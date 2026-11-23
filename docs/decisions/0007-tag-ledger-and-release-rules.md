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

### R2: a valid tag for every release (amended in session 2b)

- For each version X with at least one release commit at least one day older than the run date, tag
  `vX` is **valid** when all four hold:
  1. (a) the tag exists;
  2. (b) its peeled commit is on `main` (an ancestor of, or equal to, `main`);
  3. (c) its peeled commit equals or descends from **at least one** release commit for X;
  4. (d) `VERSION` read at the tag equals X.
- R2 fires on an invalid tag. Its evidence names the first failing condition (`missing`,
  `not_on_main`, `not_after_release_commit`, `version_mismatch`) and the newest release commit for X.
- Retried releases are therefore valid. The session 2 reality check found two patterns: a later
  `Release vX` commit carries the tag, or the tag sits on a fix commit made after the release commit.
  The first definition ("the tag peels to the release commit") raised a false positive for each.
- Ancestry is checked with `git merge-base --is-ancestor`, the only `merge-base` form the collector's
  allowlist accepts.

### The one-day R2 grace

- `release.sh` creates the tag after it has seen CI pass on the release commit, so a scheduled run can
  land between the commit and the tag. Without the grace that window would raise an error on every
  normal release.

### R2 yields to R5 (session 2b)

- When R5 reports tag `vX` as rewritten or deleted in a run, R2 emits nothing for X in that run. The
  ledger event is the root cause; a second issue for the same tag would add noise, not information.

### R1: VERSION on main (amended in session 2b)

R1 compares `VERSION` at `main` with the latest release tag:

| Situation | Subject | Fires |
|---|---|---|
| `VERSION` absent | `version:missing` | yes |
| `VERSION` present but not `X.Y.Z` (for example `1.2` or `v1.2.3`) | `version:invalid` | yes |
| `VERSION` present, no release tag | `tag:none` | yes |
| `VERSION` below the latest tag | `version:behind` | yes |
| `VERSION` equal to the latest tag | none | no |
| `VERSION` above the latest tag | none | no |

`version:invalid` replaces session 2's use of `version:missing` for an unparseable `VERSION`.

### R1 yields to R2

- When `VERSION` is ahead of the latest tag and a release commit for that version exists, the problem
  is the missing tag. Once the one-day grace has passed, R2 reports it; inside the grace, silence is
  correct. R1 stays silent in both cases: one issue per problem.
- `VERSION` ahead of the latest tag **without** a release commit is a release in progress, and nothing
  fires.
- The first specification had a fourth R1 case ("VERSION ahead, a release commit exists, and R2 does not
  fire"). It had no subject and was reachable only inside the grace, where it would have defeated the
  grace. It is **removed from the specification** (session 2b).

### Bootstrap limitation

- When a client first enters the ledger, every tag is recorded as found, with no event. History before
  Sentinel's first run cannot be judged. The known example is the corporate-actions `v1.0.0` rewrite
  of 2026-09-14, which happened before any ledger existed.

## Consequences

- A tag rewrite is caught from the second run after it, and is never forgotten while it persists.
- The ledger grows monotonically. Its size is bounded by the number of release tags ever published.
- Correcting a deliberate rewrite needs a maintainer decision (accepting the finding). The ledger is
  never edited to make an event disappear.
- A rewritten or deleted release tag raises R5 only; R2 yields to it.
