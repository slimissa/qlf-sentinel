# 0001: Deterministic core and no LLM in v0

- **Status:** Accepted

## Context

Sentinel opens and closes GitHub issues from its findings. If two runs over the same inputs could
disagree, issues would flap, deduplication would fail, and no report could be reproduced during a
review. Language models are non-deterministic and widen the attack surface (prompt injection, T3).

## Decision

- The core is a set of pure functions. The same inputs plus the same `run_date` give byte-identical
  outputs (report bytes, state blocks, lifecycle states).
- The clock is injected as a `RunDate` parsed from an ISO string. Only `src/qlf_sentinel/clock.py`
  may touch dates, and it contains no function that reads the system clock. An AST test fails on
  `date.today`, `datetime.now`, `datetime.utcnow`, `datetime.today` or `time.time` anywhere else.
- Serialization is canonical: sorted keys, fixed separators, UTF-8, findings in a total order.
- v0 uses no LLM. No LLM SDK (`anthropic`, `openai`, `langchain`) may appear in any dependency file;
  a test enforces this.

## Consequences

- Every run can be replayed exactly from its inputs and run date.
- Tests never depend on the wall clock.
- Any future LLM stage (v1+) must live in a separate job without write tokens, and its output must
  be re-validated before the deterministic core consumes it.
