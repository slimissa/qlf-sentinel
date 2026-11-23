"""HMAC state block codec."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from datetime import timedelta

import pytest

from qlf_sentinel.findings import state_block
from qlf_sentinel.findings.state_block import MAX_PAYLOAD_BYTES, StateBlockError, decode, encode

from lifecycle_helpers import R, state

KEY = b"k" * 32
OTHER = b"o" * 32


def _states():
    a = state("open")
    b = state("resolved", key="1" * 64, absent_runs=2, streak=0)
    c = state("snoozed", key="2" * 64, snoozed_from="escalated", runs_since_open=3)
    return [c, a, b]


def _forge(payload: bytes, key: bytes = KEY) -> str:
    b64 = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    mac = hmac.new(key, b64.encode(), hashlib.sha256).hexdigest()
    return f"<!-- sentinel-state v1 {b64} {mac} -->"


def _parts(block: str) -> tuple[str, str]:
    m = re.fullmatch(r"<!-- sentinel-state v1 (\S+) ([0-9a-f]{64}) -->", block)
    assert m
    return m.group(1), m.group(2)


def test_encode_is_one_line_and_deterministic() -> None:
    block = encode(_states(), KEY)
    assert "\n" not in block
    _parts(block)
    assert encode(list(reversed(_states())), KEY) == block


def test_round_trip_inside_issue_body() -> None:
    body = f"Finding text\n\n{encode(_states(), KEY)}\n\nmore text"
    assert decode(body, KEY) == sorted(_states(), key=lambda s: s.key)
    assert decode(encode([], KEY), KEY) == []


def test_flipped_payload_byte_is_rejected() -> None:
    b64, mac = _parts(encode(_states(), KEY))
    i = len(b64) // 2
    flipped = b64[:i] + ("A" if b64[i] != "A" else "B") + b64[i + 1 :]
    with pytest.raises(StateBlockError, match="HMAC"):
        decode(f"<!-- sentinel-state v1 {flipped} {mac} -->", KEY)


def test_flipped_mac_digit_is_rejected() -> None:
    b64, mac = _parts(encode(_states(), KEY))
    bad = ("0" if mac[0] != "0" else "1") + mac[1:]
    with pytest.raises(StateBlockError, match="HMAC"):
        decode(f"<!-- sentinel-state v1 {b64} {bad} -->", KEY)


def test_wrong_key_is_rejected() -> None:
    with pytest.raises(StateBlockError, match="HMAC"):
        decode(encode(_states(), KEY), OTHER)


def test_two_blocks_are_rejected() -> None:
    block = encode(_states(), KEY)
    with pytest.raises(StateBlockError, match="exactly one"):
        decode(f"{block}\n{block}", KEY)
    with pytest.raises(StateBlockError, match="exactly one"):
        decode(f"{block}\n<!-- sentinel-state v2 junk -->", KEY)


def test_no_block_is_rejected() -> None:
    with pytest.raises(StateBlockError, match="found 0"):
        decode("no state here", KEY)
    with pytest.raises(StateBlockError, match="malformed"):
        decode("<!-- sentinel-state v1 !!! nothex -->", KEY)


def test_oversize_payload_is_rejected() -> None:
    big = json.dumps(["x" * (MAX_PAYLOAD_BYTES + 10)]).encode()
    with pytest.raises(StateBlockError, match="exceeds"):
        decode(_forge(big), KEY)
    just_over = b"[" + b" " * (MAX_PAYLOAD_BYTES - 1) + b"]"  # MAX+1 bytes, encoded length in bound
    with pytest.raises(StateBlockError, match="exceeds"):
        decode(_forge(just_over), KEY)
    many = [state("open", key=f"{i:064x}") for i in range(200)]
    with pytest.raises(StateBlockError, match="exceeds"):
        encode(many, KEY)


def test_schema_invalid_payload_with_valid_mac_is_rejected() -> None:
    bad = state("open").to_json()
    bad["streak"] = -1
    with pytest.raises(StateBlockError, match="schema"):
        decode(_forge(json.dumps([bad]).encode()), KEY)
    extra = dict(state("open").to_json(), issue="x/y#1")
    with pytest.raises(StateBlockError, match="schema"):
        decode(_forge(json.dumps([extra]).encode()), KEY)


def test_inconsistent_or_malformed_payload_with_valid_mac_is_rejected() -> None:
    incoherent = dict(state("open").to_json(), runs_since_open=None)  # schema-valid, invariant-invalid
    with pytest.raises(StateBlockError, match="inconsistent"):
        decode(_forge(json.dumps([incoherent]).encode()), KEY)
    with pytest.raises(StateBlockError, match="array"):
        decode(_forge(b"{}"), KEY)
    with pytest.raises(StateBlockError, match="JSON"):
        decode(_forge(b"\xff\xfe"), KEY)
    with pytest.raises(StateBlockError, match="duplicate member"):
        decode(_forge(b'[{"key":"a","key":"b"}]'), KEY)
    s = state("open").to_json()
    with pytest.raises(StateBlockError, match="duplicate finding key"):
        decode(_forge(json.dumps([s, s]).encode()), KEY)


def test_encode_rejects_duplicates_and_short_keys() -> None:
    with pytest.raises(StateBlockError, match="duplicate"):
        encode([state("open"), state("open", last_run=R - timedelta(days=1))], KEY)
    with pytest.raises(StateBlockError, match="at least"):
        encode([], b"short")
    with pytest.raises(StateBlockError, match="at least"):
        decode("x", "k" * 32)  # type: ignore[arg-type]
    with pytest.raises(StateBlockError, match="string"):
        decode(b"x", KEY)  # type: ignore[arg-type]


def test_module_never_reads_environment() -> None:
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(state_block))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "os" not in names and not {"environ", "getenv"} & attrs
