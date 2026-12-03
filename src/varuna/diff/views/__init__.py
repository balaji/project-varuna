"""Deterministic Surface/Layer Matrix and Temporal Sequence Flow architectural views."""

from __future__ import annotations

import networkx as nx

from varuna.diff.views.constants import (
    ADAPTER_NAMESPACES,
    EMBEDDED_RUNTIME_BOUNDARIES,
    ENTRYPOINT_NAMESPACES,
    SERVICE_NAMESPACES,
    SINK_NAMESPACES,
)
from varuna.diff.views.hotspots import (
    _build_cycle_and_layer_summary,
    _compute_boundary_shifts,
    _compute_review_hotspots,
)
from varuna.diff.views.layering import (
    _compute_matrix_cells,
    _infer_deterministic_layer_order,
)
from varuna.diff.views.remediation import (
    _build_remediation_playbook,
    _compute_caller_watchlist,
)
from varuna.diff.views.surface import _compute_surface_changes
from varuna.diff.views.temporal import _compute_temporal_traces
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    SurfaceLayerMatrixView,
    TemporalSequenceFlowView,
)
from varuna.models.graph_schema import AnalysisResult

__all__ = [
    "ADAPTER_NAMESPACES",
    "EMBEDDED_RUNTIME_BOUNDARIES",
    "ENTRYPOINT_NAMESPACES",
    "SERVICE_NAMESPACES",
    "SINK_NAMESPACES",
    "_compute_matrix_cells",
    "build_surface_layer_matrix_view",
    "build_temporal_sequence_flow_view",
    "populate_architectural_views",
]

# Output caps (identical to the original inline literals).
MAX_BOUNDARY_SHIFTS = 10
MAX_SUMMARY_COMPONENTS = 4


