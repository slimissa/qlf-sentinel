"""Append-only tag ledger."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date

import pytest

from qlf_sentinel.clients import ledger as L
from qlf_sentinel.clients.snapshot import ClientSnapshot

from pathlib import Path

FIX = Path(__file__).parent / "fixtures" / "schema" / "client-snapshot" / "valid" / "full.json"
A, B, C = "a" * 40, "b" * 40, "c" * 40


def snap(tags: dict, on: str = "2026-11-23", client: str = "iso10383") -> ClientSnapshot:
    base = ClientSnapshot.from_json(FIX.read_text(encoding="utf-8"))
    latest = max(tags, key=lambda t: tuple(int(x) for x in t[1:].split("."))) if tags else None
    return dataclasses.replace(base, client=client, tags=tags, latest_tag=latest, collected_on=date.fromisoformat(on))


def test_bootstrap_records_everything_without_events() -> None:
    new, events = L.update({}, snap({"v1.0.0": A, "v1.1.0": B}))
    assert events == []
    assert new == {"iso10383": {"v1.0.0": {"commit": A, "first_seen": "2026-11-23"},
                                "v1.1.0": {"commit": B, "first_seen": "2026-11-23"}}}


def test_new_tag_added_without_event() -> None:
    led, _ = L.update({}, snap({"v1.0.0": A}, "2026-11-16"))
    new, events = L.update(led, snap({"v1.0.0": A, "v1.1.0": B}))
    assert events == []
    assert new["iso10383"]["v1.0.0"]["first_seen"] == "2026-11-16"
    assert new["iso10383"]["v1.1.0"] == {"commit": B, "first_seen": "2026-11-23"}


def test_rewritten_tag_keeps_recorded_commit() -> None:
    led, _ = L.update({}, snap({"v1.0.0": A}, "2026-11-16"))
    new, events = L.update(led, snap({"v1.0.0": C}))
    assert events == [L.LedgerEvent("rewritten", "iso10383", "v1.0.0", A, C)]
    assert new["iso10383"]["v1.0.0"] == {"commit": A, "first_seen": "2026-11-16"}


def test_deleted_tag_keeps_entry() -> None:
    led, _ = L.update({}, snap({"v1.0.0": A, "v1.1.0": B}, "2026-11-16"))
    new, events = L.update(led, snap({"v1.1.0": B}))
    assert events == [L.LedgerEvent("deleted", "iso10383", "v1.0.0", A, None)]
    assert new == led


def test_events_sorted_by_version_then_kind() -> None:
    led, _ = L.update({}, snap({"v1.10.0": A, "v1.2.0": B, "v1.9.0": C}, "2026-11-16"))
    _, events = L.update(led, snap({"v1.10.0": B, "v1.9.0": C}))
    assert [(e.tag, e.kind) for e in events] == [("v1.2.0", "deleted"), ("v1.10.0", "rewritten")]


def test_other_clients_untouched_and_input_not_mutated() -> None:
    led, _ = L.update({}, snap({"v1.0.0": A}, client="iso4217"))
    frozen = copy.deepcopy(led)
    new, _ = L.update(led, snap({"v2.0.0": B}))
    assert led == frozen
    assert new["iso4217"] == led["iso4217"] and "iso10383" in new


def test_idempotent_same_snapshot_twice() -> None:
    s = snap({"v1.0.0": A})
    led, _ = L.update({}, s)
    again, events = L.update(led, s)
    assert again == led and events == []
    # An anomaly repeats identically (it stays observed) but adds nothing new.
    rewritten = snap({"v1.0.0": C})
    l1, e1 = L.update(led, rewritten)
    l2, e2 = L.update(l1, rewritten)
    assert l1 == l2 == led and e1 == e2


def test_serialization_is_deterministic() -> None:
    a, _ = L.update({}, snap({"v1.1.0": B, "v1.0.0": A}))
    b, _ = L.update({}, snap({"v1.0.0": A, "v1.1.0": B}))
    assert L.dumps(a) == L.dumps(b)
    assert L.dumps(a).endswith("}\n")
    assert L.loads(L.dumps(a)) == a
    assert list(L.loads('{"z":{}, "a":{}}')) == ["a", "z"]


@pytest.mark.parametrize(
    "bad",
    [{"ISO": {}}, {"x": {"latest": {"commit": A, "first_seen": "2026-01-01"}}},
     {"x": {"v1.0.0": {"commit": A}}}, {"x": {"v1.0.0": {"commit": A, "first_seen": "2026-01-01", "by": "me"}}}],
)
def test_invalid_ledger_rejected(bad) -> None:
    with pytest.raises(L.LedgerError):
        L.update(bad, snap({}))
    import json
    with pytest.raises(L.LedgerError):
        L.loads(json.dumps(bad))
    with pytest.raises(L.LedgerError, match="not JSON"):
        L.loads("{")
