"""Confidence Engine — Evidence-Based Scoring & Strict Hook Safety Gating (v4.7).

Policy thresholds (hard invariants):
  - 95..100 (VERIFIED):     Eligible for native hooks AND memory reads.
  - 80..94  (CAUTIOUS):     Eligible for read-only memory snapshots ONLY (hooks disabled).
  - 60..79  (EXPERIMENTAL): Disabled at runtime; flagged for developer investigation.
  - < 60    (REJECTED):     Disabled and ignored.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ConfidenceTier(str, Enum):
    VERIFIED = "VERIFIED"
    CAUTIOUS = "CAUTIOUS"
    EXPERIMENTAL = "EXPERIMENTAL"
    REJECTED = "REJECTED"


EVIDENCE_WEIGHTS: dict[str, float] = {
    "unique_aob": 25.0,
    "historical_aob": 20.0,
    "call_graph_context": 20.0,
    "semantic_match": 20.0,
    "struct_invariant": 20.0,
    "operand_analysis": 15.0,
    "historical_continuity": 15.0,
    "runtime_selftest": 15.0,
}


@dataclass(frozen=True)
class ConfidenceReport:
    target: str
    score: float
    tier: ConfidenceTier
    allow_hook: bool
    allow_read: bool
    evidences: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "target": self.target,
            "score": round(self.score, 2),
            "tier": self.tier.value,
            "allow_hook": self.allow_hook,
            "allow_read": self.allow_read,
            "evidences": dict(self.evidences),
        }


def classify_score(score: float) -> ConfidenceTier:
    if score >= 95.0:
        return ConfidenceTier.VERIFIED
    if score >= 80.0:
        return ConfidenceTier.CAUTIOUS
    if score >= 60.0:
        return ConfidenceTier.EXPERIMENTAL
    return ConfidenceTier.REJECTED


def evaluate_confidence(target: str, evidences: dict[str, float]) -> ConfidenceReport:
    """Compute bounded [0..100] confidence score and enforce hook/read safety gates."""
    total = min(100.0, max(0.0, sum(evidences.values())))
    tier = classify_score(total)
    return ConfidenceReport(
        target=target,
        score=round(total, 2),
        tier=tier,
        allow_hook=(tier == ConfidenceTier.VERIFIED),
        allow_read=(tier in (ConfidenceTier.VERIFIED, ConfidenceTier.CAUTIOUS)),
        evidences=dict(evidences),
    )
