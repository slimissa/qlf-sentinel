# Contributing

## Sources

- Use **primary sources only**: the standard's maintainer, the exchange, the registry's own tags
  and files. Secondary summaries are leads to verify, never facts to encode.
- When an observation contradicts a document or a prompt, trust the observation and record the
  discrepancy.

## Tests

- **Never weaken a test to make it pass.** If a test is wrong, fix it in its own reviewed change
  and explain why in the commit message.
- Tests never open network connections and never read the system clock; the harness enforces both.
- Run the full gate in the foreground before every commit:
  `pytest --cov=qlf_sentinel.findings --cov=qlf_sentinel.report --cov=qlf_sentinel.clients
  --cov=qlf_sentinel.rules --cov=qlf_sentinel.pipeline --cov-fail-under=95` (the command CI runs) and
  `python tools/check_mojibake.py`.

## Staging and commits

- Stage paths explicitly (`git add <paths>`); never `git add -A` or `git add .`.
- Check `git diff --cached --stat` before each commit.
- Write the message to a file and commit with `git commit -F <file>`. Use Conventional Commit
  subjects (`feat:`, `fix:`, `test:`, `docs:`, `ci:`, `chore:`).
- Do not amend, rebase or force-push shared history.
- Dependencies change only through `requirements*.in` followed by
  `pip-compile --generate-hashes --allow-unsafe --strip-extras --output-file=constraints.txt requirements.in requirements-dev.in`.

## Versioning

See `RELEASE_PATTERN.md`. Do not edit `VERSION` by hand.
