"""Deterministic before/after graph delta engine, fixed structural C3 containers, contract tainting, and blast-radius scoping."""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import networkx as nx

from varuna.diff.alignment import evaluate_architectural_alignment, load_varuna_policy
from varuna.diff.git_loader import materialize_git_snapshot, resolve_changeset_refs
from varuna.graph.builder import GraphBuilder
from varuna.models.diff_schema import (
    BoundaryDiff,
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    EdgeSemantics,
    FileDiffRecord,
    GoalEvaluation,
    GraphSnapshotSummary,
    ModuleDiff,
    SurfaceLayerMatrixView,
    TemporalSequenceFlowView,
)
from varuna.models.graph_schema import (
    AnalysisResult,
    C3Component,
    CodeNode,
    DependencyEdge,
    EdgeKind,
    EntrypointInfo,
    ExternalBoundary,
    RouteEndpoint,
)

logger = logging.getLogger(__name__)


def build_snapshot_analysis(
    snapshot_root: Path,
    project_name: str,
    openapi_path: Path | None = None,
    resolution: float = 1.0,
    include_tests: bool = False,
    enrich_fn: Callable[[list[C3Component], dict[str, CodeNode]], None] | None = None,
) -> tuple[AnalysisResult, nx.DiGraph]:
    """
    Run deterministic Stage 1-4 Varuna graph analysis on a materialized directory snapshot,
    preserving Louvain modularity/drift diagnostics while grouping diff C3 containers by
    deterministic physical `directory_namespace` (`comp_<ns>`).
    """
    resolved_openapi: Path | None = None
    if openapi_path:
        candidate = snapshot_root / openapi_path if not openapi_path.is_absolute() else openapi_path
        if candidate.is_file():
            resolved_openapi = candidate

    builder = GraphBuilder(
        repo_root=snapshot_root,
        openapi_path=resolved_openapi,
        include_tests=include_tests,
    )
    (
        graph,
        nodes,
        edges,
        external_boundaries,
        unmatched_routes,
        utility_sinks,
        topological_entrypoints,
        _louvain_components,
        modularity_score,
        alignment_score,
        drift_issues,
    ) = builder.analyze_graph(resolution=resolution)

    components = _build_structural_c3_components(
        graph=graph,
        nodes=nodes,
        external_boundaries=external_boundaries,
        utility_sinks=utility_sinks,
    )

    if enrich_fn is not None:
        enrich_fn(components, nodes)

    languages_detected = sorted(
        {n.language for n in nodes.values()},
        key=lambda lang: lang.value,
    )

    return (
        AnalysisResult(
            project_name=project_name,
            root_path=str(snapshot_root),
            languages_detected=languages_detected,
            nodes=nodes,
            edges=edges,
            external_boundaries=external_boundaries,
            utility_sinks=utility_sinks,
            topological_entrypoints=topological_entrypoints,
            components=components,
            unmatched_openapi_routes=unmatched_routes,
            modularity_score=modularity_score,
            namespace_alignment_score=alignment_score,
            drift_issues=drift_issues,
        ),
        graph,
    )