def populate_architectural_views(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> None:
    """Populate `surface_matrix` and `temporal_flow` deterministically on `diff_result`."""
    diff_result.surface_matrix = build_surface_layer_matrix_view(
        diff_result=diff_result,
        base_result=base_result,
        head_result=head_result,
        base_graph=base_graph,
        head_graph=head_graph,
    )
    diff_result.temporal_flow = build_temporal_sequence_flow_view(
        diff_result=diff_result,
        head_result=head_result,
        head_graph=head_graph,
        base_result=base_result,
    )


def build_surface_layer_matrix_view(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> SurfaceLayerMatrixView:
    """
    Construct the Surface & Layer Dependency Structure Matrix (DSM) view:
    - Deterministic topological `layer_order` from entrypoints (0) down to foundational sinks (N-1)
    - `matrix_cells` flagging lower-triangle upward inversions (`row_idx > col_idx`) and zero-precedent shortcuts
    - `surface_changes` across HTTP routes, CLI commands, workers, mutated contract schemas, and external side effects
    - Ranked `hotspots` excluding collapsed mechanical edits
    """
    comp_to_layer, mod_to_layer, layer_order = _infer_deterministic_layer_order(diff_result)
    layer_index = {layer: idx for idx, layer in enumerate(layer_order)}

    matrix_cells = _compute_matrix_cells(
        diff_result=diff_result,
        comp_to_layer=comp_to_layer,
        mod_to_layer=mod_to_layer,
        layer_index=layer_index,
    )
    surface_changes = _compute_surface_changes(
        diff_result=diff_result,
        base_result=base_result,
        head_result=head_result,
        base_graph=base_graph,
        head_graph=head_graph,
    )
    hotspots = _compute_review_hotspots(
        diff_result=diff_result,
        base_graph=base_graph,
        head_graph=head_graph,
    )
    boundary_shifts = _compute_boundary_shifts(diff_result, comp_to_layer)
    cycle_summary = _build_cycle_and_layer_summary(diff_result, matrix_cells)

    mechanical_cnt = len(diff_result.collapsed_mechanical_modules)
    substantive_cnt = sum(
        1
        for mid in diff_result.changed_module_ids
        if diff_result.module_diffs[mid].change_classification != ChangeClassification.MECHANICAL
        and mid not in diff_result.collapsed_mechanical_modules
    )
    touched_comps = [c for c in diff_result.component_diffs if c.status != ChangeStatus.UNCHANGED]
    upward_cnt = sum(1 for c in matrix_cells if c.is_upward_violation and c.weight_after > 0)
    zero_prec_cnt = sum(1 for c in matrix_cells if c.is_zero_precedent)

    exec_summary = (
        f"Changeset modifies {substantive_cnt} substantive module(s) across "
        f"{len(touched_comps)} structural container(s) "
        f"({mechanical_cnt} mechanical edit(s) collapsed) — "
        f"Fitness Gate: {diff_result.alignment.fitness_gate.value}, "
        f"Verdict: {diff_result.alignment.verdict.value} ({diff_result.alignment.score:.0f}/100)."
    )
    if upward_cnt or zero_prec_cnt:
        exec_summary += (
            f" DSM flags {upward_cnt} upward layer violation cell(s) and "
            f"{zero_prec_cnt} zero-precedent coupling cell(s)."
        )
    elif hotspots:
        exec_summary += (
            f" Top hotspot: `{hotspots[0].relative_path}` (Risk {hotspots[0].risk_score:.0f}/100)."
        )

    return SurfaceLayerMatrixView(
        executive_summary=exec_summary,
        layer_order=layer_order,
        matrix_cells=matrix_cells,
        surface_changes=surface_changes,
        hotspots=hotspots,
        boundary_shifts=boundary_shifts[:MAX_BOUNDARY_SHIFTS],
        cycle_and_layer_summary=cycle_summary,
    )


def build_temporal_sequence_flow_view(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    head_graph: nx.DiGraph,
    base_result: AnalysisResult | None = None,
) -> TemporalSequenceFlowView:
    """
    Build runtime sequence traces (`Actor -> Entrypoint -> Service -> Repository/Contract -> External`),
    symbol-sliced `caller_watchlist` (prioritizing contract-tainted callers), and `remediation_playbook`.
    """
    traces = _compute_temporal_traces(diff_result, head_result, head_graph)
    watchlist = _compute_caller_watchlist(diff_result)
    playbook = _build_remediation_playbook(diff_result)

    added_cnt = sum(1 for m in diff_result.module_diffs.values() if m.status == ChangeStatus.ADDED)
    mod_cnt = sum(
        1
        for m in diff_result.module_diffs.values()
        if m.status == ChangeStatus.MODIFIED
        and m.change_classification != ChangeClassification.MECHANICAL
    )
    rem_cnt = sum(1 for m in diff_result.module_diffs.values() if m.status == ChangeStatus.REMOVED)
    tainted_cnt = sum(1 for ed in diff_result.edge_diffs if ed.tainted_contracts)

    if not diff_result.changed_module_ids:
        flow_summary = "No source modules were added, modified, or removed in this changeset."
    elif not traces and diff_result.collapsed_mechanical_modules:
        flow_summary = (
            f"All {len(diff_result.collapsed_mechanical_modules)} touched module(s) contain purely "
            "mechanical edits (formatting, docstrings, or type-only imports) with zero runtime flow changes."
        )
    else:
        impacted_comps = [
            c.dominant_namespace or c.name
            for c in diff_result.component_diffs
            if c.status != ChangeStatus.UNCHANGED
        ]
        comp_str = ", ".join(impacted_comps[:MAX_SUMMARY_COMPONENTS]) or "core"
        flow_summary = (
            f"Traced {len(traces)} runtime execution path(s) through `{comp_str}` "
            f"(+{added_cnt} added, ~{mod_cnt} behavioral/contract-modified, -{rem_cnt} removed modules; "
            f"{len(watchlist)} upstream caller(s) on watchlist, {tainted_cnt} contract-tainted edge(s))."
        )

    return TemporalSequenceFlowView(
        flow_summary=flow_summary,
        traces=traces,
        caller_watchlist=watchlist,
        remediation_playbook=playbook,
    )
