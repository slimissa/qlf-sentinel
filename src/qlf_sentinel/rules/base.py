"""Rule protocol, evaluation context and the evidence allowlist."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from ..clients.ledger import LedgerEvent
from ..clients.snapshot import ClientSnapshot
from ..clock import RunDate
from ..findings.model import Observation


class EvidenceError(ValueError):
    """A rule tried to emit an evidence key outside its allowlist."""


@dataclass(frozen=True)
class RuleContext:
    snapshot: ClientSnapshot
    run: RunDate
    events: tuple[LedgerEvent, ...] = field(default_factory=tuple)


class Rule(Protocol):
    id: str
    evidence_keys: frozenset[str]

    def evaluate(self, ctx: RuleContext) -> list[Observation]: ...


def observe(rule: Rule, ctx: RuleContext, subject: str, severity: str, evidence: Mapping[str, Any],
            confidence: str = "confirmed") -> Observation:
    extra = set(evidence) - set(rule.evidence_keys)
    if extra:
        raise EvidenceError(f"rule {rule.id} may not emit evidence keys {sorted(extra)}")
    return Observation(rule.id, ctx.snapshot.client, subject, severity, confidence, dict(evidence))