def _build_structural_c3_components(
    graph: nx.DiGraph,
    nodes: dict[str, CodeNode],
    external_boundaries: dict[str, ExternalBoundary],
    utility_sinks: list[str],
) -> list[C3Component]:
    """
    Construct fixed deterministic structural C3 containers grouped strictly by
    `CodeNode.directory_namespace` (`comp_<ns>`) so containers never vanish or merge
    when cross-folder dependencies are introduced.
    """
    sink_set = set(utility_sinks)
    by_ns: dict[str, list[str]] = {}
    for nid in sorted(nodes.keys()):
        ns = nodes[nid].directory_namespace or "root"
        by_ns.setdefault(ns, []).append(nid)

    for boundary in external_boundaries.values():
        boundary.referenced_by_components.clear()

    raw_components: list[C3Component] = []
    node_to_comp_id: dict[str, str] = {}
    used_ids: set[str] = set()

    for idx, (ns, member_ids) in enumerate(sorted(by_ns.items())):
        clean_ns = re.sub(r"[^a-z0-9_]+", "_", ns.lower()).strip("_") or "root"
        comp_id = f"comp_{clean_ns}"
        if comp_id in used_ids:
            comp_id = f"comp_{clean_ns}_{idx}"
        used_ids.add(comp_id)

        for nid in member_ids:
            nodes[nid].community_id = comp_id
            node_to_comp_id[nid] = comp_id

        langs = Counter(nodes[nid].language.value for nid in member_ids)
        top_lang = langs.most_common(1)[0][0].title() if langs else "Python"

        routes: list[RouteEndpoint] = []
        entrypoints: list[EntrypointInfo] = []
        used_sinks: set[str] = set()
        internal_edges = 0
        total_edges = 0
        member_set = set(member_ids)

        for nid in member_ids:
            n_obj = nodes[nid]
            routes.extend(n_obj.routes)
            entrypoints.extend(n_obj.entrypoints)
            for _, dst_id in graph.out_edges(nid):
                if dst_id in sink_set and dst_id not in member_set:
                    used_sinks.add(dst_id)
                else:
                    total_edges += 1
                    if dst_id in member_set:
                        internal_edges += 1

        cohesion = round(internal_edges / float(total_edges), 3) if total_edges > 0 else 1.0
        is_entry = any(
            nodes[nid].is_topological_entrypoint or bool(nodes[nid].routes) for nid in member_ids
        )

        raw_components.append(
            C3Component(
                id=comp_id,
                name=ns.replace("_", " ").title(),
                technology=top_lang,
                community_index=idx,
                node_ids=member_ids,
                directory_namespaces=[ns],
                dominant_namespace=ns,
                exposed_routes=routes,
                entrypoints=entrypoints,
                utility_sink_ids=sorted(used_sinks),
                internal_cohesion=cohesion,
                is_entrypoint_component=is_entry,
            )
        )

    # Sort entrypoint containers first, domain containers middle, pure utility-sink containers last
    def _comp_order_key(comp: C3Component) -> tuple[int, str]:
        all_sinks = bool(comp.node_ids) and all(nodes[m].is_utility_sink for m in comp.node_ids)
        if comp.is_entrypoint_component and not all_sinks:
            tier = 0
        elif all_sinks:
            tier = 2
        else:
            tier = 1
        return (tier, comp.id)

    components = sorted(raw_components, key=_comp_order_key)
    for idx, comp in enumerate(components):
        comp.community_index = idx
        outbound_weights: dict[str, float] = {}
        for src_id in comp.node_ids:
            for _, dst_id, edge_data in graph.out_edges(src_id, data=True):
                dst_comp_id = node_to_comp_id.get(dst_id)
                if dst_comp_id and dst_comp_id != comp.id:
                    w = float(edge_data.get("weight", 1.0))
                    outbound_weights[dst_comp_id] = round(
                        outbound_weights.get(dst_comp_id, 0.0) + w, 2
                    )
        comp.outbound_component_deps = outbound_weights

        for b_id, boundary in sorted(external_boundaries.items()):
            if any(nid in boundary.referenced_by_modules for nid in comp.node_ids):
                if b_id not in comp.external_boundary_ids:
                    comp.external_boundary_ids.append(b_id)
                if comp.id not in boundary.referenced_by_components:
                    boundary.referenced_by_components.append(comp.id)

    return components


