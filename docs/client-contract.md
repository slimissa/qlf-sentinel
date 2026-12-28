# Client contract

Every registry that Sentinel watches (a *client*) offers the same minimal surface, so that one set
of rules can judge all of them. The surface is six contract items, CC-1 to CC-6.

## Where detection happens

- Every item is detected from the client's git objects, read with local read-only git commands. Nothing
  in the client is executed.
- The **detection point** is the client's *latest tag*: the highest SemVer among tags matching
  `^v\d+\.\d+\.\d+$`, peeled to its commit. Other tags are ignored.
- A client with **no qualifying tag** is detected at `main` instead, because there is no release tree to
  read. CC-1 needs a tag (its version must equal the tag), so CC-1 is `missing` for such a client.
- "Parses" means: the blob decodes as UTF-8 and is valid JSON.

## Statuses

Each item gets one of three statuses in the client snapshot:

- `satisfied`: the detection rule holds;
- `missing`: the item applies and the detection rule does not hold (the snapshot's `detail` says why);
- `not_applicable`: the item does not apply to this client.

In the report, `contract.CC-n` is a boolean: **`true` means satisfied or not applicable**, `false`
means missing. The snapshot keeps the three-way status, so the difference between "satisfied" and
"not applicable" is never lost. Rule C1 reports each `missing` item as an `info` finding, and never
reports a `not_applicable` one.

## CC-1 Release manifest

- **Definition.** The repo root holds `registry_release.json` and `registry_release.schema.json`. The
  JSON describes the release: `registry` (string), `version` (the tag without its leading `v`) and
  `files`, an array of `{path, sha256, bytes}` entries.
- **Why.** A self-describing release lets Sentinel check that the files shipped at the tag are the files
  the release claims (rule R3), without trusting anything outside the tag.
- **Detection (at the latest tag).**
  1. Both files exist at the repo root.
  2. `registry_release.json` parses to an object.
  3. `registry` is a string.
  4. `version` is a string equal to the latest tag without `v`.
  5. `files` is an array; every entry is an object whose `path` is a non-empty string, `sha256` is 64
     lowercase hex and `bytes` is an integer ≥ 0. Extra keys in an entry (for example `layer`) are
     allowed and ignored.

  The schema file must exist; Sentinel does not validate the manifest against it.
- **Applicability.** Every client.

## CC-2 Vendoring metadata

- **Definition.** Every vendored snapshot of a QuantOS registry, `tools/<sibling>_snapshot.json` with
  `<sibling>` in {`iso4217`, `iso3166`, `iso10383`, `exchange_calendar`}, has a sibling file
  `tools/<sibling>_snapshot.meta.json` whose **`meta` object** contains:
  - `source` (string),
  - `source_version` (SemVer),
  - `vendored_at` (date, `YYYY-MM-DD`),
  - `review_by` (date, `YYYY-MM-DD`),
  - `refresh_cadence` (string).

  Top-level copies of these keys are allowed and ignored: only the `meta` object counts. This follows
  the ecosystem's convention, which `tools/check_snapshot_freshness.py` in the registries reads as
  `meta.review_by` (amended in session 2b; the first wording required the keys at the top level).
- **Why.** A vendored snapshot silently ages. Its provenance and review date must be machine-readable
  so that staleness can be judged (later snapshot rules).
- **Detection (at the detection point).** For each sibling snapshot present, the `.meta.json` exists,
  parses to an object, has a `meta` object, and that object has the five keys with the types above.
  Every present snapshot must pass; the `detail` names the first that fails.
- **Scope.** Only the four registry snapshot names above count. Snapshots of non-registry data (for
  example iso3166's EU membership snapshots) are out of scope.
- **Applicability.** Clients that vendor at least one registry snapshot. Others: `not_applicable`.

## CC-3 Gate inventory

- **Definition.** `tools/sentinel_gates.json` lists the client's gates.
- **Why.** Sentinel runs a client's own gates in an isolated job (session 3). It needs a declared,
  shell-free inventory with timeouts and network flags instead of guessing commands.
- **Detection (at the detection point).** The file exists, parses, and validates against
  `schema/sentinel_gates.schema.json`.
- **Applicability.** Every client.

### Release baseline 1.0

The inventory can also declare which gates implement the **release baseline**: the thirteen checks,
B1 to B13, that every registry release is expected to pass. Baseline 1.0 extends CC-3 additively: every
inventory that was valid before stays valid, and all the fields below are optional.

**Gate fields**

| Field | Type | Rule |
|---|---|---|
| `baseline` | array of B-ids | Unique ids `B1` to `B13` (`^B(1[0-3]\|[1-9])$`), at least one item. When present, `phase` and `source` are required. |
| `phase` | `release` \| `post_tag` \| `scheduled` | When the gate runs. A missing `phase` means `release`. |
| `schedule` | `daily` \| `weekly` | Required if and only if `phase` is `scheduled`. |
| `blocking` | boolean | Default `true`. If `false`, `baseline` may contain only `B9`. |
| `source` | object | Where the gate is wired, one of two closed shapes: a workflow step `{"file", "job", "step"}` with `file` matching `^\.github/workflows/[^/]+\.ya?ml$`, or a script `{"file", "marker"}` with a repo-relative `file` (no `..`, not starting with `/`) and a `marker` of at least 8 characters found in that file. |

**Top-level fields**

| Field | Type | Rule |
|---|---|---|
| `baseline_version` | `"1.0"` | Required if any gate has `baseline`. |
| `baseline_not_applicable` | array of `{"id", "reason"}` | Closed objects. Ids are B-ids, unique within the array. `reason` has at least 20 characters and contains none of `todo`, `tbd`, `fixme` (any case). |

**One gate = one phase.** A gate has exactly one `phase`; there is no list of phases. A command that
runs at two moments (for example at release and on a schedule) is declared as two entries with
**distinct ids**.

**Baseline 1.0**

| ID | Item | Required phase | n/a allowed only when |
|---|---|---|---|
| B1 | Manifest hashes | release | never |
| B2 | Release claims | release | never |
| B3 | Doc numbers generated or checked | release | never |
| B4 | Mojibake | release | never |
| B5 | Links | release or scheduled | never |
| B6 | Recheck dates | scheduled, daily (a release gate as well is allowed) | the registry has no `recheck_date` field |
| B7 | Snapshot freshness | release | the registry vendors no registry snapshot |
| B8 | Sibling currency (ADR 0003 pattern) | scheduled, daily (a release gate as well is allowed) | the registry vendors no registry snapshot |
| B9 | Dependency audit | release, blocking, for runtime dependencies; a scheduled non-blocking gate is allowed for comparison-only dependencies | the registry has no dependency lock file |
| B10 | Cross-language fixture | release | the registry has no wrappers |
| B11 | Export drift | release | the CC-1 manifest lists no export files |
| B12 | Published-tag check | post_tag | never |
| B13 | Author name | release | never |

**Runner rule.** A tool that executes `sentinel_gates.json` selects gates whose `phase` is `release` (a missing `phase` means `release`) and never runs `post_tag` or `scheduled` gates.
Sentinel itself executes only those release gates that declare `network: false`.

**What the schema checks, and what Sentinel checks.** The schema checks each entry on its own. The
constraints that span entries cannot be expressed in JSON Schema; they are **checked by Sentinel,
session 4** (rules C2, C3 and C4):

- **coverage**: each B-id is covered either by at least one gate in its required phase (table
  above) or by one `baseline_not_applicable` entry, never both. More gates for the same B-id are
  allowed, in any phase the table lists for that item (B6 and B8: a release gate as well; B9: a
  non-blocking scheduled gate for comparison-only dependencies);
- `baseline_not_applicable` is used only in the cases the table allows;
- each `source` resolves at the tag: the workflow file has that job and step, or the script file
  contains the marker. A `source` that does not resolve is a **warning**, never a failure.

**Schema rules added on 2026-12-29.** `baseline_version` is required as soon as any gate has
`baseline` or the file has `baseline_not_applicable` (a not-applicable entry also refers to baseline
1.0). `blocking` requires `baseline`: it only has a meaning relative to the baseline.

**Example.** A complete, valid inventory (identical to
`tests/fixtures/schema/sentinel_gates/valid/baseline_full.json`; a test keeps them identical):

<!-- baseline-example:start -->
```json
{
  "baseline_version": "1.0",
  "gates": [
    {
      "id": "check_release",
      "argv": [
        "python3",
        "tools/check_release.py"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B1",
        "B2"
      ],
      "phase": "release",
      "source": {
        "file": "scripts/release.sh",
        "marker": "tools/check_release.py"
      }
    },
    {
      "id": "gen_facts",
      "argv": [
        "python3",
        "tools/gen_facts.py",
        "--check"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B3"
      ],
      "phase": "release",
      "source": {
        "file": ".github/workflows/release.yml",
        "job": "gate",
        "step": "Doc numbers are generated"
      }
    },
    {
      "id": "check_mojibake",
      "argv": [
        "python3",
        "tools/check_mojibake.py"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B4"
      ],
      "phase": "release",
      "source": {
        "file": ".github/workflows/release.yml",
        "job": "gate",
        "step": "Mojibake"
      }
    },
    {
      "id": "check_links",
      "argv": [
        "python3",
        "tools/check_doc_links.py",
        "--external"
      ],
      "network": true,
      "timeout_s": 600,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B5"
      ],
      "phase": "scheduled",
      "schedule": "weekly",
      "source": {
        "file": ".github/workflows/scheduled.yml",
        "job": "links",
        "step": "External links"
      }
    },
    {
      "id": "check_recheck_dates",
      "argv": [
        "python3",
        "tools/check_recheck_dates.py"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B6"
      ],
      "phase": "scheduled",
      "schedule": "daily",
      "source": {
        "file": ".github/workflows/scheduled.yml",
        "job": "recheck",
        "step": "Recheck dates"
      }
    },
    {
      "id": "check_snapshot_freshness",
      "argv": [
        "python3",
        "tools/check_snapshot_freshness.py"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B7"
      ],
      "phase": "release",
      "source": {
        "file": ".github/workflows/release.yml",
        "job": "gate",
        "step": "Snapshot freshness"
      }
    },
    {
      "id": "check_siblings_current",
      "argv": [
        "python3",
        "tools/check_siblings_current.py"
      ],
      "network": true,
      "timeout_s": 600,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B8"
      ],
      "phase": "scheduled",
      "schedule": "daily",
      "source": {
        "file": ".github/workflows/scheduled.yml",
        "job": "siblings",
        "step": "Sibling currency"
      }
    },
    {
      "id": "audit_comparison_deps",
      "argv": [
        "python3",
        "-m",
        "pip_audit",
        "-r",
        "requirements-compare.txt"
      ],
      "network": true,
      "timeout_s": 600,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B9"
      ],
      "phase": "scheduled",
      "schedule": "weekly",
      "blocking": false,
      "source": {
        "file": ".github/workflows/scheduled.yml",
        "job": "audit",
        "step": "Audit comparison-only dependencies"
      }
    },
    {
      "id": "check_export_drift",
      "argv": [
        "python3",
        "tools/export.py",
        "--check"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B11"
      ],
      "phase": "release",
      "source": {
        "file": "tools/export.py",
        "marker": "def check_drift("
      }
    },
    {
      "id": "check_published_tag",
      "argv": [
        "python3",
        "tools/check_published_tag.py"
      ],
      "network": true,
      "timeout_s": 300,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B12"
      ],
      "phase": "post_tag",
      "source": {
        "file": ".github/workflows/release.yml",
        "job": "post_tag",
        "step": "Published tag"
      }
    },
    {
      "id": "check_author_name",
      "argv": [
        "python3",
        "tools/check_author_name.py"
      ],
      "network": false,
      "timeout_s": 60,
      "ok_exit_codes": [
        0
      ],
      "baseline": [
        "B13"
      ],
      "phase": "release",
      "source": {
        "file": ".github/workflows/release.yml",
        "job": "gate",
        "step": "Author name"
      }
    },
    {
      "id": "tests",
      "argv": [
        "python3",
        "-m",
        "pytest",
        "-q"
      ],
      "network": false,
      "timeout_s": 900,
      "ok_exit_codes": [
        0
      ]
    }
  ],
  "baseline_not_applicable": [
    {
      "id": "B10",
      "reason": "the registry ships no language wrappers, so no cross-language fixture exists"
    }
  ]
}
```
<!-- baseline-example:end -->

## CC-4 Source inventory

- **Definition.** `tools/sentinel_sources.json` lists the external sources the registry is built from.
- **Why.** Source checks (layer L1, a later session) need to know which URLs a registry depends on.
- **Detection (at the detection point).** The file exists, parses to an object, and has a top-level
  `sources` array. The full schema arrives with L1; until then the item is detected only.
- **Applicability.** Every client.

## CC-5 Consumers

- **Definition.** `tools/consumers.json` lists who vendors this registry: a top-level `consumers` array
  of `{name, repo, snapshot_path, fields_read}`. The pattern is iso3166's file.
- **Why.** A registry change can break the registries that vendor it. Knowing which fields each
  consumer reads lets cross-registry rules (a later session) judge impact.
- **Detection (at the detection point).** The file exists, parses to an object, and `consumers` is an
  array whose entries are objects with `name`, `repo` and `snapshot_path` as strings and `fields_read`
  as an array of strings. Extra keys in an entry are allowed.
- **Applicability.** Registries that others vendor: iso4217, iso3166, iso10383, exchange-calendar.
  Others: `not_applicable`.

## CC-6 Visibility

- **Definition.** The client's `visibility` (`public` or `private`) is declared in `sentinel.toml`.
- **Why.** Private clients' findings must never reach public sinks (threat T5); the visibility must be
  explicit, never inferred.
- **Detection.** Satisfied whenever the client appears in a valid `sentinel.toml`. Nothing is read from
  the client repository.
- **Applicability.** Every client.
