"""Graph layout primitives shared by the C3/C4 scenes: layering, ordering, and edge routing."""

from __future__ import annotations

from collections.abc import Iterable

import networkx as nx

from varuna.emitters.visual.palette import STATUS_SORT_RANK, STATUS_SORT_RANK_DEFAULT
from varuna.emitters.visual.scene import CanvasEdge, CanvasNode
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangeStatus,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    ModuleDiff,
)

# --- Edge routing geometry ---
PORT_SHIFT_SPAN = 400.0  # horizontal distance at which the exit port shift saturates
PORT_SHIFT_RATIO = 0.22  # max exit port shift as a fraction of the source width
DST_PORT_SHIFT_RATIO = 0.6  # entry port shift relative to the exit port shift
DOWNWARD_TOLERANCE = 8.0  # overlap allowed while still treating dst as "below" src
BOW_MIN_VERTICAL_SPAN = 210.0
BOW_MAX_HORIZONTAL_OFFSET = 180.0
BOW_OFFSET_X = 155.0
BOW_FIRST_CONTROL = 0.28
BOW_SECOND_CONTROL = 0.72
SAME_ROW_RATIO = 0.75  # |dy| below this fraction of src height counts as the same row
ADJACENT_EXTRA_SPAN = 64.0
ARCH_PORT_OFFSET = 18.0
ARCH_ABOVE_GAP = 34.0
ARCH_BELOW_GAP = 38.0
SIDE_CHANNEL_MARGIN = 28.0
SIDE_CHANNEL_GAP = 64.0
BARYCENTER_NO_PREDECESSOR = 999.0


def _status_sort_rank(status: ChangeStatus) -> int:
    return STATUS_SORT_RANK.get(status, STATUS_SORT_RANK_DEFAULT)


def _module_order_key(md: ModuleDiff) -> int:
    if md.status == ChangeStatus.BLAST_CALLER:
        return 0
    if md.change_classification == ChangeClassification.CONTRACT_MUTATING or md.mutated_contracts:
        return 1
    if md.status == ChangeStatus.ADDED:
        return 2
    if md.status == ChangeStatus.MODIFIED:
        return 3
    if md.status == ChangeStatus.REMOVED:
        return 4
    if md.status == ChangeStatus.BLAST_CALLEE:
        return 5
    return 6


def _component_dag(
    node_ids: Iterable[str], component_edge_diffs: list[ComponentEdgeDiff]
) -> nx.DiGraph:
    """Container DAG of live, non-cycle, non-inversion edges between the given component ids."""
    dag = nx.DiGraph()
    for cid in node_ids:
        dag.add_node(cid)
    for ced in component_edge_diffs:
        if (
            ced.status != ChangeStatus.REMOVED
            and ced.source in dag
            and ced.target in dag
            and not ced.is_cycle_edge
            and not ced.is_layer_inversion
        ):
            dag.add_edge(ced.source, ced.target)
    return dag


def _violating_endpoint_ids(edges: Iterable[EdgeDiff | ComponentEdgeDiff]) -> set[str]:
    """Ids at either end of any cycle, layer-inversion, or policy-violating edge."""
    violating: set[str] = set()
    for ed in edges:
        if ed.is_cycle_edge or ed.is_layer_inversion or ed.is_policy_violation:
            violating.add(ed.source)
            violating.add(ed.target)
    return violating


def _assign_topological_layers(
    dag: nx.DiGraph,
    comps: list[ComponentDiff],
) -> dict[str, int]:
    comp_map = {c.id: c for c in comps}
    work = dag.copy()
    while not nx.is_directed_acyclic_graph(work):
        cyc = next(nx.simple_cycles(work))
        work.remove_edge(cyc[-1], cyc[0])

    layers: dict[str, int] = {}
    for cid in nx.topological_sort(work):
        preds = list(work.predecessors(cid))
        c_obj = comp_map.get(cid)
        if c_obj and c_obj.is_entrypoint_component and not preds:
            layers[cid] = 0
        elif preds:
            layers[cid] = max(layers[p] for p in preds) + 1
        else:
            layers[cid] = 0

    if layers:
        max_l = max(layers.values())
        for cid, c_obj in comp_map.items():
            if c_obj.is_utility_sink_component and max_l >= 1:
                layers[cid] = max(
                    layers.get(cid, 0),
                    max_l
                    + (
                        0
                        if list(layers.values()).count(max_l) == 1 and layers.get(cid) == max_l
                        else 1
                    ),
                )

    distinct = sorted(set(layers.values()))
    remap = {old: idx for idx, old in enumerate(distinct)}
    return {cid: remap[lyr] for cid, lyr in layers.items()}


def _barycenter_sweep(layers: dict[int, list[str]], dag: nx.DiGraph) -> None:
    for lyr in sorted(layers):
        if lyr == 0:
            continue
        prev_order = {nid: idx for idx, nid in enumerate(layers.get(lyr - 1, []))}
        if not prev_order:
            continue

        def bary_key(nid: str, order_map: dict[str, int] = prev_order) -> tuple[float, str]:
            preds = [order_map[p] for p in dag.predecessors(nid) if p in order_map]
            avg = sum(preds) / float(len(preds)) if preds else BARYCENTER_NO_PREDECESSOR
            return (avg, nid)

        layers[lyr].sort(key=bary_key)


