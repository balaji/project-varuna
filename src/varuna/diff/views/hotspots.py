"""Ranked review hotspots, boundary shift notes, and cycle/layer summary text."""

from __future__ import annotations

import networkx as nx

from varuna.diff.views.constants import EMBEDDED_RUNTIME_BOUNDARIES
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    MatrixCell,
    ModuleDiff,
    ReviewHotspot,
)

# Output caps (identical to the original inline literals).
MAX_HOTSPOTS = 8
MAX_FOCUS_SYMBOLS = 5
MAX_SUMMARY_UPWARD_PAIRS = 3

# Higher rank wins when several ledger items touch the same module.
_SEVERITY_RANK: dict[str, int] = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _compute_review_hotspots(
    diff_result: ChangesetDiffResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> list[ReviewHotspot]:
    violation_modules = _violation_modules_by_severity(diff_result)
    precedent_namespaces: set[str] = {
        pv.source_namespace for pv in diff_result.alignment.precedent_violations
    }
    precedent_subjects: set[str] = {
        pv.subject for pv in diff_result.alignment.precedent_violations if pv.subject
    }
    cross_comp_touched_sources = _cross_component_targets_by_source(diff_result)

    mechanical_set = set(diff_result.collapsed_mechanical_modules)
    candidates: list[tuple[float, str, ReviewHotspot]] = []

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if (
            md.change_classification == ChangeClassification.MECHANICAL or mid in mechanical_set
        ) and mid not in violation_modules:
            continue

        active_graph = base_graph if md.status == ChangeStatus.REMOVED else head_graph
        transitive_deps = len(nx.ancestors(active_graph, mid)) if mid in active_graph else 0
        max_pr = max(md.pagerank_before, md.pagerank_after)
        churn = md.lines_added + md.lines_removed

        score, reasons = _score_hotspot(
            mid,
            md,
            transitive_deps,
            max_pr,
            churn,
            violation_modules,
            precedent_namespaces,
            precedent_subjects,
            cross_comp_touched_sources,
        )

        clamped_score = round(min(100.0, score), 1)
        hotspot = ReviewHotspot(
            rank=0,
            module_id=mid,
            relative_path=md.relative_path,
            component_id=md.component_after or md.component_before or "",
            status=md.status,
            risk_score=clamped_score,
            transitive_dependents=transitive_deps,
            pagerank=max_pr,
            lines_churn=churn,
            reasons=reasons,
            focus_symbols=_focus_symbols(md),
        )
        candidates.append((clamped_score, mid, hotspot))

    candidates.sort(key=lambda item: (-item[0], item[1]))
    top_hotspots: list[ReviewHotspot] = []
    for idx, (_, _, hs) in enumerate(candidates[:MAX_HOTSPOTS], start=1):
        hs.rank = idx
        top_hotspots.append(hs)
    return top_hotspots


def _violation_modules_by_severity(diff_result: ChangesetDiffResult) -> dict[str, str]:
    violation_modules: dict[str, str] = {}
    for item in diff_result.alignment.ledger:
        if item.points_delta < 0:
            for m in (item.source, item.target):
                if m and m in diff_result.module_diffs:
                    prev = violation_modules.get(m, "")
                    if _SEVERITY_RANK.get(item.severity, 0) > _SEVERITY_RANK.get(prev, 0):
                        violation_modules[m] = item.severity
    return violation_modules


def _cross_component_targets_by_source(diff_result: ChangesetDiffResult) -> dict[str, list[str]]:
    cross_comp_touched_sources: dict[str, list[str]] = {}
    for ed in diff_result.edge_diffs:
        if ed.status == ChangeStatus.ADDED and ed.is_cross_component:
            dst_md = diff_result.module_diffs.get(ed.target)
            dst_comp = dst_md.component_after if dst_md else ed.target
            if dst_comp:
                cross_comp_touched_sources.setdefault(ed.source, [])
                if dst_comp not in cross_comp_touched_sources[ed.source]:
                    cross_comp_touched_sources[ed.source].append(dst_comp)
    return cross_comp_touched_sources


def _score_hotspot(
    mid: str,
    md: ModuleDiff,
    transitive_deps: int,
    max_pr: float,
    churn: int,
    violation_modules: dict[str, str],
    precedent_namespaces: set[str],
    precedent_subjects: set[str],
    cross_comp_touched_sources: dict[str, list[str]],
) -> tuple[float, list[str]]:
    """Return the unclamped risk score and the human-readable reasons for one module."""
    score = 10.0
    reasons: list[str] = []

    if md.change_classification == ChangeClassification.CONTRACT_MUTATING:
        score += 18.0
        contracts_label = ", ".join(md.mutated_contracts[:3]) or "exported symbols"
        reasons.append(f"Contract-mutating change ({contracts_label})")
    elif md.change_classification == ChangeClassification.BOUNDARY_SHIFTING:
        score += 14.0
        reasons.append("Shifts container boundary or public surface")

    if transitive_deps > 0:
        score += min(30.0, transitive_deps * 4.5)
        reasons.append(f"{transitive_deps} transitive dependent module(s) in blast radius")

    if md.is_utility_sink_before or md.is_utility_sink_after:
        score += 14.0
        reasons.append("Cross-cutting foundational schema/utility sink")
    elif max_pr >= 0.04:
        score += min(16.0, max_pr * 180.0)
        reasons.append(f"High graph PageRank ({max_pr:.3f})")

    if mid in cross_comp_touched_sources:
        targets = ", ".join(cross_comp_touched_sources[mid][:2])
        score += 14.0
        reasons.append(f"Adds cross-container coupling to {targets}")

    if md.added_routes or md.removed_routes or md.added_entrypoints or md.removed_entrypoints:
        score += 10.0
        reasons.append("Modifies HTTP routes or CLI/worker entrypoints")

    if md.stub_functions:
        score += 12.0
        reasons.append(f"Contains stub function(s): {', '.join(md.stub_functions[:3])}")

    if mid in violation_modules:
        sev = violation_modules[mid]
        score += 22.0 if sev in ("CRITICAL", "HIGH") else 12.0
        reasons.append(f"Involved in {sev} architectural alignment finding")
    elif md.directory_namespace in precedent_namespaces or mid in precedent_subjects:
        score += 14.0
        reasons.append("Triggers baseline statistical precedent outlier")

    score += min(12.0, churn / 18.0)
    if not reasons:
        reasons.append(f"{md.status.value.title()} module ({churn} lines churn)")
    return score, reasons


def _focus_symbols(md: ModuleDiff) -> list[str]:
    return (
        [f"~contract {c}" for c in md.mutated_contracts[:2]]
        + [f"+class {c}" for c in md.added_classes[:2] if c not in md.mutated_contracts]
        + [f"-class {c}" for c in md.removed_classes[:2]]
        + [f"+fn {f}" for f in md.added_functions[:3]]
        + [f"-fn {f}" for f in md.removed_functions[:2]]
        + [f"+route {r}" for r in md.added_routes[:2]]
    )[:MAX_FOCUS_SYMBOLS]


def _compute_boundary_shifts(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
) -> list[str]:
    shifts: list[str] = []
    for ced in diff_result.component_edge_diffs:
        src_lbl = comp_to_layer.get(ced.source, ced.source)
        dst_lbl = comp_to_layer.get(ced.target, ced.target)
        if ced.status == ChangeStatus.ADDED:
            shifts.append(
                f"New container dependency `{src_lbl} -> {dst_lbl}` (weight `{ced.weight_after:.1f}`)"
            )
        elif ced.status == ChangeStatus.REMOVED:
            shifts.append(
                f"Removed container dependency `{src_lbl} -> {dst_lbl}` (was `{ced.weight_before:.1f}`)"
            )
        elif abs(ced.weight_delta) >= 2.5:
            shifts.append(
                f"Coupling shift `{src_lbl} -> {dst_lbl}`: `{ced.weight_before:.1f}` -> `{ced.weight_after:.1f}` (`{ced.weight_delta:+.1f}`)"
            )

    for bid, b_diff in sorted(diff_result.boundary_diffs.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if b_diff.status == ChangeStatus.ADDED:
            shifts.append(f"Introduced external boundary `{b_diff.name}` ({b_diff.technology})")
        elif b_diff.newly_referencing_components:
            shifts.append(
                f"Boundary `{b_diff.name}` newly referenced by `{', '.join(b_diff.newly_referencing_components)}`"
            )

    for pv in diff_result.alignment.precedent_violations:
        shifts.append(f"Precedent outlier [{pv.outlier_kind}]: {pv.description}")

    return shifts


def _build_cycle_and_layer_summary(
    diff_result: ChangesetDiffResult,
    matrix_cells: list[MatrixCell],
) -> str:
    upward_cells = [c for c in matrix_cells if c.is_upward_violation and c.weight_after > 0]
    zero_prec_cells = [c for c in matrix_cells if c.is_zero_precedent]
    if diff_result.alignment.new_c3_cycles or diff_result.alignment.new_c4_cycles:
        return (
            f"ALERT: {len(diff_result.alignment.new_c3_cycles)} new container cycle(s) and "
            f"{len(diff_result.alignment.new_c4_cycles)} new module cycle(s) detected."
        )
    if upward_cells:
        pairs = ", ".join(
            f"`{c.row_layer} -> {c.col_layer}`" for c in upward_cells[:MAX_SUMMARY_UPWARD_PAIRS]
        )
        return (
            f"ALERT: {len(upward_cells)} lower-triangle upward dependency violation(s) ({pairs})."
        )
    if diff_result.alignment.precedent_violations or zero_prec_cells:
        return (
            f"DAG intact, but {len(diff_result.alignment.precedent_violations)} statistical precedent "
            f"violation(s) and {len(zero_prec_cells)} zero-precedent coupling cell(s) detected."
        )
    return "DAG hierarchy intact: zero new cycles, zero upward layer inversions, and zero precedent violations."
