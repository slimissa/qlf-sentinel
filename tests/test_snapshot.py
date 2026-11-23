"""Client snapshot model: canonical JSON round-trip and validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from qlf_sentinel.clients.snapshot import Checksums, ClientSnapshot, ContractItem, SnapshotError

FIX = Path(__file__).parent / "fixtures" / "schema" / "client-snapshot"


@pytest.mark.parametrize("path", sorted((FIX / "valid").glob("*.json")), ids=lambda p: p.stem)
def test_round_trip_is_canonical(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    snap = ClientSnapshot.from_json(text)
    out = snap.to_json()
    assert out == json.dumps(json.loads(text), sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    assert ClientSnapshot.from_json(out) == snap
    assert out.endswith("}\n")


@pytest.mark.parametrize("path", sorted((FIX / "invalid").glob("*.json")), ids=lambda p: p.stem)
def test_invalid_examples_rejected(path: Path) -> None:
    with pytest.raises(SnapshotError):
        ClientSnapshot.from_json(path.read_text(encoding="utf-8"))


def test_not_json_and_not_object() -> None:
    with pytest.raises(SnapshotError, match="not JSON"):
        ClientSnapshot.from_json("{")
    with pytest.raises(SnapshotError, match="object"):
        ClientSnapshot.from_json("[]")


def test_model_invariants() -> None:
    with pytest.raises(SnapshotError):
        ContractItem("partial", "x")
    with pytest.raises(SnapshotError):
        Checksums()
    with pytest.raises(SnapshotError):
        Checksums(files={}, error="x")
    assert ContractItem("not_applicable", "").ok and not ContractItem("missing", "").ok
    base = ClientSnapshot.from_json((FIX / "valid" / "full.json").read_text(encoding="utf-8"))
    import dataclasses
    with pytest.raises(SnapshotError, match="CC-1..CC-6"):
        dataclasses.replace(base, contract={k: v for k, v in base.contract.items() if k != "CC-6"})
    with pytest.raises(SnapshotError, match="invalid at"):
        dataclasses.replace(base, main_commit="xyz")
