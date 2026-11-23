# qlf-sentinel

qlf-sentinel is a read-only watchdog for the QuantOS registries: iso4217, iso3166, iso10383,
exchange-calendar, asset-identifiers, corporate-actions, and the private asset-identifiers-data.
It reads each registry at its tags, evaluates rules, and reports what it finds through
deduplicated GitHub issues, a machine-readable report, and Telegram or email digests.

The authoritative design is the *QLF Sentinel — Production Specification*.

## What Sentinel is

- **A reader.** It inspects registry tags, gate results and published sources, and never changes them.
- **Deterministic.** The same inputs and the same run date give byte-identical outputs. The run
  date is injected; nothing in the core reads the system clock.
- **A deduplicating reporter.** Each finding has a stable key derived from its rule, client and
  subject, and a lifecycle (watching, open, escalated, snoozed, accepted, resolved, and reported for
  informational findings) so that one problem maps to one issue.
- **Visibility-aware.** Findings about private clients never appear in the public report; the
  public report carries only per-severity counts for them.

## What Sentinel is not

- **Not part of QLF.** Sentinel is a separate project that consumes QLF artifacts. qlf-core never
  depends on Sentinel and never reads its report. See `docs/decisions/` (Sentinel is outside QLF).
- **Not a writer.** Sentinel never writes registry contents and never holds or requests
  `contents: write` on a client repository.
- **Not an LLM system.** The first version uses no language model, and no LLM SDK appears in any
  dependency file.
- **Not a load source.** Fetching is rate-limited, cached and infrequent by design.

## Repository layout

- `src/qlf_sentinel/`: the package (`clock`, `config`, `findings`, `report`, `net`).
- `schema/`: JSON Schemas for the report, the persisted state block, the client gate inventory
  and the configuration.
- `sentinel.toml`: the client list, notification channels and lifecycle policy. It holds no secrets.
- `docs/decisions/`: architecture decision records.

## Running the tests

```bash
python -m venv .venv
. .venv/bin/activate
pip install --require-hashes -r constraints.txt
pip install --no-deps -e .
pytest
```

The test suite blocks all non-local network access and fails if any module outside `clock.py`
reads the system clock.

## Licence

Apache License, Version Two. See `LICENSE`.
