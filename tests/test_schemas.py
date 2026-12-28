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


# --- CC-3 baseline 1.0 (session 2c) ---------------------------------------------------

GATES = "sentinel_gates"
# Valid fixtures that existed before baseline 1.0: the extension is additive, so they must still pass.
PRE_BASELINE_VALID = ["empty.json", "single.json"]
# invalid fixture -> (JSON pointer of the failing instance, failing keyword): each fails for its own reason.
BASELINE_INVALID = {
    "baseline_01_without_phase": ("/gates/0", "dependentRequired"),
    "baseline_02_without_source": ("/gates/0", "dependentRequired"),
    "baseline_03_scheduled_without_schedule": ("/gates/4", "required"),
    "baseline_04_schedule_on_release_gate": ("/gates/0", "not"),
    "baseline_05_non_blocking_b4": ("/gates/2/baseline/0", "const"),
    "baseline_06_b14_id": ("/gates/0/baseline/1", "pattern"),
    "baseline_07_duplicate_baseline_id": ("/gates/0/baseline", "uniqueItems"),
    "baseline_08_no_baseline_version": ("/", "required"),
    "baseline_09_reason_19_chars": ("/baseline_not_applicable/0/reason", "minLength"),
    "baseline_10_reason_todo": ("/baseline_not_applicable/0/reason", "not"),
    "baseline_11_duplicate_not_applicable_id": ("/baseline_not_applicable", "maxContains"),
    "baseline_12_source_job_and_marker": ("/gates/1/source", "oneOf"),
    "baseline_13_script_source_dotdot": ("/gates/0/source", "oneOf"),
    "baseline_14_workflow_source_outside_workflows": ("/gates/1/source", "oneOf"),
    "baseline_15_unknown_gate_key": ("/gates/0", "additionalProperties"),
    "baseline_16_not_applicable_without_version": ("/", "required"),
    "baseline_17_blocking_without_baseline": ("/gates/0", "dependentRequired"),
}


def _gates_validator() -> Draft202012Validator:
    return Draft202012Validator(_schema(GATES))


@pytest.mark.parametrize("name", PRE_BASELINE_VALID)
def test_every_pre_baseline_valid_fixture_still_validates(name: str) -> None:
    data = json.loads((FIXTURES / GATES / "valid" / name).read_text(encoding="utf-8"))
    assert list(_gates_validator().iter_errors(data)) == []


def test_pre_baseline_list_is_complete() -> None:
    valid = sorted(p.name for p in (FIXTURES / GATES / "valid").glob("*.json"))
    assert sorted(set(valid) - {"baseline_full.json"}) == PRE_BASELINE_VALID


@pytest.mark.parametrize("name,expected", sorted(BASELINE_INVALID.items()))
def test_baseline_invalid_fixture_fails_for_its_own_reason(name: str, expected: tuple[str, str]) -> None:
    data = json.loads((FIXTURES / GATES / "invalid" / f"{name}.json").read_text(encoding="utf-8"))
    errors = list(_gates_validator().iter_errors(data))
    assert len(errors) == 1, [e.message for e in errors]
    e = errors[0]
    assert ("/" + "/".join(map(str, e.absolute_path)), e.validator) == expected


def test_every_baseline_invalid_fixture_is_listed() -> None:
    names = sorted(p.stem for p in (FIXTURES / GATES / "invalid").glob("baseline_*.json"))
    assert names == sorted(BASELINE_INVALID)


def test_main_baseline_fixture_uses_every_new_field() -> None:
    data = json.loads((FIXTURES / GATES / "valid" / "baseline_full.json").read_text(encoding="utf-8"))
    gates = data["gates"]
    assert data["baseline_version"] == "1.0" and data["baseline_not_applicable"]
    assert {g.get("phase") for g in gates} >= {"release", "post_tag", "scheduled", None}
    assert {g.get("schedule") for g in gates} >= {"daily", "weekly"}
    assert any(g.get("blocking") is False and g["baseline"] == ["B9"] for g in gates)
    assert any("job" in g.get("source", {}) for g in gates) and any("marker" in g.get("source", {}) for g in gates)


@pytest.mark.parametrize(
    "gate,ok",
    [
        ({"blocking": False}, False),  # blocking only has a meaning relative to the baseline
        ({"blocking": False, "baseline": ["B9"], "phase": "scheduled", "schedule": "weekly",
          "source": {"file": "tools/audit.py", "marker": "def audit("}}, True),
        ({"blocking": False, "baseline": ["B9", "B4"], "phase": "release",
          "source": {"file": "tools/audit.py", "marker": "def audit("}}, False),
        ({"phase": "post_tag"}, True),  # phase without baseline is allowed
        ({"phase": "post_tag", "schedule": "daily"}, False),
        ({"schedule": "daily"}, False),  # no phase means release, which takes no schedule
        ({"phase": "scheduled", "schedule": "hourly"}, False),
        ({"baseline": [], "phase": "release", "source": {"file": "a.py", "marker": "12345678"}}, False),
        ({"source": {"file": "/abs/path.py", "marker": "12345678"}}, False),
        ({"source": {"file": "tools/x.py", "marker": "1234567"}}, False),
        ({"source": {"file": ".github/workflows/sub/ci.yml", "job": "j", "step": "s"}}, False),
        ({"source": {"file": ".github/workflows/ci.yaml", "job": "j", "step": "s"}}, True),
    ],
)
def test_baseline_gate_rules(gate: dict, ok: bool) -> None:
    base = {"id": "g", "argv": ["python3", "x.py"], "network": False, "timeout_s": 60, "ok_exit_codes": [0]}
    doc = {"gates": [{**base, **gate}]}
    if "baseline" in gate:
        doc["baseline_version"] = "1.0"
    assert (list(_gates_validator().iter_errors(doc)) == []) is ok


@pytest.mark.parametrize(
    "reason,ok",
    [("x" * 20, True), ("x" * 19, False), ("decide later, tbd by the maintainer", False),
     ("FixMe once wrappers are published", False), ("the registry ships no wrappers at all", True)],
)
def test_not_applicable_reason(reason: str, ok: bool) -> None:
    doc = {"baseline_version": "1.0", "gates": [], "baseline_not_applicable": [{"id": "B10", "reason": reason}]}
    assert (list(_gates_validator().iter_errors(doc)) == []) is ok


def test_contract_example_is_identical_to_main_baseline_fixture() -> None:
    doc = (ROOT / "docs" / "client-contract.md").read_text(encoding="utf-8")
    start = doc.index("<!-- baseline-example:start -->\n```json\n") + len("<!-- baseline-example:start -->\n```json\n")
    end = doc.index("```\n<!-- baseline-example:end -->")
    fixture = (FIXTURES / GATES / "valid" / "baseline_full.json").read_text(encoding="utf-8")
    assert doc[start:end] == fixture


def test_contract_states_the_runner_rule_word_for_word() -> None:
    doc = (ROOT / "docs" / "client-contract.md").read_text(encoding="utf-8")
    rule = ("A tool that executes `sentinel_gates.json` selects gates whose `phase` is `release` "
            "(a missing `phase` means `release`) and never runs `post_tag` or `scheduled` gates.")
    assert rule in doc
