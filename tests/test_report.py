"""Deterministic report builder and private segregation."""

from __future__ import annotations

import json
import random

import pytest

from qlf_sentinel.report.build import ReportError, build_report, serialize, split_public_private

from report_fixtures import SECRET, VISIBILITY, clients, meta, record, records


def _report(recs=None, cl=None):
    return build_report(meta(), cl if cl is not None else clients(), recs if recs is not None else records())


def test_serialize_twice_is_byte_identical() -> None:
    assert serialize(_report()) == serialize(_report())


@pytest.mark.parametrize("seed", range(5))
def test_shuffled_input_gives_identical_bytes(seed: int) -> None:
    recs, cl = records(), clients()
    rng = random.Random(seed)
    rng.shuffle(recs)
    rng.shuffle(cl)
    assert serialize(_report(recs, cl)) == serialize(_report())
    pub_a, priv_a = split_public_private(_report(recs, cl), VISIBILITY)
    pub_b, priv_b = split_public_private(_report(), VISIBILITY)
    assert serialize(pub_a) == serialize(pub_b) and serialize(priv_a) == serialize(priv_b)


def test_serialization_format() -> None:
    raw = serialize(_report())
    assert raw.endswith(b"}\n") and not raw.endswith(b"\n\n")
    assert "ünïcode é".encode("utf-8") in raw  # ensure_ascii=False
    text = raw.decode("utf-8")
    assert text == json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def test_findings_sorted_severity_desc_client_rule_subject() -> None:
    order = [(f["severity"], f["client"], f["rule"], f["subject"]) for f in _report()["findings"]]
    assert order == [
        ("error", "asset-identifiers-data", "S3", f"tag:{SECRET}"),
        ("error", "iso3166", "G1", "code:AA"),
        ("error", "iso3166", "G1", "code:XK"),
        ("error", "iso4217", "G1", "url:https://example.com/a?b=1"),
        ("warning", "asset-identifiers-data", "G1", "snapshot:2026-11"),
        ("warning", "iso4217", "G2", "tag:v1.0.0"),
        ("info", "iso4217", "R1", "date:2026-11-20"),
    ]


def test_leak_private_sentinel_never_in_public_report() -> None:
    public, private = split_public_private(_report(), VISIBILITY)
    pub_bytes = serialize(public)
    assert SECRET.encode() not in pub_bytes
    assert b"asset-identifiers-data" in pub_bytes  # only as a private_summary client name
    assert all(f["client"] != "asset-identifiers-data" for f in public["findings"])
    assert all(c["registry"] != "asset-identifiers-data" for c in public["clients"])
    assert public["private_summary"] == [{"client": "asset-identifiers-data", "error": 1, "warning": 1, "info": 0}]
    assert SECRET.encode() in serialize(private)
    assert len(private["findings"]) == len(records())


def test_summary_counts_match() -> None:
    full = _report()
    assert full["summary"] == {"error": 4, "warning": 2, "info": 1}
    public, private = split_public_private(full, VISIBILITY)
    assert public["summary"] == {"error": 3, "warning": 1, "info": 1}
    assert private["summary"] == full["summary"]
    for rep in (full, public, private):
        counts = {"error": 0, "warning": 0, "info": 0}
        for f in rep["findings"]:
            counts[f["severity"]] += 1
        assert rep["summary"] == counts


def test_split_fails_closed() -> None:
    with pytest.raises(ReportError, match="no visibility"):
        split_public_private(_report(), {"iso4217": "public", "iso3166": "public"})
    with pytest.raises(ReportError, match="mismatch"):
        split_public_private(_report(), {**VISIBILITY, "iso3166": "private"})
    rep = _report()
    rep["clients"] = [c for c in rep["clients"] if c["registry"] != "iso3166"]
    with pytest.raises(ReportError, match="no visibility"):
        split_public_private(rep, {k: v for k, v in VISIBILITY.items() if k != "iso3166"})


def test_build_rejects_inconsistent_inputs() -> None:
    dup = records()[:1] * 2
    with pytest.raises(ReportError, match="duplicate finding"):
        _report(dup)
    with pytest.raises(ReportError, match="undeclared"):
        _report([record("G1", "iso10383", "code:XNYS", "error")])
    with pytest.raises(ReportError, match="duplicate client"):
        _report([], clients() + clients()[:1])
    a, b = records()[0], records()[1]
    mixed = type(a)(a.observation, b.state)
    with pytest.raises(ReportError, match="keys differ"):
        _report([mixed])


def test_serialize_validates_schema() -> None:
    rep = _report()
    rep["extra"] = 1
    with pytest.raises(ReportError, match="schema"):
        serialize(rep)
    rep = _report()
    rep["findings"][0]["evidence"]["nested"] = {"a": 1}
    with pytest.raises(ReportError, match="findings/0/evidence"):
        serialize(rep)
