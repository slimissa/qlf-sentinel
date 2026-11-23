# 0002: Finding key and lifecycle

- **Status:** Accepted

## Context

One real problem must map to one issue across runs, survive noise (a single flaky observation),
escalate when ignored, and respect maintainer decisions expressed as labels (snooze, accept).

## Decision

### Identity

- Finding key = lowercase hex `sha256(f"{rule}|{client}|{subject}")` over canonical strings.
- Rule IDs match `^[A-Z][0-9]+$`. Clients are lowercased, stripped and must match
  `^[a-z0-9][a-z0-9-]*$`.
- Subjects are `kind:value` with kind in `snapshot`, `tag`, `gate`, `url`, `code`, `contract`,
  `pin`, `date`, `version` (added in session 2 for rule R1). URLs are canonicalised: scheme and host lowercased, default ports and fragment
  dropped, path and query kept byte for byte.
- `evidence_hash` is the SHA-256 of the canonical JSON of the evidence (sorted keys, compact
  separators, UTF-8).

### States

`watching`, `open`, `escalated`, `resolved`, `snoozed`, `accepted`, and **`reported`**.

`reported` is **added beyond the specification's state table**. It holds `info` findings, which are
recorded in the report but never open an issue. A `warning` or `error` observation on a `reported`
finding upgrades it by a fresh start (S2).

### Transitions

`step()` is a total pure function implemented as steps S0–S13, evaluated in order (first match
wins). The complete 160-combination table lives in `tests/fixtures/lifecycle_table.json` and is
checked on every test run. Notable rules:

- **No re-accept on changed evidence.** When an `accepted` finding is observed with evidence that
  differs from its `accepted_hash`, it returns to `open` and keeps that hash. The still-present
  label does not re-accept it. To accept the new evidence, a maintainer removes the label for at
  least one observed run and re-applies it.
- **No de-escalation.** Once `escalated`, a finding stays escalated while observed; a severity drop
  (error to warning) never de-escalates it.
- **Snooze freezes the escalation counter.** `runs_since_open` does not advance while snoozed; when
  the snooze ends the finding resumes its previous state in the same step (`S5>S6`, `S5>S7`).
- **Accepted label removed under an active snooze** goes to `snoozed` from `open` with the counter
  at zero in the same step (`S4>S5`).
- **Absent bookkeeping only in S12.** Missing (or `info`) runs count towards resolution only for
  issue-bearing states; `watching` is forgotten (S11), `resolved` is kept or forgotten by its
  reopen window (S13), `reported` is forgotten (S1).
- **`accepted_hash` is kept on resolution** and on every absent or `info` run. A finding that
  returns inside the reopen window with different evidence therefore cannot be auto-accepted by a
  label that was left on the issue.
- Labels act only on issue-bearing states and never move a state while the finding is absent.
- Reopen inside the window reuses the key and therefore the issue; outside the window the finding
  starts fresh.

## Consequences

- Deduplication is exact and stable across runs and across rule-set versions that keep the key.
- Maintainer intent is honoured but cannot silently cover new evidence.
- The lifecycle is fully specified by a reviewed table; any change to it is a visible fixture diff.

## Amendment (session 2)

**Labels on non-issue-bearing states (planner-confirmed after session 1b).** At S9 the clearing rule
reads the real `labels.accepted`. "Labels on any other state are ignored" means that labels cannot
**move** a non-issue-bearing state. It does not mean the label's value is treated as false for
`accepted_hash` bookkeeping. Consequently, a resolved finding that returns inside the window while an
`accepted` label is still on keeps its recorded `accepted_hash`, and the label alone cannot accept
different evidence.
