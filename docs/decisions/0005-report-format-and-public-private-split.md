# 0005: Report format and public/private split

- **Status:** Accepted

## Context

The report is consumed by machines (dashboards, later sessions) and by people. One client,
asset-identifiers-data, carries licensed data that must never be published (SECURITY.md T5).

## Decision

- `report_format` is `1.0.0`, described by JSON Schema 2020-12 in
  `schema/sentinel-report.schema.json`, with `additionalProperties: false` on every record object.
  Map-shaped objects (finding evidence) constrain every value through a typed
  `additionalProperties` schema; evidence values are strings, numbers, booleans, null, or arrays of
  strings, never nested objects.
- Findings are sorted by severity (error, warning, info), then client, rule and subject.
- Serialization is canonical: `sort_keys`, `ensure_ascii=False`, two-space indent, UTF-8, one
  trailing newline. The serializer validates against the schema before returning bytes.
- `split_public_private()` produces two reports:
  - **public:** no finding and no client entry for any private client; `private_summary` carries
    only `{client, error, warning, info}` counts for each private client; `summary` counts the
    findings it lists;
  - **private:** everything, for private sinks only.
- The split fails closed: a client with no known visibility, or whose visibility disagrees with the
  configuration, raises an error instead of producing a report.

## Consequences

- Public reports are byte-reproducible and safe to publish; a leak test asserts that a sentinel
  string from a private finding never appears in them.
- Consumers can validate any report against a versioned schema; format changes require a new
  `report_format`.