def compute_changeset_diff(
    repo_root: Path,
    ref_spec: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
    commit: str | None = None,
    pr: str | None = None,
    openapi_path: Path | None = None,
    policy_path: Path | None = None,
    resolution: float = 1.0,
    include_tests: bool = False,
    enrich_fn: Callable[[list[C3Component], dict[str, CodeNode]], None] | None = None,
) -> tuple[ChangesetDiffResult, AnalysisResult, AnalysisResult, nx.DiGraph, nx.DiGraph]:
    """
    Execute deterministic before/after graph extraction, fixed structural C3 container anchoring,
    mechanical edit collapsing, contract taint propagation, blast-radius scoping, and alignment scoring.
    """
    repo_root = repo_root.resolve()
    project_name = repo_root.name

    changeset = resolve_changeset_refs(
        repo_root=repo_root,
        ref_spec=ref_spec,
        base_ref=base_ref,
        head_ref=head_ref,
        commit=commit,
        pr=pr,
    )

    logger.info(
        "[Diff 1/4] Analyzing baseline snapshot '%s' (%s) vs head '%s' (%s)...",
        changeset.base_ref,
        changeset.base_sha,
        changeset.head_ref,
        changeset.head_sha,
    )

    with materialize_git_snapshot(repo_root, changeset.base_ref) as base_dir:
        base_result, base_graph = build_snapshot_analysis(
            snapshot_root=base_dir,
            project_name=project_name,
            openapi_path=openapi_path,
            resolution=resolution,
            include_tests=include_tests,
            enrich_fn=enrich_fn,
        )

    with materialize_git_snapshot(repo_root, changeset.head_ref) as head_dir:
        head_result, head_graph = build_snapshot_analysis(
            snapshot_root=head_dir,
            project_name=project_name,
            openapi_path=openapi_path,
            resolution=resolution,
            include_tests=include_tests,
            enrich_fn=enrich_fn,
        )
        policy, resolved_policy_path, policy_loaded = load_varuna_policy(
            head_dir, explicit_policy_path=policy_path
        )

    logger.info(
        "[Diff 2/4] Anchoring structural containers and computing module/edge/contract deltas..."
    )
    head_to_base_comp, base_to_head_comp = _anchor_c3_components(
        base_result.components, head_result.components
    )

    file_diff_by_path: dict[str, FileDiffRecord] = {
        rec.path: rec for rec in changeset.files_changed
    }

    module_diffs, changed_module_ids = _compute_module_diffs(
        base_result=base_result,
        head_result=head_result,
        file_diff_by_path=file_diff_by_path,
    )

    edge_diffs = _compute_edge_diffs(
        base_result=base_result,
        head_result=head_result,
        module_diffs=module_diffs,
    )

    _classify_modules_and_taint_edges(
        base_result=base_result,
        head_result=head_result,
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
    )

    component_diffs = _compute_component_diffs(
        base_result=base_result,
        head_result=head_result,
        head_to_base_comp=head_to_base_comp,
        base_to_head_comp=base_to_head_comp,
        module_diffs=module_diffs,
    )

    component_edge_diffs = _compute_component_edge_diffs(
        base_result=base_result,
        head_result=head_result,
        base_to_head_comp=base_to_head_comp,
    )

    boundary_diffs = _compute_boundary_diffs(
        base_result=base_result,
        head_result=head_result,
        base_to_head_comp=base_to_head_comp,
    )

    logger.info(
        "[Diff 3/4] Scoring deterministic architectural alignment, precedent mining, and policy..."
    )
    alignment = evaluate_architectural_alignment(
        base_result=base_result,
        head_result=head_result,
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
        component_diffs=component_diffs,
        component_edge_diffs=component_edge_diffs,
        boundary_diffs=boundary_diffs,
        policy=policy,
        policy_path=resolved_policy_path,
        policy_loaded=policy_loaded,
    )

    # Identify collapsed mechanical modules (excluding any module with alignment/edge violations)
    violating_modules: set[str] = {
        item.source for item in alignment.ledger if item.points_delta < 0 and item.source
    }
    for ed in edge_diffs:
        if (
            ed.is_cycle_edge
            or ed.is_layer_inversion
            or ed.is_policy_violation
            or ed.is_cross_boundary_drift
        ):
            violating_modules.add(ed.source)
            violating_modules.add(ed.target)

    collapsed_mechanical_modules = sorted(
        mid
        for mid in changed_module_ids
        if module_diffs[mid].change_classification == ChangeClassification.MECHANICAL
        and mid not in violating_modules
    )
    collapsed_set = set(collapsed_mechanical_modules)

    for cd in component_diffs:
        cd.mechanical_hidden_count = sum(1 for m in cd.modules_after if m in collapsed_set)

    blast_0, blast_1, blast_2 = _compute_blast_radius_sets(
        changed_module_ids=changed_module_ids,
        collapsed_mechanical_set=collapsed_set,
        base_graph=base_graph,
        head_graph=head_graph,
        module_diffs=module_diffs,
    )

    all_langs = sorted(
        set(base_result.languages_detected) | set(head_result.languages_detected),
        key=lambda lang: lang.value,
    )

    diff_result = ChangesetDiffResult(
        project_name=project_name,
        root_path=str(repo_root),
        languages_detected=all_langs,
        changeset=changeset,
        base_summary=_summarize_snapshot(base_result),
        head_summary=_summarize_snapshot(head_result),
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
        component_diffs=component_diffs,
        component_edge_diffs=component_edge_diffs,
        boundary_diffs=boundary_diffs,
        changed_module_ids=changed_module_ids,
        collapsed_mechanical_modules=collapsed_mechanical_modules,
        blast_radius_0hop=blast_0,
        blast_radius_1hop=blast_1,
        blast_radius_2hop=blast_2,
        alignment=alignment,
        goal_evaluation=GoalEvaluation(),
        surface_matrix=SurfaceLayerMatrixView(),
        temporal_flow=TemporalSequenceFlowView(),
    )

    return diff_result, base_result, head_result, base_graph, head_graph


def _summarize_snapshot(res: AnalysisResult) -> GraphSnapshotSummary:
    return GraphSnapshotSummary(
        module_count=len(res.nodes),
        edge_count=len(res.edges),
        component_count=len(res.components),
        utility_sink_count=len(res.utility_sinks),
        entrypoint_count=len(res.topological_entrypoints),
        external_boundary_count=len(res.external_boundaries),
        modularity_score=res.modularity_score,
        namespace_alignment_score=res.namespace_alignment_score,
        total_loc=sum(n.lines_of_code for n in res.nodes.values()),
    )


def _anchor_c3_components(
    base_comps: list[C3Component],
    head_comps: list[C3Component],
) -> tuple[dict[str, str], dict[str, str]]:
    """Anchor deterministic `comp_<ns>` structural containers 1-to-1 by ID and namespace."""
    head_to_base: dict[str, str] = {}
    base_to_head: dict[str, str] = {}
    base_by_id = {b.id: b for b in base_comps}

    for h_comp in head_comps:
        if h_comp.id in base_by_id:
            head_to_base[h_comp.id] = h_comp.id
            base_to_head[h_comp.id] = h_comp.id

    # Fallback namespace match if sanitized IDs ever differed
    for h_comp in head_comps:
        if h_comp.id in head_to_base:
            continue
        for b_comp in base_comps:
            if b_comp.id in base_to_head:
                continue
            if h_comp.dominant_namespace and h_comp.dominant_namespace == b_comp.dominant_namespace:
                head_to_base[h_comp.id] = b_comp.id
                base_to_head[b_comp.id] = h_comp.id
                break

    return head_to_base, base_to_head


