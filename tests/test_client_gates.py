"""CC-3 baseline 1.0 stays compatible with the two registries waiting for it."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
CLIENTS = Path(__file__).parent / "fixtures" / "clients"
COPIES = {
    "fin-conventions-v0.4.0-sentinel_gates.json": "f2128454fb7a5da983aab147546a0074ee316c52aac8920c9c1c3cdf07bde74d",
    "settlement-calendar-v0.5.0-sentinel_gates.json": "0cc4c3cdeaa3922d73808cefaaf45ca42beb76c0ae0d72fd199d3b2f800c4068",
}


def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads((ROOT / "schema" / "sentinel_gates.schema.json").read_text(encoding="utf-8")))


@pytest.mark.parametrize("name", sorted(COPIES))
def test_copy_is_unchanged(name: str) -> None:
    assert hashlib.sha256((CLIENTS / name).read_bytes()).hexdigest() == COPIES[name]


@pytest.mark.parametrize("name", sorted(COPIES))
def test_client_inventory_validates_against_extended_schema(name: str) -> None:
    data = json.loads((CLIENTS / name).read_text(encoding="utf-8"))
    assert list(_validator().iter_errors(data)) == []
    assert data["gates"]


def test_readme_records_every_copy() -> None:
    readme = (CLIENTS / "README.md").read_text(encoding="utf-8")
    for name, digest in COPIES.items():
        assert name in readme and digest in readme
