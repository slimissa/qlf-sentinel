"""Release integrity rules R1-R5 and the contract rule C1.

R4 parses only the ``checksums.json`` format of slimissa/exchange-calendar (``tools/verify_checksums.py``):
``{"algorithm": "sha256", "files": {<repo-relative path>: <sha256 of the file's raw bytes>}}``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..findings.key import canonical_subject
from ..findings.model import Observation
from .base import RuleContext, observe

_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
MAX_PATHS = 50


def _v(s: str) -> tuple[int, int, int] | None:
    m = _VERSION.match(s)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


@dataclass(frozen=True)
class _Base:
    id: str
    evidence_keys: frozenset[str]


class R2(_Base):
    """Tag ``vX`` of a released version X is missing or not valid.

    For each version X with at least one release commit at least one day older than the run (the
    grace lets release.sh tag after its CI poll), tag ``vX`` is valid when (a) it exists, (b) its commit
    is on ``main``, (c) its commit equals or descends from at least one release commit for X, and
    (d) ``VERSION`` at the tag is X. The first failing condition is the reason. R2 yields to R5: a tag
    that R5 reports as rewritten or deleted in this run gets no R2 finding.
    """

    REASONS = ("missing", "not_on_main", "not_after_release_commit", "version_mismatch")

    def __init__(self) -> None:
        super().__init__("R2", frozenset({"version", "release_commit", "tag_commit", "reason"}))

    def failing(self, ctx: RuleContext) -> dict[str, tuple[str, str | None, str]]:
        """version -> (newest release commit, tag commit, reason) for every version R2 fires on."""
        snap, run = ctx.snapshot, ctx.run.value
        r5_tags = {e.tag for e in ctx.events if e.client == snap.client}
        due = {rc.version for rc in snap.release_commits if (run - rc.commit_date).days >= 1}
        out: dict[str, tuple[str, str | None, str]] = {}
        for version in sorted(due, key=lambda v: _v(v) or (0, 0, 0)):
            if f"v{version}" in r5_tags:
                continue  # R2 yields to R5
            facts = snap.release_tags[version]
            if facts.tag_commit is None:
                reason = "missing"
            elif not facts.on_main:
                reason = "not_on_main"
            elif not facts.descends_from:
                reason = "not_after_release_commit"
            elif facts.version_at_tag != version:
                reason = "version_mismatch"
            else:
                continue
            out[version] = (facts.newest_release_commit, facts.tag_commit, reason)
        return out

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        return [
            observe(self, ctx, canonical_subject("tag", f"v{version}"), "error",
                    {"version": version, "release_commit": rel, "tag_commit": tag, "reason": reason})
            for version, (rel, tag, reason) in self.failing(ctx).items()
        ]


class R1(_Base):
    """VERSION on main is missing, behind the latest tag, or has no tag at all."""

    def __init__(self) -> None:
        super().__init__("R1", frozenset({"version_main", "latest_tag", "reason"}))

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        snap = ctx.snapshot
        ev = {"version_main": snap.version_main, "latest_tag": snap.latest_tag}

        def fire(kind: str, value: str, reason: str) -> list[Observation]:
            return [observe(self, ctx, canonical_subject(kind, value), "error", dict(ev, reason=reason))]

        if snap.version_main is None:
            return fire("version", "missing", "VERSION is absent at main")
        version = _v(snap.version_main)
        if version is None:
            return fire("version", "missing", "VERSION at main is not X.Y.Z")
        if snap.latest_tag is None:
            return fire("tag", "none", "VERSION exists but there is no release tag")
        latest = _v(snap.latest_tag[1:])
        assert latest is not None
        if version < latest:
            return fire("version", "behind", f"VERSION {snap.version_main} is behind {snap.latest_tag}")
        # VERSION == latest tag: consistent. VERSION > latest tag: a release in progress, or an untagged
        # release that R2 reports (binding decision 6: R1 yields to R2). The remaining case (a release
        # commit inside R2's one-day grace) is deliberately silent; see the session 2 report.
        return []


class R3(_Base):
    """A file listed in registry_release.json differs from the file at the latest tag."""

    def __init__(self) -> None:
        super().__init__("R3", frozenset({"mismatched_paths", "count"}))

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        snap = ctx.snapshot
        if snap.contract["CC-1"].status != "satisfied" or snap.release_manifest is None:
            return []
        bad = sorted({f.path for f in snap.release_manifest.files
                      if (d := snap.file_digests_at_tag.get(f.path)) is None or d.sha256 != f.sha256 or d.bytes != f.bytes})
        if not bad:
            return []
        return [observe(self, ctx, canonical_subject("pin", "registry_release.json"), "error",
                        {"mismatched_paths": bad[:MAX_PATHS], "count": len(bad)})]


class R4(_Base):
    """A digest listed in checksums.json differs from the file at the latest tag."""

    def __init__(self) -> None:
        super().__init__("R4", frozenset({"mismatched_paths", "count"}))

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        snap = ctx.snapshot
        if snap.checksums is None:
            return []
        subject = canonical_subject("pin", "checksums.json")
        if snap.checksums.files is None:  # present but not in the recognised format
            return [observe(self, ctx, subject, "error", {"mismatched_paths": [], "count": -1})]
        bad = sorted(p for p, digest in snap.checksums.files.items()
                     if (d := snap.file_digests_at_tag.get(p)) is None or d.sha256 != digest)
        if not bad:
            return []
        return [observe(self, ctx, subject, "error", {"mismatched_paths": bad[:MAX_PATHS], "count": len(bad)})]


class R5(_Base):
    """A release tag was rewritten (error) or deleted (warning) since Sentinel first saw it."""

    def __init__(self) -> None:
        super().__init__("R5", frozenset({"recorded", "current"}))

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        out = []
        for e in ctx.events:
            if e.client != ctx.snapshot.client:
                continue
            severity = "error" if e.kind == "rewritten" else "warning"
            out.append(observe(self, ctx, canonical_subject("tag", e.tag), severity,
                               {"recorded": e.recorded, "current": e.current}))
        return out


class C1(_Base):
    """A contract item applies and is missing (info: reported, never an issue)."""

    def __init__(self) -> None:
        super().__init__("C1", frozenset({"item", "detail"}))

    def evaluate(self, ctx: RuleContext) -> list[Observation]:
        return [observe(self, ctx, canonical_subject("contract", item), "info", {"item": item, "detail": c.detail})
                for item, c in ctx.snapshot.contract.items() if c.status == "missing"]


RULES = (R1(), R2(), R3(), R4(), R5(), C1())


def evaluate_all(ctx: RuleContext) -> list[Observation]:
    obs = [o for rule in RULES for o in rule.evaluate(ctx)]
    keys = [o.key for o in obs]
    if len(set(keys)) != len(keys):  # pragma: no cover - each rule emits one observation per subject
        raise AssertionError("duplicate finding key within one client")
    return sorted(obs, key=lambda o: (o.rule, o.subject))
