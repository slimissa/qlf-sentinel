"""Collect a :class:`ClientSnapshot` from a local git clone, with local read-only git commands only."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from .._schemas import first_error
from ..clock import RunDate
from ..config import ClientConfig
from .git import as_bytes, git, is_ancestor
from .snapshot import (Checksums, ClientSnapshot, ContractItem, Digest, FileEntry, ReleaseCommit, ReleaseManifest,
                       ReleaseTag)

TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CC2_SIBLINGS = ("iso4217", "iso3166", "iso10383", "exchange_calendar")
CC5_CLIENTS = frozenset({"iso4217", "iso3166", "iso10383", "exchange-calendar"})
CC2_KEYS = ("source", "source_version", "vendored_at", "review_by", "refresh_cadence")


class CollectError(RuntimeError):
    """The repository cannot be collected."""


def tag_version(tag: str) -> tuple[int, int, int]:
    m = TAG_RE.match(tag)
    if not m:
        raise ValueError(f"not a release tag: {tag}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


class _Tree:
    """Listing and blob reads for one commit."""

    def __init__(self, repo: Path, commit: str) -> None:
        self.repo = repo
        self.commit = commit
        self.entries: dict[str, tuple[str, str]] = {}
        out = git(repo, "ls-tree", "-r", "-z", "--full-tree", commit)
        for record in out.split("\0"):
            if not record:
                continue
            meta, _, path = record.partition("\t")
            _mode, kind, sha = meta.split(" ")
            self.entries[path] = (kind, sha)

    def has(self, path: str) -> bool:
        return self.entries.get(path, ("", ""))[0] == "blob"

    def read(self, path: str) -> bytes | None:
        if not self.has(path):
            return None
        return as_bytes(git(self.repo, "cat-file", "blob", self.entries[path][1]))


def _json(blob: bytes | None) -> tuple[Any, str | None]:
    if blob is None:
        return None, "not found"
    try:
        return json.loads(blob.decode("utf-8")), None
    except UnicodeDecodeError:
        return None, "not UTF-8"
    except json.JSONDecodeError as exc:
        return None, f"not valid JSON ({exc.msg} at line {exc.lineno})"


def _is_date(v: Any) -> bool:
    if not isinstance(v, str) or not DATE.match(v):
        return False
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _manifest_files(files: Any) -> tuple[FileEntry, ...] | str:
    if not isinstance(files, list):
        return "files is not an array"
    out = []
    for i, f in enumerate(files):
        if not isinstance(f, dict):
            return f"files[{i}] is not an object"
        path, sha, size = f.get("path"), f.get("sha256"), f.get("bytes")
        if not isinstance(path, str) or not path:
            return f"files[{i}].path is not a non-empty string"
        if not isinstance(sha, str) or not HEX64.match(sha):
            return f"files[{i}].sha256 is not 64 lowercase hex"
        if type(size) is not int or size < 0:
            return f"files[{i}].bytes is not an integer >= 0"
        out.append(FileEntry(path, sha, size))
    return tuple(out)


def _cc1(tree: _Tree, tag: str | None) -> tuple[ContractItem, ReleaseManifest | None]:
    if tag is None:
        return ContractItem("missing", "no release tag: the manifest version cannot be checked"), None
    for name in ("registry_release.json", "registry_release.schema.json"):
        if not tree.has(name):
            return ContractItem("missing", f"{name} not found at {tag}"), None
    data, err = _json(tree.read("registry_release.json"))
    if err:
        return ContractItem("missing", f"registry_release.json {err}"), None
    if not isinstance(data, dict):
        return ContractItem("missing", "registry_release.json is not an object"), None
    files = _manifest_files(data.get("files"))
    version = data.get("version")
    manifest = None
    if not isinstance(files, str) and isinstance(version, str):
        manifest = ReleaseManifest(version, files)
    if not isinstance(data.get("registry"), str):
        return ContractItem("missing", "registry is not a string"), manifest
    if not isinstance(version, str):
        return ContractItem("missing", "version is not a string"), manifest
    if version != tag[1:]:
        return ContractItem("missing", f"version {version} does not match tag {tag}"), manifest
    if isinstance(files, str):
        return ContractItem("missing", files), None
    return ContractItem("satisfied", f"registry_release.json valid at {tag}"), manifest


def _cc2(tree: _Tree, where: str) -> ContractItem:
    present = [s for s in CC2_SIBLINGS if tree.has(f"tools/{s}_snapshot.json")]
    if not present:
        return ContractItem("not_applicable", "no QuantOS registry snapshot vendored")
    for s in present:
        meta_path = f"tools/{s}_snapshot.meta.json"
        data, err = _json(tree.read(meta_path))
        if err:
            return ContractItem("missing", f"{meta_path} {err}")
        if not isinstance(data, dict):
            return ContractItem("missing", f"{meta_path} is not an object")
        if not isinstance(data.get("meta"), dict):
            return ContractItem("missing", f"{meta_path} has no meta object")
        data = data["meta"]  # top-level copies of the keys are allowed and ignored
        absent = [k for k in CC2_KEYS if k not in data]
        if absent:
            return ContractItem("missing", f"{meta_path} meta lacks {', '.join(absent)}")
        if not isinstance(data["source"], str) or not isinstance(data["refresh_cadence"], str):
            return ContractItem("missing", f"{meta_path}: source and refresh_cadence must be strings")
        if not isinstance(data["source_version"], str) or not SEMVER.match(data["source_version"]):
            return ContractItem("missing", f"{meta_path}: source_version is not SemVer")
        for k in ("vendored_at", "review_by"):
            if not _is_date(data[k]):
                return ContractItem("missing", f"{meta_path}: {k} is not a YYYY-MM-DD date")
    return ContractItem("satisfied", f"metadata valid for {', '.join(present)} at {where}")


def _cc3(tree: _Tree, where: str) -> ContractItem:
    data, err = _json(tree.read("tools/sentinel_gates.json"))
    if err:
        return ContractItem("missing", f"tools/sentinel_gates.json {err} at {where}")
    error = first_error("sentinel_gates", data)
    if error:
        return ContractItem("missing", f"tools/sentinel_gates.json fails schema at {error}")
    return ContractItem("satisfied", f"tools/sentinel_gates.json valid at {where}")


def _cc4(tree: _Tree, where: str) -> ContractItem:
    data, err = _json(tree.read("tools/sentinel_sources.json"))
    if err:
        return ContractItem("missing", f"tools/sentinel_sources.json {err} at {where}")
    if not isinstance(data, dict) or not isinstance(data.get("sources"), list):
        return ContractItem("missing", "tools/sentinel_sources.json has no top-level sources array")
    return ContractItem("satisfied", f"tools/sentinel_sources.json has a sources array at {where}")


def _cc5(tree: _Tree, client: str, where: str) -> ContractItem:
    if client not in CC5_CLIENTS:
        return ContractItem("not_applicable", "not a registry that others vendor")
    data, err = _json(tree.read("tools/consumers.json"))
    if err:
        return ContractItem("missing", f"tools/consumers.json {err} at {where}")
    if not isinstance(data, dict) or not isinstance(data.get("consumers"), list):
        return ContractItem("missing", "tools/consumers.json has no top-level consumers array")
    for i, c in enumerate(data["consumers"]):
        ok = (isinstance(c, dict) and all(isinstance(c.get(k), str) for k in ("name", "repo", "snapshot_path"))
              and isinstance(c.get("fields_read"), list) and all(isinstance(x, str) for x in c["fields_read"]))
        if not ok:
            return ContractItem("missing", f"tools/consumers.json consumers[{i}] lacks name/repo/snapshot_path/fields_read")
    return ContractItem("satisfied", f"tools/consumers.json valid at {where}")


def _checksums(tree: _Tree) -> Checksums | None:
    if not tree.has("checksums.json"):
        return None
    data, err = _json(tree.read("checksums.json"))
    if err:
        return Checksums(error=f"checksums.json {err}")
    if not isinstance(data, dict):
        return Checksums(error="checksums.json is not an object")
    if data.get("algorithm") != "sha256":
        return Checksums(error="algorithm is not sha256")
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        return Checksums(error="files is not a non-empty object")
    for path, digest in files.items():
        if not path or not isinstance(digest, str) or not HEX64.match(digest):
            return Checksums(error="files must map paths to 64 lowercase hex digests")
    return Checksums(files=files)


def _version(tree: _Tree) -> str | None:
    blob = tree.read("VERSION")
    return None if blob is None else blob.decode("utf-8", "replace").strip()


def _version_at(repo: Path, commit: str) -> str | None:
    listing = git(repo, "ls-tree", "-z", commit, "--", "VERSION")
    record = listing.split("\0")[0]
    if not record:
        return None
    meta, _, _path = record.partition("\t")
    _mode, kind, sha = meta.split(" ")
    if kind != "blob":
        return None
    return as_bytes(git(repo, "cat-file", "blob", sha)).decode("utf-8", "replace").strip()


def _release_tags(repo: Path, main_commit: str, tags: dict[str, str], releases: list[ReleaseCommit],
                  newest: dict[str, str]) -> dict[str, ReleaseTag]:
    """Facts behind R2's conditions (b)-(d) for every version that has a release commit."""
    out: dict[str, ReleaseTag] = {}
    for version in sorted(newest):
        tag_commit = tags.get(f"v{version}")
        if tag_commit is None:
            out[version] = ReleaseTag(newest[version], None, None, (), None)
            continue
        commits = sorted({r.commit for r in releases if r.version == version})
        out[version] = ReleaseTag(
            newest_release_commit=newest[version],
            tag_commit=tag_commit,
            on_main=is_ancestor(repo, tag_commit, main_commit),
            descends_from=tuple(c for c in commits if is_ancestor(repo, c, tag_commit)),
            version_at_tag=_version_at(repo, tag_commit),
        )
    return out


