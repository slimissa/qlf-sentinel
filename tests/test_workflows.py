"""Workflow policy, the mojibake tool, and packaging metadata."""

from __future__ import annotations

import importlib.util
import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
SHA_REF = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
USES_LINE = re.compile(r"^\s*(-\s*)?uses:\s*(\S+)\s*(#.*)?$")


def _walk(node, key=None):
    yield key, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v, key)


def _load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), path
    return data


def _ref_ok(ref: str) -> bool:
    if ref.startswith("./"):
        return True
    if ref.startswith("docker://"):
        return "@sha256:" in ref
    return bool(SHA_REF.match(ref))


def _permissions_ok(perms) -> bool:
    if isinstance(perms, str):
        return perms not in ("write-all",)
    if isinstance(perms, dict):
        return perms.get("contents") != "write"
    return perms is None


def test_workflows_exist() -> None:
    assert [p.name for p in WORKFLOWS] == ["ci.yml"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_uses_is_sha_pinned_with_tag_comment(path: Path) -> None:
    refs = [v for k, v in _walk(_load(path)) if k == "uses"]
    assert refs, "no actions found"
    assert [r for r in refs if not _ref_ok(r)] == []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = USES_LINE.match(line)
        if m and not m.group(2).startswith("./"):
            assert m.group(3) and re.match(r"#\s*v\d+(\.\d+)*", m.group(3)), f"missing tag comment: {line}"


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_pull_request_target(path: Path) -> None:
    data = _load(path)
    triggers = data.get("on", data.get(True))  # YAML 1.1 parses a bare `on` as True
    names = set(triggers) if isinstance(triggers, (dict, list)) else {triggers}
    assert "pull_request_target" not in names
    assert "pull_request_target" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_contents_write(path: Path) -> None:
    data = _load(path)
    assert data.get("permissions") == {"contents": "read"}
    for k, v in _walk(data):
        if k == "permissions":
            assert _permissions_ok(v), f"{path.name}: {v!r}"


def test_ci_runs_the_gate() -> None:
    data = _load(ROOT / ".github" / "workflows" / "ci.yml")
    job = data["jobs"]["test"]
    assert job["strategy"]["matrix"]["python-version"] == ["3.11", "3.12"]
    runs = [s.get("run", "") for s in job["steps"]]
    assert "pip install --require-hashes -r constraints.txt" in runs
    assert "pip install --no-deps -e ." in runs
    targets = ("findings", "report", "clients", "rules", "pipeline")
    assert any("--cov-fail-under=95" in r and all(f"--cov=qlf_sentinel.{m}" in r for m in targets) for r in runs)
    assert "python tools/check_mojibake.py" in runs


@pytest.mark.parametrize(
    "perms,ok",
    [({"contents": "read"}, True), ({"contents": "write"}, False), ("write-all", False), ("read-all", True), (None, True)],
)
def test_permissions_checker(perms, ok) -> None:
    assert _permissions_ok(perms) is ok


@pytest.mark.parametrize(
    "ref,ok",
    [("actions/checkout@" + "a" * 40, True), ("actions/checkout@v4", False), ("actions/checkout@main", False),
     ("actions/checkout@" + "A" * 40, False), ("./local", True), ("docker://alpine:3", False),
     ("docker://alpine@sha256:" + "0" * 64, True)],
)
def test_ref_checker(ref: str, ok: bool) -> None:
    assert _ref_ok(ref) is ok


# --- mojibake tool -------------------------------------------------------------


def _tool():
    spec = importlib.util.spec_from_file_location("check_mojibake", ROOT / "tools" / "check_mojibake.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("text", ["caf\u00c3\u00a9", "it\u00e2\u20ac\u2122s", "\u00c2\u00a0x", "bad \ufffd"])
def test_mojibake_detected(text: str) -> None:
    assert _tool().scan_text(text)


@pytest.mark.parametrize("text", ["caf\u00e9 \u2014 \u201cquoted\u201d", "\u00c2 alone before a space", ""])
def test_clean_text_passes(text: str) -> None:
    assert _tool().scan_text(text) == []


def test_mojibake_file_handling(tmp_path: Path) -> None:
    tool = _tool()
    (tmp_path / "bin").write_bytes(b"\x00\xc3")
    (tmp_path / "latin1").write_bytes(b"caf\xe9")
    assert tool.scan_file(tmp_path / "bin") == []
    assert tool.scan_file(tmp_path / "latin1") == [(1, "U+FFFD")]


# --- packaging metadata ---------------------------------------------------------


def test_project_license_is_spdx_string_not_table() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not isinstance(project.get("license"), dict), "project.license must not be a table"
    assert project["license"] == "Apache-2.0"
    assert project["license-files"] == ["LICENSE"]
