# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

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

- Session 2: the subject kind `version` is added for rule R1 (ADR 0002).
- Session 2: ADR 0002 amended. At S9, labels cannot move a non-issue-bearing state, but the real value
  of the accepted label still governs `accepted_hash` bookkeeping.
