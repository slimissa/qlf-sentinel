# Security model

qlf-sentinel reads untrusted inputs (client repositories, gate output, web sources, issue bodies)
and holds credentials to post issues. The threats below and their mitigations bind every job.

| # | Threat | Mitigation |
|---|---|---|
| T1 | Client repo code steals tokens during gate runs | Gate job holds no secrets, read-only token, network off unless declared; output only a schema-checked artifact |
| T2 | Hostile web content (SSRF, bombs, parser bugs) | Private IP ranges refused, size/time caps, no rendering or JS |
| T3 | Prompt injection (v1+) | LLM job has no write token; output re-validated by a separate job |
| T4 | Forged state via fake issues | State read only from App-authored issues; HMAC-signed state block |
| T5 | Licensed data leak from private clients | Visibility enforced in code; private sinks only; leak test |
| T6 | Secrets in issues or reports | Evidence field allowlist; redaction guard; env never serialised |
| T7 | Supply chain | Actions pinned by SHA; `--require-hashes`; no `pull_request_target` |
| T8 | Sentinel as load source | Per-host rate limits, robots.txt, weekly cadence, conditional GET |
| T9 | Token overreach | GitHub App: `contents:read` + `issues:write` on clients; no PAT |

## What is enforced in this repository today

- T4: `findings/state_block.py` verifies an HMAC-SHA256 with a constant-time comparison, accepts
  exactly one block, caps the payload size and validates every state against its schema.
- T5: `report/build.py` drops private clients' findings and client entries from the public report
  and fails closed on any client without a known visibility; a leak test guards it.
- T6: `config.py` rejects token-like strings in `sentinel.toml`; the state block codec takes its key
  as a parameter and never reads the environment.
- T7: workflows pin every action by commit SHA, use `--require-hashes`, and a test rejects
  `pull_request_target` and `contents: write`.
- Tests run with the network blocked.

The other mitigations arrive with the components they protect (adapters, fetching, issue sync).

## Reporting a vulnerability

security contact: see repository owner profile

Please report privately; do not open a public issue for a suspected vulnerability.