def _compute_module_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    file_diff_by_path: dict[str, FileDiffRecord],
) -> tuple[dict[str, ModuleDiff], list[str]]:
    all_ids = sorted(set(base_result.nodes.keys()) | set(head_result.nodes.keys()))
    diffs: dict[str, ModuleDiff] = {}
    changed_ids: list[str] = []

    for mid in all_ids:
        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)
        primary = h_node if h_node is not None else b_node
        assert primary is not None
        f_rec = file_diff_by_path.get(primary.relative_path)

        if b_node is None and h_node is not None:
            status = ChangeStatus.ADDED
        elif h_node is None and b_node is not None:
            status = ChangeStatus.REMOVED
        else:
            assert b_node is not None and h_node is not None
            ast_changed = _has_ast_or_loc_change(b_node, h_node)
            git_touched = f_rec is not None
            status = (
                ChangeStatus.MODIFIED if (ast_changed or git_touched) else ChangeStatus.UNCHANGED
            )

        if status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED, ChangeStatus.REMOVED):
            changed_ids.append(mid)

        b_classes = set(b_node.classes) if b_node else set()
        h_classes = set(h_node.classes) if h_node else set()
        b_fns = set(b_node.functions) if b_node else set()
        h_fns = set(h_node.functions) if h_node else set()
        b_routes = {f"{r.method} {r.path}" for r in b_node.routes} if b_node else set()
        h_routes = {f"{r.method} {r.path}" for r in h_node.routes} if h_node else set()
        b_eps = (
            {ep.name for ep in b_node.entrypoints if ep.kind.value != "topological_source"}
            if b_node
            else set()
        )
        h_eps = (
            {ep.name for ep in h_node.entrypoints if ep.kind.value != "topological_source"}
            if h_node
            else set()
        )

        comp_before = b_node.community_id if b_node else None
        comp_after = h_node.community_id if h_node else None
        migrated = bool(
            b_node
            and h_node
            and comp_before
            and comp_after
            and comp_before != comp_after
            and b_node.directory_namespace != h_node.directory_namespace
        )

        loc_before = b_node.lines_of_code if b_node else 0
        loc_after = h_node.lines_of_code if h_node else 0

        diffs[mid] = ModuleDiff(
            id=mid,
            name=primary.name,
            relative_path=primary.relative_path,
            language=primary.language,
            directory_namespace=primary.directory_namespace,
            status=status,
            component_before=comp_before,
            component_after=comp_after,
            community_migrated=migrated,
            lines_added=f_rec.lines_added if f_rec else max(0, loc_after - loc_before),
            lines_removed=f_rec.lines_removed if f_rec else max(0, loc_before - loc_after),
            loc_before=loc_before,
            loc_after=loc_after,
            loc_delta=loc_after - loc_before,
            in_degree_before=b_node.in_degree if b_node else 0,
            in_degree_after=h_node.in_degree if h_node else 0,
            out_degree_before=b_node.out_degree if b_node else 0,
            out_degree_after=h_node.out_degree if h_node else 0,
            pagerank_before=b_node.pagerank if b_node else 0.0,
            pagerank_after=h_node.pagerank if h_node else 0.0,
            is_utility_sink_before=b_node.is_utility_sink if b_node else False,
            is_utility_sink_after=h_node.is_utility_sink if h_node else False,
            is_entrypoint_before=bool(
                b_node and (b_node.is_topological_entrypoint or b_node.routes or b_node.entrypoints)
            ),
            is_entrypoint_after=bool(
                h_node and (h_node.is_topological_entrypoint or h_node.routes or h_node.entrypoints)
            ),
            added_classes=sorted(h_classes - b_classes),
            removed_classes=sorted(b_classes - h_classes),
            added_functions=sorted(h_fns - b_fns),
            removed_functions=sorted(b_fns - h_fns),
            added_routes=sorted(h_routes - b_routes),
            removed_routes=sorted(b_routes - h_routes),
            added_entrypoints=sorted(h_eps - b_eps),
            removed_entrypoints=sorted(b_eps - h_eps),
            stub_functions=sorted(h_node.stub_symbols) if h_node else [],
            docstring=(h_node.docstring if h_node else b_node.docstring if b_node else ""),
            patch_excerpt=f_rec.patch_excerpt if f_rec else "",
        )

    return diffs, changed_ids


def _has_ast_or_loc_change(b_node: CodeNode, h_node: CodeNode) -> bool:
    return (
        b_node.lines_of_code != h_node.lines_of_code
        or b_node.classes != h_node.classes
        or b_node.functions != h_node.functions
        or b_node.raw_imports != h_node.raw_imports
        or b_node.type_only_imports != h_node.type_only_imports
        or b_node.di_dependencies != h_node.di_dependencies
        or b_node.class_fields != h_node.class_fields
        or b_node.called_symbols != h_node.called_symbols
        or b_node.routes != h_node.routes
        or b_node.symbol_decorators != h_node.symbol_decorators
        or b_node.stub_symbols != h_node.stub_symbols
    )


