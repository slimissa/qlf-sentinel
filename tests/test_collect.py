"""Hermetic git wrapper and collector over the fixture scenarios."""

from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import pytest

from qlf_sentinel.clients import git as gitmod
from qlf_sentinel.clients.collect import CollectError, collect, tag_version
from qlf_sentinel.clients.git import GitError, git
from qlf_sentinel.clock import RunDate
from qlf_sentinel.config import ClientConfig

import repo_builder as rb

ROOT = Path(__file__).resolve().parents[1]
RUN = RunDate.parse("2026-11-23")


@pytest.fixture(scope="module")
def repos(tmp_path_factory):
    return rb.build_all(tmp_path_factory.mktemp("repos"))


@pytest.fixture(scope="module")
def snaps(repos):
    return {name: collect(ClientConfig(name, f"fixtures/{name}", rb.VISIBILITY[name]), r.path, RUN)
            for name, r in repos.items()}


def statuses(s):
    return {k: v.status for k, v in s.contract.items()}


# --- scenarios -------------------------------------------------------------------


def test_healthy(snaps, repos) -> None:
    s = snaps["healthy"]
    r = repos["healthy"]
    assert s.collected_on == date(2026, 11, 23)
    assert s.main_commit == r.head()
    assert s.tags == {"v1.2.0": r.head()} and s.latest_tag == "v1.2.0"
    assert (s.version_main, s.version_latest_tag) == ("1.2.0", "1.2.0")
    assert [(c.version, c.commit, c.commit_date) for c in s.release_commits] == [("1.2.0", r.head(), date(2026, 11, 10))]
    assert statuses(s) == {"CC-1": "satisfied", "CC-2": "not_applicable", "CC-3": "satisfied",
                           "CC-4": "missing", "CC-5": "not_applicable", "CC-6": "satisfied"}
    assert s.release_manifest.version == "1.2.0"
    assert [f.path for f in s.release_manifest.files] == ["data.json"]
    assert s.release_manifest.files[0].sha256 == s.file_digests_at_tag["data.json"].sha256
    assert set(s.checksums.files) == {"data.json", "tools/check.py"}
    assert set(s.file_digests_at_tag) == {"data.json", "tools/check.py"}
    assert all(d is not None for d in s.file_digests_at_tag.values())


def test_untagged_release(snaps) -> None:
    s = snaps["untagged-release"]
    assert list(s.tags) == ["v1.9.4"] and s.latest_tag == "v1.9.4"
    assert (s.version_main, s.version_latest_tag) == ("1.9.5", "1.9.4")
    assert [(c.version, c.commit_date) for c in s.release_commits] == [
        ("1.9.4", date(2026, 10, 28)), ("1.9.5", date(2026, 11, 21))]
    assert s.release_commits[1].commit == s.main_commit
    assert statuses(s)["CC-1"] == "missing" and "not found at v1.9.4" in s.contract["CC-1"].detail


def test_no_release_chain(snaps) -> None:
    s = snaps["no-release-chain"]
    assert s.tags == {} and s.latest_tag is None
    assert (s.version_main, s.version_latest_tag) == (None, None)
    assert s.release_commits == () and s.release_manifest is None and s.checksums is None
    assert s.file_digests_at_tag == {}
    assert statuses(s) == {"CC-1": "missing", "CC-2": "not_applicable", "CC-3": "missing",
                           "CC-4": "missing", "CC-5": "not_applicable", "CC-6": "satisfied"}
    assert "no release tag" in s.contract["CC-1"].detail
    assert "main (no release tag)" in s.contract["CC-3"].detail


def test_annotated_tags_are_peeled(snaps, repos) -> None:
    s = snaps["annotated-tags"]
    r = repos["annotated-tags"]
    for name in ("v0.9.0", "v1.0.0"):
        tag_object = r._git("rev-parse", f"refs/tags/{name}")
        peeled = r._git("rev-parse", f"refs/tags/{name}^{{commit}}")
        assert tag_object != peeled
        assert s.tags[name] == peeled
    assert s.latest_tag == "v1.0.0" and s.tags["v1.0.0"] == s.main_commit
    assert statuses(s)["CC-3"] == "satisfied"


def test_manifest_mismatch(snaps) -> None:
    s = snaps["manifest-mismatch"]
    assert statuses(s)["CC-1"] == "satisfied"
    manifest = {f.path: f for f in s.release_manifest.files}
    assert manifest["data.json"].sha256 != s.file_digests_at_tag["data.json"].sha256
    assert manifest["other.json"].sha256 == s.file_digests_at_tag["other.json"].sha256
    assert s.file_digests_at_tag["gone.json"] is None
    assert s.checksums.files["gone.json"] == "0" * 64


