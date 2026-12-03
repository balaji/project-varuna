"""Layout for the deterministic top-to-bottom layered C3 Structural Container Impact Map."""

from __future__ import annotations

import networkx as nx

from varuna.emitters.visual.graph_layout import (
    _assign_topological_layers,
    _barycenter_sweep,
    _component_dag,
    _route_directed_edge,
    _status_sort_rank,
    _violating_endpoint_ids,
)
from varuna.emitters.visual.palette import (
    EDGE_ACTOR_COLOR,
    EDGE_ADDED_COLOR,
    EDGE_BOUNDARY_IDLE_COLOR,
    EDGE_NEUTRAL_COLOR,
    EDGE_REMOVED_COLOR,
    EDGE_VIOLATION_COLOR,
    EDGE_WEIGHT_SHIFT_COLOR,
)
from varuna.emitters.visual.scene import HEADER_HEIGHT, CanvasEdge, CanvasNode, VisualScene
from varuna.emitters.visual.text import _badge_label, _ref_label, _truncate
from varuna.models.diff_schema import (
    BoundaryDiff,
    ChangesetDiffResult,
    ChangeStatus,
    ComponentDiff,
    ComponentEdgeDiff,
)

# --- Container cards ---
CARD_W = 328.0
CARD_H = 108.0
H_GAP = 44.0
V_GAP = 96.0
MARGIN_X = 64.0
CANVAS_MIN_W = 1120.0
CANVAS_MIN_H = 620.0
CANVAS_BOTTOM_PAD = 28.0
CONTENT_TOP_GAP = 30.0

# --- Actor node ---
ACTOR_W = 240.0
ACTOR_H = 68.0
ACTOR_GAP = 72.0

# --- External boundary rows ---
BOUNDARIES_PER_ROW = 4
BOUNDARY_W = 284.0
BOUNDARY_H = 84.0
BOUNDARY_H_GAP = 36.0
BOUNDARY_ROW_GAP = 48.0

# Edge weight change that counts as a notable shift.
WEIGHT_SHIFT_THRESHOLD = 0.5


def build_c3_diff_scene(diff_result: ChangesetDiffResult) -> VisualScene:
    """Build deterministic top-to-bottom layered C3 Structural Container Impact Map."""
    comps = diff_result.component_diffs
    comp_by_id = {c.id: c for c in comps}

    c3_graph = _component_dag((c.id for c in comps), diff_result.component_edge_diffs)
    layers = _ordered_layer_rows(c3_graph, comps, comp_by_id)
    active_boundaries = _active_boundaries(diff_result)
    canvas_w = _c3_canvas_width(layers, active_boundaries)

    node_box: dict[str, CanvasNode] = {}
    curr_y = HEADER_HEIGHT + CONTENT_TOP_GAP
    actor_node = _actor_node(canvas_w, curr_y)
    nodes: list[CanvasNode] = [actor_node]
    node_box[actor_node.id] = actor_node
    curr_y += ACTOR_H + ACTOR_GAP

    violating_comps = _violating_endpoint_ids(diff_result.component_edge_diffs)
    curr_y = _place_component_rows(
        layers, comp_by_id, violating_comps, canvas_w, curr_y, nodes, node_box
    )
    curr_y = _place_boundary_rows(active_boundaries, canvas_w, curr_y, nodes, node_box)
    canvas_h = max(CANVAS_MIN_H, curr_y + CANVAS_BOTTOM_PAD)

    edges = _c3_entry_edges(comps, actor_node, node_box, canvas_w)
    for ced in diff_result.component_edge_diffs:
        if ced.source not in node_box or ced.target not in node_box:
            continue
        color, width, dashed, label = _component_edge_style(ced)
        edges.append(
            _route_directed_edge(
                src=node_box[ced.source],
                dst=node_box[ced.target],
                label=label,
                color=color,
                width=width,
                dashed=dashed,
                is_violation=ced.is_cycle_edge or ced.is_layer_inversion or ced.is_policy_violation,
                canvas_w=canvas_w,
            )
        )
    edges.extend(_boundary_link_edges(comps, node_box, canvas_w))

    al = diff_result.alignment
    mech_total = len(diff_result.collapsed_mechanical_modules)
    banner = (
        f"Fitness Gate: {al.fitness_gate.value}  |  Score: {al.score:.0f}/100  |  "
        f"Modularity Q: {al.modularity_after:.3f} ({al.modularity_delta:+.3f})  |  "
        f"Changed: {len(diff_result.changed_module_ids)} (+{mech_total} mechanical hidden)"
    )

    return VisualScene(
        scene_id="c3_diff_map",
        title=f"C3 Container Impact Map — {diff_result.project_name}",
        subtitle=f"Changeset: {_ref_label(diff_result.changeset)} · Fixed Structural Containers",
        verdict=al.verdict,
        score=al.score,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        nodes=nodes,
        edges=edges,
    )


