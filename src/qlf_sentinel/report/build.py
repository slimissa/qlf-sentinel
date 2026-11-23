"""Deterministic report builder and public/private segregation."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

from jsonschema import Draft202012Validator

from ..clock import RunDate
from ..findings.model import Observation, State

REPORT_FORMAT = "1.0.0"
_SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}  # severity desc
_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schema" / "sentinel-report.schema.json"


class ReportError(ValueError):
    """The report inputs are inconsistent or the report fails its schema."""


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_PATH.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class RunMeta:
    sentinel_version: str
    rule_set_version: str
    run_id: str
    run_date: RunDate
    commit: str | None = None
    layers: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class FindingRecord:
    observation: Observation
    state: State
    issue: str | None = None


def _counts(findings: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    out = {"error": 0, "warning": 0, "info": 0}
    for f in findings:
        out[f["severity"]] += 1
    return out


def _sort_key(f: Mapping[str, Any]) -> tuple:
    return (_SEVERITY_RANK[f["severity"]], f["client"], f["rule"], f["subject"])


def _finding(rec: FindingRecord) -> dict[str, Any]:
    o, s = rec.observation, rec.state
    if o.key != s.key:
        raise ReportError(f"observation and state keys differ for {o.rule}/{o.client}/{o.subject}")
    return {
        "key": s.key, "rule": o.rule, "client": o.client, "subject": o.subject,
        "severity": s.severity, "confidence": o.confidence, "state": s.state,
        "first_seen": s.first_seen.isoformat(), "last_seen": s.last_seen.isoformat(),
        "streak": s.streak, "evidence": copy.deepcopy(dict(o.evidence)), "issue": rec.issue,
    }


def build_report(run_meta: RunMeta, clients: Iterable[Mapping[str, Any]],
                 findings_with_state: Iterable[FindingRecord]) -> dict[str, Any]:
    findings = sorted((_finding(r) for r in findings_with_state), key=_sort_key)
    keys = [f["key"] for f in findings]
    if len(set(keys)) != len(keys):
        raise ReportError("duplicate finding key")
    client_list = sorted((copy.deepcopy(dict(c)) for c in clients), key=lambda c: c.get("registry", ""))
    names = [c.get("registry") for c in client_list]
    if len(set(names)) != len(names):
        raise ReportError("duplicate client registry")
    unknown = {f["client"] for f in findings} - set(names)
    if unknown:
        raise ReportError(f"findings for undeclared clients: {sorted(unknown)}")
    return {
        "report_format": REPORT_FORMAT,
        "sentinel_version": run_meta.sentinel_version,
        "rule_set_version": run_meta.rule_set_version,
        "run": {"id": run_meta.run_id, "date": run_meta.run_date.isoformat(),
                "commit": run_meta.commit, "layers": sorted(run_meta.layers)},
        "clients": client_list,
        "findings": findings,
        "private_summary": [],
        "summary": _counts(findings),
    }


def validate(report: Mapping[str, Any]) -> None:
    errors = sorted(_validator().iter_errors(report), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        raise ReportError(f"report fails schema at {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}")


def serialize(report: Mapping[str, Any]) -> bytes:
    validate(report)
    text = json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2)
    return (text + "\n").encode("utf-8")


def split_public_private(report: Mapping[str, Any],
                         visibility_map: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (public, private). Fails closed on any client without a known visibility."""
    for c in report["clients"]:
        vis = visibility_map.get(c["registry"])
        if vis not in ("public", "private"):
            raise ReportError(f"no visibility for client {c['registry']!r}")
        if c["visibility"] != vis:
            raise ReportError(f"visibility mismatch for client {c['registry']!r}")
    for f in report["findings"]:
        if visibility_map.get(f["client"]) not in ("public", "private"):
            raise ReportError(f"no visibility for client {f['client']!r}")

    private_clients = sorted({c for c, v in visibility_map.items() if v == "private"}
                             & ({c["registry"] for c in report["clients"]} | {f["client"] for f in report["findings"]}))
    private_summary = []
    for name in private_clients:
        counts = _counts(f for f in report["findings"] if f["client"] == name)
        private_summary.append({"client": name, **counts})

    public_findings = [copy.deepcopy(f) for f in report["findings"] if visibility_map[f["client"]] == "public"]
    public = {
        "report_format": report["report_format"],
        "sentinel_version": report["sentinel_version"],
        "rule_set_version": report["rule_set_version"],
        "run": copy.deepcopy(report["run"]),
        "clients": [copy.deepcopy(c) for c in report["clients"] if visibility_map[c["registry"]] == "public"],
        "findings": public_findings,
        "private_summary": private_summary,
        "summary": _counts(public_findings),
    }
    private = copy.deepcopy(dict(report))
    private["private_summary"] = copy.deepcopy(private_summary)
    private["summary"] = _counts(private["findings"])
    return public, private
