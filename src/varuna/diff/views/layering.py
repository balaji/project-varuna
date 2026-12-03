"""Deterministic layer-order inference and DSM matrix cell computation."""

from __future__ import annotations

import heapq
from collections.abc import Callable

import networkx as nx

from varuna.diff.views.constants import (
    ADAPTER_NAMESPACES,
    ENTRYPOINT_NAMESPACES,
    SERVICE_NAMESPACES,
    SINK_NAMESPACES,
)
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    ChangeStatus,
    EdgeSemantics,
    MatrixCell,
)

_LayerMeta = dict[str, tuple[bool, bool]]
_PairWeights = dict[tuple[str, str], float]
_PairCounts = dict[tuple[str, str], int]


def _infer_deterministic_layer_order(
    diff_result: ChangesetDiffResult,
) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """
    Map components & modules to canonical layer labels and compute a deterministic top-to-bottom
    topological ordering (index 0 = entrypoints/orchestrators, index N-1 = foundational leaf sinks).
    """
    comp_to_layer, layer_meta = _assign_component_layers(diff_result)
    mod_to_layer = _assign_module_layers(diff_result, comp_to_layer, layer_meta)

    all_layers = sorted(layer_meta.keys())
    if not all_layers:
        return comp_to_layer, mod_to_layer, []

    base_weights, head_clean_weights = _collect_layer_weights(
        diff_result, comp_to_layer, mod_to_layer, layer_meta
    )

    def tier_prior(layer: str) -> int:
        return _tier_prior(layer, layer_meta, base_weights)

    dag = _build_layer_dag(all_layers, base_weights, head_clean_weights, tier_prior)
    ordered = _tier_ordered_topological_sort(dag, all_layers, tier_prior)
    return comp_to_layer, mod_to_layer, ordered


def _assign_component_layers(
    diff_result: ChangesetDiffResult,
) -> tuple[dict[str, str], _LayerMeta]:
    comp_to_layer: dict[str, str] = {}
    layer_meta: _LayerMeta = {}

    ns_counts: dict[str, int] = {}
    for cd in diff_result.component_diffs:
        ns = (cd.dominant_namespace or "").strip()
        if ns:
            ns_counts[ns] = ns_counts.get(ns, 0) + 1

    for cd in diff_result.component_diffs:
        ns = (cd.dominant_namespace or "").strip()
        if ns and ns_counts.get(ns, 0) == 1:
            label = ns
        else:
            label = cd.id.removeprefix("comp_") if cd.id.startswith("comp_") else cd.id
        comp_to_layer[cd.id] = label
        if cd.base_id:
            comp_to_layer[cd.base_id] = label
        prev_ep, prev_sink = layer_meta.get(label, (False, False))
        layer_meta[label] = (
            prev_ep or cd.is_entrypoint_component,
            prev_sink or cd.is_utility_sink_component,
        )
    return comp_to_layer, layer_meta


def _assign_module_layers(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
    layer_meta: _LayerMeta,
) -> dict[str, str]:
    """Map modules to layer labels, updating `layer_meta` in place."""
    mod_to_layer: dict[str, str] = {}
    for mid, md in sorted(diff_result.module_diffs.items()):
        comp_id = md.component_after or md.component_before or ""
        if comp_id and comp_id in comp_to_layer:
            lbl = comp_to_layer[comp_id]
        else:
            lbl = md.directory_namespace or comp_id or "root"
        mod_to_layer[mid] = lbl
        prev_ep, prev_sink = layer_meta.get(lbl, (False, False))
        layer_meta[lbl] = (
            prev_ep or md.is_entrypoint_before or md.is_entrypoint_after,
            prev_sink or (md.is_utility_sink_before and not prev_ep),
        )
    return mod_to_layer


def _collect_layer_weights(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
    mod_to_layer: dict[str, str],
    layer_meta: _LayerMeta,
) -> tuple[_PairWeights, _PairWeights]:
    base_weights: _PairWeights = {}
    head_clean_weights: _PairWeights = {}

    if diff_result.component_edge_diffs:
        for ced in diff_result.component_edge_diffs:
            u = comp_to_layer.get(ced.source, ced.source.removeprefix("comp_"))
            v = comp_to_layer.get(ced.target, ced.target.removeprefix("comp_"))
            if u == v or u not in layer_meta or v not in layer_meta:
                continue
            if ced.weight_before > 0:
                base_weights[(u, v)] = base_weights.get((u, v), 0.0) + ced.weight_before
            is_violation = ced.is_cycle_edge or ced.is_layer_inversion or ced.is_policy_violation
            if ced.weight_after > 0 and not is_violation:
                head_clean_weights[(u, v)] = head_clean_weights.get((u, v), 0.0) + ced.weight_after
    else:
        for ed in diff_result.edge_diffs:
            u = mod_to_layer.get(ed.source, "")
            v = mod_to_layer.get(ed.target, "")
            if not u or not v or u == v:
                continue
            if ed.weight_before > 0:
                base_weights[(u, v)] = base_weights.get((u, v), 0.0) + ed.weight_before
            is_violation = ed.is_cycle_edge or ed.is_layer_inversion or ed.is_policy_violation
            if ed.weight_after > 0 and not is_violation:
                head_clean_weights[(u, v)] = head_clean_weights.get((u, v), 0.0) + ed.weight_after
    return base_weights, head_clean_weights


