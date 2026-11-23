# 0006: Sentinel is outside QLF

- **Status:** Accepted

## Context

QLF (the QuantOS Ledger Foundation, built around qlf-core) is the infrastructure layer above the
registries. Sentinel watches the registries and QLF artifacts. If QLF depended on Sentinel, a
watchdog failure could break the thing it watches, and the dependency graph would gain a cycle.

## Decision

- Sentinel is a separate project in its own repository.
- **Sentinel consumes QLF artifacts; qlf-core never depends on Sentinel and never reads its
  report.** This mirrors the proposed QLF decision QLF-D25.
- Sentinel never writes registry contents and holds no `contents: write` permission on any client.

## Consequences

- QLF releases never wait on Sentinel, and Sentinel can be stopped without affecting QLF.
- Sentinel may lag behind QLF changes; that lag is surfaced as findings, not hidden by coupling.
