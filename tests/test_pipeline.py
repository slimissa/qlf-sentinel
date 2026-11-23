"""Evaluate pipeline, CLI and the golden end-to-end report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from qlf_sentinel.__main__ import main
from qlf_sentinel.clients import ledger as ledger_mod
from qlf_sentinel.clients.snapshot import ClientSnapshot
from qlf_sentinel.clock import RunDate
from qlf_sentinel.config import load
from qlf_sentinel.findings.lifecycle import Labels
from qlf_sentinel.pipeline import PipelineError, Tracked, dumps_states, evaluate, loads_states
from qlf_sentinel.rules import RULE_SET_VERSION

import repo_builder as rb

GOLDEN = Path(__file__).parent / "fixtures" / "golden"
RUN1, RUN2 = "2026-11-23", "2026-11-30"


def _between_runs(repos: dict) -> None:
    """Changes made between the two golden runs."""
    # v1.9.5 finally gets its tag: R2 goes absent (S12 bookkeeping).
    repos["untagged-release"].tag("v1.9.5", "2026-11-24")
    # v1.0.0 is force-moved to a new commit: the ledger reports a rewrite (R5).
    r = repos["noise-tags"]
    r.write("NOTES.md", "moved\n").commit("Unrelated change", "2026-11-25")
    r._git("tag", "-f", "v1.0.0", when="2026-11-25")


def _cli_collect(cfg: Path, repos: dict, run: str, out: Path) -> None:
    out.mkdir()
    for name, r in repos.items():
        assert main(["--config", str(cfg), "collect", "--client", name, "--repo", str(r.path),
                     "--run-date", run, "--out", str(out / f"{name}.json")]) == 0


def _cli_evaluate(cfg: Path, snaps: Path, prev: Path, out: Path, run: str) -> None:
    out.mkdir()
    args = ["--config", str(cfg), "evaluate", "--snapshots", str(snaps),
            "--ledger", str(prev / "ledger.json"), "--states", str(prev / "states.json"), "--run-date", run,
            "--out-public", str(out / "public.json"), "--out-private", str(out / "private.json"),
            "--out-states", str(out / "states.json"), "--out-ledger", str(out / "ledger.json")]
    assert main(args) == 0


def _golden(name: str, actual: bytes, regen: bool) -> None:
    path = GOLDEN / name
    if regen:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(actual)
    assert path.exists(), f"missing golden file {name}; run pytest --regen-golden once and review the diff"
    assert actual == path.read_bytes(), f"{name} differs from the golden file"


@pytest.fixture(scope="module")
def e2e(tmp_path_factory):
    root = tmp_path_factory.mktemp("e2e")
    cfg = root / "sentinel.toml"
    cfg.write_text(rb.sentinel_toml(), encoding="utf-8")
    repos = rb.build_all(root / "repos")
    _cli_collect(cfg, repos, RUN1, root / "snap1")
    empty = root / "empty"
    empty.mkdir()
    _cli_evaluate(cfg, root / "snap1", empty, root / "out1", RUN1)
    _between_runs(repos)
    _cli_collect(cfg, repos, RUN2, root / "snap2")
    _cli_evaluate(cfg, root / "snap2", root / "out1", root / "out2", RUN2)
    return root


def test_golden_run1_public_report(e2e, regen_golden) -> None:
    _golden("s2_report_public.json", (e2e / "out1" / "public.json").read_bytes(), regen_golden)


def test_golden_run2_public_report(e2e, regen_golden) -> None:
    _golden("s2_report_public_run2.json", (e2e / "out2" / "public.json").read_bytes(), regen_golden)


def test_lifecycle_advances_between_runs(e2e) -> None:
    r1 = json.loads((e2e / "out1" / "private.json").read_text("utf-8"))
    r2 = json.loads((e2e / "out2" / "private.json").read_text("utf-8"))
    f1 = {(f["client"], f["rule"], f["subject"]): f for f in r1["findings"]}
    f2 = {(f["client"], f["rule"], f["subject"]): f for f in r2["findings"]}
    r2_key = ("untagged-release", "R2", "tag:v1.9.5")
    assert f1[r2_key]["state"] == "open" and f2[r2_key]["state"] == "open"
    assert f2[r2_key]["streak"] == 0 and f2[r2_key]["last_seen"] == RUN1 and f2[r2_key]["evidence"] == {}
    r3 = ("manifest-mismatch", "R3", "pin:registry_release.json")
    assert (f1[r3]["state"], f2[r3]["state"]) == ("open", "open")  # an error escalates on its 3rd run
    assert f2[r3]["streak"] == 2 and f2[r3]["first_seen"] == RUN1 and f2[r3]["last_seen"] == RUN2
    c1 = ("healthy", "C1", "contract:CC-4")
    assert (f1[c1]["state"], f2[c1]["state"], f2[c1]["streak"]) == ("reported", "reported", 2)
    r5 = ("noise-tags", "R5", "tag:v1.0.0")
    assert r5 not in f1 and f2[r5]["state"] == "open" and f2[r5]["severity"] == "error"
    ledger = json.loads((e2e / "out2" / "ledger.json").read_text("utf-8"))
    snap1 = json.loads((e2e / "snap1" / "noise-tags.json").read_text("utf-8"))
    assert ledger["noise-tags"]["v1.0.0"]["commit"] == snap1["tags"]["v1.0.0"]  # never overwritten
    assert ledger["untagged-release"]["v1.9.5"]["first_seen"] == RUN2


def test_every_state_carries_rule_set_version(e2e) -> None:
    for out in ("out1", "out2"):
        states = loads_states((e2e / out / "states.json").read_text("utf-8"))
        assert states and all(t.state.rule_set_version == RULE_SET_VERSION for t in states.values())
        report = json.loads((e2e / out / "public.json").read_text("utf-8"))
        assert report["rule_set_version"] == RULE_SET_VERSION


def test_private_client_absent_from_public_reports(e2e) -> None:
    for out in ("out1", "out2"):
        public = (e2e / out / "public.json").read_text("utf-8")
        report = json.loads(public)
        assert all(f["client"] != "version-behind" for f in report["findings"])
        assert [p["client"] for p in report["private_summary"]] == ["version-behind"]
        assert "version:behind" not in public
        assert "version:behind" in (e2e / out / "private.json").read_text("utf-8")


def test_states_and_ledger_round_trip(e2e) -> None:
    text = (e2e / "out2" / "states.json").read_text("utf-8")
    assert dumps_states(loads_states(text)) == text
    ltext = (e2e / "out2" / "ledger.json").read_text("utf-8")
    assert ledger_mod.dumps(ledger_mod.loads(ltext)) == ltext


def _inputs(e2e):
    cfg = load(e2e / "sentinel.toml")
    snaps = [ClientSnapshot.from_json(p.read_text("utf-8")) for p in sorted((e2e / "snap1").glob("*.json"))]
    return cfg, snaps


def test_evaluate_is_deterministic_and_order_independent(e2e) -> None:
    cfg, snaps = _inputs(e2e)
    run = RunDate.parse(RUN1)
    a = evaluate(snaps, {}, {}, {}, run, cfg.policy, cfg)
    b = evaluate(list(reversed(snaps)), {}, {}, {}, run, cfg.policy, cfg)
    assert a[0] == b[0] and a[1] == b[1] and dumps_states(a[2]) == dumps_states(b[2]) and a[3] == b[3]
    assert a[0] == (e2e / "out1" / "public.json").read_bytes()


def test_labels_reach_the_lifecycle(e2e) -> None:
    cfg, snaps = _inputs(e2e)
    run1, run2 = RunDate.parse(RUN1), RunDate.parse(RUN2)
    _, _, states, led = evaluate(snaps, {}, {}, {}, run1, cfg.policy, cfg)
    key = next(k for k, t in states.items() if t.rule == "R3")
    snaps2 = [ClientSnapshot.from_dict(dict(s.to_dict(), collected_on=RUN2)) for s in snaps]
    _, _, states2, _ = evaluate(snaps2, led, states, {key: Labels(accepted=True)}, run2, cfg.policy, cfg)
    assert states2[key].state.state == "accepted"


def test_states_of_clients_without_snapshot_are_carried(e2e) -> None:
    cfg, snaps = _inputs(e2e)
    run = RunDate.parse(RUN1)
    _, _, states, led = evaluate(snaps, {}, {}, {}, run, cfg.policy, cfg)
    only = [s for s in snaps if s.client == "healthy"]
    snaps2 = [ClientSnapshot.from_dict(dict(s.to_dict(), collected_on=RUN2)) for s in only]
    pub, _, states2, _ = evaluate(snaps2, led, states, {}, RunDate.parse(RUN2), cfg.policy, cfg)
    carried = {k: t for k, t in states.items() if t.client != "healthy"}
    assert all(states2[k] == t for k, t in carried.items())
    assert {f["client"] for f in json.loads(pub)["findings"]} == {"healthy"}


def test_pipeline_rejects_inconsistent_inputs(e2e) -> None:
    cfg, snaps = _inputs(e2e)
    run = RunDate.parse(RUN1)
    with pytest.raises(PipelineError, match="more than one"):
        evaluate(snaps + snaps[:1], {}, {}, {}, run, cfg.policy, cfg)
    with pytest.raises(PipelineError, match="collected on"):
        evaluate(snaps, {}, {}, {}, RunDate.parse(RUN2), cfg.policy, cfg)
    bad = ClientSnapshot.from_dict(dict(snaps[0].to_dict(), visibility="private"))
    with pytest.raises(PipelineError, match="visibility"):
        evaluate([bad], {}, {}, {}, run, cfg.policy, cfg)
    t = next(iter(evaluate(snaps, {}, {}, {}, run, cfg.policy, cfg)[2].values()))
    with pytest.raises(PipelineError, match="identity"):
        Tracked(t.state, t.rule, t.client, "tag:v0.0.1", t.confidence)


@pytest.mark.parametrize(
    "text,match",
    [("{", "not JSON"), ("[]", "findings array"), ('{"findings": [1]}', "wrong keys"),
     ('{"findings": [{"rule":"R1","client":"x","subject":"tag:none","confidence":"confirmed","state":{}}]}', "invalid at")],
)
def test_loads_states_rejects_bad_files(text, match) -> None:
    with pytest.raises(PipelineError, match=match):
        loads_states(text)


def test_loads_states_rejects_inconsistent_and_duplicate(e2e) -> None:
    data = json.loads((e2e / "out1" / "states.json").read_text("utf-8"))
    first = data["findings"][0]
    dup = json.dumps({"findings": [first, first]})
    with pytest.raises(PipelineError, match="repeats key"):
        loads_states(dup)
    wrong = dict(first, subject="tag:v0.0.1")
    with pytest.raises(PipelineError, match="inconsistent"):
        loads_states(json.dumps({"findings": [wrong]}))


# --- CLI exit codes ---------------------------------------------------------------------


def test_cli_usage_and_validation_errors(e2e, tmp_path, capsys) -> None:
    cfg = str(e2e / "sentinel.toml")
    assert main([]) == 2
    assert main(["--help"]) == 0
    assert main(["--config", cfg, "collect", "--client", "nope", "--repo", str(tmp_path), "--run-date", RUN1,
                 "--out", str(tmp_path / "x.json")]) == 2
    assert "not declared" in capsys.readouterr().err
    assert main(["--config", cfg, "collect", "--client", "healthy", "--repo", str(tmp_path / "missing"),
                 "--run-date", RUN1, "--out", str(tmp_path / "x.json")]) == 2
    assert main(["--config", cfg, "collect", "--client", "healthy", "--repo", str(tmp_path),
                 "--run-date", "23/11/2026", "--out", str(tmp_path / "x.json")]) == 2
    assert main(["--config", str(tmp_path / "nope.toml"), "collect", "--client", "healthy", "--repo", str(tmp_path),
                 "--run-date", RUN1, "--out", str(tmp_path / "x.json")]) == 2
    common = ["--ledger", str(tmp_path / "l.json"), "--states", str(tmp_path / "s.json"), "--run-date", RUN1,
              "--out-public", str(tmp_path / "p"), "--out-private", str(tmp_path / "q"),
              "--out-states", str(tmp_path / "s2"), "--out-ledger", str(tmp_path / "l2")]
    assert main(["--config", cfg, "evaluate", "--snapshots", str(tmp_path / "none"), *common]) == 2
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "x.json").write_text("{}", encoding="utf-8")
    assert main(["--config", cfg, "evaluate", "--snapshots", str(bad), *common]) == 2


def test_cli_findings_never_change_exit_code(e2e) -> None:
    report = json.loads((e2e / "out1" / "public.json").read_text("utf-8"))
    assert report["summary"]["error"] > 0  # and evaluate still returned 0 in the fixture


def test_ci_never_regenerates_golden_files() -> None:
    ci = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "--regen-golden" not in ci