def test_in_progress(snaps) -> None:
    s = snaps["in-progress"]
    assert (s.latest_tag, s.version_main, s.version_latest_tag) == ("v2.0.0", "2.1.0", "2.0.0")
    assert [c.version for c in s.release_commits] == ["2.0.0"]


def test_version_behind(snaps) -> None:
    s = snaps["version-behind"]
    assert (s.latest_tag, s.version_main, s.version_latest_tag) == ("v1.1.0", "1.0.0", "1.1.0")
    assert s.visibility == "private"


def test_noise_tags_only_semver_counts(snaps, repos) -> None:
    s = snaps["noise-tags"]
    all_tags = repos["noise-tags"]._git("tag", "--list").split()
    assert sorted(all_tags) == ["latest", "v1.0.0", "v1.2", "v2.0.0-rc1"]
    assert list(s.tags) == ["v1.0.0"] and s.latest_tag == "v1.0.0"


def test_snapshots_round_trip_and_are_deterministic(snaps, repos, tmp_path) -> None:
    from qlf_sentinel.clients.snapshot import ClientSnapshot
    for name, s in snaps.items():
        assert ClientSnapshot.from_json(s.to_json()) == s
    again = rb.build_all(tmp_path)
    for name, r in again.items():
        s2 = collect(ClientConfig(name, f"fixtures/{name}", rb.VISIBILITY[name]), r.path, RUN)
        assert s2.to_json() == snaps[name].to_json(), name


# --- contract detection edge cases --------------------------------------------------


def _one(tmp_path, build, client="iso3166", vis="public"):
    r = rb.Repo(tmp_path / "x")
    build(r)
    return collect(ClientConfig(client, "x/y", vis), r.path, RUN)


def _released(r, version="1.0.0"):
    r.write("VERSION", version + "\n").commit(f"Release v{version}", "2026-11-01")
    r.tag(f"v{version}", "2026-11-01")


KEYS = {"source": "iso4217", "source_version": "1.9.4", "vendored_at": "2026-11-01",
        "review_by": "2027-05-01", "refresh_cadence": "monthly"}
META = {"meta": KEYS}


def _without(d: dict, key: str) -> dict:
    return {k: v for k, v in d.items() if k != key}


@pytest.mark.parametrize(
    "meta,status,needle",
    [
        (META, "satisfied", "metadata valid"),  # keys only in meta
        (dict(KEYS, meta=KEYS), "satisfied", "metadata valid"),  # keys in both places
        (dict(KEYS, meta=_without(KEYS, "review_by")), "missing", "meta lacks review_by"),  # top-level copy ignored
        (KEYS, "missing", "has no meta object"),  # session 2 shape: top level only
        ({"meta": "x"}, "missing", "has no meta object"),
        (None, "missing", "not found"),
        ({"meta": dict(KEYS, source_version="1.9")}, "missing", "SemVer"),
        ({"meta": dict(KEYS, review_by="2027-13-01")}, "missing", "review_by"),
        ({"meta": dict(KEYS, vendored_at=20261101)}, "missing", "vendored_at"),
        ({"meta": dict(KEYS, source=3)}, "missing", "strings"),
        ("not json", "missing", "not valid JSON"),
        ([1], "missing", "not an object"),
    ],
)
def test_cc2(tmp_path, meta, status, needle) -> None:
    def build(r):
        r.write("tools/iso4217_snapshot.json", {"x": 1})
        r.write("tools/eu_membership_snapshot.json", {"x": 1})  # out of scope, never needs meta
        if meta is not None:
            r.write("tools/iso4217_snapshot.meta.json", meta if not isinstance(meta, list) else "[1]")
        _released(r)
    item = _one(tmp_path, build).contract["CC-2"]
    assert item.status == status and needle in item.detail, item.detail


def test_cc2_non_registry_snapshots_are_out_of_scope(tmp_path) -> None:
    def build(r):
        r.write("tools/eu_membership_snapshot.json", {"x": 1})
        _released(r)
    assert _one(tmp_path, build).contract["CC-2"].status == "not_applicable"


@pytest.mark.parametrize(
    "consumers,client,status",
    [
        ({"consumers": [{"name": "ISO 4217", "repo": "slimissa/iso4217", "snapshot_path": "tools/x.json",
                         "fields_read": ["alpha_2"], "extra": 1}]}, "iso3166", "satisfied"),
        ({"consumers": [{"name": "x", "repo": "y", "snapshot_path": "z"}]}, "iso3166", "missing"),
        ({"consumer": []}, "iso3166", "missing"),
        (None, "iso3166", "missing"),
        (None, "corporate-actions", "not_applicable"),
    ],
)
def test_cc5(tmp_path, consumers, client, status) -> None:
    def build(r):
        if consumers is not None:
            r.write("tools/consumers.json", consumers)
        _released(r)
    assert _one(tmp_path, build, client).contract["CC-5"].status == status