def collect(client: ClientConfig, repo: Path, run: RunDate) -> ClientSnapshot:
    repo = Path(repo)
    if not repo.is_dir():
        raise CollectError(f"not a directory: {repo}")
    main_commit = git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/main^{commit}").strip()
    if not HEX40.match(main_commit):  # pragma: no cover - rev-parse --verify guarantees this
        raise CollectError("refs/heads/main does not resolve to a commit")

    tags: dict[str, str] = {}
    refs = git(repo, "for-each-ref", "--format=%(refname:strip=2)%00%(objecttype)%00%(objectname)%00%(*objecttype)%00%(*objectname)", "refs/tags")
    for line in refs.splitlines():
        name, otype, oid, ptype, poid = line.split("\0")
        if not TAG_RE.match(name):
            continue
        commit, ctype = (poid, ptype) if poid else (oid, otype)
        if ctype == "commit":
            tags[name] = commit
    latest = max(tags, key=tag_version) if tags else None

    subject_re = re.compile(client.release_subject)
    log = git(repo, "log", "--topo-order", "--format=%H%x1f%cI%x1f%s%x1e", "refs/heads/main")
    releases = []
    newest: dict[str, str] = {}  # topo order lists children first: the first hit per version is the newest
    for rec in log.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, cdate, subject = rec.split("\x1f", 2)
        m = subject_re.match(subject)
        if m:
            releases.append(ReleaseCommit(m.group(1), sha, date.fromisoformat(cdate[:10])))
            newest.setdefault(m.group(1), sha)
    releases.sort(key=lambda r: (r.commit_date, r.version, r.commit))
    release_tags = _release_tags(repo, main_commit, tags, releases, newest)

    main_tree = _Tree(repo, main_commit)
    tag_tree = _Tree(repo, tags[latest]) if latest else None
    point = tag_tree or main_tree
    where = latest or "main (no release tag)"

    cc1, manifest = _cc1(point, latest)
    contract = {
        "CC-1": cc1,
        "CC-2": _cc2(point, where),
        "CC-3": _cc3(point, where),
        "CC-4": _cc4(point, where),
        "CC-5": _cc5(point, client.name, where),
        "CC-6": ContractItem("satisfied", f"visibility {client.visibility} declared in sentinel.toml"),
    }

    checksums = _checksums(tag_tree) if tag_tree else None
    digests: dict[str, Digest | None] = {}
    if tag_tree is not None:
        paths = set(f.path for f in manifest.files) if manifest else set()
        if checksums is not None and checksums.files is not None:
            paths |= set(checksums.files)
        for path in sorted(paths):
            blob = tag_tree.read(path)
            digests[path] = None if blob is None else Digest(hashlib.sha256(blob).hexdigest(), len(blob))

    return ClientSnapshot(
        client=client.name, visibility=client.visibility, collected_on=run.value, main_commit=main_commit,
        tags=tags, latest_tag=latest, version_main=_version(main_tree),
        version_latest_tag=_version(tag_tree) if tag_tree else None, release_commits=tuple(releases),
        release_tags=release_tags,
        contract=contract, release_manifest=manifest, checksums=checksums, file_digests_at_tag=digests,
    )
