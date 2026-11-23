"""HMAC-signed state block embedded in an issue body.

Format (one line)::

    <!-- sentinel-state v1 <base64url(canonical JSON)> <hex HMAC-SHA256 over the base64 text> -->

The key is always passed in by the caller; this module never reads the
environment.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from .model import State, canonical_json

MAX_PAYLOAD_BYTES = 32 * 1024
MIN_KEY_BYTES = 32
_MARKER = "<!-- sentinel-state"
_BLOCK = re.compile(r"<!-- sentinel-state v1 ([A-Za-z0-9_-]+) ([0-9a-f]{64}) -->")
_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schema" / "state-block.schema.json"


class StateBlockError(ValueError):
    """The body does not carry exactly one authentic, valid state block."""


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads(_SCHEMA_PATH.read_text(encoding="utf-8")))


def _check_key(key: bytes) -> None:
    if not isinstance(key, (bytes, bytearray)) or len(key) < MIN_KEY_BYTES:
        raise StateBlockError(f"HMAC key must be at least {MIN_KEY_BYTES} bytes")


def _mac(b64: str, key: bytes) -> str:
    return hmac.new(bytes(key), b64.encode("ascii"), hashlib.sha256).hexdigest()


def encode(states: list[State], key: bytes) -> str:
    _check_key(key)
    ordered = sorted(states, key=lambda s: s.key)
    keys = [s.key for s in ordered]
    if len(set(keys)) != len(keys):
        raise StateBlockError("duplicate finding key in state list")
    raw = canonical_json([s.to_json() for s in ordered])
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise StateBlockError(f"state payload exceeds {MAX_PAYLOAD_BYTES} bytes")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return f"{_MARKER} v1 {b64} {_mac(b64, key)} -->"


def _no_duplicate_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise StateBlockError(f"duplicate member {k!r} in state payload")
        out[k] = v
    return out


def decode(body: str, key: bytes) -> list[State]:
    _check_key(key)
    if not isinstance(body, str):
        raise StateBlockError("body must be a string")
    count = body.count(_MARKER)
    if count != 1:
        raise StateBlockError(f"expected exactly one state block, found {count}")
    m = _BLOCK.search(body)
    if m is None:
        raise StateBlockError("malformed state block")
    b64, mac = m.group(1), m.group(2)
    # Cheap bound before any decoding: 4 base64 chars per 3 bytes.
    if len(b64) > (MAX_PAYLOAD_BYTES * 4 + 2) // 3:
        raise StateBlockError(f"state payload exceeds {MAX_PAYLOAD_BYTES} bytes")
    if not hmac.compare_digest(_mac(b64, key), mac):
        raise StateBlockError("state block HMAC mismatch")
    try:
        raw = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
    except (binascii.Error, ValueError) as exc:  # pragma: no cover - alphabet already checked
        raise StateBlockError("state block is not valid base64url") from exc
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise StateBlockError(f"state payload exceeds {MAX_PAYLOAD_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_members)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StateBlockError("state payload is not UTF-8 JSON") from exc
    if not isinstance(data, list):
        raise StateBlockError("state payload must be a JSON array")
    states: list[State] = []
    validator = _validator()
    for i, item in enumerate(data):
        errors = sorted(validator.iter_errors(item), key=lambda e: list(e.path))
        if errors:
            raise StateBlockError(f"state[{i}] fails state-block.schema.json: {errors[0].message}")
        try:
            states.append(State.from_json(item))
        except (TypeError, ValueError) as exc:
            raise StateBlockError(f"state[{i}] is inconsistent: {exc}") from exc
    keys = [s.key for s in states]
    if len(set(keys)) != len(keys):
        raise StateBlockError("duplicate finding key in state payload")
    return states
