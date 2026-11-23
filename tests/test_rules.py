"""Release rules R1-R5 and C1 over every fixture scenario, plus targeted cases."""

from __future__ import annotations

import dataclasses
from datetime import date

import pytest

from qlf_sentinel.clients.collect import collect
from qlf_sentinel.clients.ledger import LedgerEvent, update
from qlf_sentinel.clients.snapshot import Checksums, ReleaseCommit, ReleaseTag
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
    # session 2b
    "retry-later-release-commit": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                                   ("C1", "contract:CC-4", "info")],
    "retry-fix-commit": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"), ("C1", "contract:CC-4", "info")],
    "tag-off-main": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"), ("C1", "contract:CC-4", "info"),
                     ("R2", "tag:v3.0.0", "error")],
    "tag-before-release": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                           ("C1", "contract:CC-4", "info"), ("R2", "tag:v3.0.0", "error")],
    "tag-version-mismatch": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                             ("C1", "contract:CC-4", "info"), ("R2", "tag:v3.0.0", "error")],
    "rewritten-release-tag": [("C1", "contract:CC-1", "info"), ("C1", "contract:CC-3", "info"),
                              ("C1", "contract:CC-4", "info"), ("R5", "tag:v3.0.0", "error")],
}
R2_REASON = {"untagged-release": "missing", "tag-off-main": "not_on_main",
             "tag-before-release": "not_after_release_commit", "tag-version-mismatch": "version_mismatch"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("rules")
    return {name: fn(root) for name, fn in rb.ALL_SCENARIOS.items()}


@pytest.fixture(scope="module")
def snaps(built):
    return {name: collect(ClientConfig(name, f"fixtures/{name}", rb.VISIBILITY[name]), r.path, RUN)
            for name, r in built.items()}


def _events(built, snaps, name):
    recorded = getattr(built[name], "recorded_ledger", {})
    return tuple(update(recorded, snaps[name])[1])


def test_expected_table_covers_every_scenario() -> None:
    assert set(EXPECTED) == set(rb.ALL_SCENARIOS)


@pytest.mark.parametrize("name", list(rb.ALL_SCENARIOS))
def test_every_rule_over_every_scenario(built, snaps, name) -> None:
    obs = evaluate_all(RuleContext(snaps[name], RUN, _events(built, snaps, name)))
    assert sorted((o.rule, o.subject, o.severity) for o in obs) == EXPECTED[name]
    assert all(o.client == name for o in obs)
    reasons = {o.evidence["reason"] for o in obs if o.rule == "R2"}
    assert reasons == ({R2_REASON[name]} if name in R2_REASON else set())


def test_retry_scenario_facts(snaps) -> None:
    a = snaps["retry-later-release-commit"]
    facts = a.release_tags["3.0.0"]
    assert len([c for c in a.release_commits if c.version == "3.0.0"]) == 2
    assert facts.newest_release_commit == facts.tag_commit == a.main_commit
    assert len(facts.descends_from) == 2 and facts.on_main and facts.version_at_tag == "3.0.0"
    b = snaps["retry-fix-commit"].release_tags["3.0.0"]
    assert b.tag_commit != b.newest_release_commit and b.descends_from == (b.newest_release_commit,)
    assert snaps["tag-off-main"].release_tags["3.0.0"].on_main is False
    assert snaps["tag-version-mismatch"].release_tags["3.0.0"].version_at_tag == "3.0.1"
    assert snaps["untagged-release"].release_tags["1.9.5"] .tag_commit is None


def test_rewritten_release_tag_is_r5_only(built, snaps) -> None:
    events = _events(built, snaps, "rewritten-release-tag")
    assert [(e.kind, e.tag) for e in events] == [("rewritten", "v3.0.0")]
    alone = R2().evaluate(RuleContext(snaps["rewritten-release-tag"], RUN))
    assert [o.evidence["reason"] for o in alone] == ["not_on_main"]  # what R2 would say without R5


def test_evidence_values(snaps) -> None:
    by = {(o.rule, o.subject): o for n in snaps for o in evaluate_all(RuleContext(snaps[n], RUN))
          if o.client in ("untagged-release", "manifest-mismatch", "no-release-chain", "version-behind")}
    r2 = by[("R2", "tag:v1.9.5")].evidence
    assert r2 == {"version": "1.9.5", "release_commit": snaps["untagged-release"].main_commit, "tag_commit": None,
                  "reason": "missing"}
    assert by[("R3", "pin:registry_release.json")].evidence == {"mismatched_paths": ["data.json"], "count": 1}
    assert by[("R4", "pin:checksums.json")].evidence == {"mismatched_paths": ["data.json", "gone.json"], "count": 2}
    assert by[("R1", "version:missing")].evidence == {"version_main": None, "latest_tag": None, "reason": "VERSION is absent at main"}
    assert by[("R1", "version:behind")].evidence["latest_tag"] == "v1.1.0"


def _with_release(snap, version: str, commit_date: date, tagged: bool, tag_commit: str | None = None,
                  on_main: bool = True, descends: bool = True, version_at_tag: str | None = None):
    rc = ReleaseCommit(version, "e" * 40, commit_date)
    tags = dict(snap.tags)
    facts = ReleaseTag(rc.commit, None, None, (), None)
    if tagged:
        tags[f"v{version}"] = tag_commit or rc.commit
        facts = ReleaseTag(rc.commit, tags[f"v{version}"], on_main, (rc.commit,) if descends else (),
                           version if version_at_tag is None else version_at_tag)
    latest = max(tags, key=lambda t: tuple(int(x) for x in t[1:].split("."))) if tags else None
    return dataclasses.replace(snap, release_commits=snap.release_commits + (rc,), tags=tags, latest_tag=latest,
                               version_main=version, release_tags=dict(snap.release_tags, **{version: facts}))


def test_r2_one_day_grace(snaps) -> None:
    base = snaps["healthy"]
    same_day = _with_release(base, "1.3.0", date(2026, 11, 23), tagged=False)
    assert [o for o in evaluate_all(RuleContext(same_day, RUN)) if o.rule in ("R1", "R2")] == []
    next_day = RunDate.parse("2026-11-24")
    obs = [(o.rule, o.subject) for o in evaluate_all(RuleContext(same_day, next_day)) if o.rule in ("R1", "R2")]
    assert obs == [("R2", "tag:v1.3.0")]


@pytest.mark.parametrize(
    "kw,reason",
    [
        (dict(tagged=False), "missing"),
        (dict(tagged=True, on_main=False, descends=False, version_at_tag="9.9.9"), "not_on_main"),
        (dict(tagged=True, descends=False, version_at_tag="9.9.9"), "not_after_release_commit"),
        (dict(tagged=True, version_at_tag="1.3.1"), "version_mismatch"),
        (dict(tagged=True, tag_commit="f" * 40), None),  # a later commit that descends from the release: valid
    ],
)
def test_r2_conditions_first_failure_wins(snaps, kw, reason) -> None:
    s = _with_release(snaps["healthy"], "1.3.0", date(2026, 11, 1), **kw)
    obs = R2().evaluate(RuleContext(s, RUN))
    if reason is None:
        assert obs == []
        return
    [o] = obs
    assert o.evidence["reason"] == reason and o.evidence["release_commit"] == "e" * 40
    assert o.evidence["tag_commit"] == s.tags.get("v1.3.0")


def test_r2_yields_to_r5(snaps) -> None:
    s = _with_release(snaps["healthy"], "1.3.0", date(2026, 11, 1), tagged=True, on_main=False)
    assert R2().evaluate(RuleContext(s, RUN))
    for kind, current in (("rewritten", "f" * 40), ("deleted", None)):
        events = (LedgerEvent(kind, "healthy", "v1.3.0", "e" * 40, current),)
        rules = sorted(o.rule for o in evaluate_all(RuleContext(s, RUN, events)) if o.subject == "tag:v1.3.0")
        assert rules == ["R5"]
    other_client = (LedgerEvent("rewritten", "other", "v1.3.0", "e" * 40, "f" * 40),)
    assert R2().evaluate(RuleContext(s, RUN, other_client))


def test_r1_yields_to_r2_for_the_same_version(snaps) -> None:
    s = snaps["untagged-release"]  # VERSION 1.9.5 > v1.9.4 with an untagged release commit
    assert R2().evaluate(RuleContext(s, RUN)) and R1().evaluate(RuleContext(s, RUN)) == []
    rules = {o.rule for o in evaluate_all(RuleContext(s, RUN))}
    assert "R2" in rules and "R1" not in rules


@pytest.mark.parametrize(
    "version_main,tags,subject,reason",
    [
        (None, {}, "version:missing", "absent"),
        ("1.2", {"v1.0.0": "a" * 40}, "version:invalid", "not X.Y.Z"),
        ("v1.2.3", {"v1.0.0": "a" * 40}, "version:invalid", "not X.Y.Z"),
        ("1.2", {}, "version:invalid", "not X.Y.Z"),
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
