"""Deterministic Surface/Layer Matrix and Temporal Sequence Flow architectural views."""

from __future__ import annotations

import heapq

import networkx as nx

from varuna.models.diff_schema import (
    CallerWatchItem,
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    EdgeDiff,
    EdgeSemantics,
    FlowStep,
    MatrixCell,
    ModuleDiff,
    RemediationStep,
    ReviewHotspot,
    SurfaceDiffItem,
    SurfaceLayerMatrixView,
    TemporalFlowTrace,
    TemporalSequenceFlowView,
)
from varuna.models.graph_schema import (
    AnalysisResult,
    CodeNode,
    EntrypointKind,
)

EMBEDDED_RUNTIME_BOUNDARIES: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}

ENTRYPOINT_NAMESPACES: set[str] = {
    "cli",
    "api",
    "routes",
    "controllers",
    "handlers",
    "views",
    "web",
    "cmd",
    "workers",
    "jobs",
    "entrypoints",
}
SERVICE_NAMESPACES: set[str] = {
    "services",
    "service",
    "domain",
    "usecases",
    "workflows",
    "orchestration",
    "diff",
    "emitters",
    "application",
}
ADAPTER_NAMESPACES: set[str] = {
    "repositories",
    "repository",
    "repos",
    "repo",
    "adapters",
    "adapter",
    "clients",
    "gateways",
    "dao",
    "store",
    "db",
    "graph",
    "enrichment",
    "extractors",
    "infra",
}
SINK_NAMESPACES: set[str] = {
    "models",
    "model",
    "schemas",
    "schema",
    "contracts",
    "types",
    "dto",
    "entities",
    "common",
    "shared",
    "utils",
    "config",
    "core",
}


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
        boundary_shifts=boundary_shifts[:10],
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
        comp_str = ", ".join(impacted_comps[:4]) or "core"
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


def _infer_deterministic_layer_order(
    diff_result: ChangesetDiffResult,
) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """
    Map components & modules to canonical layer labels and compute a deterministic top-to-bottom
    topological ordering (index 0 = entrypoints/orchestrators, index N-1 = foundational leaf sinks).
    """
    comp_to_layer: dict[str, str] = {}
    layer_meta: dict[str, tuple[bool, bool]] = {}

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

    all_layers = sorted(layer_meta.keys())
    if not all_layers:
        return comp_to_layer, mod_to_layer, []

    base_weights: dict[tuple[str, str], float] = {}
    head_clean_weights: dict[tuple[str, str], float] = {}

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

    def tier_prior(layer: str) -> int:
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

    return comp_to_layer, mod_to_layer, ordered


