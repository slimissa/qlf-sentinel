# 0007: Tag ledger and release rules

- **Status:** Accepted

## Context

A registry release is a `Release vX.Y.Z` commit on `main`, a `VERSION` file, and a tag `vX.Y.Z` created
by `release.sh`. Consumers pin tags, so a missing, late, moved or deleted tag silently changes what
they receive. Git itself keeps no history of where a tag used to point.

## Decision

### Append-only tag ledger

- Sentinel keeps a ledger: for every client and release tag, the commit the tag pointed to when
  Sentinel first saw it, and that date.
- **The ledger is append-only.** A tag that now points elsewhere produces a `rewritten` event (rule R5,
  error), and the recorded commit is kept. A tag that disappears produces a `deleted` event (R5,
  warning), and the entry is kept.
- Overwriting would make a rewrite look legitimate after a single run. Because the record never
  changes, the event repeats on every run until the tag is restored. The finding therefore stays
  observed instead of resolving by itself.

### The one-day R2 grace

- R2 fires when a `Release vX.Y.Z` commit has no tag `vX.Y.Z`, or the tag points to another commit, but
  only once the commit is at least one day older than the run date.
- `release.sh` creates the tag after it has seen CI pass on the release commit, so a scheduled run can
  land between the commit and the tag. Without the grace that window would raise an error on every
  normal release.

### R1 yields to R2

- R1 checks `VERSION` on `main` against the latest tag. When `VERSION` is ahead of the latest tag and a
  release commit for that version exists, the problem is the missing tag. R2 reports it, and R1 stays
  silent: one issue per problem.
- `VERSION` ahead of the latest tag **without** a release commit is a release in progress, and nothing
  fires.
- Inside the one-day grace, neither rule fires.

### Bootstrap limitation

- When a client first enters the ledger, every tag is recorded as found, with no event. History before
  Sentinel's first run cannot be judged. The known example is the corporate-actions `v1.0.0` rewrite
  of 2026-09-14, which happened before any ledger existed.

## Consequences

- A tag rewrite is caught from the second run after it, and is never forgotten while it persists.
- The ledger grows monotonically. Its size is bounded by the number of release tags ever published.
- Correcting a deliberate rewrite needs a maintainer decision (accepting the finding). The ledger is
  never edited to make an event disappear.
- A rewritten release tag currently raises both R5 (the rewrite) and R2 (its release commit no longer
  matches the tag). Merging them into one issue is left to a later rule-set version.