@pytest.mark.parametrize(
    "files,manifest,status,needle",
    [
        ({"registry_release.json": "{", "registry_release.schema.json": "{}"}, None, "missing", "not valid JSON"),
        ({}, ["only-json"], "missing", "registry_release.schema.json not found"),
        ({}, {"registry": "x", "version": "1.0.0", "files": "nope"}, "missing", "files is not an array"),
        ({}, {"registry": "x", "version": "1.0.0", "files": [1]}, "missing", "not an object"),
        ({}, {"registry": "x", "version": "1.0.0", "files": [{"path": "", "sha256": "0" * 64, "bytes": 1}]}, "missing", "path"),
        ({}, {"registry": "x", "version": "1.0.0", "files": [{"path": "a", "sha256": "0", "bytes": 1}]}, "missing", "sha256"),
        ({}, {"registry": "x", "version": "1.0.0", "files": [{"path": "a", "sha256": "0" * 64, "bytes": -1}]}, "missing", "bytes"),
        ({}, {"registry": 1, "version": "1.0.0", "files": []}, "missing", "registry is not a string"),
        ({}, {"registry": "x", "version": 1, "files": []}, "missing", "version is not a string"),
        ({}, {"registry": "x", "version": "0.9.0", "files": []}, "missing", "does not match tag v1.0.0"),
        ({}, [], "missing", "not an object"),
        ({}, {"registry": "x", "version": "1.0.0", "files": []}, "satisfied", "valid at v1.0.0"),
    ],
)
def test_cc1(tmp_path, files, manifest, status, needle) -> None:
    def build(r):
        for k, v in files.items():
            r.write(k, v)
        if manifest == ["only-json"]:
            r.write("registry_release.json", {"registry": "x", "version": "1.0.0", "files": []})
        elif manifest is not None:
            r.write("registry_release.json", json_text(manifest))
            r.write("registry_release.schema.json", {})
        _released(r)
    item = _one(tmp_path, build).contract["CC-1"]
    assert item.status == status and needle in item.detail, item.detail


def json_text(v) -> str:
    import json
    return json.dumps(v)


@pytest.mark.parametrize(
    "gates,sources,cc3,cc4",
    [
        (rb.GATES, {"sources": []}, "satisfied", "satisfied"),
        ({"gates": [{"id": "x", "argv": ["bash", "-c", "make"], "network": False, "timeout_s": 5, "ok_exit_codes": [0]}]},
         {"sources": {}}, "missing", "missing"),
    ],
)
def test_cc3_cc4(tmp_path, gates, sources, cc3, cc4) -> None:
    def build(r):
        r.write("tools/sentinel_gates.json", gates).write("tools/sentinel_sources.json", sources)
        _released(r)
    s = _one(tmp_path, build)
    assert (s.contract["CC-3"].status, s.contract["CC-4"].status) == (cc3, cc4)


@pytest.mark.parametrize(
    "content,needle",
    [("{", "not valid JSON"), ([], "not an object"), ({"algorithm": "md5", "files": {"a": "0" * 64}}, "algorithm"),
     ({"algorithm": "sha256", "files": {}}, "non-empty"), ({"algorithm": "sha256", "files": {"a": "xyz"}}, "hex"),
     (b"\xff\xfe", "not UTF-8")],
)
def test_checksums_format_errors(tmp_path, content, needle) -> None:
    def build(r):
        r.write("checksums.json", json_text(content) if isinstance(content, list) else content)
        _released(r)
    s = _one(tmp_path, build)
    assert s.checksums.error and needle in s.checksums.error
    assert s.file_digests_at_tag == {}


def test_tag_on_non_commit_is_ignored(tmp_path) -> None:
    def build(r):
        _released(r)
        tree = r._git("rev-parse", "HEAD^{tree}")
        r._git("tag", "v9.9.9", tree)
    s = _one(tmp_path, build)
    assert list(s.tags) == ["v1.0.0"]


def test_collect_errors(tmp_path) -> None:
    cfg = ClientConfig("iso3166", "a/b", "public")
    with pytest.raises(CollectError):
        collect(cfg, tmp_path / "missing", RUN)
    r = rb.Repo(tmp_path / "empty")
    with pytest.raises(GitError):
        collect(cfg, r.path, RUN)  # no refs/heads/main yet
    with pytest.raises(ValueError):
        tag_version("v1.2")


# --- git wrapper policy ----------------------------------------------------------------


