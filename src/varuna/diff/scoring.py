"""Point-deduction table, 0-100 score, alignment verdict, and fitness-gate computation for the alignment engine."""

from __future__ import annotations

import logging

from varuna.models.diff_schema import (
    AlignmentScoreItem,
    AlignmentVerdict,
    FitnessGateStatus,
    PrecedentViolation,
    VarunaPolicy,
)

logger = logging.getLogger(__name__)

# --- Point deductions (per ledger item) and per-rule cumulative caps --------------------------
# A capped rule keeps deducting while its running total is still strictly greater than the cap,
# so e.g. C3 cycles deduct at most twice (-25, -25) before reaching -50.
NEW_C3_CYCLE_POINTS = -25.0
NEW_C3_CYCLE_CAP = -50.0
NEW_C4_CYCLE_POINTS = -15.0
NEW_C4_CYCLE_CAP = -30.0
LAYER_INVERSION_POINTS = -20.0  # SINK_CONTAMINATION / UPWARD_LAYER_INVERSION
LAYER_INVERSION_CAP = -40.0
ZERO_PRECEDENT_EDGE_POINTS = -18.0
ZERO_PRECEDENT_EDGE_CAP = -36.0
PEER_DECORATOR_OUTLIER_POINTS = -16.0
PEER_DECORATOR_OUTLIER_CAP = -32.0
UNWIRED_NEW_MODULE_POINTS = -5.0
UNWIRED_NEW_MODULE_CAP = -15.0
BOUNDARY_ENCAPSULATION_LEAK_POINTS = -12.0
GOD_MODULE_GROWTH_POINTS = -8.0
MAX_FAN_OUT_EXCEEDED_POINTS = -8.0
POLICY_LAYER_VIOLATION_POINTS = -25.0
POLICY_UNAUTHORIZED_EXTERNAL_CALLER_POINTS = -15.0
# Keyed by the normalized rule severity (always one of these three keys).
POLICY_FORBIDDEN_DEPENDENCY_POINTS: dict[str, float] = {
    "CRITICAL": -25.0,
    "HIGH": -15.0,
    "MEDIUM": -10.0,
}
BONUS_POINTS = 0.0

MAX_SCORE = 100.0
MIN_SCORE = 0.0

CRITICAL_GATE_RULE_IDS: set[str] = {
    "NEW_C3_CYCLE",
    "NEW_C4_CYCLE",
    "POLICY_LAYER_VIOLATION",
    "POLICY_FORBIDDEN_DEPENDENCY",
    "SINK_CONTAMINATION",
    "UPWARD_LAYER_INVERSION",
}


def compute_score(ledger: list[AlignmentScoreItem]) -> float:
    """Sum negative ledger deductions from 100 and clamp to [0, 100], rounded to 0.1."""
    raw_score = MAX_SCORE + sum(item.points_delta for item in ledger if item.points_delta < 0)
    return round(max(MIN_SCORE, min(MAX_SCORE, raw_score)), 1)


def compute_verdict(
    ledger: list[AlignmentScoreItem],
    final_score: float,
    precedent_violations: list[PrecedentViolation],
    policy: VarunaPolicy,
) -> AlignmentVerdict:
    has_critical = any(item.severity == "CRITICAL" for item in ledger)
    if has_critical or final_score < policy.thresholds.drifting_min_score:
        return AlignmentVerdict.DEVIATED
    if final_score < policy.thresholds.aligned_min_score or precedent_violations:
        return AlignmentVerdict.DRIFTING
    return AlignmentVerdict.ALIGNED


def compute_fitness_gate(
    ledger: list[AlignmentScoreItem],
    verdict: AlignmentVerdict,
    precedent_violations: list[PrecedentViolation],
) -> FitnessGateStatus:
    has_critical_gate_rule = any(
        item.severity == "CRITICAL" or item.rule_id in CRITICAL_GATE_RULE_IDS for item in ledger
    )
    if verdict == AlignmentVerdict.DEVIATED or has_critical_gate_rule:
        return FitnessGateStatus.CRITICAL_VIOLATION
    if verdict == AlignmentVerdict.DRIFTING or bool(precedent_violations):
        return FitnessGateStatus.NEW_DEVIATION
    return FitnessGateStatus.PASS
