"""Sample report inputs shared by tests and the cross-process determinism check."""

from __future__ import annotations

from datetime import date

from qlf_sentinel.clock import RunDate
from qlf_sentinel.findings.model import Observation, State
from qlf_sentinel.report.build import FindingRecord, RunMeta

H40 = "0123456789abcdef0123456789abcdef01234567"
SECRET = "LICENSED-XYZZY-7731"
VISIBILITY = {"iso4217": "public", "iso3166": "public", "asset-identifiers-data": "private"}


def meta() -> RunMeta:
    return RunMeta("0.0.0", "0.1.0", "2026-11-23-weekly", RunDate.parse("2026-11-23"), H40, ("L1", "L0"))


def clients() -> list[dict]:
    def c(name, vis):
        return {"registry": name, "visibility": vis, "tag": "v1.0.0", "tag_commit": H40,
                "main_commit": H40, "contract": {f"CC-{i}": True for i in range(1, 7)}}
    return [c("iso4217", "public"), c("asset-identifiers-data", "private"), c("iso3166", "public")]


def record(rule, client, subject, severity, state="open", issue=None, **evidence) -> FindingRecord:
    o = Observation(rule, client, subject, severity, "confirmed", evidence or {"n": 1})
    d = date(2026, 11, 23)
    s = State(key=o.key, state=state, severity=severity, first_seen=date(2026, 11, 2), last_seen=d,
              last_run=d, streak=2, runs_since_open=None if state in ("watching", "reported") else 1,
              absent_runs=0, resolved_on=None, snoozed_from=None, accepted_hash=None,
              evidence_hash=o.evidence_hash, rule_set_version="0.1.0")
    return FindingRecord(o, s, issue)


def records() -> list[FindingRecord]:
    return [
        record("G2", "iso4217", "tag:v1.0.0", "warning", issue="slimissa/iso4217#4"),
        record("G1", "iso3166", "code:XK", "error", note="ünïcode é"),
        record("R1", "iso4217", "date:2026-11-20", "info", state="reported"),
        record("G1", "iso4217", "url:https://example.com/a?b=1", "error"),
        record("S3", "asset-identifiers-data", f"tag:{SECRET}", "error", state="escalated",
               leaked=SECRET, rows=[SECRET, "x"]),
        record("G1", "asset-identifiers-data", "snapshot:2026-11", "warning"),
        record("G1", "iso3166", "code:AA", "error"),
    ]