def _runtime_imports_normalized(node: CodeNode) -> list[str]:
    ignored_prefixes = ("__future__", "typing.TYPE_CHECKING")
    return sorted(
        {
            imp
            for imp in node.raw_imports
            if imp and not any(imp == p or imp.startswith(p + ".") for p in ignored_prefixes)
        }
    )


def _is_mechanical_edit(b_node: CodeNode, h_node: CodeNode) -> bool:
    """
    Return True when a git-touched module preserves identical runtime surface:
    classes, functions, routes, entrypoints, runtime imports, DI, class_fields,
    decorators, stub status, and called_symbols.
    """
    b_routes = {(r.method, r.path, r.handler_symbol) for r in b_node.routes}
    h_routes = {(r.method, r.path, r.handler_symbol) for r in h_node.routes}
    b_eps = {(e.kind, e.name) for e in b_node.entrypoints if e.kind.value != "topological_source"}
    h_eps = {(e.kind, e.name) for e in h_node.entrypoints if e.kind.value != "topological_source"}

    return (
        set(b_node.classes) == set(h_node.classes)
        and set(b_node.functions) == set(h_node.functions)
        and b_routes == h_routes
        and b_eps == h_eps
        and _runtime_imports_normalized(b_node) == _runtime_imports_normalized(h_node)
        and set(b_node.di_dependencies) == set(h_node.di_dependencies)
        and b_node.class_fields == h_node.class_fields
        and b_node.called_symbols == h_node.called_symbols
        and b_node.symbol_decorators == h_node.symbol_decorators
        and set(b_node.stub_symbols) == set(h_node.stub_symbols)
    )


def _classify_modules_and_taint_edges(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
) -> None:
    """
    Classify each touched ModuleDiff (`MECHANICAL`, `CONTRACT_MUTATING`, `BOUNDARY_SHIFTING`,
    `BEHAVIORAL`) and propagate `EdgeSemantics.DATA_CONTRACT` + `tainted_contracts` strictly
    to caller edges referencing mutated contract symbols.
    """
    added_cross_comp_sources: set[str] = {
        ed.source for ed in edge_diffs if ed.status == ChangeStatus.ADDED and ed.is_cross_component
    }

    base_ext_by_mod: dict[str, set[str]] = {}
    for bid, bb in base_result.external_boundaries.items():
        for m in bb.referenced_by_modules:
            base_ext_by_mod.setdefault(m, set()).add(bid)

    head_ext_by_mod: dict[str, set[str]] = {}
    for bid, hb in head_result.external_boundaries.items():
        for m in hb.referenced_by_modules:
            head_ext_by_mod.setdefault(m, set()).add(bid)

    for mid, md in module_diffs.items():
        if md.status == ChangeStatus.UNCHANGED:
            md.change_classification = ChangeClassification.UNCHANGED
            continue

        if md.status in (ChangeStatus.ADDED, ChangeStatus.REMOVED):
            md.change_classification = ChangeClassification.BOUNDARY_SHIFTING
            continue

        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)
        assert b_node is not None and h_node is not None

        mutated_contracts: list[str] = []
        has_strict_contract_break_or_field_edit = False

        # 1. Check `class_fields` mutations on exported classes present in both base and head
        shared_exported_classes = sorted(
            c for c in (set(b_node.classes) & set(h_node.classes)) if not c.startswith("_")
        )
        for cls_name in shared_exported_classes:
            if b_node.class_fields.get(cls_name, []) != h_node.class_fields.get(cls_name, []):
                mutated_contracts.append(cls_name)
                has_strict_contract_break_or_field_edit = True

        # 2. Check exported symbols/routes added or removed on modules with inbound callers (`in_degree > 0`)
        has_inbound = b_node.in_degree > 0 or h_node.in_degree > 0
        if has_inbound:
            for rem_cls in md.removed_classes:
                if not rem_cls.startswith("_") and rem_cls not in mutated_contracts:
                    mutated_contracts.append(rem_cls)
                    has_strict_contract_break_or_field_edit = True
            for rem_fn in md.removed_functions:
                if not rem_fn.startswith("_") and rem_fn not in mutated_contracts:
                    mutated_contracts.append(rem_fn)
                    has_strict_contract_break_or_field_edit = True
            for rem_rt in md.removed_routes:
                if rem_rt not in mutated_contracts:
                    mutated_contracts.append(rem_rt)
                    has_strict_contract_break_or_field_edit = True
            for add_cls in md.added_classes:
                if not add_cls.startswith("_") and add_cls not in mutated_contracts:
                    mutated_contracts.append(add_cls)
            for add_fn in md.added_functions:
                if not add_fn.startswith("_") and add_fn not in mutated_contracts:
                    mutated_contracts.append(add_fn)
            for add_rt in md.added_routes:
                if add_rt not in mutated_contracts:
                    mutated_contracts.append(add_rt)

        md.mutated_contracts = mutated_contracts

        new_ext_bounds = head_ext_by_mod.get(mid, set()) - base_ext_by_mod.get(mid, set())
        has_boundary_shift = bool(
            md.added_routes
            or md.removed_routes
            or md.added_entrypoints
            or md.removed_entrypoints
            or mid in added_cross_comp_sources
            or new_ext_bounds
        )

        if has_strict_contract_break_or_field_edit:
            md.change_classification = ChangeClassification.CONTRACT_MUTATING
        elif has_boundary_shift:
            md.change_classification = ChangeClassification.BOUNDARY_SHIFTING
        elif mutated_contracts:
            md.change_classification = ChangeClassification.CONTRACT_MUTATING
        elif _is_mechanical_edit(b_node, h_node):
            md.change_classification = ChangeClassification.MECHANICAL
        else:
            md.change_classification = ChangeClassification.BEHAVIORAL

    # Propagate contract tainting onto EdgeDiffs ONLY for callers referencing specific mutated symbols
    for ed in edge_diffs:
        dst_md = module_diffs.get(ed.target)
        if not dst_md or not dst_md.mutated_contracts:
            continue

        b_src = base_result.nodes.get(ed.source)
        h_src = head_result.nodes.get(ed.source)
        caller_referenced_tokens: set[str] = set()
        for sym in ed.symbols:
            caller_referenced_tokens.add(sym)
            caller_referenced_tokens.add(sym.split(".")[-1])
            caller_referenced_tokens.add(sym.split("(")[0].split(".")[-1])

        for src_node in (b_src, h_src):
            if src_node is None:
                continue
            caller_referenced_tokens.update(src_node.referenced_constants)
            for raw_imp in src_node.raw_imports:
                caller_referenced_tokens.add(raw_imp.split(".")[-1])
            for called in src_node.called_symbols:
                for part in called.split("."):
                    caller_referenced_tokens.add(part.split("(")[0])
            for parent in src_node.mixins_and_parents:
                caller_referenced_tokens.add(parent.split(".")[-1])

        tainted = sorted(
            contract_sym
            for contract_sym in dst_md.mutated_contracts
            if contract_sym in caller_referenced_tokens
        )
        if tainted:
            ed.tainted_contracts = tainted
            ed.semantics = EdgeSemantics.DATA_CONTRACT