@pytest.mark.parametrize("sub", ["fetch", "ls-remote", "clone", "pull", "remote", "submodule", "push", "config", "-c"])
def test_git_refuses_non_allowlisted_subcommands(tmp_path, sub) -> None:
    with pytest.raises(GitError, match="not allowed"):
        git(tmp_path, sub)
    with pytest.raises(GitError, match="not allowed"):
        git(tmp_path)


@pytest.mark.parametrize("opt", ["--output=/tmp/x", "--exec=sh", "--upload-pack=x", "--ext-diff"])
def test_git_refuses_writing_or_exec_options(tmp_path, opt) -> None:
    with pytest.raises(GitError, match="option not allowed"):
        git(tmp_path, "log", opt)


def test_git_failure_and_timeout(tmp_path, monkeypatch) -> None:
    with pytest.raises(GitError, match="failed"):
        git(tmp_path, "rev-parse", "HEAD")  # not a repository
    import subprocess

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="git", timeout=30)
    monkeypatch.setattr(gitmod.subprocess, "run", boom)
    with pytest.raises(GitError, match="timed out"):
        git(tmp_path, "log")

    def oserr(*a, **k):
        raise OSError("no git")
    monkeypatch.setattr(gitmod.subprocess, "run", oserr)
    with pytest.raises(GitError, match="cannot run git"):
        git(tmp_path, "log")
    with pytest.raises(GitError, match="strings"):
        git(tmp_path, "log", 3)  # type: ignore[arg-type]


def test_git_environment_is_hermetic(tmp_path, monkeypatch) -> None:
    seen = {}

    class P:
        returncode, stdout, stderr = 0, b"", b""

    def fake(argv, **kw):
        seen.update(argv=argv, **kw)
        return P()
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    monkeypatch.setattr(gitmod.subprocess, "run", fake)
    git(tmp_path, "log")
    assert seen["argv"][:4] == ["git", "-c", "core.fsmonitor=false", "log"]
    assert seen["shell"] is False and seen["timeout"] == 30
    env = seen["env"]
    assert env["GIT_CONFIG_NOSYSTEM"] == "1" and env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert env["GIT_TERMINAL_PROMPT"] == "0" and env["LC_ALL"] == "C"
    assert "GIT_DIR" not in env and set(env) == {"PATH", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL", "GIT_TERMINAL_PROMPT", "LC_ALL"}


def _src_files():
    return sorted((ROOT / "src").rglob("*.py"))


def test_only_git_module_uses_subprocess() -> None:
    offenders = []
    for path in _src_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
            elif isinstance(node, ast.Name) and node.id in {"subprocess", "os.system"}:
                names.add(node.id)
            elif isinstance(node, ast.Attribute) and node.attr in {"system", "popen", "spawnv", "execv"}:
                names.add(node.attr)
        if names & {"subprocess", "system", "popen", "spawnv", "execv", "pty"} and path.name != "git.py":
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


FORBIDDEN_SUBCOMMANDS = {"fetch", "clone", "ls-remote", "pull", "remote", "submodule"}


def test_no_network_git_subcommand_named_in_src() -> None:
    offenders = []
    for path in _src_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in FORBIDDEN_SUBCOMMANDS:
                offenders.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.value}")
    assert offenders == []


def test_allowlist_is_exactly_the_binding_set() -> None:
    assert gitmod.ALLOWED_SUBCOMMANDS == {"rev-parse", "for-each-ref", "log", "show", "cat-file", "ls-tree",
                                          "merge-base"}


@pytest.mark.parametrize(
    "args",
    [("merge-base", "a", "b"), ("merge-base", "--is-ancestor", "a"), ("merge-base", "--octopus", "a", "b"),
     ("merge-base", "--is-ancestor", "a", "b", "c"), ("merge-base", "--is-ancestor", "--all", "b"),
     ("merge-base", "--fork-point", "a", "b"), ("merge-base", "--is-ancestor", "", "b")],
)
def test_merge_base_only_as_is_ancestor(tmp_path, args) -> None:
    with pytest.raises(GitError, match="only as: merge-base --is-ancestor"):
        git(tmp_path, *args)


def test_is_ancestor_exit_codes(repos) -> None:
    r = repos["version-behind"]
    tag = r._git("rev-parse", "refs/tags/v1.1.0^{commit}")
    head = r.head()
    assert gitmod.is_ancestor(r.path, tag, head) is True
    assert gitmod.is_ancestor(r.path, head, head) is True
    assert gitmod.is_ancestor(r.path, head, tag) is False  # exit 1: a valid "no"
    with pytest.raises(GitError, match="failed"):
        gitmod.is_ancestor(r.path, "0" * 40, head)  # unknown object: exit 128 is an error
