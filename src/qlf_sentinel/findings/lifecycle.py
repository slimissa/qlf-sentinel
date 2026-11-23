"""Deterministic finding lifecycle (Task 4, steps S0-S13).

``step_traced`` returns the new state and the ID of the step that decided it;
``step`` returns only the state. Both are pure: no clock, no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from types import MappingProxyType
from typing import Mapping

from ..clock import RunDate
from .model import ISSUE_BEARING, Observation, State

__all__ = ["Labels", "Policy", "step", "step_traced"]


def _frozen_map(m: Mapping[str, int]) -> Mapping[str, int]:
    return MappingProxyType(dict(m))


@dataclass(frozen=True)
class Policy:
    streak_needed: Mapping[str, int] = field(default_factory=dict)
    streak_needed_default: int = 1
    escalate_after: Mapping[str, int] = field(default_factory=lambda: {"error": 2, "warning": 4})
    resolve_after_absent: int = 2
    reopen_window_days: int = 30
    rule_set_version: str = "0.0.0"

    def __post_init__(self) -> None:
        object.__setattr__(self, "streak_needed", _frozen_map(self.streak_needed))
        object.__setattr__(self, "escalate_after", _frozen_map(self.escalate_after))
        if set(self.escalate_after) != {"error", "warning"}:
            raise ValueError("escalate_after needs exactly error and warning")
        for v in [self.streak_needed_default, self.resolve_after_absent, *self.streak_needed.values(),
                  *self.escalate_after.values()]:
            if type(v) is not int or v < 1:
                raise ValueError("policy counts must be ints >= 1")
        if type(self.reopen_window_days) is not int or self.reopen_window_days < 0:
            raise ValueError("reopen_window_days must be an int >= 0")

    def streak_needed_for(self, rule: str) -> int:
        return self.streak_needed.get(rule, self.streak_needed_default)


@dataclass(frozen=True)
class Labels:
    snooze_until: date | None = None
    accepted: bool = False


def _in_window(prev: State, run: date, policy: Policy) -> bool:
    assert prev.resolved_on is not None
    return 0 <= (run - prev.resolved_on).days <= policy.reopen_window_days


def _fresh_start(obs: Observation, run: date, policy: Policy) -> State:
    watching = policy.streak_needed_for(obs.rule) > 1
    return State(
        key=obs.key, state="watching" if watching else "open", severity=obs.severity,
        first_seen=run, last_seen=run, last_run=run, streak=1,
        runs_since_open=None if watching else 0, absent_runs=0, resolved_on=None,
        snoozed_from=None, accepted_hash=None, evidence_hash=obs.evidence_hash,
        rule_set_version=policy.rule_set_version,
    )


def _observed(prev: State, obs: Observation, run: date, policy: Policy, labels: Labels, **changes) -> State:
    """OB, plus last_run, rule_set_version and the accepted_hash rule for problem runs."""
    base = dict(
        streak=prev.streak + 1, absent_runs=0, last_seen=run, last_run=run,
        severity=obs.severity, evidence_hash=obs.evidence_hash,
        rule_set_version=policy.rule_set_version,
    )
    if not labels.accepted:
        base["accepted_hash"] = None
    base.update(changes)
    return replace(prev, **base)


def step_traced(
    prev: State | None, obs: Observation | None, run: RunDate, policy: Policy, labels: Labels
) -> tuple[State | None, str]:
    if not isinstance(run, RunDate):
        raise TypeError("run must be a RunDate")
    if prev is not None and obs is not None and prev.key != obs.key:
        raise ValueError("prev and obs describe different findings")
    r = run.value
    problem = obs is not None and obs.is_problem
    info = obs is not None and obs.severity == "info"
    s = prev.state if prev is not None else None
    snooze_active = labels.snooze_until is not None and r < labels.snooze_until

    # S0 Idempotent
    if prev is not None and prev.last_run == r:
        return prev, "S0"
    if prev is None and obs is None:
        return None, "S0"

    # S1 Info only
    if info and s in (None, "reported"):
        assert obs is not None
        return State(
            key=obs.key, state="reported", severity="info",
            first_seen=prev.first_seen if prev else r, last_seen=r, last_run=r,
            streak=prev.streak + 1 if prev else 1, runs_since_open=None, absent_runs=0,
            resolved_on=None, snoozed_from=None, accepted_hash=None,
            evidence_hash=obs.evidence_hash, rule_set_version=policy.rule_set_version,
        ), "S1"
    if obs is None and s == "reported":
        return None, "S1"

    if problem:
        assert obs is not None
        # S2 Upgrade from reported
        if s == "reported":
            return _fresh_start(obs, r, policy), "S2"

        # S3 Accepted label, entering or keeping
        if labels.accepted and s in ISSUE_BEARING:
            assert prev is not None
            if s == "accepted":
                if obs.evidence_hash == prev.accepted_hash:
                    return _observed(prev, obs, r, policy, labels), "S3"
                return _observed(prev, obs, r, policy, labels, state="open", runs_since_open=0), "S3"
            if prev.accepted_hash is None or prev.accepted_hash == obs.evidence_hash:
                return _observed(prev, obs, r, policy, labels, state="accepted",
                                 accepted_hash=obs.evidence_hash, snoozed_from=None), "S3"
            # differs: fall through to S5-S8

        # S4 Accepted label removed (labels.accepted is false here, so OB clears accepted_hash)
        if s == "accepted" and not labels.accepted:
            assert prev is not None
            if snooze_active:
                return _observed(prev, obs, r, policy, labels, state="snoozed",
                                 snoozed_from="open", runs_since_open=0), "S4>S5"
            return _observed(prev, obs, r, policy, labels, state="open", runs_since_open=0), "S4"

        # S5 Snooze
        trace = ""
        cur = prev
        if s in ("open", "escalated", "snoozed"):
            assert prev is not None
            if snooze_active:
                return _observed(prev, obs, r, policy, labels, state="snoozed",
                                 snoozed_from=prev.snoozed_from if s == "snoozed" else s), "S5"
            if s == "snoozed":
                assert prev.snoozed_from is not None
                cur = replace(prev, state=prev.snoozed_from, snoozed_from=None)
                s = cur.state
                trace = "S5>"

        # S6 Open
        if s == "open":
            assert cur is not None and cur.runs_since_open is not None
            rso = cur.runs_since_open + 1
            new = "escalated" if rso >= policy.escalate_after[obs.severity] else "open"
            return _observed(cur, obs, r, policy, labels, state=new, runs_since_open=rso), trace + "S6"

        # S7 Escalated (a severity drop never de-escalates)
        if s == "escalated":
            assert cur is not None and cur.runs_since_open is not None
            return _observed(cur, obs, r, policy, labels, runs_since_open=cur.runs_since_open + 1), trace + "S7"

        # S8 Watching
        if s == "watching":
            assert prev is not None
            nxt = _observed(prev, obs, r, policy, labels)
            if nxt.streak >= policy.streak_needed_for(obs.rule):
                nxt = replace(nxt, state="open", runs_since_open=0)
            return nxt, "S8"

        # S9 Resolved, observed
        if s == "resolved":
            assert prev is not None
            if _in_window(prev, r, policy):
                return _observed(prev, obs, r, policy, labels, state="open",
                                 runs_since_open=0, resolved_on=None), "S9"
            return _fresh_start(obs, r, policy), "S9"

        # S10 New
        if s is None:
            return _fresh_start(obs, r, policy), "S10"

        raise AssertionError(f"unreachable: problem observation on state {s!r}")  # pragma: no cover

    # Absent or info from here on; prev is not None and not reported.
    assert prev is not None
    # S11 Absent or info, watching
    if s == "watching":
        return None, "S11"

    # S12 Absent or info, issue-bearing -> AB (accepted_hash always kept)
    if s in ISSUE_BEARING:
        absent = prev.absent_runs + 1
        if absent >= policy.resolve_after_absent:
            return replace(prev, streak=0, absent_runs=absent, last_run=r, state="resolved",
                           resolved_on=r, runs_since_open=None, snoozed_from=None), "S12"
        return replace(prev, streak=0, absent_runs=absent, last_run=r), "S12"

    # S13 Absent or info, resolved
    if s == "resolved":
        if _in_window(prev, r, policy):
            return replace(prev, last_run=r), "S13"
        return None, "S13"

    raise AssertionError(f"unreachable: state {s!r}")  # pragma: no cover


def step(prev: State | None, obs: Observation | None, run: RunDate, policy: Policy, labels: Labels) -> State | None:
    return step_traced(prev, obs, run, policy, labels)[0]
