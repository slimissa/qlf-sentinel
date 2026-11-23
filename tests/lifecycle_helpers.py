"""Shared builders for lifecycle tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

from qlf_sentinel.clock import RunDate
from qlf_sentinel.findings.key import finding_key
from qlf_sentinel.findings.lifecycle import Labels, Policy, step_traced
from qlf_sentinel.findings.model import Observation, State

RULE, CLIENT, SUBJECT = "G1", "iso4217", "tag:v1.0.0"
KEY = finding_key(RULE, CLIENT, SUBJECT)
R = date(2026, 11, 23)


def obs(severity: str = "error", **evidence) -> Observation:
    return Observation(RULE, CLIENT, SUBJECT, severity, "confirmed", evidence or {"kind": severity})


def rd(d: date) -> RunDate:
    return RunDate(d)


def day(n: int) -> date:
    """Run n (1-based) on a weekly cadence starting 2026-11-02."""
    return date(2026, 11, 2) + timedelta(days=7 * (n - 1))


def state(name: str, **kw) -> State:
    rso = {"open": 1, "escalated": 3, "snoozed": 1, "accepted": 0}.get(name)
    base = dict(
        key=KEY, state=name, severity="info" if name == "reported" else "warning",
        first_seen=R - timedelta(days=30), last_seen=R - timedelta(days=7), last_run=R - timedelta(days=7),
        streak=1, runs_since_open=rso, absent_runs=0,
        resolved_on=R - timedelta(days=10) if name == "resolved" else None,
        snoozed_from="open" if name == "snoozed" else None,
        accepted_hash=None, evidence_hash=obs("warning").evidence_hash, rule_set_version="0.0.0",
    )
    base.update(kw)
    return State(**base)


def run_seq(steps, policy: Policy | None = None, prev: State | None = None):
    """steps: iterable of (date, Observation|None, Labels). Returns [(state, step_id)]."""
    policy = policy or Policy()
    out = []
    for d, o, lab in steps:
        prev, sid = step_traced(prev, o, rd(d), policy, lab)
        out.append((prev, sid))
    return out


NO = Labels()
ACC = Labels(accepted=True)
__all__ = ["RULE", "CLIENT", "SUBJECT", "KEY", "R", "obs", "rd", "day", "state", "run_seq", "NO", "ACC", "replace"]