def _compute_blast_radius_sets(
    changed_module_ids: list[str],
    collapsed_mechanical_set: set[str],
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
    module_diffs: dict[str, ModuleDiff],
) -> tuple[list[str], list[str], list[str]]:
    hop0 = {mid for mid in changed_module_ids if mid not in collapsed_mechanical_set}
    callers_1: set[str] = set()
    callees_1: set[str] = set()

    for mid in hop0:
        if mid in head_graph:
            callers_1.update(head_graph.predecessors(mid))
            callees_1.update(head_graph.successors(mid))
        if mid in base_graph:
            callers_1.update(base_graph.predecessors(mid))
            callees_1.update(base_graph.successors(mid))

    callers_1 -= hop0 | collapsed_mechanical_set
    callees_1 -= hop0 | collapsed_mechanical_set

    # Tag direct 1-hop neighbors on ModuleDiff (callers take priority over callees if bidirectional)
    for cid in callers_1:
        if cid in module_diffs and module_diffs[cid].status == ChangeStatus.UNCHANGED:
            module_diffs[cid].status = ChangeStatus.BLAST_CALLER
    for cid in callees_1 - callers_1:
        if cid in module_diffs and module_diffs[cid].status == ChangeStatus.UNCHANGED:
            module_diffs[cid].status = ChangeStatus.BLAST_CALLEE

    hop1 = hop0 | callers_1 | callees_1
    hop2 = set(hop1)
    for mid in list(hop1):
        if mid in head_graph:
            hop2.update(head_graph.predecessors(mid))
            hop2.update(head_graph.successors(mid))
        if mid in base_graph:
            hop2.update(base_graph.predecessors(mid))
            hop2.update(base_graph.successors(mid))
    hop2 -= collapsed_mechanical_set

    return sorted(hop0), sorted(hop1), sorted(hop2)