def _compute_matrix_cells(
    diff_result: ChangesetDiffResult,
    comp_to_layer: dict[str, str],
    mod_to_layer: dict[str, str],
    layer_index: dict[str, int],
) -> list[MatrixCell]:
    weight_before_map: dict[tuple[str, str], float] = {}
    weight_after_map: dict[tuple[str, str], float] = {}
    explicit_upward_pairs: set[tuple[str, str]] = set()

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

    base_edge_counts: dict[tuple[str, str], int] = {}
    added_edge_counts: dict[tuple[str, str], int] = {}
    c4_wb: dict[tuple[str, str], float] = {}
    c4_wa: dict[tuple[str, str], float] = {}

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
        is_upward = row_idx > col_idx or (
            (row_layer, col_layer) in explicit_upward_pairs and row_idx > col_idx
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


def _compute_surface_changes(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []

    decorator_outliers_by_mod: dict[str, list[str]] = {}
    for pv in diff_result.alignment.precedent_violations:
        if pv.outlier_kind == "PEER_DECORATOR_OUTLIER":
            decorator_outliers_by_mod.setdefault(pv.subject, []).append(pv.description)
            decorator_outliers_by_mod.setdefault(pv.source_namespace, []).append(pv.description)

    tainted_caller_counts: dict[tuple[str, str], int] = {}
    for ed in diff_result.edge_diffs:
        for contract in ed.tainted_contracts:
            key = (ed.target, contract)
            tainted_caller_counts[key] = tainted_caller_counts.get(key, 0) + 1

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if md.change_classification == ChangeClassification.MECHANICAL:
            continue
        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)

        b_routes = {f"{r.method} {r.path}": r for r in (b_node.routes if b_node else [])}
        h_routes = {f"{r.method} {r.path}": r for r in (h_node.routes if h_node else [])}
        head_effects = _downstream_external_effects(head_result, head_graph, mid)
        base_effects = _downstream_external_effects(base_result, base_graph, mid)

        for sig in sorted(set(b_routes.keys()) | set(h_routes.keys())):
            if sig in h_routes and sig not in b_routes:
                r = h_routes[sig]
                guards = _guards_for_symbol(h_node, r.handler_symbol)
                outlier_notes = (
                    decorator_outliers_by_mod.get(sig) or decorator_outliers_by_mod.get(mid) or []
                )
                note_parts = [f"Handler `{r.handler_symbol}`"] if r.handler_symbol else []
                if outlier_notes:
                    note_parts.append(outlier_notes[0])
                items.append(
                    SurfaceDiffItem(
                        kind="HTTP_ROUTE",
                        status=ChangeStatus.ADDED,
                        module_id=mid,
                        symbol=sig,
                        guards_or_decorators=guards,
                        side_effects=head_effects,
                        notes="; ".join(note_parts),
                    )
                )
            elif sig in b_routes and sig not in h_routes:
                r = b_routes[sig]
                items.append(
                    SurfaceDiffItem(
                        kind="HTTP_ROUTE",
                        status=ChangeStatus.REMOVED,
                        module_id=mid,
                        symbol=sig,
                        guards_or_decorators=_guards_for_symbol(b_node, r.handler_symbol),
                        side_effects=base_effects,
                        notes=f"Removed handler `{r.handler_symbol}`" if r.handler_symbol else "",
                    )
                )
            else:
                r_b = b_routes[sig]
                r_h = h_routes[sig]
                g_b = _guards_for_symbol(b_node, r_b.handler_symbol)
                g_h = _guards_for_symbol(h_node, r_h.handler_symbol)
                if g_b != g_h or head_effects != base_effects or md.status == ChangeStatus.MODIFIED:
                    note = "Guards/decorators updated" if g_b != g_h else "Handler module modified"
                    items.append(
                        SurfaceDiffItem(
                            kind="HTTP_ROUTE",
                            status=ChangeStatus.MODIFIED,
                            module_id=mid,
                            symbol=sig,
                            guards_or_decorators=g_h,
                            side_effects=head_effects,
                            notes=note,
                        )
                    )

        # CLI commands and background workers
        b_eps = {
            (ep.kind, ep.name): ep
            for ep in (b_node.entrypoints if b_node else [])
            if ep.kind in (EntrypointKind.CLI_COMMAND, EntrypointKind.BACKGROUND_WORKER)
        }
        h_eps = {
            (ep.kind, ep.name): ep
            for ep in (h_node.entrypoints if h_node else [])
            if ep.kind in (EntrypointKind.CLI_COMMAND, EntrypointKind.BACKGROUND_WORKER)
        }
        for ep_key in sorted(
            set(b_eps.keys()) | set(h_eps.keys()), key=lambda k: (k[0].value, k[1])
        ):
            ep_kind, ep_name = ep_key
            surface_kind = (
                "CLI_COMMAND" if ep_kind == EntrypointKind.CLI_COMMAND else "BACKGROUND_WORKER"
            )
            if ep_key in h_eps and ep_key not in b_eps:
                ep = h_eps[ep_key]
                items.append(
                    SurfaceDiffItem(
                        kind=surface_kind,
                        status=ChangeStatus.ADDED,
                        module_id=mid,
                        symbol=ep_name,
                        guards_or_decorators=_guards_for_symbol(h_node, ep_name),
                        side_effects=head_effects,
                        notes=ep.detail,
                    )
                )
            elif ep_key in b_eps and ep_key not in h_eps:
                ep = b_eps[ep_key]
                items.append(
                    SurfaceDiffItem(
                        kind=surface_kind,
                        status=ChangeStatus.REMOVED,
                        module_id=mid,
                        symbol=ep_name,
                        guards_or_decorators=_guards_for_symbol(b_node, ep_name),
                        side_effects=base_effects,
                        notes=ep.detail,
                    )
                )

        # Mutated CONTRACT_SCHEMA items
        contracts = list(md.mutated_contracts)
        if not contracts and b_node and h_node:
            for cls_name in sorted(
                set(b_node.class_fields.keys()) | set(h_node.class_fields.keys())
            ):
                if b_node.class_fields.get(cls_name) != h_node.class_fields.get(cls_name):
                    contracts.append(cls_name)

        seen_contracts: set[str] = set()
        for contract_sym in contracts:
            if contract_sym in seen_contracts:
                continue
            seen_contracts.add(contract_sym)
            if contract_sym in md.added_classes or contract_sym in md.added_functions:
                c_status = ChangeStatus.ADDED
            elif contract_sym in md.removed_classes or contract_sym in md.removed_functions:
                c_status = ChangeStatus.REMOVED
            else:
                c_status = ChangeStatus.MODIFIED

            field_note = _describe_contract_delta(b_node, h_node, contract_sym)
            tainted_n = tainted_caller_counts.get((mid, contract_sym), 0)
            if tainted_n:
                suffix = f"{tainted_n} caller edge(s) tainted"
                field_note = f"{field_note}; {suffix}" if field_note else suffix

            items.append(
                SurfaceDiffItem(
                    kind="CONTRACT_SCHEMA",
                    status=c_status,
                    module_id=mid,
                    symbol=contract_sym,
                    guards_or_decorators=_guards_for_symbol(h_node or b_node, contract_sym),
                    side_effects=head_effects,
                    notes=field_note,
                )
            )

    # External boundaries newly added or newly referenced
    for bid, b_diff in sorted(diff_result.boundary_diffs.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        hb = head_result.external_boundaries.get(bid)
        bb = base_result.external_boundaries.get(bid)
        if b_diff.status == ChangeStatus.ADDED and hb:
            ref_mod = hb.referenced_by_modules[0] if hb.referenced_by_modules else "external"
            items.append(
                SurfaceDiffItem(
                    kind="EXTERNAL_SIDE_EFFECT",
                    status=ChangeStatus.ADDED,
                    module_id=ref_mod,
                    symbol=b_diff.name,
                    side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                    notes=b_diff.description,
                )
            )
        elif b_diff.status == ChangeStatus.REMOVED and bb:
            ref_mod = bb.referenced_by_modules[0] if bb.referenced_by_modules else "external"
            items.append(
                SurfaceDiffItem(
                    kind="EXTERNAL_SIDE_EFFECT",
                    status=ChangeStatus.REMOVED,
                    module_id=ref_mod,
                    symbol=b_diff.name,
                    side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                    notes="External dependency removed",
                )
            )
        elif hb and bb:
            new_mods = sorted(set(hb.referenced_by_modules) - set(bb.referenced_by_modules))
            if new_mods or b_diff.newly_referencing_components:
                ref_mod = (
                    new_mods[0]
                    if new_mods
                    else (hb.referenced_by_modules[0] if hb.referenced_by_modules else "external")
                )
                comps_note = ", ".join(b_diff.newly_referencing_components or new_mods[:3])
                items.append(
                    SurfaceDiffItem(
                        kind="EXTERNAL_SIDE_EFFECT",
                        status=ChangeStatus.MODIFIED,
                        module_id=ref_mod,
                        symbol=b_diff.name,
                        side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                        notes=f"Newly referenced by `{comps_note}`",
                    )
                )

    return items


def _compute_review_hotspots(
    diff_result: ChangesetDiffResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> list[ReviewHotspot]:
    violation_modules: dict[str, str] = {}
    for item in diff_result.alignment.ledger:
        if item.points_delta < 0:
            for m in (item.source, item.target):
                if m and m in diff_result.module_diffs:
                    prev = violation_modules.get(m, "")
                    if prev != "CRITICAL":
                        violation_modules[m] = item.severity

    precedent_namespaces: set[str] = {
        pv.source_namespace for pv in diff_result.alignment.precedent_violations
    }
    precedent_subjects: set[str] = {
        pv.subject for pv in diff_result.alignment.precedent_violations if pv.subject
    }

    cross_comp_touched_sources: dict[str, list[str]] = {}
    for ed in diff_result.edge_diffs:
        if ed.status == ChangeStatus.ADDED and ed.is_cross_component:
            dst_md = diff_result.module_diffs.get(ed.target)
            dst_comp = dst_md.component_after if dst_md else ed.target
            if dst_comp:
                cross_comp_touched_sources.setdefault(ed.source, [])
                if dst_comp not in cross_comp_touched_sources[ed.source]:
                    cross_comp_touched_sources[ed.source].append(dst_comp)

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

        clamped_score = round(min(100.0, score), 1)
        focus_syms = (
            [f"~contract {c}" for c in md.mutated_contracts[:2]]
            + [f"+class {c}" for c in md.added_classes[:2] if c not in md.mutated_contracts]
            + [f"-class {c}" for c in md.removed_classes[:2]]
            + [f"+fn {f}" for f in md.added_functions[:3]]
            + [f"-fn {f}" for f in md.removed_functions[:2]]
            + [f"+route {r}" for r in md.added_routes[:2]]
        )[:5]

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
            focus_symbols=focus_syms,
        )
        candidates.append((clamped_score, mid, hotspot))

    candidates.sort(key=lambda item: (-item[0], item[1]))
    top_hotspots: list[ReviewHotspot] = []
    for idx, (_, _, hs) in enumerate(candidates[:8], start=1):
        hs.rank = idx
        top_hotspots.append(hs)
    return top_hotspots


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
        pairs = ", ".join(f"`{c.row_layer} -> {c.col_layer}`" for c in upward_cells[:3])
        return (
            f"ALERT: {len(upward_cells)} lower-triangle upward dependency violation(s) ({pairs})."
        )
    if diff_result.alignment.precedent_violations or zero_prec_cells:
        return (
            f"DAG intact, but {len(diff_result.alignment.precedent_violations)} statistical precedent "
            f"violation(s) and {len(zero_prec_cells)} zero-precedent coupling cell(s) detected."
        )
    return "DAG hierarchy intact: zero new cycles, zero upward layer inversions, and zero precedent violations."


def _compute_temporal_traces(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    head_graph: nx.DiGraph,
) -> list[TemporalFlowTrace]:
    entrypoints = sorted(head_result.topological_entrypoints)
    if not entrypoints:
        entrypoints = sorted(
            mid
            for mid, n in head_result.nodes.items()
            if n.routes or n.entrypoints or n.in_degree == 0
        )

    sink_ids = set(head_result.utility_sinks)
    mechanical_set = set(diff_result.collapsed_mechanical_modules)

    edge_diff_by_pair: dict[tuple[str, str], list[EdgeDiff]] = {}
    for ed in diff_result.edge_diffs:
        if ed.status != ChangeStatus.REMOVED and ed.semantics != EdgeSemantics.TYPE_ONLY:
            edge_diff_by_pair.setdefault((ed.source, ed.target), []).append(ed)

    prec_violation_ns_pairs = {
        (pv.source_namespace, pv.target_namespace)
        for pv in diff_result.alignment.precedent_violations
        if pv.outlier_kind == "ZERO_PRECEDENT_EDGE" and pv.target_namespace
    }
    prec_violation_subjects = {
        pv.subject for pv in diff_result.alignment.precedent_violations if pv.subject
    }

    active_targets = [
        mid
        for mid in diff_result.changed_module_ids
        if diff_result.module_diffs[mid].status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
        and diff_result.module_diffs[mid].change_classification != ChangeClassification.MECHANICAL
        and mid not in mechanical_set
        and mid in head_graph
    ]

    # Prioritize entrypoints, contract-mutating, and boundary-shifting modules first
    active_targets.sort(
        key=lambda mid: (
            0
            if diff_result.module_diffs[mid].is_entrypoint_after
            else 1
            if diff_result.module_diffs[mid].change_classification
            in (ChangeClassification.BOUNDARY_SHIFTING, ChangeClassification.CONTRACT_MUTATING)
            else 2,
            mid,
        )
    )

    traces: list[TemporalFlowTrace] = []
    seen_chains: set[tuple[str, ...]] = set()

    for target_mid in active_targets:
        best_prefix: list[str] | None = None
        for ep_id in entrypoints:
            if ep_id not in head_graph:
                continue
            if ep_id == target_mid:
                best_prefix = [ep_id]
                break
            if nx.has_path(head_graph, ep_id, target_mid):
                path = list(nx.shortest_path(head_graph, ep_id, target_mid))
                if best_prefix is None or len(path) < len(best_prefix):
                    best_prefix = path

        if best_prefix is None:
            best_prefix = [target_mid]

        chain = list(best_prefix)
        visited = set(chain)
        curr = target_mid

        for _ in range(3):
            succs = [s for s in sorted(head_graph.successors(curr)) if s not in visited]
            if not succs:
                break
            succs.sort(
                key=lambda s: (
                    0
                    if diff_result.module_diffs.get(
                        s, ModuleDiff(id=s, name=s, relative_path=s)
                    ).status
                    in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
                    else 1
                    if _has_non_embedded_external_boundary(head_result, s)
                    else 2
                    if s in sink_ids
                    else 3,
                    s,
                )
            )
            nxt = succs[0]
            chain.append(nxt)
            visited.add(nxt)
            curr = nxt
            if curr in sink_ids and len(chain) >= 3:
                break

        canon = tuple(chain)
        if canon in seen_chains:
            continue
        seen_chains.add(canon)

        first_node = head_result.nodes.get(chain[0])
        actor_label, trigger_label = _actor_and_trigger_for_node(first_node, chain[0])

        steps: list[FlowStep] = [
            FlowStep(
                step_index=1,
                lifeline_id="actor",
                lifeline_label=actor_label,
                lifeline_role="actor",
                action_label=trigger_label,
                status=ChangeStatus.UNCHANGED,
                is_stub_or_violation=False,
            )
        ]

        touched_in_trace: list[str] = []
        last_contract = ""
        ext_boundary_info: tuple[str, str, str, ChangeStatus] | None = None

        for idx, mod_id in enumerate(chain):
            md = diff_result.module_diffs.get(mod_id)
            node = head_result.nodes.get(mod_id)
            role = _infer_lifeline_role(node, md, is_first=(idx == 0), head_result=head_result)
            short_name = md.name if md else mod_id.split(".")[-1]
            ns = md.directory_namespace if md else ""
            lifeline_label = f"{short_name} ({ns})" if ns and ns != "root" else short_name

            prev_id = chain[idx - 1] if idx > 0 else ""
            pair_edges = edge_diff_by_pair.get((prev_id, mod_id), []) if prev_id else []

            action_label = _step_action_label(
                node, md, pair_edges, is_first=(idx == 0), trigger=trigger_label
            )
            contract_payload = _step_contract_payload(node, md, pair_edges)
            if contract_payload:
                last_contract = contract_payload

            ext_match = _primary_external_boundary(diff_result, head_result, mod_id)
            side_effect_str = ext_match[1] if ext_match else ""
            if ext_match is not None:
                ext_boundary_info = ext_match

            edge_violation = any(
                ed.is_cycle_edge
                or ed.is_layer_inversion
                or ed.is_policy_violation
                or ed.is_cross_boundary_drift
                for ed in pair_edges
            )
            prev_md = diff_result.module_diffs.get(prev_id) if prev_id else None
            prec_violation = bool(
                (
                    prev_md
                    and md
                    and (prev_md.directory_namespace, md.directory_namespace)
                    in prec_violation_ns_pairs
                )
                or mod_id in prec_violation_subjects
                or trigger_label in prec_violation_subjects
            )
            has_stub = bool(
                md
                and md.stub_functions
                and (
                    md.status == ChangeStatus.ADDED
                    or any(sf in action_label for sf in md.stub_functions)
                    or set(md.added_functions) & set(md.stub_functions)
                )
            )

            step_status = md.status if md else ChangeStatus.UNCHANGED
            if md and md.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED):
                touched_in_trace.append(mod_id)

            steps.append(
                FlowStep(
                    step_index=len(steps) + 1,
                    lifeline_id=mod_id,
                    lifeline_label=lifeline_label,
                    lifeline_role=role,
                    action_label=action_label,
                    contract_payload=contract_payload,
                    side_effect=side_effect_str,
                    status=step_status,
                    is_stub_or_violation=bool(edge_violation or prec_violation or has_stub),
                )
            )

        terminal_boundary = ""
        if ext_boundary_info is not None:
            b_id, b_name, b_tech, b_status = ext_boundary_info
            terminal_boundary = b_name
            steps.append(
                FlowStep(
                    step_index=len(steps) + 1,
                    lifeline_id=b_id,
                    lifeline_label=b_name,
                    lifeline_role="external",
                    action_label=f"{b_tech or 'External I/O'}",
                    contract_payload=last_contract,
                    side_effect=f"{b_name} ({b_tech})" if b_tech else b_name,
                    status=b_status,
                    is_stub_or_violation=False,
                )
            )
        else:
            last_node = head_result.nodes.get(chain[-1])
            if last_node and last_node.is_utility_sink:
                terminal_boundary = f"Contract Sink ({last_node.name})"

        target_name = diff_result.module_diffs[target_mid].name
        traces.append(
            TemporalFlowTrace(
                title=f"Sequence through `{target_name}`",
                trigger_label=trigger_label,
                steps=steps,
                touched_modules=touched_in_trace,
                terminal_boundary=terminal_boundary,
            )
        )
        if len(traces) >= 6:
            break

    return traces


def _compute_caller_watchlist(diff_result: ChangesetDiffResult) -> list[CallerWatchItem]:
    scored_items: list[tuple[int, str, str, CallerWatchItem]] = []
    seen: set[tuple[str, str]] = set()

    for ed in diff_result.edge_diffs:
        if ed.status == ChangeStatus.REMOVED or ed.semantics == EdgeSemantics.TYPE_ONLY:
            continue
        caller_md = diff_result.module_diffs.get(ed.source)
        target_md = diff_result.module_diffs.get(ed.target)
        if not caller_md or not target_md:
            continue
        if target_md.change_classification == ChangeClassification.MECHANICAL:
            continue

        is_untouched_caller = caller_md.status in (
            ChangeStatus.BLAST_CALLER,
            ChangeStatus.UNCHANGED,
        )
        has_taint = bool(ed.tainted_contracts)
        is_target_changed = target_md.status in (ChangeStatus.MODIFIED, ChangeStatus.REMOVED)

        if not (
            (is_untouched_caller and is_target_changed)
            or (has_taint and caller_md.status != ChangeStatus.REMOVED)
        ):
            continue

        pair = (ed.source, ed.target)
        if pair in seen:
            continue
        seen.add(pair)

        coupled = list(ed.tainted_contracts) + [
            s for s in ed.symbols if s not in ed.tainted_contracts
        ]
        syms = coupled[:4]

        if ed.tainted_contracts:
            priority = 0
            contracts_str = ", ".join(ed.tainted_contracts[:3])
            advice = (
                f"CONTRACT TAINT: `{caller_md.relative_path}` consumes mutated contract "
                f"`{contracts_str}` from `{target_md.name}`; verify field and signature compatibility."
            )
        elif target_md.status == ChangeStatus.REMOVED:
            priority = 1
            advice = (
                f"URGENT: `{caller_md.relative_path}` still references removed module "
                f"`{target_md.relative_path}`."
            )
        elif target_md.removed_functions or target_md.removed_classes:
            priority = 2
            removed_list = ", ".join((target_md.removed_classes + target_md.removed_functions)[:3])
            advice = (
                f"Verify `{caller_md.name}` is not broken by removed symbols "
                f"({removed_list}) in `{target_md.name}`."
            )
        else:
            priority = 3
            sym_hint = f" (`{', '.join(syms)}`)" if syms else ""
            advice = (
                f"Caller `{caller_md.name}` depends on modified `{target_md.name}`{sym_hint}; "
                "verify runtime behavioral compatibility."
            )

        scored_items.append(
            (
                priority,
                caller_md.relative_path,
                target_md.relative_path,
                CallerWatchItem(
                    caller_module=ed.source,
                    caller_path=caller_md.relative_path,
                    caller_component=caller_md.component_after or caller_md.component_before or "",
                    modified_target=ed.target,
                    coupled_symbols=syms,
                    advice=advice,
                ),
            )
        )

    scored_items.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in scored_items[:10]]


