"""Deterministic 0-100 architectural alignment engine, baseline precedent mining, and optional `.varuna.yaml` policy evaluator."""

from __future__ import annotations

import logging

from varuna.diff.alignment_rules import (
    EMBEDDED_RUNTIME_BOUNDARY_IDS,
    MAX_REPORTED_C3_CYCLES,
    MAX_REPORTED_C4_CYCLES,
    _append_unique,
    _mark_underlying_c4_edges_cycle,
    build_edge_lookups,
    record_improvements,
    record_modularity_drop,
    record_new_drift_issues,
    score_boundary_leaks,
    score_layer_inversions,
    score_new_c3_cycles,
    score_new_c4_cycles,
    score_unwired_modules,
)
from varuna.diff.policy import (
    _evaluate_policy_rules,
    _flag_c3_policy_violation,
    _matches_policy_target,
    evaluate_policy_fan_out,
    load_varuna_policy,
)
from varuna.diff.precedent import (
    ADAPTER_MODULE_SUFFIXES,
    NON_GUARD_DECORATORS,
    _extract_route_guards,
    _mine_peer_route_decorator_outliers,
    _mine_zero_precedent_edges,
)
from varuna.diff.scoring import (
    CRITICAL_GATE_RULE_IDS,
    compute_fitness_gate,
    compute_score,
    compute_verdict,
)
from varuna.models.diff_schema import (
    AlignmentReport,
    AlignmentScoreItem,
    BoundaryDiff,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    ModuleDiff,
    PrecedentViolation,
    VarunaPolicy,
)
from varuna.models.graph_schema import AnalysisResult

logger = logging.getLogger(__name__)

__all__ = [
    "ADAPTER_MODULE_SUFFIXES",
    "CRITICAL_GATE_RULE_IDS",
    "EMBEDDED_RUNTIME_BOUNDARY_IDS",
    "MAX_REPORTED_C3_CYCLES",
    "MAX_REPORTED_C4_CYCLES",
    "NON_GUARD_DECORATORS",
    "_append_unique",
    "_evaluate_policy_rules",
    "_extract_route_guards",
    "_flag_c3_policy_violation",
    "_mark_underlying_c4_edges_cycle",
    "_matches_policy_target",
    "_mine_peer_route_decorator_outliers",
    "_mine_zero_precedent_edges",
    "evaluate_architectural_alignment",
    "load_varuna_policy",
]


def evaluate_architectural_alignment(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    component_diffs: list[ComponentDiff],
    component_edge_diffs: list[ComponentEdgeDiff],
    boundary_diffs: dict[str, BoundaryDiff],
    policy: VarunaPolicy,
    policy_path: str = "",
    policy_loaded: bool = False,
) -> AlignmentReport:
    """
    Compute a 100% deterministic 0-100 alignment score, verdict (`ALIGNED`, `DRIFTING`, `DEVIATED`),
    `FitnessGateStatus`, and zero-config statistical `PrecedentViolation`s by auditing structural
    invariants between `base` and `head` plus optional `.varuna.yaml` rules.

    Rule families run in a fixed order; that order is the ledger order.
    """
    ledger: list[AlignmentScoreItem] = []
    precedent_violations: list[PrecedentViolation] = []
    louvain_advisory_smells: list[str] = []
    c4_edge_lookup, c3_edge_lookup = build_edge_lookups(edge_diffs, component_edge_diffs)

    # 1-2. New C3 inter-component and C4 module-level cycles
    new_c3_cycles = score_new_c3_cycles(
        base_result=base_result,
        module_diffs=module_diffs,
        component_diffs=component_diffs,
        component_edge_diffs=component_edge_diffs,
        c4_edge_lookup=c4_edge_lookup,
        c3_edge_lookup=c3_edge_lookup,
        ledger=ledger,
    )
    new_c4_cycles = score_new_c4_cycles(base_result, edge_diffs, c4_edge_lookup, ledger)

    # 3. Optional `.varuna.yaml` policy rules (layers, forbidden dependencies, allowed external callers)
    if policy_loaded:
        _evaluate_policy_rules(
            policy, head_result, module_diffs, edge_diffs, c3_edge_lookup, ledger
        )

    # 4. Zero-config sink contamination & upward layer inversion
    seen_inversion_pairs = score_layer_inversions(
        module_diffs, edge_diffs, c4_edge_lookup, c3_edge_lookup, ledger
    )

    # 5. Zero-config baseline precedent & peer outlier mining
    _mine_zero_precedent_edges(
        base_result=base_result,
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
        c4_edge_lookup=c4_edge_lookup,
        c3_edge_lookup=c3_edge_lookup,
        seen_inversion_pairs=seen_inversion_pairs,
        precedent_violations=precedent_violations,
        ledger=ledger,
    )
    _mine_peer_route_decorator_outliers(base_result, head_result, precedent_violations, ledger)

    # 6. External boundary encapsulation leak
    score_boundary_leaks(boundary_diffs, ledger)

    # 7. Louvain drift issues as advisory smells (+ god-module growth), then policy max fan-out
    record_new_drift_issues(base_result, head_result, louvain_advisory_smells, ledger)
    if policy_loaded:
        evaluate_policy_fan_out(policy, head_result, module_diffs, ledger)

    # 8. Modularity Q & folder alignment metrics
    mod_delta = round(head_result.modularity_score - base_result.modularity_score, 4)
    align_delta = round(
        head_result.namespace_alignment_score - base_result.namespace_alignment_score, 4
    )
    record_modularity_drop(base_result, head_result, mod_delta, louvain_advisory_smells)

    # 9. Unwired new modules; 10. positive improvements (informational bonus)
    score_unwired_modules(module_diffs, ledger)
    record_improvements(base_result, head_result, mod_delta, ledger)

    final_score = compute_score(ledger)
    verdict = compute_verdict(ledger, final_score, precedent_violations, policy)
    return AlignmentReport(
        score=final_score,
        verdict=verdict,
        fitness_gate=compute_fitness_gate(ledger, verdict, precedent_violations),
        modularity_before=base_result.modularity_score,
        modularity_after=head_result.modularity_score,
        modularity_delta=mod_delta,
        folder_alignment_before=base_result.namespace_alignment_score,
        folder_alignment_after=head_result.namespace_alignment_score,
        folder_alignment_delta=align_delta,
        policy_loaded=policy_loaded,
        policy_path=policy_path,
        new_c3_cycles=new_c3_cycles,
        new_c4_cycles=new_c4_cycles,
        precedent_violations=precedent_violations,
        louvain_advisory_smells=louvain_advisory_smells,
        ledger=ledger,
    )