def _ordered_layer_rows(
    c3_graph: nx.DiGraph, comps: list[ComponentDiff], comp_by_id: dict[str, ComponentDiff]
) -> dict[int, list[str]]:
    """Component ids per topological layer, status-ranked then barycenter-ordered."""
    layer_map = _assign_topological_layers(c3_graph, comps)
    layers: dict[int, list[str]] = {}
    for cid, lyr in layer_map.items():
        layers.setdefault(lyr, []).append(cid)
    for lyr in sorted(layers):
        layers[lyr].sort(key=lambda cid: (_status_sort_rank(comp_by_id[cid].status), cid))
    _barycenter_sweep(layers, c3_graph)
    return layers


def _active_boundaries(diff_result: ChangesetDiffResult) -> list[BoundaryDiff]:
    active = [
        b
        for b in diff_result.boundary_diffs.values()
        if b.components_after or b.status != ChangeStatus.UNCHANGED
    ]
    active.sort(key=lambda b: (_status_sort_rank(b.status), b.id))
    return active


def _c3_canvas_width(layers: dict[int, list[str]], active_boundaries: list[BoundaryDiff]) -> float:
    max_row_items = max(
        [1]
        + [len(v) for v in layers.values()]
        + ([min(BOUNDARIES_PER_ROW, len(active_boundaries))] if active_boundaries else [])
    )
    return max(
        CANVAS_MIN_W, MARGIN_X * 2 + max_row_items * CARD_W + max(0, max_row_items - 1) * H_GAP
    )


def _actor_node(canvas_w: float, y: float) -> CanvasNode:
    return CanvasNode(
        id="actor_consumer",
        entity_id="actor_consumer",
        kind="actor",
        title="Developer / Consumer",
        subtitle="CLI / HTTP / Worker Entry",
        detail_line="",
        badge_text="ACTOR",
        status_key="actor",
        x=(canvas_w - ACTOR_W) / 2.0,
        y=y,
        width=ACTOR_W,
        height=ACTOR_H,
    )


def _place_component_rows(
    layers: dict[int, list[str]],
    comp_by_id: dict[str, ComponentDiff],
    violating_comps: set[str],
    canvas_w: float,
    curr_y: float,
    nodes: list[CanvasNode],
    node_box: dict[str, CanvasNode],
) -> float:
    """Center one row of container cards per layer; return the y below the last row."""
    max_comp_layer = max(layers, default=0)
    for lyr in range(max_comp_layer + 1):
        row_ids = layers.get(lyr, [])
        if not row_ids:
            continue
        row_total_w = len(row_ids) * CARD_W + (len(row_ids) - 1) * H_GAP
        start_x = (canvas_w - row_total_w) / 2.0
        for idx, cid in enumerate(row_ids):
            c_node = _component_node(
                comp_by_id[cid], start_x + idx * (CARD_W + H_GAP), curr_y, violating_comps
            )
            nodes.append(c_node)
            node_box[cid] = c_node
        curr_y += CARD_H + V_GAP
    return curr_y


def _component_node(c: ComponentDiff, x: float, y: float, violating_comps: set[str]) -> CanvasNode:
    delta_parts: list[str] = []
    if c.added_modules:
        delta_parts.append(f"+{len(c.added_modules)} new")
    if c.modified_modules:
        delta_parts.append(f"~{len(c.modified_modules)} mod")
    if c.removed_modules:
        delta_parts.append(f"-{len(c.removed_modules)} del")
    if c.mechanical_hidden_count > 0:
        delta_parts.append(f"{c.mechanical_hidden_count} mech hidden")

    mod_summary = (
        f"{len(c.modules_after)} mod ({', '.join(delta_parts)})"
        if delta_parts
        else f"{len(c.modules_after)} module(s) · unchanged"
    )
    coh_str = f"Cohesion {c.cohesion_after:.0%}"
    if c.cohesion_delta != 0 and c.base_id:
        coh_str += f" ({c.cohesion_delta:+.0%})"

    badge_txt = _badge_label(c.status)
    max_title_chars = max(16, int((CARD_W - (len(badge_txt) * 7 + 38)) / 7.8))
    return CanvasNode(
        id=c.id,
        entity_id=c.id,
        kind="component",
        title=_truncate(c.name, max_title_chars),
        subtitle=_truncate(f"{c.technology} · {coh_str}", 40),
        detail_line=_truncate(mod_summary, 42),
        badge_text=badge_txt,
        status_key=c.status.value,
        x=x,
        y=y,
        width=CARD_W,
        height=CARD_H,
        has_violation=c.id in violating_comps,
    )