def _route_directed_edge(
    src: CanvasNode,
    dst: CanvasNode,
    label: str,
    color: str,
    width: float,
    dashed: bool,
    is_violation: bool,
    canvas_w: float,
) -> CanvasEdge:
    if dst.y >= src.y + src.height - DOWNWARD_TOLERANCE:
        pts = _downward_route_points(src, dst, canvas_w)
        is_upward = False
    elif abs((dst.y + dst.height / 2.0) - (src.y + src.height / 2.0)) < src.height * SAME_ROW_RATIO:
        pts, going_right = _same_row_route_points(src, dst, is_violation)
        is_upward = is_violation or not going_right
    else:
        pts = _side_channel_route_points(src, dst, canvas_w)
        is_upward = True
    return CanvasEdge(
        source_id=src.id,
        target_id=dst.id,
        points=pts,
        label=label,
        color=color,
        width=width,
        dashed=dashed,
        is_violation=is_violation,
        is_upward=is_upward,
    )


def _downward_route_points(
    src: CanvasNode, dst: CanvasNode, canvas_w: float
) -> list[tuple[float, float]]:
    """Bottom-port to top-port cubic, bowed sideways when the drop is long and nearly vertical."""
    src_cx = src.x + src.width / 2.0
    dst_cx = dst.x + dst.width / 2.0
    dx_norm = max(-1.0, min(1.0, (dst_cx - src_cx) / PORT_SHIFT_SPAN))
    port_shift = dx_norm * (src.width * PORT_SHIFT_RATIO)

    p0 = (src_cx + port_shift, src.y + src.height)
    p3 = (dst_cx - port_shift * DST_PORT_SHIFT_RATIO, dst.y)
    vert_span = p3[1] - p0[1]
    if vert_span > BOW_MIN_VERTICAL_SPAN and abs(src_cx - dst_cx) < BOW_MAX_HORIZONTAL_OFFSET:
        side = -1.0 if src_cx < canvas_w / 2.0 else 1.0
        bow_x = src_cx + side * BOW_OFFSET_X
        return [
            p0,
            (bow_x, p0[1] + vert_span * BOW_FIRST_CONTROL),
            (bow_x, p0[1] + vert_span * BOW_SECOND_CONTROL),
            p3,
        ]
    mid_y = (p0[1] + p3[1]) / 2.0
    return [p0, (p0[0], mid_y), (p3[0], mid_y), p3]


def _same_row_route_points(
    src: CanvasNode, dst: CanvasNode, is_violation: bool
) -> tuple[list[tuple[float, float]], bool]:
    """Side-to-side link for neighbours, otherwise an arch above (rightward) or below (leftward)."""
    src_cx = src.x + src.width / 2.0
    dst_cx = dst.x + dst.width / 2.0
    src_cy = src.y + src.height / 2.0
    dst_cy = dst.y + dst.height / 2.0
    going_right = dst_cx > src_cx
    horiz_span = abs(dst_cx - src_cx)
    if horiz_span <= src.width + ADJACENT_EXTRA_SPAN and not is_violation:
        p0 = (src.x + src.width if going_right else src.x, src_cy)
        p3 = (dst.x if going_right else dst.x + dst.width, dst_cy)
        pts = [p0, ((p0[0] + p3[0]) / 2.0, src_cy), ((p0[0] + p3[0]) / 2.0, dst_cy), p3]
    elif going_right:
        p0 = (src_cx + ARCH_PORT_OFFSET, src.y)
        p3 = (dst_cx - ARCH_PORT_OFFSET, dst.y)
        arch_y = min(src.y, dst.y) - ARCH_ABOVE_GAP
        pts = [p0, (p0[0], arch_y), (p3[0], arch_y), p3]
    else:
        p0 = (src_cx - ARCH_PORT_OFFSET, src.y + src.height)
        p3 = (dst_cx + ARCH_PORT_OFFSET, dst.y + dst.height)
        arch_y = max(src.y + src.height, dst.y + dst.height) + ARCH_BELOW_GAP
        pts = [p0, (p0[0], arch_y), (p3[0], arch_y), p3]
    return pts, going_right


def _side_channel_route_points(
    src: CanvasNode, dst: CanvasNode, canvas_w: float
) -> list[tuple[float, float]]:
    """Upward edge routed through an outer side channel on the source's half of the canvas."""
    src_cx = src.x + src.width / 2.0
    src_cy = src.y + src.height / 2.0
    dst_cy = dst.y + dst.height / 2.0
    use_right = src_cx >= canvas_w / 2.0
    p0 = (src.x + src.width if use_right else src.x, src_cy)
    p3 = (dst.x + dst.width if use_right else dst.x, dst_cy)
    outer_x = (
        min(
            canvas_w - SIDE_CHANNEL_MARGIN,
            max(src.x + src.width, dst.x + dst.width) + SIDE_CHANNEL_GAP,
        )
        if use_right
        else max(SIDE_CHANNEL_MARGIN, min(src.x, dst.x) - SIDE_CHANNEL_GAP)
    )
    return [p0, (outer_x, p0[1]), (outer_x, p3[1]), p3]
