"""Append-only tag ledger.

The ledger records, for every client and release tag, the commit the tag pointed to when Sentinel
first saw it. Recorded commits are never overwritten and entries are never removed, so a rewritten or
deleted tag keeps producing its event on every run until a maintainer restores the tag. That keeps the
corresponding finding observed rather than letting it resolve by itself.

History before a client's first run cannot be judged: at bootstrap every tag is recorded as found,
with no event. The known example is the corporate-actions v1.0.0 rewrite of 2026-09-14.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Mapping

from .._schemas import first_error
from .collect import tag_version
from .snapshot import ClientSnapshot

Ledger = dict[str, dict[str, dict[str, str]]]


class LedgerError(ValueError):
    """A ledger does not match its schema."""


@dataclass(frozen=True)
class LedgerEvent:
    kind: str  # "rewritten" | "deleted"
    client: str
    tag: str
    recorded: str
    current: str | None


def validate(ledger: Mapping[str, Any]) -> None:
    error = first_error("tag-ledger", ledger)
    if error:
        raise LedgerError(f"tag ledger invalid at {error}")


def update(ledger: Mapping[str, Any], snapshot: ClientSnapshot) -> tuple[Ledger, list[LedgerEvent]]:
    """Pure: return the new ledger and the events for ``snapshot``. The input is not modified."""
    validate(ledger)
    new: Ledger = copy.deepcopy(dict(ledger))
    seen_on = snapshot.collected_on.isoformat()
    client = snapshot.client
    events: list[LedgerEvent] = []
    if client not in new:
        new[client] = {t: {"commit": c, "first_seen": seen_on} for t, c in snapshot.tags.items()}
        return _sorted(new), events
    recorded = new[client]
    for tag, commit in snapshot.tags.items():
        entry = recorded.get(tag)
        if entry is None:
            recorded[tag] = {"commit": commit, "first_seen": seen_on}
        elif entry["commit"] != commit:
            events.append(LedgerEvent("rewritten", client, tag, entry["commit"], commit))
    for tag, entry in recorded.items():
        if tag not in snapshot.tags:
            events.append(LedgerEvent("deleted", client, tag, entry["commit"], None))
    events.sort(key=lambda e: (tag_version(e.tag), e.kind))
    return _sorted(new), events


def _sorted(ledger: Ledger) -> Ledger:
    return {c: dict(sorted(tags.items())) for c, tags in sorted(ledger.items())}


def dumps(ledger: Mapping[str, Any]) -> str:
    validate(ledger)
    return json.dumps(ledger, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def loads(text: str) -> Ledger:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"tag ledger is not JSON: {exc}") from exc
    validate(data)
    return _sorted(data)