def _place_boundary_rows(
    active_boundaries: list[BoundaryDiff],
    canvas_w: float,
    curr_y: float,
    nodes: list[CanvasNode],
    node_box: dict[str, CanvasNode],
) -> float:
    """Lay external boundaries out in centered rows of four; return the y below the last row."""
    for r_start in range(0, len(active_boundaries), BOUNDARIES_PER_ROW):
        chunk = active_boundaries[r_start : r_start + BOUNDARIES_PER_ROW]
        row_w = len(chunk) * BOUNDARY_W + (len(chunk) - 1) * BOUNDARY_H_GAP
        sx = (canvas_w - row_w) / 2.0
        for idx, b in enumerate(chunk):
            b_node = _boundary_node(b, sx + idx * (BOUNDARY_W + BOUNDARY_H_GAP), curr_y)
            nodes.append(b_node)
            node_box[b_node.id] = b_node
        curr_y += BOUNDARY_H + BOUNDARY_ROW_GAP
    return curr_y


def _boundary_node(b: BoundaryDiff, x: float, y: float) -> CanvasNode:
    st_key = b.status.value if b.status != ChangeStatus.UNCHANGED else "boundary"
    badge = f"EXT {_badge_label(b.status)}" if b.status != ChangeStatus.UNCHANGED else "EXTERNAL"
    max_b_chars = max(14, int((BOUNDARY_W - (len(badge) * 7 + 36)) / 7.8))
    return CanvasNode(
        id=f"ext_{b.id}",
        entity_id=b.id,
        kind="boundary",
        title=_truncate(b.name, max_b_chars),
        subtitle=_truncate(b.technology, 34),
        detail_line=f"Used by {len(b.components_after)} container(s)",
        badge_text=badge,
        status_key=st_key,
        x=x,
        y=y,
        width=BOUNDARY_W,
        height=BOUNDARY_H,
    )


def _c3_entry_edges(
    comps: list[ComponentDiff],
    actor_node: CanvasNode,
    node_box: dict[str, CanvasNode],
    canvas_w: float,
) -> list[CanvasEdge]:
    """Actor -> entrypoint container edges (first container when none is an entrypoint)."""
    entry_comps = [c for c in comps if c.is_entrypoint_component and c.id in node_box]
    if not entry_comps and comps:
        first_id = comps[0].id
        if first_id in node_box:
            entry_comps = [comps[0]]
    return [
        _route_directed_edge(
            src=actor_node,
            dst=node_box[ec.id],
            label="invokes",
            color=EDGE_ACTOR_COLOR,
            width=2.0,
            dashed=False,
            is_violation=False,
            canvas_w=canvas_w,
        )
        for ec in entry_comps
    ]


def _component_edge_style(ced: ComponentEdgeDiff) -> tuple[str, float, bool, str]:
    """(color, width, dashed, label) for one container dependency edge."""
    if ced.is_cycle_edge or ced.is_layer_inversion or ced.is_policy_violation:
        tag = "CYCLE" if ced.is_cycle_edge else "VIOLATION"
        return EDGE_VIOLATION_COLOR, 3.2, False, f"! {tag} (w={ced.weight_after:.1f})"
    if ced.status == ChangeStatus.ADDED:
        return EDGE_ADDED_COLOR, 2.6, False, f"+NEW w={ced.weight_after:.1f}"
    if ced.status == ChangeStatus.REMOVED:
        return EDGE_REMOVED_COLOR, 2.0, True, f"-DEL (was {ced.weight_before:.1f})"
    if abs(ced.weight_delta) >= WEIGHT_SHIFT_THRESHOLD:
        label = f"w={ced.weight_after:.1f} ({ced.weight_delta:+.1f})"
        return EDGE_WEIGHT_SHIFT_COLOR, 2.2, False, label
    return EDGE_NEUTRAL_COLOR, 1.6, False, f"w={ced.weight_after:.1f}"


def _boundary_link_edges(
    comps: list[ComponentDiff], node_box: dict[str, CanvasNode], canvas_w: float
) -> list[CanvasEdge]:
    """Dashed container -> external boundary usage edges, highlighted when newly added."""
    edges: list[CanvasEdge] = []
    for c in comps:
        if c.id not in node_box:
            continue
        for bid in c.external_boundary_ids:
            ext_key = f"ext_{bid}"
            if ext_key not in node_box:
                continue
            is_new_link = bid in c.added_boundary_ids
            edges.append(
                _route_directed_edge(
                    src=node_box[c.id],
                    dst=node_box[ext_key],
                    label="+uses" if is_new_link else "",
                    color=EDGE_ADDED_COLOR if is_new_link else EDGE_BOUNDARY_IDLE_COLOR,
                    width=2.2 if is_new_link else 1.3,
                    dashed=True,
                    is_violation=False,
                    canvas_w=canvas_w,
                )
            )
    return edges
