"""Deterministic fixture git repositories, built under ``tmp_path`` at test time.

Fixed author/committer names, emails and dates make every object id reproducible on any git version.
No ``.git`` directory is ever committed to qlf-sentinel.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

GATES = {"gates": [{"id": "pytest", "argv": ["python", "-m", "pytest", "-q"], "network": False,
                    "timeout_s": 600, "ok_exit_codes": [0]}]}


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir(parents=True)
        self._git("-c", "init.defaultBranch=main", "init", "-q")

    def _env(self, when: str) -> dict[str, str]:
        stamp = f"{when}T12:00:00+0000"
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp,
        }

    def _git(self, *args: str, when: str = "2026-01-01") -> str:
        out = subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                             cwd=self.path, env=self._env(when), check=True, capture_output=True)
        return out.stdout.decode().strip()

    def write(self, rel: str, content: str | bytes | dict) -> "Repo":
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, dict):
            content = json.dumps(content, indent=2, sort_keys=True) + "\n"
        p.write_bytes(content.encode() if isinstance(content, str) else content)
        return self

    def remove(self, rel: str) -> "Repo":
        (self.path / rel).unlink()
        return self

    def commit(self, message: str, when: str) -> str:
        self._git("add", "-A", when=when)
        self._git("commit", "-q", "--allow-empty", "-m", message, when=when)
        return self.head()

    def checkout(self, branch: str, create: bool = False) -> "Repo":
        self._git("checkout", "-q", *(["-b"] if create else []), branch)
        return self

    def head(self) -> str:
        return self._git("rev-parse", "HEAD")

    def tag(self, name: str, when: str, annotated: bool = False, target: str = "HEAD") -> str:
        if annotated:
            self._git("tag", "-a", name, "-m", f"Release {name}", target, when=when)
        else:
            self._git("tag", name, target, when=when)
        return self._git("rev-parse", f"refs/tags/{name}")

    def digest(self, rel: str) -> dict:
        data = (self.path / rel).read_bytes()
        return {"path": rel, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}

    def manifest(self, registry: str, version: str, files: list[str]) -> "Repo":
        self.write("registry_release.schema.json", {"title": "registry_release.json"})
        return self.write("registry_release.json", {"registry": registry, "version": version,
                                                    "files": [dict(self.digest(f), layer="data") for f in files]})

    def checksums(self, files: list[str], extra: dict[str, str] | None = None) -> "Repo":
        listed = {f: self.digest(f)["sha256"] for f in files}
        listed.update(extra or {})
        return self.write("checksums.json", {"algorithm": "sha256", "files": listed})


# --- scenarios ------------------------------------------------------------------


def healthy(root: Path) -> Repo:
    r = Repo(root / "healthy")
    r.write("README.md", "healthy\n").commit("Initial commit", "2026-11-01")
    r.write("data.json", {"rows": [1, 2, 3]}).write("tools/check.py", "print('ok')\n")
    r.write("VERSION", "1.2.0\n").write("tools/sentinel_gates.json", GATES)
    r.manifest("healthy", "1.2.0", ["data.json"]).checksums(["data.json", "tools/check.py"])
    r.commit("Release v1.2.0", "2026-11-10")
    r.tag("v1.2.0", "2026-11-10")
    return r


def untagged_release(root: Path) -> Repo:
    """Modelled on iso4217 on 2026-11-22: v1.9.5 released on main but never tagged."""
    r = Repo(root / "untagged-release")
    r.write("VERSION", "1.9.4\n").write("data.json", {"v": 4}).commit("Release v1.9.4", "2026-10-28")
    r.tag("v1.9.4", "2026-10-28")
    r.write("VERSION", "1.9.5\n").write("data.json", {"v": 5}).commit("Release v1.9.5", "2026-11-21")
    return r


def no_release_chain(root: Path) -> Repo:
    """Modelled on asset-identifiers: no VERSION, no tags."""
    r = Repo(root / "no-release-chain")
    r.write("README.md", "data\n").write("schema.json", {"type": "object"}).commit("Initial commit", "2026-09-01")
    r.write("tools/build.py", "pass\n").commit("Add build tool", "2026-10-01")
    return r


def annotated_tags(root: Path) -> Repo:
    r = Repo(root / "annotated-tags")
    r.write("VERSION", "0.9.0\n").commit("Release v0.9.0", "2026-10-01")
    r.tag("v0.9.0", "2026-10-01", annotated=True)
    r.write("VERSION", "1.0.0\n").write("tools/sentinel_gates.json", GATES).commit("Release v1.0.0", "2026-10-15")
    r.tag("v1.0.0", "2026-10-15", annotated=True)
    return r


def manifest_mismatch(root: Path) -> Repo:
    r = Repo(root / "manifest-mismatch")
    r.write("data.json", {"rows": [1]}).write("other.json", {"x": 1}).write("VERSION", "3.0.0\n")
    r.manifest("manifest-mismatch", "3.0.0", ["data.json", "other.json"])
    r.checksums(["data.json", "other.json"], extra={"gone.json": "0" * 64})
    r.write("data.json", {"rows": [1, 2]})  # bytes change after the manifest and checksums were generated
    r.commit("Release v3.0.0", "2026-11-05")
    r.tag("v3.0.0", "2026-11-05")
    return r


def in_progress(root: Path) -> Repo:
    r = Repo(root / "in-progress")
    r.write("VERSION", "2.0.0\n").commit("Release v2.0.0", "2026-10-20")
    r.tag("v2.0.0", "2026-10-20")
    r.write("VERSION", "2.1.0\n").commit("Bump VERSION to 2.1.0 for the next release", "2026-11-18")
    return r


def version_behind(root: Path) -> Repo:
    r = Repo(root / "version-behind")
    r.write("VERSION", "1.1.0\n").commit("Release v1.1.0", "2026-10-10")
    r.tag("v1.1.0", "2026-10-10")
    r.write("VERSION", "1.0.0\n").commit("Revert VERSION by mistake", "2026-11-12")
    return r


def noise_tags(root: Path) -> Repo:
    r = Repo(root / "noise-tags")
    r.write("VERSION", "1.0.0\n").commit("Release v1.0.0", "2026-09-20")
    r.tag("v1.0.0", "2026-09-20")
    for name in ("v1.2", "latest", "v2.0.0-rc1"):
        r.tag(name, "2026-09-21")
    return r


# --- session 2b: retried releases and invalid release tags (R2's new definition) -----------------


def retry_later_release_commit(root: Path) -> Repo:
    """Pattern A: two `Release v3.0.0` commits; the tag is on the second one."""
    r = Repo(root / "retry-later-release-commit")
    r.write("VERSION", "3.0.0\n").write("data.json", {"v": 1}).commit("Release v3.0.0", "2026-11-01")
    r.write("data.json", {"v": 2}).commit("Fix the release build", "2026-11-01")
    r.write("data.json", {"v": 3}).commit("Release v3.0.0", "2026-11-02")
    r.tag("v3.0.0", "2026-11-02")
    return r


def retry_fix_commit(root: Path) -> Repo:
    """Pattern B: `Release v3.0.0`, two fix commits, the tag on the second fix (VERSION still 3.0.0)."""
    r = Repo(root / "retry-fix-commit")
    r.write("VERSION", "3.0.0\n").write("data.json", {"v": 1}).commit("Release v3.0.0", "2026-11-01")
    r.write("data.json", {"v": 2}).commit("Fix CI job names", "2026-11-01")
    r.write("data.json", {"v": 3}).commit("Allow one day of skew", "2026-11-02")
    r.tag("v3.0.0", "2026-11-02")
    return r


def tag_off_main(root: Path) -> Repo:
    r = Repo(root / "tag-off-main")
    r.write("VERSION", "3.0.0\n").commit("Release v3.0.0", "2026-11-01")
    r.checkout("side", create=True).write("side.txt", "x\n").commit("Side change", "2026-11-02")
    r.tag("v3.0.0", "2026-11-02")
    r.checkout("main")
    return r


def tag_before_release(root: Path) -> Repo:
    r = Repo(root / "tag-before-release")
    r.write("VERSION", "3.0.0\n").commit("Prepare v3.0.0", "2026-11-01")
    r.tag("v3.0.0", "2026-11-01")
    r.write("data.json", {"v": 1}).commit("Release v3.0.0", "2026-11-02")
    return r


def tag_version_mismatch(root: Path) -> Repo:
    r = Repo(root / "tag-version-mismatch")
    r.write("VERSION", "3.0.0\n").commit("Release v3.0.0", "2026-11-01")
    r.write("VERSION", "3.0.1\n").commit("Bump VERSION too early", "2026-11-02")
    r.tag("v3.0.0", "2026-11-02")
    return r


def rewritten_release_tag(root: Path) -> Repo:
    """The ledger recorded v3.0.0 on A; the tag now points at B (off main, so R2 alone would fire)."""
    r = Repo(root / "rewritten-release-tag")
    r.write("VERSION", "3.0.0\n").commit("Release v3.0.0", "2026-11-01")
    a = r.tag("v3.0.0", "2026-11-01")
    r.checkout("side", create=True).write("side.txt", "x\n").commit("Side change", "2026-11-03")
    r._git("tag", "-f", "v3.0.0", when="2026-11-03")
    r.checkout("main")
    r.recorded_ledger = {"rewritten-release-tag": {"v3.0.0": {"commit": a, "first_seen": "2026-11-01"}}}
    return r


RETRY_SCENARIOS = {
    "retry-later-release-commit": retry_later_release_commit,
    "retry-fix-commit": retry_fix_commit,
    "tag-off-main": tag_off_main,
    "tag-before-release": tag_before_release,
    "tag-version-mismatch": tag_version_mismatch,
    "rewritten-release-tag": rewritten_release_tag,
}


SCENARIOS = {
    "healthy": healthy,
    "untagged-release": untagged_release,
    "no-release-chain": no_release_chain,
    "annotated-tags": annotated_tags,
    "manifest-mismatch": manifest_mismatch,
    "in-progress": in_progress,
    "version-behind": version_behind,
    "noise-tags": noise_tags,
}
ALL_SCENARIOS = {**SCENARIOS, **RETRY_SCENARIOS}
# One private client so the golden public report exercises private segregation.
VISIBILITY = {name: ("private" if name == "version-behind" else "public") for name in ALL_SCENARIOS}


def sentinel_toml() -> str:
    lines = []
    for name in SCENARIOS:
        lines += [f"[clients.{name}]", f'repo = "fixtures/{name}"', f'visibility = "{VISIBILITY[name]}"', ""]
    lines += ["[channels]", "github = true", "telegram = false", "email = false", "",
              "[policy]", "streak_needed_default = 1", "resolve_after_absent = 2", "reopen_window_days = 30", "",
              "[policy.escalate_after]", "error = 2", "warning = 4", ""]
    return "\n".join(lines)


def build_all(root: Path) -> dict[str, Repo]:
    return {name: fn(root) for name, fn in SCENARIOS.items()}