def _compute_edge_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
) -> list[EdgeDiff]:
    base_map: dict[tuple[str, str, EdgeKind], DependencyEdge] = {
        (e.source, e.target, e.kind): e for e in base_result.edges
    }
    head_map: dict[tuple[str, str, EdgeKind], DependencyEdge] = {
        (e.source, e.target, e.kind): e for e in head_result.edges
    }

    all_keys = sorted(
        set(base_map.keys()) | set(head_map.keys()),
        key=lambda k: (k[0], k[1], k[2].value),
    )
    results: list[EdgeDiff] = []

    for key in all_keys:
        src, dst, kind = key
        b_edge = base_map.get(key)
        h_edge = head_map.get(key)
        if b_edge is None and h_edge is not None:
            status = ChangeStatus.ADDED
        elif h_edge is None and b_edge is not None:
            status = ChangeStatus.REMOVED
        else:
            assert b_edge is not None and h_edge is not None
            status = (
                ChangeStatus.MODIFIED
                if round(b_edge.weight, 2) != round(h_edge.weight, 2)
                or set(b_edge.symbols) != set(h_edge.symbols)
                else ChangeStatus.UNCHANGED
            )

        w_before = round(b_edge.weight, 2) if b_edge else 0.0
        w_after = round(h_edge.weight, 2) if h_edge else 0.0
        syms = sorted(set(h_edge.symbols if h_edge else []) | set(b_edge.symbols if b_edge else []))

        s_md = module_diffs.get(src)
        d_md = module_diffs.get(dst)
        s_comp = (s_md.component_after or s_md.component_before) if s_md else None
        d_comp = (d_md.component_after or d_md.component_before) if d_md else None
        cross_comp = bool(s_comp and d_comp and s_comp != d_comp)

        semantics = _infer_edge_semantics(src, dst, kind, syms, base_result, head_result)

        results.append(
            EdgeDiff(
                source=src,
                target=dst,
                kind=kind,
                semantics=semantics,
                status=status,
                weight_before=w_before,
                weight_after=w_after,
                weight_delta=round(w_after - w_before, 2),
                symbols=syms,
                is_cross_component=cross_comp,
            )
        )

    return results


def _infer_edge_semantics(
    src: str,
    dst: str,
    kind: EdgeKind,
    syms: list[str],
    base_result: AnalysisResult,
    head_result: AnalysisResult,
) -> EdgeSemantics:
    b_src = base_result.nodes.get(src)
    h_src = head_result.nodes.get(src)
    di_syms: set[str] = set()
    for sn in (b_src, h_src):
        if sn:
            for d in sn.di_dependencies:
                di_syms.add(d)
                di_syms.add(d.split(".")[-1])

    if di_syms and any(s in di_syms or s.split(".")[-1] in di_syms for s in syms):
        return EdgeSemantics.DI_OR_FRAMEWORK

    if kind in (EdgeKind.CALLS, EdgeKind.ROUTES_TO):
        return EdgeSemantics.RUNTIME_CALL

    b_dst = base_result.nodes.get(dst)
    h_dst = head_result.nodes.get(dst)
    dst_classes: set[str] = set()
    for dn in (b_dst, h_dst):
        if dn:
            dst_classes.update(dn.classes)

    if kind in (EdgeKind.REFERENCES_CONSTANT, EdgeKind.INHERITS_OR_MIXIN, EdgeKind.ASSOCIATION):
        if any(s in dst_classes or s.split(".")[-1] in dst_classes for s in syms):
            return EdgeSemantics.DATA_CONTRACT
        return EdgeSemantics.RUNTIME_CALL

    return EdgeSemantics.MODULE_IMPORT


def _compute_component_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    head_to_base_comp: dict[str, str],
    base_to_head_comp: dict[str, str],
    module_diffs: dict[str, ModuleDiff],
) -> list[ComponentDiff]:
    base_by_id = {c.id: c for c in base_result.components}
    comp_diffs: list[ComponentDiff] = []

    for h_comp in head_result.components:
        b_id = head_to_base_comp.get(h_comp.id)
        b_comp = base_by_id.get(b_id) if b_id else None

        mods_before = list(b_comp.node_ids) if b_comp else []
        mods_after = list(h_comp.node_ids)
        b_set = set(mods_before)
        h_set = set(mods_after)

        added_mods = [m for m in mods_after if module_diffs[m].status == ChangeStatus.ADDED]
        mod_mods = [m for m in mods_after if module_diffs[m].status == ChangeStatus.MODIFIED]
        removed_mods = [
            m
            for m in mods_before
            if m in module_diffs and module_diffs[m].status == ChangeStatus.REMOVED
        ]
        migrated_in = [
            m
            for m in sorted(h_set - b_set)
            if m in module_diffs
            and module_diffs[m].status != ChangeStatus.ADDED
            and b_comp is not None
        ]
        migrated_out = [
            m
            for m in sorted(b_set - h_set)
            if m in module_diffs and module_diffs[m].status != ChangeStatus.REMOVED
        ]

        if b_comp is None:
            status = ChangeStatus.ADDED
        elif added_mods or mod_mods or removed_mods or migrated_in or migrated_out:
            status = ChangeStatus.MODIFIED
        else:
            status = ChangeStatus.UNCHANGED

        b_bounds = set(b_comp.external_boundary_ids) if b_comp else set()
        h_bounds = set(h_comp.external_boundary_ids)
        is_sink_comp = bool(
            mods_after
            and all(module_diffs[m].is_utility_sink_after for m in mods_after if m in module_diffs)
        )

        coh_before = b_comp.internal_cohesion if b_comp else 0.0
        coh_after = h_comp.internal_cohesion

        comp_diffs.append(
            ComponentDiff(
                id=h_comp.id,
                base_id=b_id,
                name=h_comp.name,
                technology=h_comp.technology,
                description=h_comp.description,
                dominant_namespace=h_comp.dominant_namespace,
                status=status,
                is_structural_container=True,
                is_entrypoint_component=h_comp.is_entrypoint_component,
                is_utility_sink_component=is_sink_comp,
                modules_before=mods_before,
                modules_after=mods_after,
                added_modules=added_mods,
                modified_modules=mod_mods,
                removed_modules=removed_mods,
                migrated_in_modules=migrated_in,
                migrated_out_modules=migrated_out,
                cohesion_before=coh_before,
                cohesion_after=coh_after,
                cohesion_delta=round(coh_after - coh_before, 3),
                external_boundary_ids=list(h_comp.external_boundary_ids),
                added_boundary_ids=sorted(h_bounds - b_bounds),
            )
        )

    for b_comp in base_result.components:
        if b_comp.id not in base_to_head_comp:
            comp_diffs.append(
                ComponentDiff(
                    id=b_comp.id,
                    base_id=b_comp.id,
                    name=b_comp.name,
                    technology=b_comp.technology,
                    description=b_comp.description,
                    dominant_namespace=b_comp.dominant_namespace,
                    status=ChangeStatus.REMOVED,
                    is_structural_container=True,
                    is_entrypoint_component=b_comp.is_entrypoint_component,
                    modules_before=list(b_comp.node_ids),
                    removed_modules=list(b_comp.node_ids),
                    cohesion_before=b_comp.internal_cohesion,
                    cohesion_after=0.0,
                    cohesion_delta=round(-b_comp.internal_cohesion, 3),
                    external_boundary_ids=list(b_comp.external_boundary_ids),
                )
            )

    return comp_diffs


