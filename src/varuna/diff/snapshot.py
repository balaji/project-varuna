"""Deterministic snapshot graph analysis and fixed structural C3 container construction."""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import networkx as nx

from varuna.graph.builder import GraphBuilder
from varuna.models.graph_schema import (
    AnalysisResult,
    C3Component,
    CodeNode,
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
    builder = GraphBuilder(
        repo_root=snapshot_root,
        openapi_path=_resolve_snapshot_openapi(snapshot_root, openapi_path),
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


def _resolve_snapshot_openapi(snapshot_root: Path, openapi_path: Path | None) -> Path | None:
    """Resolve an OpenAPI path relative to the snapshot root, returning it only if it exists."""
    if openapi_path:
        candidate = snapshot_root / openapi_path if not openapi_path.is_absolute() else openapi_path
        if candidate.is_file():
            return candidate
    return None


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
    by_ns = _group_node_ids_by_namespace(nodes)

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

        raw_components.append(
            _build_namespace_component(graph, nodes, sink_set, comp_id, idx, ns, member_ids)
        )

    # Sort entrypoint containers first, domain containers middle, pure utility-sink containers last
    components = sorted(raw_components, key=lambda comp: _component_order_key(comp, nodes))
    for idx, comp in enumerate(components):
        comp.community_index = idx
        comp.outbound_component_deps = _outbound_component_weights(graph, comp, node_to_comp_id)
        _link_component_boundaries(comp, external_boundaries)

    return components


def _group_node_ids_by_namespace(nodes: dict[str, CodeNode]) -> dict[str, list[str]]:
    by_ns: dict[str, list[str]] = {}
    for nid in sorted(nodes.keys()):
        ns = nodes[nid].directory_namespace or "root"
        by_ns.setdefault(ns, []).append(nid)
    return by_ns


def _build_namespace_component(
    graph: nx.DiGraph,
    nodes: dict[str, CodeNode],
    sink_set: set[str],
    comp_id: str,
    idx: int,
    ns: str,
    member_ids: list[str],
) -> C3Component:
    """Build one `comp_<ns>` container with routes, entrypoints, sinks, and cohesion."""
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

    return C3Component(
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


def _component_order_key(comp: C3Component, nodes: dict[str, CodeNode]) -> tuple[int, str]:
    all_sinks = bool(comp.node_ids) and all(nodes[m].is_utility_sink for m in comp.node_ids)
    if comp.is_entrypoint_component and not all_sinks:
        tier = 0
    elif all_sinks:
        tier = 2
    else:
        tier = 1
    return (tier, comp.id)


def _outbound_component_weights(
    graph: nx.DiGraph,
    comp: C3Component,
    node_to_comp_id: dict[str, str],
) -> dict[str, float]:
    outbound_weights: dict[str, float] = {}
    for src_id in comp.node_ids:
        for _, dst_id, edge_data in graph.out_edges(src_id, data=True):
            dst_comp_id = node_to_comp_id.get(dst_id)
            if dst_comp_id and dst_comp_id != comp.id:
                w = float(edge_data.get("weight", 1.0))
                outbound_weights[dst_comp_id] = round(outbound_weights.get(dst_comp_id, 0.0) + w, 2)
    return outbound_weights


def _link_component_boundaries(
    comp: C3Component,
    external_boundaries: dict[str, ExternalBoundary],
) -> None:
    for b_id, boundary in sorted(external_boundaries.items()):
        if any(nid in boundary.referenced_by_modules for nid in comp.node_ids):
            if b_id not in comp.external_boundary_ids:
                comp.external_boundary_ids.append(b_id)
            if comp.id not in boundary.referenced_by_components:
                boundary.referenced_by_components.append(comp.id)