def _build_remediation_playbook(diff_result: ChangesetDiffResult) -> list[RemediationStep]:
    playbook: list[RemediationStep] = []
    seen_keys: set[tuple[str, str]] = set()

    for item in diff_result.alignment.ledger:
        if item.points_delta >= 0:
            continue
        affected = [x for x in (item.source, item.target) if x]
        key = (item.rule_id, ",".join(affected))
        seen_keys.add(key)

        if item.rule_id in ("NEW_C3_CYCLE", "NEW_C4_CYCLE"):
            steps = [
                f"Inspect the newly added import/call between `{item.source}` and `{item.target}`.",
                "Extract shared contracts, DTOs, or constants into a foundational leaf module (e.g., `models`).",
                "Re-run `varuna diff .` to confirm the back-edge disappears and the dependency graph returns to a DAG.",
            ]
        elif item.rule_id in (
            "SINK_CONTAMINATION",
            "UPWARD_LAYER_INVERSION",
            "POLICY_LAYER_VIOLATION",
        ):
            steps = [
                f"Remove the upward dependency from `{item.source}` to `{item.target}`.",
                item.remediation
                or "Pass required behavior downward via parameters, protocols, or dependency injection.",
                "Re-run `varuna diff .` to verify lower-triangle DSM violations clear.",
            ]
        elif item.rule_id == "UNWIRED_NEW_MODULE":
            steps = [
                f"Import and invoke `{item.source}` from its owning orchestrator, service, or CLI command.",
                "Or attach the missing HTTP route / CLI / background worker decorator if it is a public entrypoint.",
            ]
        else:
            steps = [
                item.remediation
                or "Refactor cross-boundary coupling so calls route through the owning layer interface.",
                "Re-run `varuna diff .` to verify alignment score and fitness gate recovery.",
            ]

        playbook.append(
            RemediationStep(
                rule_id=item.rule_id,
                severity=item.severity,
                title=item.title,
                affected_elements=affected,
                steps=steps,
            )
        )

    for pv in diff_result.alignment.precedent_violations:
        affected = [x for x in (pv.source_namespace, pv.target_namespace, pv.subject) if x]
        dedup_key = (pv.outlier_kind, ",".join(affected[:2]))
        if any(
            p.rule_id == pv.outlier_kind and set(affected[:2]).issubset(set(p.affected_elements))
            for p in playbook
        ):
            continue
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        if pv.outlier_kind == "ZERO_PRECEDENT_EDGE":
            sev = "HIGH"
            title = (
                f"Zero-Precedent Layer Shortcut (`{pv.source_namespace} -> {pv.target_namespace}`)"
            )
            steps = [
                pv.remediation
                or f"Route `{pv.source_namespace}` calls through the established intermediate service layer instead of calling `{pv.target_namespace}` directly.",
                "Re-run `varuna diff .` to confirm the zero-precedent DSM cell is eliminated.",
            ]
        elif pv.outlier_kind == "PEER_DECORATOR_OUTLIER":
            sev = "HIGH"
            title = f"Missing Peer Guard/Decorator on `{pv.subject or pv.source_namespace}`"
            steps = [
                pv.remediation
                or f"Attach the standard guard/authentication decorator used by peer handlers in `{pv.source_namespace}`.",
                "Verify route security/middleware parity with peer endpoints and re-run `varuna diff .`.",
            ]
        else:
            sev = "MEDIUM"
            title = f"Statistical Precedent Outlier ({pv.outlier_kind})"
            steps = [
                pv.remediation or pv.description,
                "Re-run `varuna diff .` to confirm fitness gate passes.",
            ]

        playbook.append(
            RemediationStep(
                rule_id=pv.outlier_kind,
                severity=sev,
                title=title,
                affected_elements=affected,
                steps=steps,
            )
        )

    return playbook


