"""Observation and persisted State models."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Mapping

from .key import canonical_client, canonical_rule, finding_key

SEVERITIES = ("info", "warning", "error")
CONFIDENCES = ("confirmed", "lead")
STATES = ("watching", "open", "escalated", "resolved", "snoozed", "accepted", "reported")
ISSUE_BEARING = frozenset({"open", "escalated", "snoozed", "accepted"})
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SEMVER = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _check_evidence(evidence: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(evidence, Mapping):
        raise ValueError("evidence must be a mapping")
    out: dict[str, Any] = {}
    for k, v in evidence.items():
        if not isinstance(k, str):
            raise ValueError("evidence keys must be strings")
        if isinstance(v, list):
            if not all(isinstance(i, str) for i in v):
                raise ValueError(f"evidence[{k!r}] must be a list of strings")
            out[k] = list(v)
        elif v is None or isinstance(v, (str, bool, int, float)):
            if isinstance(v, float) and v != v:
                raise ValueError(f"evidence[{k!r}] is NaN")
            out[k] = v
        else:
            raise ValueError(f"evidence[{k!r}] has unsupported type {type(v).__name__}")
    return out


@dataclass(frozen=True)
class Observation:
    rule: str
    client: str
    subject: str
    severity: str
    confidence: str
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        canonical_rule(self.rule)
        if canonical_client(self.client) != self.client:
            raise ValueError(f"client must be canonical: {self.client!r}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"invalid severity: {self.severity!r}")
        if self.confidence not in CONFIDENCES:
            raise ValueError(f"invalid confidence: {self.confidence!r}")
        object.__setattr__(self, "evidence", _check_evidence(self.evidence))
        object.__setattr__(self, "key", finding_key(self.rule, self.client, self.subject))
        object.__setattr__(self, "evidence_hash", hashlib.sha256(canonical_json(self.evidence)).hexdigest())

    key: str = field(init=False, repr=False, compare=False)
    evidence_hash: str = field(init=False, compare=False)

    @property
    def is_problem(self) -> bool:
        return self.severity in ("warning", "error")


@dataclass(frozen=True)
class State:
    """Persisted per-key state; mirrors ``state-block.schema.json``."""

    key: str
    state: str
    severity: str
    first_seen: date
    last_seen: date
    last_run: date
    streak: int
    runs_since_open: int | None
    absent_runs: int
    resolved_on: date | None
    snoozed_from: str | None
    accepted_hash: str | None
    evidence_hash: str
    rule_set_version: str

    def __post_init__(self) -> None:
        if not _HEX64.match(self.key) or not _HEX64.match(self.evidence_hash):
            raise ValueError("key and evidence_hash must be 64 lowercase hex")
        if self.accepted_hash is not None and not _HEX64.match(self.accepted_hash):
            raise ValueError("accepted_hash must be 64 lowercase hex or None")
        if self.state not in STATES or self.severity not in SEVERITIES:
            raise ValueError(f"invalid state/severity: {self.state}/{self.severity}")
        for name in ("first_seen", "last_seen", "last_run"):
            if type(getattr(self, name)) is not date:
                raise ValueError(f"{name} must be a date")
        if self.resolved_on is not None and type(self.resolved_on) is not date:
            raise ValueError("resolved_on must be a date or None")
        for name in ("streak", "absent_runs"):
            v = getattr(self, name)
            if type(v) is not int or v < 0:
                raise ValueError(f"{name} must be an int >= 0")
        if not _SEMVER.match(self.rule_set_version):
            raise ValueError("rule_set_version must be semver")
        # Structural invariants that every state produced by step() satisfies.
        counted = self.state in ISSUE_BEARING
        if counted != (type(self.runs_since_open) is int and self.runs_since_open >= 0):
            raise ValueError(f"runs_since_open must be an int >= 0 exactly for issue-bearing states ({self.state})")
        if (self.state == "snoozed") != (self.snoozed_from in ("open", "escalated")):
            raise ValueError("snoozed_from must be open/escalated exactly when state is snoozed")
        if (self.state == "resolved") != (self.resolved_on is not None):
            raise ValueError("resolved_on must be set exactly when state is resolved")
        if (self.state == "reported") != (self.severity == "info"):
            raise ValueError("severity is info exactly when state is reported")

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        for name in ("first_seen", "last_seen", "last_run", "resolved_on"):
            if d[name] is not None:
                d[name] = d[name].isoformat()
        return d

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> "State":
        kw = dict(d)
        for name in ("first_seen", "last_seen", "last_run", "resolved_on"):
            if kw.get(name) is not None:
                kw[name] = date.fromisoformat(kw[name])
        return cls(**kw)
