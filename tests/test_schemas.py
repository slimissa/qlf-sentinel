"""Every schema is a valid 2020-12 schema; valid fixtures pass, invalid ones fail."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "schema"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "schema"
NAMES = ["sentinel-report", "state-block", "sentinel_gates", "sentinel-config", "client-snapshot", "tag-ledger"]
ID_BASE = "https://github.com/slimissa/qlf-sentinel/schema/"


def _schema(name: str) -> dict:
    return json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))


def _cases(kind: str) -> list[tuple[str, Path]]:
    out = []
    for name in NAMES:
        for p in sorted((FIXTURES / name / kind).glob("*.json")):
            out.append((name, p))
    return out


def _walk_objects(node, path="#"):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield path, node
        for k, v in node.items():
            yield from _walk_objects(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk_objects(v, f"{path}/{i}")


def test_every_schema_file_is_covered() -> None:
    assert sorted(p.name for p in SCHEMAS.glob("*.schema.json")) == sorted(f"{n}.schema.json" for n in NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_schema_is_valid_against_metaschema(name: str) -> None:
    schema = _schema(name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == f"{ID_BASE}{name}.schema.json"
    Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize("name", NAMES)
def test_every_object_level_is_closed(name: str) -> None:
    for path, node in _walk_objects(_schema(name)):
        ap = node.get("additionalProperties")
        # Closed means: no undeclared names. Maps (evidence, clients, rule overrides)
        # constrain every value through an additionalProperties schema instead.
        assert ap is False or isinstance(ap, dict), f"{name} {path} is open"
        if ap is not False:
            assert "properties" not in node, f"{name} {path} mixes properties with an open map"


@pytest.mark.parametrize("name", NAMES)
def test_fixture_counts(name: str) -> None:
    valid = list((FIXTURES / name / "valid").glob("*.json"))
    invalid = list((FIXTURES / name / "invalid").glob("*.json"))
    assert len(valid) >= 1
    assert len(invalid) >= 3
    assert any("extra_property" in p.stem for p in invalid)


@pytest.mark.parametrize("name,path", _cases("valid"), ids=lambda x: getattr(x, "stem", x))
def test_valid_examples_pass(name: str, path: Path) -> None:
    Draft202012Validator(_schema(name)).validate(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("name,path", _cases("invalid"), ids=lambda x: getattr(x, "stem", x))
def test_invalid_examples_fail(name: str, path: Path) -> None:
    errors = list(Draft202012Validator(_schema(name)).iter_errors(json.loads(path.read_text(encoding="utf-8"))))
    assert errors, f"{path.name} unexpectedly validated"
