"""Dependency-edge, component-edge, and external-boundary before/after deltas with edge semantics inference."""

from __future__ import annotations

import logging

from varuna.models.diff_schema import (
    BoundaryDiff,
    ChangeStatus,
    ComponentEdgeDiff,
    EdgeDiff,
    EdgeSemantics,
    ModuleDiff,
)
from varuna.models.graph_schema import AnalysisResult, DependencyEdge, EdgeKind

logger = logging.getLogger(__name__)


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
        status = _edge_change_status(b_edge, h_edge)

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


def _edge_change_status(
    b_edge: DependencyEdge | None,
    h_edge: DependencyEdge | None,
) -> ChangeStatus:
    if b_edge is None and h_edge is not None:
        return ChangeStatus.ADDED
    if h_edge is None and b_edge is not None:
        return ChangeStatus.REMOVED
    assert b_edge is not None and h_edge is not None
    return (
        ChangeStatus.MODIFIED
        if round(b_edge.weight, 2) != round(h_edge.weight, 2)
        or set(b_edge.symbols) != set(h_edge.symbols)
        else ChangeStatus.UNCHANGED
    )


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