def _compute_component_edge_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_to_head_comp: dict[str, str],
) -> list[ComponentEdgeDiff]:
    base_weights: dict[tuple[str, str], float] = {}
    for b_comp in base_result.components:
        mapped_src = base_to_head_comp.get(b_comp.id, b_comp.id)
        for dst_b, w in b_comp.outbound_component_deps.items():
            mapped_dst = base_to_head_comp.get(dst_b, dst_b)
            if mapped_src != mapped_dst:
                base_weights[(mapped_src, mapped_dst)] = round(
                    base_weights.get((mapped_src, mapped_dst), 0.0) + w, 2
                )

    head_weights: dict[tuple[str, str], float] = {}
    for h_comp in head_result.components:
        for dst_h, w in h_comp.outbound_component_deps.items():
            if h_comp.id != dst_h:
                head_weights[(h_comp.id, dst_h)] = round(w, 2)

    all_pairs = sorted(set(base_weights.keys()) | set(head_weights.keys()))
    diffs: list[ComponentEdgeDiff] = []
    for pair in all_pairs:
        src, dst = pair
        wb = base_weights.get(pair, 0.0)
        wa = head_weights.get(pair, 0.0)
        if wb == 0.0 and wa > 0.0:
            status = ChangeStatus.ADDED
        elif wa == 0.0 and wb > 0.0:
            status = ChangeStatus.REMOVED
        elif round(wb, 1) != round(wa, 1):
            status = ChangeStatus.MODIFIED
        else:
            status = ChangeStatus.UNCHANGED

        diffs.append(
            ComponentEdgeDiff(
                source=src,
                target=dst,
                status=status,
                weight_before=wb,
                weight_after=wa,
                weight_delta=round(wa - wb, 2),
            )
        )

    return diffs


def _compute_boundary_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_to_head_comp: dict[str, str],
) -> dict[str, BoundaryDiff]:
    all_bids = sorted(
        set(base_result.external_boundaries.keys()) | set(head_result.external_boundaries.keys())
    )
    out: dict[str, BoundaryDiff] = {}
    for bid in all_bids:
        bb = base_result.external_boundaries.get(bid)
        hb = head_result.external_boundaries.get(bid)
        primary = hb or bb
        assert primary is not None

        comps_before = (
            sorted({base_to_head_comp.get(c, c) for c in bb.referenced_by_components}) if bb else []
        )
        comps_after = sorted(hb.referenced_by_components) if hb else []
        newly_ref = sorted(set(comps_after) - set(comps_before))

        if bb is None and hb is not None:
            status = ChangeStatus.ADDED
        elif hb is None and bb is not None:
            status = ChangeStatus.REMOVED
        elif newly_ref or set(comps_before) != set(comps_after):
            status = ChangeStatus.MODIFIED
        else:
            status = ChangeStatus.UNCHANGED

        out[bid] = BoundaryDiff(
            id=bid,
            name=primary.name,
            kind=primary.kind,
            technology=primary.technology,
            description=primary.description,
            status=status,
            components_before=comps_before,
            components_after=comps_after,
            newly_referencing_components=newly_ref,
        )
    return out
