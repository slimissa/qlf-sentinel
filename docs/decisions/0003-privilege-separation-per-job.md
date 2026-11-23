# 0003: Privilege separation per job

- **Status:** Accepted

## Context

Sentinel executes client gate commands (untrusted code), fetches hostile web content, and posts
issues. A single job holding every credential would let any one compromise reach all of them
(SECURITY.md T1, T2, T3, T9).

## Decision

- **Gate job:** no secrets, read-only token, network off unless the gate declares it; it emits only
  a schema-checked artifact.
- **Fetch job:** no write token; private address ranges refused; size and time caps.
- **Report and issue job:** the only job with a write credential, a GitHub App installation token
  limited to `contents: read` and `issues: write` on client repositories. No personal access token.
- **LLM job (v1+ only):** no write token; its output is re-validated by a separate job.
- **CI for this repository:** top-level `permissions: contents: read`; a test rejects any workflow
  that grants `contents: write` or uses `pull_request_target`.
- Only `qlf_sentinel.net` may open sockets.

## Consequences

- Compromising a gate or a fetch yields no credential.
- Jobs exchange data only through validated artifacts, which adds plumbing but makes every boundary
  checkable.
