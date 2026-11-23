"""Lifecycle steps S0-S13, scenarios and the 160-row totality table."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from qlf_sentinel.findings.lifecycle import Labels, Policy, step, step_traced
from qlf_sentinel.findings.model import State

from lifecycle_helpers import ACC, KEY, NO, R, day, obs, rd, run_seq, state

ROOT = Path(__file__).resolve().parents[1]
STATE_SCHEMA = Draft202012Validator(json.loads((ROOT / "schema" / "state-block.schema.json").read_text("utf-8")))
P2 = Policy(streak_needed={"G1": 2})
RUN = rd(R)


def traced(prev, o, labels=NO, policy=Policy(), run=RUN):
    return step_traced(prev, o, run, policy, labels)


# --- one test per step --------------------------------------------------------


def test_S0_idempotent_same_run_and_nothing_to_forget() -> None:
    prev = state("open", last_run=R)
    assert traced(prev, obs("error")) == (prev, "S0")
    assert traced(None, None) == (None, "S0")


def test_S1_info_reported_then_forgotten() -> None:
    new, sid = traced(None, obs("info"))
    assert (new.state, sid, new.streak, new.first_seen, new.runs_since_open) == ("reported", "S1", 1, R, None)
    again, sid = traced(state("reported"), obs("info"))
    assert (again.state, sid, again.streak, again.first_seen) == ("reported", "S1", 2, R - timedelta(days=30))
    assert traced(state("reported"), None) == (None, "S1")


def test_S2_upgrade_from_reported_is_fresh_start() -> None:
    new, sid = traced(state("reported", streak=5), obs("warning"))
    assert (new.state, sid, new.streak, new.first_seen, new.runs_since_open) == ("open", "S2", 1, R, 0)


def test_S3_accepted_label_enter_keep_and_evidence_change() -> None:
    o = obs("error")
    entered, sid = traced(state("open"), o, ACC)
    assert (entered.state, entered.accepted_hash, sid) == ("accepted", o.evidence_hash, "S3")
    kept, sid = traced(state("accepted", accepted_hash=o.evidence_hash), o, ACC)
    assert (kept.state, sid) == ("accepted", "S3")
    changed, sid = traced(state("accepted", accepted_hash=o.evidence_hash), obs("error", x=1), ACC)
    assert (changed.state, changed.runs_since_open, changed.accepted_hash, sid) == ("open", 0, o.evidence_hash, "S3")
    from_snooze, sid = traced(state("snoozed", snoozed_from="escalated", runs_since_open=3), o, ACC)
    assert (from_snooze.state, from_snooze.snoozed_from, sid) == ("accepted", None, "S3")


def test_S3_differing_hash_falls_through_without_reaccept() -> None:
    prev = state("open", accepted_hash=obs("error", old=1).evidence_hash)
    new, sid = traced(prev, obs("error"), ACC)
    assert (new.state, sid) == ("escalated", "S6")


def test_S4_accepted_label_removed() -> None:
    o = obs("warning")
    new, sid = traced(state("accepted", accepted_hash=o.evidence_hash), o, NO)
    assert (new.state, new.runs_since_open, new.accepted_hash, sid) == ("open", 0, None, "S4")


def test_S4_S5_accepted_label_removed_while_snoozed() -> None:
    o = obs("warning")
    new, sid = traced(state("accepted", accepted_hash=o.evidence_hash), o, Labels(snooze_until=R + timedelta(days=7)))
    assert (new.state, new.snoozed_from, new.runs_since_open, new.accepted_hash, sid) == ("snoozed", "open", 0, None, "S4>S5")


def test_S5_snooze_enter_keep_and_restore() -> None:
    active = Labels(snooze_until=R + timedelta(days=7))
    new, sid = traced(state("escalated"), obs("error"), active)
    assert (new.state, new.snoozed_from, new.runs_since_open, sid) == ("snoozed", "escalated", 3, "S5")
    kept, sid = traced(state("snoozed", snoozed_from="open"), obs("error"), active)
    assert (kept.state, kept.snoozed_from, kept.runs_since_open, sid) == ("snoozed", "open", 1, "S5")
    restored, sid = traced(state("snoozed", snoozed_from="open"), obs("warning"), Labels(snooze_until=R))
    assert (restored.state, restored.snoozed_from, restored.runs_since_open, sid) == ("open", None, 2, "S5>S6")
    restored, sid = traced(state("snoozed", snoozed_from="escalated", runs_since_open=3), obs("warning"), NO)
    assert (restored.state, restored.runs_since_open, sid) == ("escalated", 4, "S5>S7")


def test_S6_open_counts_and_escalates() -> None:
    new, sid = traced(state("open", runs_since_open=0), obs("error"))
    assert (new.state, new.runs_since_open, sid) == ("open", 1, "S6")
    new, sid = traced(state("open", runs_since_open=1), obs("error"))
    assert (new.state, new.runs_since_open, sid) == ("escalated", 2, "S6")


def test_S7_escalated_never_deescalates() -> None:
    new, sid = traced(state("escalated", severity="error"), obs("warning"))
    assert (new.state, new.severity, new.runs_since_open, sid) == ("escalated", "warning", 4, "S7")


def test_S8_watching_promotes_at_streak() -> None:
    new, sid = traced(state("watching", streak=1), obs("warning"), policy=P2)
    assert (new.state, new.streak, new.runs_since_open, sid) == ("open", 2, 0, "S8")
    p3 = Policy(streak_needed={"G1": 3})
    new, sid = traced(state("watching", streak=1), obs("warning"), policy=p3)
    assert (new.state, new.streak, new.runs_since_open, sid) == ("watching", 2, None, "S8")


def test_S9_resolved_reopen_inside_fresh_start_outside() -> None:
    prev = state("resolved", resolved_on=R - timedelta(days=30), streak=0, absent_runs=2, first_seen=R - timedelta(days=90))
    new, sid = traced(prev, obs("error"))
    assert (new.state, new.resolved_on, new.first_seen, sid) == ("open", None, R - timedelta(days=90), "S9")
    new, sid = traced(replace(prev, resolved_on=R - timedelta(days=31)), obs("error"))
    assert (new.state, new.first_seen, new.streak, sid) == ("open", R, 1, "S9")


def test_S10_new_problem() -> None:
    new, sid = traced(None, obs("error"))
    assert (new.state, new.runs_since_open, new.key, sid) == ("open", 0, KEY, "S10")
    new, sid = traced(None, obs("error"), policy=P2)
    assert (new.state, new.runs_since_open, sid) == ("watching", None, "S10")


def test_S11_absent_or_info_watching_is_forgotten() -> None:
    assert traced(state("watching"), None) == (None, "S11")
    assert traced(state("watching"), obs("info")) == (None, "S11")


def test_S12_absent_bookkeeping_and_resolution() -> None:
    once, sid = traced(state("escalated", absent_runs=0, streak=4), None, ACC)
    assert (once.state, once.absent_runs, once.streak, once.runs_since_open, sid) == ("escalated", 1, 0, 3, "S12")
    h = obs("error").evidence_hash
    twice, sid = traced(state("accepted", absent_runs=1, accepted_hash=h), obs("info"), NO)
    assert (twice.state, twice.resolved_on, twice.runs_since_open, twice.accepted_hash, sid) == ("resolved", R, None, h, "S12")


def test_S13_absent_resolved_kept_inside_forgotten_outside() -> None:
    prev = state("resolved", resolved_on=R - timedelta(days=30), absent_runs=2, streak=0)
    new, sid = traced(prev, None)
    assert sid == "S13" and new == replace(prev, last_run=R)
    assert traced(replace(prev, resolved_on=R - timedelta(days=31)), obs("info")) == (None, "S13")


# --- scenarios ----------------------------------------------------------------


def test_escalation_error_at_run_3_warning_at_run_5() -> None:
    errs = run_seq([(day(n), obs("error"), NO) for n in range(1, 4)])
    assert [s.state for s, _ in errs] == ["open", "open", "escalated"]
    warns = run_seq([(day(n), obs("warning"), NO) for n in range(1, 6)])
    assert [s.state for s, _ in warns] == ["open"] * 4 + ["escalated"]


def test_reopen_day_30_vs_fresh_start_day_31_and_forget_day_31() -> None:
    resolved = state("resolved", resolved_on=R, absent_runs=2, streak=0, last_run=R)
    d30, d31 = R + timedelta(days=30), R + timedelta(days=31)
    assert traced(resolved, obs("error"), run=rd(d30))[0].state == "open"
    fresh, sid = traced(resolved, obs("error"), run=rd(d31))
    assert (fresh.first_seen, fresh.streak, sid) == (d31, 1, "S9")
    assert traced(resolved, None, run=rd(d30))[0] is not None
    assert traced(resolved, None, run=rd(d31)) == (None, "S13")


def test_snooze_freezes_then_escalates_on_second_run_after() -> None:
    snooze = Labels(snooze_until=day(5))  # active on runs 2, 3, 4
    seq = [(day(1), obs("error"), NO)] + [(day(n), obs("error"), snooze) for n in range(2, 7)]
    states = run_seq(seq)
    assert [(s.state, s.runs_since_open) for s, _ in states] == [
        ("open", 0), ("snoozed", 0), ("snoozed", 0), ("snoozed", 0), ("open", 1), ("escalated", 2)]
    assert [sid for _, sid in states] == ["S10", "S5", "S5", "S5", "S5>S6", "S6"]


def test_accept_change_no_reaccept_then_reaccept_after_removal() -> None:
    a, b = obs("error", v="A"), obs("error", v="B")
    states = run_seq([
        (day(1), a, NO), (day(2), a, ACC),     # accepted(A)
        (day(3), b, ACC),                       # evidence changes -> open, hash A kept
        (day(4), b, ACC),                       # label still on: no re-accept
        (day(5), b, NO),                        # label removed for one observed run
        (day(6), b, ACC),                       # re-added -> accepted(B)
    ])
    assert [s.state for s, _ in states] == ["open", "accepted", "open", "open", "escalated", "accepted"]
    assert states[3][0].accepted_hash == a.evidence_hash and states[3][1] == "S6"
    assert states[4][0].accepted_hash is None
    assert states[5][0].accepted_hash == b.evidence_hash


def test_no_spurious_reopen_after_absent_run_with_label_removed() -> None:
    a = obs("error", v="A")
    states = run_seq([(day(1), a, NO), (day(2), a, ACC), (day(3), None, NO), (day(4), a, ACC)])
    assert [s.state for s, _ in states] == ["open", "accepted", "accepted", "accepted"]
    assert states[3][1] == "S3" and states[2][0].accepted_hash == a.evidence_hash


@pytest.mark.parametrize("returning,final", [("B", "open"), ("A", "accepted")])
def test_no_auto_accept_after_resolution(returning: str, final: str) -> None:
    a = obs("error", v="A")
    ret = obs("error", v=returning)
    states = run_seq([
        (day(1), a, NO), (day(2), a, ACC),      # accepted(A)
        (day(3), None, ACC), (day(4), None, ACC),  # resolved after 2 absent runs, hash A kept
        (day(5), ret, ACC),                      # S9 inside the window -> open
        (day(6), ret, ACC),
    ])
    assert states[3][0].state == "resolved" and states[3][0].accepted_hash == a.evidence_hash
    assert (states[4][0].state, states[4][1]) == ("open", "S9")
    assert states[5][0].state == final
    assert states[5][1] == ("S6" if returning == "B" else "S3")


def test_idempotent_same_run_twice() -> None:
    first = step(state("open"), obs("error"), RUN, Policy(), NO)
    assert step(first, obs("error"), RUN, Policy(), NO) == first
    assert step(first, None, RUN, Policy(), NO) == first


def test_mismatched_key_is_rejected() -> None:
    other = replace(state("open"), key="0" * 64)
    with pytest.raises(ValueError):
        step(other, obs("error"), RUN, Policy(), NO)


def test_run_must_be_rundate() -> None:
    with pytest.raises(TypeError):
        step(None, obs("error"), R, Policy(), NO)  # type: ignore[arg-type]


# --- totality table -----------------------------------------------------------

TABLE = json.loads((Path(__file__).parent / "fixtures" / "lifecycle_table.json").read_text("utf-8"))
EVID = {sev: obs(sev) for sev in ("info", "warning", "error")}
LABELS = {
    "none": Labels(),
    "accepted": Labels(accepted=True),
    "snooze active": Labels(snooze_until=R + timedelta(days=7)),
    "snooze expired": Labels(snooze_until=R - timedelta(days=1)),
}


def _table_prev(name: str, row_hash: str) -> State | None:
    if name == "None":
        return None
    ib = dict(absent_runs=1, streak=0)
    common = dict(evidence_hash=row_hash)
    return {
        "watching": lambda: state("watching", streak=1, **common),
        "open": lambda: state("open", runs_since_open=1, **ib, **common),
        "escalated": lambda: state("escalated", runs_since_open=3, **ib, **common),
        "snoozed(open)": lambda: state("snoozed", snoozed_from="open", runs_since_open=1, **ib, **common),
        "snoozed(escalated)": lambda: state("snoozed", snoozed_from="escalated", runs_since_open=3, **ib, **common),
        "accepted": lambda: state("accepted", accepted_hash=row_hash, runs_since_open=0, **ib, **common),
        "resolved(in)": lambda: state("resolved", resolved_on=R - timedelta(days=10), absent_runs=2, streak=0, **common),
        "resolved(out)": lambda: state("resolved", resolved_on=R - timedelta(days=31), absent_runs=2, streak=0, **common),
        "reported": lambda: state("reported", streak=1, evidence_hash=EVID["info"].evidence_hash),
    }[name]()


def test_table_shape() -> None:
    rows = TABLE["rows"]
    assert len(rows) == 160
    assert len({(r["prev"], r["obs"], r["labels"]) for r in rows}) == 160


@pytest.mark.parametrize("row", TABLE["rows"], ids=lambda r: f"{r['prev']}|{r['obs']}|{r['labels']}")
def test_totality_table(row: dict) -> None:
    o = None if row["obs"] == "absent" else EVID[row["obs"]]
    row_hash = (o or EVID["warning"]).evidence_hash
    prev = _table_prev(row["prev"], row_hash)
    result, sid = step_traced(prev, o, RUN, P2, LABELS[row["labels"]])
    assert (result.state if result else None, sid) == (row["state"], row["step"])
    if result is not None:
        STATE_SCHEMA.validate(result.to_json())
        assert result.last_run == R
        if prev is not None and (o is None or o.severity == "info"):  # absent/info keep accepted_hash
            assert result.accepted_hash == prev.accepted_hash


@pytest.mark.parametrize(
    "kw",
    [dict(escalate_after={"error": 2}), dict(streak_needed={"G1": 0}), dict(resolve_after_absent=0),
     dict(reopen_window_days=-1), dict(streak_needed_default=True)],
)
def test_policy_validation(kw) -> None:
    with pytest.raises(ValueError):
        Policy(**kw)


def test_policy_is_immutable_and_per_rule() -> None:
    src = {"G1": 3}
    p = Policy(streak_needed=src)
    src["G1"] = 9
    assert p.streak_needed_for("G1") == 3 and p.streak_needed_for("R2") == 1
    with pytest.raises(TypeError):
        p.streak_needed["G1"] = 5  # type: ignore[index]