def _tier_prior(layer: str, layer_meta: _LayerMeta, base_weights: _PairWeights) -> int:
    low = layer.lower().split("/")[-1]
    is_ep, is_sink = layer_meta.get(layer, (False, False))
    base_out = sum(w for (src, _), w in base_weights.items() if src == layer)
    base_in = sum(w for (_, dst), w in base_weights.items() if dst == layer)
    if low in SINK_NAMESPACES or (is_sink and base_out == 0.0 and not is_ep):
        return 3
    if low in ENTRYPOINT_NAMESPACES or (is_ep and base_in == 0.0):
        return 0
    if low in SERVICE_NAMESPACES:
        return 1
    if low in ADAPTER_NAMESPACES:
        return 2
    if is_ep:
        return 0
    if is_sink:
        return 3
    return 1 if base_out >= base_in else 2


def _build_layer_dag(
    all_layers: list[str],
    base_weights: _PairWeights,
    head_clean_weights: _PairWeights,
    tier_prior: Callable[[str], int],
) -> nx.DiGraph:
    dag = nx.DiGraph()
    for lyr in all_layers:
        dag.add_node(lyr)

    # Insert baseline cross-layer edges first, prioritized by downward tier flow then weight
    sorted_base_edges = sorted(
        base_weights.items(),
        key=lambda kv: (
            0 if tier_prior(kv[0][0]) <= tier_prior(kv[0][1]) else 1,
            -kv[1],
            kv[0][0],
            kv[0][1],
        ),
    )
    for (u, v), w in sorted_base_edges:
        if u != v and not nx.has_path(dag, v, u):
            dag.add_edge(u, v, weight=w)

    # Insert clean head-only edges only when they do not invert tier priors or create cycles
    sorted_head_edges = sorted(
        head_clean_weights.items(),
        key=lambda kv: (-kv[1], kv[0][0], kv[0][1]),
    )
    for (u, v), w in sorted_head_edges:
        if (u, v) in base_weights or u == v:
            continue
        if tier_prior(u) > tier_prior(v):
            continue
        if not nx.has_path(dag, v, u):
            dag.add_edge(u, v, weight=w)
    return dag


def _tier_ordered_topological_sort(
    dag: nx.DiGraph,
    all_layers: list[str],
    tier_prior: Callable[[str], int],
) -> list[str]:
    in_deg = {lyr: dag.in_degree(lyr) for lyr in all_layers}
    net_flow = {
        lyr: sum(d["weight"] for _, _, d in dag.out_edges(lyr, data=True))
        - sum(d["weight"] for _, _, d in dag.in_edges(lyr, data=True))
        for lyr in all_layers
    }

    heap: list[tuple[int, float, str]] = []
    for lyr in all_layers:
        if in_deg[lyr] == 0:
            heapq.heappush(heap, (tier_prior(lyr), -net_flow[lyr], lyr))

    ordered: list[str] = []
    while heap:
        _, _, curr = heapq.heappop(heap)
        ordered.append(curr)
        for succ in sorted(dag.successors(curr)):
            in_deg[succ] -= 1
            if in_deg[succ] == 0:
                heapq.heappush(heap, (tier_prior(succ), -net_flow[succ], succ))

    for leftover in all_layers:
        if leftover not in ordered:
            ordered.append(leftover)
    return ordered


