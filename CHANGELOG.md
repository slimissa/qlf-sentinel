# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed

- CC-3 baseline 1.0: "each B-id exactly once" is replaced by a coverage rule (at least one gate in
  the required phase, or one not-applicable entry, never both; extra gates allowed where the table
  allows them). `baseline_version` is now also required by `baseline_not_applicable`, and `blocking`
  requires `baseline` (ADR 0009 amendment).

### Added

- Session 2c: CC-3 release baseline 1.0 in `schema/sentinel_gates.schema.json`: optional gate fields
  `baseline`, `phase`, `schedule`, `blocking` and `source`, and top-level `baseline_version` and
  `baseline_not_applicable`. The extension is additive: every inventory valid before stays valid.
- Session 2c: the baseline 1.0 table, the one-gate-one-phase rule and the runner rule in
  `docs/client-contract.md`, and ADR 0009.
- Session 2b: per-client `release_subject` in `sentinel.toml`, validated as an anchored regex with one
  version capture group. iso3166's subject is read from its own release script.
- Session 2b: rule R1 reports `version:invalid` for a `VERSION` that is not `X.Y.Z`.
- Session 2b: the git allowlist accepts `merge-base --is-ancestor A B`, and only that form.
- Session 2: client contract CC-1 to CC-6 with detection rules (`docs/client-contract.md`, ADR 0004).
- Session 2: client snapshot schema and model, collected from a local git clone by a hermetic git
  wrapper restricted to read-only subcommands.
- Session 2: append-only tag ledger reporting rewritten and deleted release tags (ADR 0007).
- Session 2: release integrity rules R1 to R5 and contract rule C1, with a per-rule evidence allowlist.
- Session 2: evaluate pipeline and `python -m qlf_sentinel collect|evaluate`, with a golden end-to-end
  report test over fixture repositories built at test time.
- Session 1b: finding key and the total finding lifecycle, checked against a reviewed table of every
  combination of previous state, observation and labels.
- Session 1b: HMAC-signed state block, deterministic report builder with public/private segregation,
  `sentinel.toml` loading with a secret guard, security model, contributing rules and ADRs 0001 to 0006.
- Session 1b: CI workflow with SHA-pinned actions, a coverage gate, workflow policy tests and SPDX
  licence metadata.
- Session 1: repository skeleton with a hash-pinned environment, a test harness that blocks the network
  and the system clock, and JSON Schemas for the report, the state block, the gate inventory and the
  configuration.

### Changed

- Session 2b: R2 accepts retried releases. A tag is valid when it exists, is on `main`, equals or descends
  from a release commit of its version, and carries that version in `VERSION`; the first failing
  condition is reported as `reason` (ADR 0007).
- Session 2b: R2 yields to R5 for a tag that R5 reports as rewritten or deleted (ADR 0007).
- Session 2b: CC-2 reads the vendoring keys from the `meta` object; top-level copies are ignored
  (ADR 0004).
- Session 2b: R1's former fourth case is removed from the specification (ADR 0007).
- Session 2: the subject kind `version` is added for rule R1 (ADR 0002).
- Session 2: ADR 0002 amended. At S9, labels cannot move a non-issue-bearing state, but the real value
  of the accepted label still governs `accepted_hash` bookkeeping.
