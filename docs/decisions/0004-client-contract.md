# 0004: The client contract CC-1…CC-6

- **Status:** Accepted

## Context

Sentinel watches several independent registries. To evaluate them uniformly, each client must offer
the same minimal surface: six contract items, CC-1 to CC-6. The full wording and detection rules live
in `docs/client-contract.md`; this record fixes the decisions behind them.

## Decision

- **The items.**
  - CC-1 Release manifest: `registry_release.json` and `registry_release.schema.json` at the root.
  - CC-2 Vendoring metadata: a `.meta.json` whose `meta` object carries `source`, `source_version`,
    `vendored_at`, `review_by` and `refresh_cadence`, for every vendored registry snapshot. Top-level
    copies are ignored (amended in session 2b to follow the registries' `meta` convention).
  - CC-3 Gate inventory: `tools/sentinel_gates.json`, valid against `schema/sentinel_gates.schema.json`.
  - CC-4 Source inventory: `tools/sentinel_sources.json` with a `sources` array.
  - CC-5 Consumers: `tools/consumers.json` with a `consumers` array.
  - CC-6 Visibility: declared in `sentinel.toml`.
- **Detection point.** Items are detected at the client's latest SemVer tag (peeled), with local
  read-only git commands; nothing in the client is executed. A client without a qualifying tag is
  detected at `main`, and CC-1 is then `missing`.
- **Applicability.** CC-2 applies only to clients that vendor a registry snapshot (iso4217, iso3166,
  iso10383 or exchange_calendar). CC-5 applies only to iso4217, iso3166, iso10383 and
  exchange-calendar. All other items apply to every client.
- **Three statuses, one boolean.** The client snapshot records `satisfied`, `missing` or
  `not_applicable` with a detail string. The report's `contract.CC-n` boolean is `true` for satisfied
  **or** not applicable and `false` for missing. Rule C1 raises an `info` finding for each missing
  item and never for a not-applicable one.
- **CC-3 shape.** Each gate has an `id`, an `argv` whose first element is not a shell, a `network`
  flag, a `timeout_s` between 1 and 1800 seconds, and the accepted exit codes. Gates run without a
  shell and without network unless they declare it (session 3).

## Consequences

- Adding a client means meeting the contract, not changing Sentinel.
- A missing item is visible as an `info` finding instead of being silently skipped, but never opens an
  issue by itself.
- Because the report boolean merges "satisfied" and "not applicable", readers who need the difference
  use the client snapshot.
