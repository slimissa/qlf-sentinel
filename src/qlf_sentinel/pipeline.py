"""Evaluate pipeline: snapshots -> rules -> lifecycle -> report.

Pure apart from its inputs: no clock, no network, no environment. The same inputs give byte-identical
reports.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, Mapping

from .clients import ledger as ledger_mod
from .clients.snapshot import ClientSnapshot
from .clock import RunDate
from .config import Config
from .findings.key import finding_key
from .findings.lifecycle import Labels, Policy, step
from .findings.model import Observation, State
from .report.build import FindingRecord, RunMeta, build_report, serialize, split_public_private
from .rules import RULE_SET_VERSION
from .rules.base import RuleContext
from .rules.release import evaluate_all

_VERSION_FILE = Path(__file__).resolve().parents[2] / "VERSION"


class PipelineError(ValueError):
    """The pipeline inputs are inconsistent."""


@dataclass(frozen=True)
class Tracked:
    """A persisted finding state with the identity needed to report it when it is not observed."""

    state: State
    rule: str
    client: str
    subject: str
    confidence: str

    def __post_init__(self) -> None:
        if finding_key(self.rule, self.client, self.subject) != self.state.key:
            raise PipelineError(f"tracked identity does not match key for {self.rule}/{self.client}/{self.subject}")

    def to_dict(self) -> dict[str, Any]:
        return {"rule": self.rule, "client": self.client, "subject": self.subject,
                "confidence": self.confidence, "state": self.state.to_json()}


def sentinel_version() -> str:
    return _VERSION_FILE.read_text(encoding="utf-8").strip()


def evaluate(
    snapshots: Iterable[ClientSnapshot],
    ledger: Mapping[str, Any],
    prev_states: Mapping[str, Tracked],
    labels_by_key: Mapping[str, Labels],
    run: RunDate,
    policy: Policy,
    config: Config,
) -> tuple[bytes, bytes, dict[str, Tracked], dict]:
    policy = replace(policy, rule_set_version=RULE_SET_VERSION)
    visibility = config.visibility_map
    snaps = sorted(snapshots, key=lambda s: s.client)
    names = [s.client for s in snaps]
    if len(set(names)) != len(names):
        raise PipelineError("more than one snapshot for a client")
    for s in snaps:
        if visibility.get(s.client) != s.visibility:
            raise PipelineError(f"snapshot {s.client} is not declared with visibility {s.visibility} in sentinel.toml")
        if s.collected_on != run.value:
            raise PipelineError(f"snapshot {s.client} was collected on {s.collected_on}, not {run}")

    new_ledger = dict(ledger)
    observations: dict[str, Observation] = {}
    for s in snaps:
        new_ledger, events = ledger_mod.update(new_ledger, s)
        for o in evaluate_all(RuleContext(s, run, tuple(events))):
            observations[o.key] = o

    present = set(names)
    new_states: dict[str, Tracked] = {k: t for k, t in prev_states.items() if t.client not in present}
    keys = set(observations) | {k for k, t in prev_states.items() if t.client in present}
    records: list[FindingRecord] = []
    for key in sorted(keys):
        prev = prev_states.get(key)
        obs = observations.get(key)
        state = step(prev.state if prev else None, obs, run, policy, labels_by_key.get(key, Labels()))
        if state is None:
            continue
        ident = obs or prev
        assert ident is not None
        tracked = Tracked(state, ident.rule, ident.client, ident.subject, ident.confidence)
        new_states[key] = tracked
        shown = obs if obs is not None else Observation(
            tracked.rule, tracked.client, tracked.subject, state.severity, tracked.confidence, {})
        records.append(FindingRecord(shown, state))

    clients = [{
        "registry": s.client,
        "visibility": s.visibility,
        "tag": s.latest_tag,
        "tag_commit": s.tags[s.latest_tag] if s.latest_tag else None,
        "main_commit": s.main_commit,
        "contract": {k: v.ok for k, v in s.contract.items()},
    } for s in snaps]
    meta = RunMeta(sentinel_version(), RULE_SET_VERSION, f"run-{run}", run, None, ())
    full = build_report(meta, clients, records)
    public, private = split_public_private(full, visibility)
    return serialize(public), serialize(private), dict(sorted(new_states.items())), new_ledger


def dumps_states(states: Mapping[str, Tracked]) -> str:
    return json.dumps({"findings": [states[k].to_dict() for k in sorted(states)]},
                      sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def loads_states(text: str) -> dict[str, Tracked]:
    from ._schemas import first_error
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PipelineError(f"states file is not JSON: {exc}") from exc
    if not isinstance(data, dict) or set(data) != {"findings"} or not isinstance(data["findings"], list):
        raise PipelineError("states file must be an object with a findings array")
    out: dict[str, Tracked] = {}
    for i, item in enumerate(data["findings"]):
        if not isinstance(item, dict) or set(item) != {"rule", "client", "subject", "confidence", "state"}:
            raise PipelineError(f"states file findings[{i}] has the wrong keys")
        error = first_error("state-block", item["state"])
        if error:
            raise PipelineError(f"states file findings[{i}].state invalid at {error}")
        try:
            t = Tracked(State.from_json(item["state"]), item["rule"], item["client"], item["subject"], item["confidence"])
        except (TypeError, ValueError) as exc:
            raise PipelineError(f"states file findings[{i}] is inconsistent: {exc}") from exc
        if t.state.key in out:
            raise PipelineError(f"states file repeats key {t.state.key}")
        out[t.state.key] = t
    return out
