"""Client snapshot: everything Sentinel knows about one client at one run.

Mirrors ``schema/client-snapshot.schema.json``. ``to_json`` is canonical (sorted keys, two-space
indent, one trailing newline); ``from_json`` validates against the schema.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Mapping

from .._schemas import first_error

CC_ITEMS = tuple(f"CC-{i}" for i in range(1, 7))
STATUSES = ("satisfied", "missing", "not_applicable")


class SnapshotError(ValueError):
    """A snapshot does not match its schema."""


def _frozen(m: Mapping) -> Mapping:
    return MappingProxyType(dict(sorted(m.items())))


@dataclass(frozen=True)
class FileEntry:
    path: str
    sha256: str
    bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "sha256": self.sha256, "bytes": self.bytes}


@dataclass(frozen=True)
class Digest:
    sha256: str
    bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {"sha256": self.sha256, "bytes": self.bytes}


@dataclass(frozen=True)
class ReleaseCommit:
    version: str
    commit: str
    commit_date: date

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "commit": self.commit, "commit_date": self.commit_date.isoformat()}


@dataclass(frozen=True)
class ReleaseTag:
    """Facts about tag ``v<version>`` for one released version (R2's conditions b-d)."""

    newest_release_commit: str
    tag_commit: str | None
    on_main: bool | None
    descends_from: tuple[str, ...]
    version_at_tag: str | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "descends_from", tuple(sorted(self.descends_from)))

    def to_dict(self) -> dict[str, Any]:
        return {"newest_release_commit": self.newest_release_commit, "tag_commit": self.tag_commit,
                "on_main": self.on_main, "descends_from": list(self.descends_from),
                "version_at_tag": self.version_at_tag}


@dataclass(frozen=True)
class ContractItem:
    status: str
    detail: str

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise SnapshotError(f"invalid contract status {self.status!r}")

    @property
    def ok(self) -> bool:
        """Report boolean: satisfied or not applicable."""
        return self.status != "missing"


@dataclass(frozen=True)
class ReleaseManifest:
    version: str
    files: tuple[FileEntry, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "files": [f.to_dict() for f in self.files]}


@dataclass(frozen=True)
class Checksums:
    """Parsed ``checksums.json`` (format of slimissa/exchange-calendar), or the reason it did not parse."""

    files: Mapping[str, str] | None = None
    error: str | None = None
    algorithm: str = "sha256"

    def __post_init__(self) -> None:
        if (self.files is None) == (self.error is None):
            raise SnapshotError("checksums carries either files or an error")
        if self.files is not None:
            object.__setattr__(self, "files", _frozen(self.files))

    def to_dict(self) -> dict[str, Any]:
        if self.error is not None:
            return {"error": self.error}
        return {"algorithm": self.algorithm, "files": dict(self.files or {})}


@dataclass(frozen=True)
class ClientSnapshot:
    client: str
    visibility: str
    collected_on: date
    main_commit: str
    tags: Mapping[str, str]
    latest_tag: str | None
    version_main: str | None
    version_latest_tag: str | None
    release_commits: tuple[ReleaseCommit, ...]
    release_tags: Mapping[str, ReleaseTag]
    contract: Mapping[str, ContractItem]
    release_manifest: ReleaseManifest | None
    checksums: Checksums | None
    file_digests_at_tag: Mapping[str, Digest | None]

    def __post_init__(self) -> None:
        object.__setattr__(self, "tags", _frozen(self.tags))
        object.__setattr__(self, "contract", _frozen(self.contract))
        object.__setattr__(self, "file_digests_at_tag", _frozen(self.file_digests_at_tag))
        object.__setattr__(self, "release_commits", tuple(self.release_commits))
        object.__setattr__(self, "release_tags", _frozen(self.release_tags))
        if tuple(self.contract) != CC_ITEMS:
            raise SnapshotError("contract must hold exactly CC-1..CC-6")
        error = first_error("client-snapshot", self.to_dict())
        if error:
            raise SnapshotError(f"client snapshot invalid at {error}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "client": self.client,
            "visibility": self.visibility,
            "collected_on": self.collected_on.isoformat(),
            "main_commit": self.main_commit,
            "tags": dict(self.tags),
            "latest_tag": self.latest_tag,
            "version_main": self.version_main,
            "version_latest_tag": self.version_latest_tag,
            "release_commits": [r.to_dict() for r in self.release_commits],
            "release_tags": {v: rt.to_dict() for v, rt in self.release_tags.items()},
            "contract": {k: {"status": v.status, "detail": v.detail} for k, v in self.contract.items()},
            "release_manifest": self.release_manifest.to_dict() if self.release_manifest else None,
            "checksums": self.checksums.to_dict() if self.checksums else None,
            "file_digests_at_tag": {k: (v.to_dict() if v else None) for k, v in self.file_digests_at_tag.items()},
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "ClientSnapshot":
        error = first_error("client-snapshot", d)
        if error:
            raise SnapshotError(f"client snapshot invalid at {error}")
        rm = d["release_manifest"]
        cs = d["checksums"]
        return cls(
            client=d["client"],
            visibility=d["visibility"],
            collected_on=date.fromisoformat(d["collected_on"]),
            main_commit=d["main_commit"],
            tags=d["tags"],
            latest_tag=d["latest_tag"],
            version_main=d["version_main"],
            version_latest_tag=d["version_latest_tag"],
            release_commits=tuple(
                ReleaseCommit(r["version"], r["commit"], date.fromisoformat(r["commit_date"])) for r in d["release_commits"]
            ),
            release_tags={v: ReleaseTag(rt["newest_release_commit"], rt["tag_commit"], rt["on_main"],
                                        tuple(rt["descends_from"]), rt["version_at_tag"])
                          for v, rt in d["release_tags"].items()},
            contract={k: ContractItem(v["status"], v["detail"]) for k, v in d["contract"].items()},
            release_manifest=None if rm is None else ReleaseManifest(
                rm["version"], tuple(FileEntry(f["path"], f["sha256"], f["bytes"]) for f in rm["files"])),
            checksums=None if cs is None else (
                Checksums(error=cs["error"]) if "error" in cs else Checksums(files=cs["files"], algorithm=cs["algorithm"])),
            file_digests_at_tag={k: (None if v is None else Digest(v["sha256"], v["bytes"]))
                                 for k, v in d["file_digests_at_tag"].items()},
        )

    @classmethod
    def from_json(cls, text: str) -> "ClientSnapshot":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SnapshotError(f"client snapshot is not JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise SnapshotError("client snapshot must be a JSON object")
        return cls.from_dict(data)
