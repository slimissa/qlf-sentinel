# 0009: Release baseline 1.0 in the CC-3 gate inventory

- **Status:** Accepted

## Context

Every QuantOS registry is expected to pass the same release checks: manifest hashes, release claims,
generated doc numbers, mojibake, links, recheck dates, snapshot freshness, sibling currency,
dependency audit, cross-language fixtures, export drift, the published tag and the author name. These
are the baseline items B1 to B13. Registries waiting to adopt them (fin-conventions, settlement-calendar)
need a published schema to declare which of their gates implement which item, when each runs, and why
an item does not apply. The CC-3 schema was closed and refused any such field.

## Decision

- **Extend CC-3 rather than add a file.** The baseline is a property of gates, and a registry has one
  list of gates. A second file would duplicate ids, commands and timeouts, and the two lists would
  drift. The extension is additive: every inventory valid before stays valid, and all new fields are
  optional. `baseline_version` ("1.0") marks an inventory that uses them.
- **One gate equals one phase.** A gate is one command run at one moment (`release`, `post_tag` or
  `scheduled`). A command needed at two moments is two entries with distinct ids. A list of phases
  would make "which gates run now" depend on reading every list, would blur which entry covers a
  B-id in its required phase, and would let one id carry different timeouts or network needs per
  moment without saying so.
- **`source` is an object.** It points at where the gate is wired, so that Sentinel can check the
  declaration against the repository. The two real shapes need different fields: a workflow step is
  located by file, job and step name; a script by file and a marker string. Closed objects let the
  schema reject a mixture (a `job` with a `marker`) and paths outside `.github/workflows/` or with
  `..`, instead of parsing a free-form string.
- **A `source` that does not resolve is a warning.** Workflows and scripts are renamed and refactored
  more often than the checks they run change. The command in `argv` is what is executed; `source` is
  documentation that Sentinel verifies. Failing a release for a stale pointer would punish a
  documentation lag as if it were a missing check.
- **Sentinel executes only offline release gates.** Running registry code is the largest threat (T1).
  `post_tag` gates need the published tag, and `scheduled` gates exist precisely because they depend
  on time or the outside world. Neither belongs in a release run. Of the release gates, Sentinel runs
  only those with `network: false`, so that a gate job needs no network and no credentials. The runner
  rule in `docs/client-contract.md` states the same selection for any tool that executes the file.
- **Cross-entry constraints are rules, not schema.** Coverage of each B-id, the required phase per
  B-id, the allowed not-applicable cases and source resolution span entries or need the repository.
  JSON Schema cannot express them; rules C2, C3 and C4 (session 4) check them.

## Consequences

- Registries can publish baseline declarations now, and older inventories need no change.
- Until session 4, a declaration can be schema-valid and still incomplete (a missing B-id, a wrong
  phase). The schema guarantees shape, not coverage.
- A command that runs at release and on a schedule appears twice; the duplication is visible and
  intended.

## Amendment (2026-12-29)

- **Coverage replaces "exactly once".** The first wording ("each B-id appears exactly once") contradicted
  the table's own "as well" cases for B6, B8 and B9. The rule is now: each B-id is covered either by at
  least one gate in its required phase or by one not-applicable entry, never both; more gates for the
  same B-id are allowed in the phases the table lists. Rule C2 (session 4) checks it.
- **`baseline_version` is required by `baseline_not_applicable` too**, since a not-applicable entry
  refers to baseline 1.0 as much as a gate's `baseline` does.
- **`blocking` requires `baseline`.** It only has a meaning relative to the baseline.
