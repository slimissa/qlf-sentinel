# 0004: The client contract CC-1…CC-6

- **Status:** Accepted

## Context

Sentinel watches several independent registries. To evaluate them uniformly, each client must offer
the same minimal surface. The specification defines this surface as six contract clauses,
CC-1 to CC-6.

## Decision

- Every client is evaluated against the six clauses on each run, and the report records the result
  per client as `contract: {"CC-1": bool, …, "CC-6": bool}` (see `schema/sentinel-report.schema.json`).
- **CC-3, gate inventory:** a client declares its gates in a file validated by
  `schema/sentinel_gates.schema.json`. Each gate has an `id`, an `argv` whose first element is not a
  shell, a `network` flag, a `timeout_s` between 1 and 1800 seconds, and the accepted exit codes.
  Gates run without a shell and without network unless they declare it.
- The wording of each clause is owned by the specification. This ADR fixes how clause results are
  represented and checked; the clause adapters arrive with the client adapters.

## Consequences

- Adding a client means meeting the contract, not changing Sentinel.
- A failed clause is itself reportable, so a client that breaks the contract is visible rather than
  silently skipped.
