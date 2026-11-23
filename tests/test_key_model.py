"""Finding key canonicalisation and the Observation / State models."""

from __future__ import annotations

import hashlib
from datetime import date

import pytest

from qlf_sentinel.findings.key import IdentityError, canonical_client, canonical_subject, finding_key
from qlf_sentinel.findings.model import Observation, State, canonical_json

from lifecycle_helpers import state


def test_canonical_client() -> None:
    assert canonical_client("  ISO4217 ") == "iso4217"
    assert canonical_client("asset-identifiers-data") == "asset-identifiers-data"
    for bad in ["", "-x", "iso_4217", "a b", "é", 3]:
        with pytest.raises(IdentityError):
            canonical_client(bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("kind", ["snapshot", "tag", "gate", "code", "contract", "pin", "date", "version"])
def test_canonical_subject_plain_kinds(kind: str) -> None:
    assert canonical_subject(kind, "V1 x") == f"{kind}:V1 x"


def test_canonical_subject_rejects_bad_kind_and_empty_value() -> None:
    with pytest.raises(IdentityError):
        canonical_subject("file", "x")
    with pytest.raises(IdentityError):
        canonical_subject("tag", "")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("HTTPS://Example.COM:443/A/b?Q=1&x=Y#frag", "url:https://example.com/A/b?Q=1&x=Y"),
        ("http://EXAMPLE.com:80/", "url:http://example.com/"),
        ("http://example.com:8080/p", "url:http://example.com:8080/p"),
        ("https://example.com:80/p", "url:https://example.com:80/p"),
        ("https://example.com", "url:https://example.com"),
        ("https://example.com/p?", "url:https://example.com/p?"),
        ("https://example.com/%7Euser?a=%20b", "url:https://example.com/%7Euser?a=%20b"),
        ("https://User:PW@Example.com/x", "url:https://User:PW@example.com/x"),
        ("https://[2001:DB8::1]:443/x", "url:https://[2001:db8::1]/x"),
    ],
)
def test_canonical_url(raw: str, expected: str) -> None:
    assert canonical_subject("url", raw) == expected


@pytest.mark.parametrize("raw", ["example.com/x", "https:///x", "mailto:a@b.c", "https://example.com:99999/"])
def test_canonical_url_rejects(raw: str) -> None:
    with pytest.raises(IdentityError):
        canonical_subject("url", raw)


def test_finding_key_definition() -> None:
    expected = hashlib.sha256(b"G1|iso4217|tag:v1").hexdigest()
    assert finding_key("G1", "iso4217", "tag:v1") == expected
    assert finding_key("G1", " ISO4217", "tag:v1") == expected
    assert expected == expected.lower() and len(expected) == 64


@pytest.mark.parametrize(
    "rule,client,subject",
    [("g1", "iso4217", "tag:v1"), ("G1", "iso 4217", "tag:v1"), ("G1", "iso4217", "v1"),
     ("G1", "iso4217", "url:HTTPS://x.com/"), ("G1", "iso4217", "tag:"), ("G1", "iso4217", 5)],
)
def test_finding_key_rejects_non_canonical(rule, client, subject) -> None:
    with pytest.raises(IdentityError):
        finding_key(rule, client, subject)


def test_observation_hash_and_key() -> None:
    o = Observation("G1", "iso4217", "tag:v1", "error", "lead", {"b": 1, "a": ["x"], "c": None, "d": True, "e": 1.5})
    assert o.evidence_hash == hashlib.sha256(b'{"a":["x"],"b":1,"c":null,"d":true,"e":1.5}').hexdigest()
    assert o.key == finding_key("G1", "iso4217", "tag:v1")
    assert canonical_json({"é": 1}) == '{"é":1}'.encode("utf-8")
    assert Observation("G1", "iso4217", "tag:v1", "error", "lead", {"a": ["x"], "b": 1, "c": None, "d": True, "e": 1.5}).evidence_hash == o.evidence_hash


@pytest.mark.parametrize(
    "kw",
    [dict(severity="fatal"), dict(confidence="maybe"), dict(client="ISO4217"), dict(rule="G"),
     dict(evidence={"n": {"x": 1}}), dict(evidence={"n": [1]}), dict(evidence={1: "x"}),
     dict(evidence={"n": float("nan")}), dict(evidence=["x"])],
)
def test_observation_validation(kw) -> None:
    args = dict(rule="G1", client="iso4217", subject="tag:v1", severity="error", confidence="confirmed", evidence={})
    args.update(kw)
    with pytest.raises(ValueError):
        Observation(**args)


def test_state_json_round_trip() -> None:
    s = state("resolved", absent_runs=2, streak=0)
    assert State.from_json(s.to_json()) == s


@pytest.mark.parametrize(
    "kw",
    [dict(state="open", runs_since_open=None), dict(state="watching", runs_since_open=0),
     dict(state="snoozed", snoozed_from=None), dict(state="open", snoozed_from="open"),
     dict(state="resolved", resolved_on=None, runs_since_open=None), dict(state="open", resolved_on=date(2026, 1, 1)),
     dict(state="open", severity="info"), dict(state="reported", severity="warning", runs_since_open=None),
     dict(state="closed"), dict(key="X" * 64), dict(evidence_hash="0"), dict(accepted_hash="0"),
     dict(streak=-1), dict(absent_runs=True), dict(first_seen="2026-11-01"), dict(resolved_on="2026-11-01"),
     dict(rule_set_version="v1"), dict(runs_since_open=-1)],
)
def test_state_invariants(kw) -> None:
    with pytest.raises(ValueError):
        state(kw.pop("state", "open"), **kw)