def _compute_matrix_cells(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
    mod_to_layer: dict[str, str],
    layer_index: dict[str, int],
) -> list[MatrixCell]:
    explicit_upward_pairs: set[tuple[str, str]] = set()
    weight_before_map, weight_after_map = _component_pair_weights(
        diff_result, comp_to_layer, layer_index, explicit_upward_pairs
    )
    base_edge_counts, added_edge_counts, c4_wb, c4_wa = _module_pair_weights(
        diff_result, mod_to_layer, layer_index, explicit_upward_pairs
    )

    if not weight_before_map and not weight_after_map:
        weight_before_map = c4_wb
        weight_after_map = c4_wa
    else:
        for pair, wa in c4_wa.items():
            if pair not in weight_before_map and pair not in weight_after_map:
                weight_before_map[pair] = c4_wb.get(pair, 0.0)
                weight_after_map[pair] = wa

    zero_prec_violations = {
        (pv.source_namespace, pv.target_namespace)
        for pv in diff_result.alignment.precedent_violations
        if pv.outlier_kind == "ZERO_PRECEDENT_EDGE" and pv.target_namespace
    }

    all_pairs = sorted(
        set(weight_before_map.keys()) | set(weight_after_map.keys()),
        key=lambda p: (layer_index[p[0]], layer_index[p[1]]),
    )

    cells: list[MatrixCell] = []
    for row_layer, col_layer in all_pairs:
        wb = round(weight_before_map.get((row_layer, col_layer), 0.0), 2)
        wa = round(weight_after_map.get((row_layer, col_layer), 0.0), 2)
        if wb == 0.0 and wa == 0.0:
            continue
        row_idx = layer_index[row_layer]
        col_idx = layer_index[col_layer]
        # Only a dependency that still exists in the head can be a violation; a removed
        # back-edge is an improvement. Explicitly flagged pairs (inversion, cycle, policy)
        # count even when the inferred layer order puts them above the diagonal.
        is_upward = wa > 0 and (
            row_idx > col_idx or (row_layer, col_layer) in explicit_upward_pairs
        )
        is_zero_prec = (wb == 0.0 and wa > 0.0) or ((row_layer, col_layer) in zero_prec_violations)

        cells.append(
            MatrixCell(
                row_layer=row_layer,
                col_layer=col_layer,
                weight_before=wb,
                weight_after=wa,
                weight_delta=round(wa - wb, 2),
                base_precedent_edges=base_edge_counts.get((row_layer, col_layer), 0),
                added_edge_count=added_edge_counts.get((row_layer, col_layer), 0),
                is_upward_violation=is_upward,
                is_zero_precedent=is_zero_prec,
            )
        )

    return cells


def _component_pair_weights(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
    layer_index: dict[str, int],
    explicit_upward_pairs: set[tuple[str, str]],
) -> tuple[_PairWeights, _PairWeights]:
    """Aggregate C3 component-edge weights per layer pair; records flagged pairs in place."""
    weight_before_map: _PairWeights = {}
    weight_after_map: _PairWeights = {}
    for ced in diff_result.component_edge_diffs:
        u = comp_to_layer.get(ced.source, ced.source.removeprefix("comp_"))
        v = comp_to_layer.get(ced.target, ced.target.removeprefix("comp_"))
        if u == v or u not in layer_index or v not in layer_index:
            continue
        weight_before_map[(u, v)] = round(weight_before_map.get((u, v), 0.0) + ced.weight_before, 2)
        weight_after_map[(u, v)] = round(weight_after_map.get((u, v), 0.0) + ced.weight_after, 2)
        if (
            ced.is_layer_inversion or ced.is_cycle_edge or ced.is_policy_violation
        ) and ced.weight_after > 0:
            explicit_upward_pairs.add((u, v))
    return weight_before_map, weight_after_map


def _module_pair_weights(
    diff_result: ChangesetDiffResult,
    mod_to_layer: dict[str, str],
    layer_index: dict[str, int],
    explicit_upward_pairs: set[tuple[str, str]],
) -> tuple[_PairCounts, _PairCounts, _PairWeights, _PairWeights]:
    """Aggregate C4 module-edge counts and weights per layer pair; records flagged pairs in place."""
    base_edge_counts: _PairCounts = {}
    added_edge_counts: _PairCounts = {}
    c4_wb: _PairWeights = {}
    c4_wa: _PairWeights = {}

    for ed in diff_result.edge_diffs:
        if ed.semantics == EdgeSemantics.TYPE_ONLY:
            continue
        u = mod_to_layer.get(ed.source, "")
        v = mod_to_layer.get(ed.target, "")
        if not u or not v or u == v or u not in layer_index or v not in layer_index:
            continue
        pair = (u, v)
        if ed.weight_before > 0:
            base_edge_counts[pair] = base_edge_counts.get(pair, 0) + 1
            c4_wb[pair] = round(c4_wb.get(pair, 0.0) + ed.weight_before, 2)
        if ed.weight_after > 0:
            c4_wa[pair] = round(c4_wa.get(pair, 0.0) + ed.weight_after, 2)
        if ed.status == ChangeStatus.ADDED:
            added_edge_counts[pair] = added_edge_counts.get(pair, 0) + 1
        if (
            ed.is_layer_inversion or ed.is_cycle_edge or ed.is_policy_violation
        ) and ed.weight_after > 0:
            explicit_upward_pairs.add(pair)
    return base_edge_counts, added_edge_counts, c4_wb, c4_wa
