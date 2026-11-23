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