def _guards_for_symbol(node: CodeNode | None, symbol: str) -> list[str]:
    if node is None:
        return []
    guards: list[str] = []
    if symbol and symbol in node.symbol_decorators:
        guards.extend(node.symbol_decorators[symbol])
    elif not symbol:
        for decs in node.symbol_decorators.values():
            for d in decs:
                if d not in guards:
                    guards.append(d)
    for di in node.di_dependencies:
        tag = f"Depends({di})" if not di.startswith(("Depends(", "@")) else di
        if tag not in guards:
            guards.append(tag)
    return guards[:6]


def _downstream_external_effects(
    result: AnalysisResult,
    graph: nx.DiGraph,
    mod_id: str,
) -> list[str]:
    reachable = {mod_id}
    if mod_id in graph:
        frontier = {mod_id}
        for _ in range(2):
            nxt: set[str] = set()
            for cur in frontier:
                if cur in graph:
                    nxt.update(graph.successors(cur))
            nxt -= reachable
            reachable |= nxt
            frontier = nxt

    effects: list[str] = []
    for bid, b in sorted(result.external_boundaries.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if reachable & set(b.referenced_by_modules):
            label = f"{b.name} ({b.technology})" if b.technology else b.name
            if label not in effects:
                effects.append(label)
    return effects[:4]


def _describe_contract_delta(
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    contract_sym: str,
) -> str:
    b_fields = set(b_node.class_fields.get(contract_sym, [])) if b_node else set()
    h_fields = set(h_node.class_fields.get(contract_sym, [])) if h_node else set()
    added_f = sorted(h_fields - b_fields)
    removed_f = sorted(b_fields - h_fields)
    parts: list[str] = []
    if added_f:
        parts.append(f"+fields: {', '.join(added_f[:3])}")
    if removed_f:
        parts.append(f"-fields: {', '.join(removed_f[:3])}")
    return "; ".join(parts)


def _has_non_embedded_external_boundary(result: AnalysisResult, mod_id: str) -> bool:
    for bid, b in result.external_boundaries.items():
        if bid not in EMBEDDED_RUNTIME_BOUNDARIES and mod_id in b.referenced_by_modules:
            return True
    return False


def _primary_external_boundary(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    mod_id: str,
) -> tuple[str, str, str, ChangeStatus] | None:
    for bid, b in sorted(head_result.external_boundaries.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if mod_id in b.referenced_by_modules:
            b_diff = diff_result.boundary_diffs.get(bid)
            st = b_diff.status if b_diff else ChangeStatus.UNCHANGED
            return bid, b.name, b.technology, st
    return None


def _actor_and_trigger_for_node(node: CodeNode | None, mod_id: str) -> tuple[str, str]:
    if node is None:
        return "Caller", mod_id.split(".")[-1]
    if node.routes:
        r = node.routes[0]
        return "HTTP Client", f"{r.method} {r.path}"
    for ep in node.entrypoints:
        if ep.kind == EntrypointKind.CLI_COMMAND:
            return "CLI Invoker", f"CLI {ep.name}"
        if ep.kind == EntrypointKind.BACKGROUND_WORKER:
            return "Worker Scheduler", f"Job {ep.name}"
    if node.entrypoints:
        return "System Trigger", node.entrypoints[0].name
    if node.functions:
        return "Upstream Caller", f"{node.functions[0]}()"
    return "Upstream Caller", node.name


def _infer_lifeline_role(
    node: CodeNode | None,
    md: ModuleDiff | None,
    is_first: bool,
    head_result: AnalysisResult,
) -> str:
    ns = (md.directory_namespace if md else node.directory_namespace if node else "").lower()
    name = (md.name if md else node.name if node else "").lower()
    mod_id = md.id if md else node.id if node else ""

    if is_first and (
        (node and (node.routes or node.entrypoints or node.is_topological_entrypoint))
        or ns in ENTRYPOINT_NAMESPACES
    ):
        return "entrypoint"
    if (
        (node and node.is_utility_sink)
        or ns in SINK_NAMESPACES
        or "schema" in name
        or "model" in name
    ):
        return "contract"
    if (
        ns in ADAPTER_NAMESPACES
        or any(
            tok in name
            for tok in (
                "repo",
                "store",
                "adapter",
                "client",
                "gateway",
                "dao",
                "extractor",
                "emitter",
            )
        )
        or (mod_id and _has_non_embedded_external_boundary(head_result, mod_id))
    ):
        return "repository"
    if is_first:
        return "entrypoint"
    return "service"


def _step_action_label(
    node: CodeNode | None,
    md: ModuleDiff | None,
    pair_edges: list[EdgeDiff],
    is_first: bool,
    trigger: str,
) -> str:
    if is_first:
        if node and node.routes and node.routes[0].handler_symbol:
            return f"{trigger} -> {node.routes[0].handler_symbol}()"
        if md and md.added_functions:
            return f"{md.added_functions[0]}()"
        if node and node.functions:
            return f"{node.functions[0]}()"
        return trigger

    call_syms: list[str] = []
    other_syms: list[str] = []
    for ed in pair_edges:
        for sym in ed.symbols:
            short = sym.split(".")[-1]
            if ed.semantics in (EdgeSemantics.RUNTIME_CALL, EdgeSemantics.DI_OR_FRAMEWORK):
                if short not in call_syms:
                    call_syms.append(short)
            elif short not in other_syms:
                other_syms.append(short)

    if call_syms:
        fn = call_syms[0]
        return fn if fn.endswith(")") else f"{fn}()"
    if md and md.added_functions:
        return f"{md.added_functions[0]}()"
    if other_syms:
        return f"use {other_syms[0]}"
    return f"call {md.name if md else 'module'}"


def _step_contract_payload(
    node: CodeNode | None,
    md: ModuleDiff | None,
    pair_edges: list[EdgeDiff],
) -> str:
    for ed in pair_edges:
        if ed.tainted_contracts:
            return ", ".join(ed.tainted_contracts[:2])
    if md and md.mutated_contracts:
        return ", ".join(md.mutated_contracts[:2])
    for ed in pair_edges:
        pascal = [
            s.split(".")[-1]
            for s in ed.symbols
            if s.split(".")[-1][:1].isupper() and not s.split(".")[-1].isupper()
        ]
        if pascal:
            return ", ".join(pascal[:2])
    if node and node.classes:
        return node.classes[0]
    return ""
