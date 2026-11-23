"""Command line: ``python -m qlf_sentinel collect|evaluate``.

Exit 0 on success, 2 on a usage or validation error. Findings never change the exit code.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .clients import ledger as ledger_mod
from .clients.collect import CollectError, collect
from .clients.git import GitError
from .clients.snapshot import ClientSnapshot, SnapshotError
from .clock import RunDate
from .config import ConfigError, load
from .pipeline import PipelineError, dumps_states, evaluate, loads_states
from .report.build import ReportError


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m qlf_sentinel")
    p.add_argument("--config", default="sentinel.toml", help="path to sentinel.toml (default: ./sentinel.toml)")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect", help="read a local git clone into a client snapshot")
    c.add_argument("--client", required=True)
    c.add_argument("--repo", required=True, type=Path)
    c.add_argument("--run-date", required=True)
    c.add_argument("--out", required=True, type=Path)
    e = sub.add_parser("evaluate", help="evaluate snapshots into reports, states and ledger")
    for name in ("--snapshots", "--ledger", "--states", "--out-public", "--out-private", "--out-states", "--out-ledger"):
        e.add_argument(name, required=True, type=Path)
    e.add_argument("--run-date", required=True)
    return p


def _collect(args, config) -> None:
    client = next((c for c in config.clients if c.name == args.client), None)
    if client is None:
        raise ConfigError(f"client {args.client!r} is not declared in {args.config}")
    snap = collect(client, args.repo, RunDate.parse(args.run_date))
    args.out.write_text(snap.to_json(), encoding="utf-8")


def _evaluate(args, config) -> None:
    run = RunDate.parse(args.run_date)
    if not args.snapshots.is_dir():
        raise PipelineError(f"not a directory: {args.snapshots}")
    snaps = [ClientSnapshot.from_json(p.read_text(encoding="utf-8")) for p in sorted(args.snapshots.glob("*.json"))]
    ledger = ledger_mod.loads(args.ledger.read_text(encoding="utf-8")) if args.ledger.exists() else {}
    states = loads_states(args.states.read_text(encoding="utf-8")) if args.states.exists() else {}
    public, private, new_states, new_ledger = evaluate(snaps, ledger, states, {}, run, config.policy, config)
    args.out_public.write_bytes(public)
    args.out_private.write_bytes(private)
    args.out_states.write_text(dumps_states(new_states), encoding="utf-8")
    args.out_ledger.write_text(ledger_mod.dumps(new_ledger), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # argparse: usage error (2) or --help (0)
        return int(exc.code or 0)
    try:
        config = load(args.config)
        (_collect if args.command == "collect" else _evaluate)(args, config)
    except (ConfigError, CollectError, GitError, SnapshotError, PipelineError, ReportError,
            ledger_mod.LedgerError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
