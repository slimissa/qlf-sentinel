"""Release rules R1-R5 and C1 over every fixture scenario, plus targeted cases."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from qlf_sentinel.clients.collect import collect
from qlf_sentinel.clients.ledger import LedgerEvent
from qlf_sentinel.clients.snapshot import Checksums, ReleaseCommit
from qlf_sentinel.clock import RunDate
from qlf_sentinel.config import ClientConfig
from qlf_sentinel.rules import RULE_SET_VERSION
from qlf_sentinel.rules.base import EvidenceError, RuleContext, observe
from qlf_sentinel.rules.release import C1, R1, R2, R4, R5, RULES, evaluate_all

import repo_builder as rb

RUN = RunDate.parse("2026-11-23")

# scenario -> sorted [(rule, subject, severity)] at run 2026-11-23, empty ledger.
EXPECTED = {
    "healthy": [("C1", "contract:CC-4", "info")],
    "untagged-release": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                         ("C1", "contract:CC-4", "info"), ("R2", "tag:v1.9.5", "error")],
    "no-release-chain": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                         ("C1", "contract:CC-4", "info"), ("R1", "version:missing", "error")],
    "annotated-tags": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-4", "info")],
    "manifest-mismatch": [("C1", "contract:CC-3", "info"), ("C1", "contract:CC-4", "info"),
                          ("R3", "pin:registry_release.json", "error"), ("R4", "pin:checksums.json", "error")],
    "in-progress": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"), ("C1", "contract:CC-4", "info")],
    "version-behind": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                       ("C1", "contract:CC-4", "info"), ("R1", "version:behind", "error")],
    "noise-tags": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"), ("C1", "contract:CC-4", "info")],
}


@pytest.fixture(scope="module")
def snaps(tmp_path_factory):
    root = tmp_path_factory.mktemp("rules")
    return {name: collect(ClientConfig(name, f"fixtures/{name}", rb.VISIBILITY[name]), fn(root).path, RUN)
            for name, fn in rb.SCENARIOS.items()}


def test_expected_table_covers_every_scenario() -> None:
    assert set(EXPECTED) == set(rb.SCENARIOS)


@pytest.mark.parametrize("name", list(rb.SCENARIOS))
def test_every_rule_over_every_scenario(snaps, name) -> None:
    obs = evaluate_all(RuleContext(snaps[name], RUN))
    assert sorted((o.rule, o.subject, o.severity) for o in obs) == EXPECTED[name]
    assert all(o.client == name for o in obs)


def test_evidence_values(snaps) -> None:
    by = {(o.rule, o.subject): o for n in snaps for o in evaluate_all(RuleContext(snaps[n], RUN))
          if o.client in ("untagged-release", "manifest-mismatch", "no-release-chain", "version-behind")}
    r2 = by[("R2", "tag:v1.9.5")].evidence
    assert r2 == {"version": "1.9.5", "release_commit": snaps["untagged-release"].main_commit, "tag_commit": None}
    assert by[("R3", "pin:registry_release.json")].evidence == {"mismatched_paths": ["data.json"], "count": 1}
    assert by[("R4", "pin:checksums.json")].evidence == {"mismatched_paths": ["data.json", "gone.json"], "count": 2}
    assert by[("R1", "version:missing")].evidence == {"version_main": None, "latest_tag": None, "reason": "VERSION is absent at main"}
    assert by[("R1", "version:behind")].evidence["latest_tag"] == "v1.1.0"


def _with_release(snap, version: str, commit_date: date, tagged: bool, tag_commit: str | None = None):
    rc = ReleaseCommit(version, "e" * 40, commit_date)
    tags = dict(snap.tags)
    if tagged:
        tags[f"v{version}"] = tag_commit or rc.commit
    latest = max(tags, key=lambda t: tuple(int(x) for x in t[1:].split("."))) if tags else None
    return dataclasses.replace(snap, release_commits=snap.release_commits + (rc,), tags=tags, latest_tag=latest,
                               version_main=version)


def test_r2_one_day_grace(snaps) -> None:
    base = snaps["healthy"]
    same_day = _with_release(base, "1.3.0", date(2026, 11, 23), tagged=False)
    assert [o for o in evaluate_all(RuleContext(same_day, RUN)) if o.rule in ("R1", "R2")] == []
    next_day = RunDate.parse("2026-11-24")
    obs = [(o.rule, o.subject) for o in evaluate_all(RuleContext(same_day, next_day)) if o.rule in ("R1", "R2")]
    assert obs == [("R2", "tag:v1.3.0")]


def test_r2_tag_on_wrong_commit(snaps) -> None:
    s = _with_release(snaps["healthy"], "1.3.0", date(2026, 11, 1), tagged=True, tag_commit="f" * 40)
    [o] = R2().evaluate(RuleContext(s, RUN))
    assert o.evidence == {"version": "1.3.0", "release_commit": "e" * 40, "tag_commit": "f" * 40}


def test_r1_yields_to_r2_for_the_same_version(snaps) -> None:
    s = snaps["untagged-release"]  # VERSION 1.9.5 > v1.9.4 with an untagged release commit
    assert R2().evaluate(RuleContext(s, RUN)) and R1().evaluate(RuleContext(s, RUN)) == []
    rules = {o.rule for o in evaluate_all(RuleContext(s, RUN))}
    assert "R2" in rules and "R1" not in rules


@pytest.mark.parametrize(
    "version_main,tags,subject,reason",
    [
        (None, {}, "version:missing", "absent"),
        ("1.2", {"v1.0.0": "a" * 40}, "version:missing", "not X.Y.Z"),
        ("1.0.0", {}, "tag:none", "no release tag"),
        ("0.9.9", {"v1.0.0": "a" * 40}, "version:behind", "behind"),
    ],
)
def test_r1_cases(snaps, version_main, tags, subject, reason) -> None:
    latest = max(tags) if tags else None
    s = dataclasses.replace(snaps["healthy"], version_main=version_main, tags=tags, latest_tag=latest, release_commits=())
    [o] = R1().evaluate(RuleContext(s, RUN))
    assert o.subject == subject and reason in o.evidence["reason"]


@pytest.mark.parametrize("version_main", ["1.2.0", "1.3.0"])
def test_r1_silent_when_equal_or_in_progress(snaps, version_main) -> None:
    s = dataclasses.replace(snaps["healthy"], version_main=version_main)
    assert R1().evaluate(RuleContext(s, RUN)) == []


def test_r3_requires_cc1_satisfied(snaps) -> None:
    s = snaps["manifest-mismatch"]
    from qlf_sentinel.clients.snapshot import ContractItem
    contract = dict(s.contract, **{"CC-1": ContractItem("missing", "x")})
    assert [o for o in evaluate_all(RuleContext(dataclasses.replace(s, contract=contract), RUN)) if o.rule == "R3"] == []


def test_r4_unrecognised_format_reports_count_minus_one(snaps) -> None:
    s = dataclasses.replace(snaps["healthy"], checksums=Checksums(error="algorithm is not sha256"), file_digests_at_tag={})
    [o] = R4().evaluate(RuleContext(s, RUN))
    assert o.subject == "pin:checksums.json" and o.evidence == {"mismatched_paths": [], "count": -1}


def test_r3_r4_cap_paths_at_50(snaps) -> None:
    s = snaps["healthy"]
    files = {f"f{i:03d}.json": "0" * 64 for i in range(60)}
    s2 = dataclasses.replace(s, checksums=Checksums(files=files), file_digests_at_tag={k: None for k in files})
    [o] = R4().evaluate(RuleContext(s2, RUN))
    assert o.evidence["count"] == 60 and len(o.evidence["mismatched_paths"]) == 50
    assert o.evidence["mismatched_paths"] == sorted(files)[:50]


def test_r5_rewritten_and_deleted(snaps) -> None:
    s = snaps["healthy"]
    events = (LedgerEvent("rewritten", "healthy", "v1.2.0", "a" * 40, "b" * 40),
              LedgerEvent("deleted", "healthy", "v1.1.0", "c" * 40, None),
              LedgerEvent("deleted", "other", "v9.0.0", "c" * 40, None))
    obs = R5().evaluate(RuleContext(s, RUN, events))
    assert [(o.subject, o.severity, o.evidence) for o in obs] == [
        ("tag:v1.2.0", "error", {"recorded": "a" * 40, "current": "b" * 40}),
        ("tag:v1.1.0", "warning", {"recorded": "c" * 40, "current": None}),
    ]


def test_c1_never_for_not_applicable(snaps) -> None:
    obs = C1().evaluate(RuleContext(snaps["healthy"], RUN))
    assert [o.subject for o in obs] == ["contract:CC-4"]
    assert obs[0].evidence["item"] == "CC-4" and obs[0].severity == "info"


def test_evidence_allowlist_rejects_extra_key(snaps) -> None:
    ctx = RuleContext(snaps["healthy"], RUN)
    with pytest.raises(EvidenceError, match="token"):
        observe(R1(), ctx, "version:missing", "error", {"reason": "x", "token": "ghp_x"})
    for rule in RULES:
        assert rule.evidence_keys, rule.id


def test_every_emitted_evidence_key_is_allowlisted(snaps) -> None:
    allow = {r.id: r.evidence_keys for r in RULES}
    for s in snaps.values():
        for o in evaluate_all(RuleContext(s, RUN)):
            assert set(o.evidence) <= allow[o.rule]


def test_rule_set_version_constant() -> None:
    assert RULE_SET_VERSION == "0.1.0"
    assert [r.id for r in RULES] == ["R1", "R2", "R3", "R4", "R5", "C1"]
