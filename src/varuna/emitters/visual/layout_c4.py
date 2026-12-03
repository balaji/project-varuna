"""Layout for the C4 Module Blast-Radius scene grouped into fixed C3 container swimlanes."""

from __future__ import annotations

from dataclasses import dataclass

from varuna.emitters.visual.graph_layout import (
    _assign_topological_layers,
    _component_dag,
    _module_order_key,
    _route_directed_edge,
    _violating_endpoint_ids,
)
from varuna.emitters.visual.palette import (
    EDGE_ADDED_COLOR,
    EDGE_CONTRACT_TAINT_COLOR,
    EDGE_NEUTRAL_COLOR,
    EDGE_REMOVED_COLOR,
    EDGE_VIOLATION_COLOR,
    _swimlane_colors,
)
from varuna.emitters.visual.scene import (
    HEADER_HEIGHT,
    CanvasEdge,
    CanvasNode,
    CanvasSwimlane,
    VisualScene,
)
from varuna.emitters.visual.text import (
    _badge_label,
    _format_module_symbol_delta,
    _ref_label,
    _truncate,
)
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    ComponentDiff,
    EdgeDiff,
    ModuleDiff,
)

# --- Module cards & swimlanes ---
MOD_W = 290.0
MOD_H = 100.0
MOD_H_GAP = 28.0
MOD_V_GAP = 28.0
LANE_PAD_X = 26.0
LANE_HEADER_H = 54.0
LANE_PAD_BOTTOM = 44.0
LANE_GAP = 52.0
MAX_COLS = 4
LANE_MIN_W = 580.0
LANE_TITLE_CHAR_PX = 8.2
LANE_SUBTITLE_CHAR_PX = 6.8
LANE_TEXT_PAD = 64.0
LANE_DEFAULT_MAX_W = 640.0
LANE_SIDE_MARGIN = 140.0

# --- Canvas ---
CANVAS_MIN_W = 1160.0
CANVAS_MIN_H = 620.0
CANVAS_BOTTOM_PAD = 24.0
CONTENT_TOP_GAP = 30.0

# --- Clean (empty blast radius) notice ---
NOTICE_CANVAS_W = 1040.0
NOTICE_CANVAS_H = 400.0
NOTICE_W = 560.0
NOTICE_H = 115.0
NOTICE_TOP_GAP = 70.0

# --- Edge filtering ---
BUNDLED_SINK_MIN_IN_DEGREE = 5
SINK_EDGE_PRUNE_MIN_VISIBLE = 8
MAX_LABELLED_EDGE_PAIRS = 14
EDGE_LABEL_MAX_CHARS = 24

CHANGED_STATUSES = (ChangeStatus.ADDED, ChangeStatus.MODIFIED, ChangeStatus.REMOVED)


@dataclass(frozen=True)
class _LaneSpec:
    cid: str
    title: str
    subtitle: str
    hidden_count: int
    cols: int
    width: float


def build_c4_blast_radius_scene(
    diff_result: ChangesetDiffResult,
    hop_level: int = 1,
) -> VisualScene:
    """
    Build deterministic C4 Module Blast-Radius Diagram grouped into Fixed C3 Container Swimlanes,
    showing mechanical hidden counts and clearly tagging CONTRACT_MUTATING modules.
    """
    al = diff_result.alignment
    hop_label = _hop_label(hop_level)
    mech_total = len(diff_result.collapsed_mechanical_modules)
    banner = (
        f"Scope: {hop_label}  |  Fitness Gate: {al.fitness_gate.value} ({al.score:.0f}/100)  |  "
        f"Active 0-Hop: {len(diff_result.blast_radius_0hop)}  |  Mechanical Hidden: {mech_total}"
    )
    visible_set = set(
        diff_result.blast_radius_0hop
        if hop_level == 0
        else diff_result.blast_radius_1hop
        if hop_level == 1
        else diff_result.blast_radius_2hop
    )

    swimlanes: list[CanvasSwimlane] = []
    nodes: list[CanvasNode] = []
    edges: list[CanvasEdge] = []
    if not visible_set:
        canvas_w = NOTICE_CANVAS_W
        canvas_h = NOTICE_CANVAS_H
        nodes.append(_clean_notice_node(diff_result, mech_total, canvas_w))
    else:
        comp_by_id = {c.id: c for c in diff_result.component_diffs}
        comp_to_visible_mods = _group_visible_modules(diff_result, visible_set)
        lane_specs = _lane_specs(diff_result, comp_by_id, comp_to_visible_mods)
        max_lane_w = max((sp.width for sp in lane_specs), default=LANE_DEFAULT_MAX_W)
        canvas_w = max(CANVAS_MIN_W, max_lane_w + LANE_SIDE_MARGIN)

        node_box: dict[str, CanvasNode] = {}
        curr_y = _place_swimlanes(
            diff_result,
            lane_specs,
            comp_by_id,
            comp_to_visible_mods,
            canvas_w,
            swimlanes,
            nodes,
            node_box,
        )
        canvas_h = max(CANVAS_MIN_H, curr_y + CANVAS_BOTTOM_PAD)
        edges = _c4_edges(diff_result, node_box, visible_set, canvas_w)

    return VisualScene(
        scene_id=f"c4_blast_hop{hop_level}",
        title=f"C4 Changeset Blast Radius — {diff_result.project_name}",
        subtitle=f"Changeset: {_ref_label(diff_result.changeset)} · {hop_label}",
        verdict=al.verdict,
        score=al.score,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        swimlanes=swimlanes,
        nodes=nodes,
        edges=edges,
    )


def _hop_label(hop_level: int) -> str:
    if hop_level == 0:
        return "0-Hop (Changed Modules Only)"
    if hop_level == 1:
        return "1-Hop Blast Radius (Changed + Direct Callers/Callees)"
    return "2-Hop Extended Neighborhood"


def _clean_notice_node(
    diff_result: ChangesetDiffResult, mech_total: int, canvas_w: float
) -> CanvasNode:
    sub_msg = (
        f"{mech_total} mechanical-only edit(s) collapsed out of blast radius."
        if mech_total > 0
        else "Working tree / commit range matches architectural baseline."
    )
    head = diff_result.head_summary
    return CanvasNode(
        id="clean_changeset_notice",
        entity_id="clean_changeset_notice",
        kind="notice",
        title="Zero Architectural Module Deltas in Blast Radius",
        subtitle=sub_msg,
        detail_line=f"{head.module_count} modules across {head.component_count} structural containers verified.",
        badge_text="CLEAN",
        status_key=ChangeStatus.ADDED.value,
        x=(canvas_w - NOTICE_W) / 2.0,
        y=HEADER_HEIGHT + NOTICE_TOP_GAP,
        width=NOTICE_W,
        height=NOTICE_H,
    )


def _group_visible_modules(
    diff_result: ChangesetDiffResult, visible_set: set[str]
) -> dict[str, list[ModuleDiff]]:
    comp_to_visible_mods: dict[str, list[ModuleDiff]] = {}
    for mid in sorted(visible_set):
        md = diff_result.module_diffs.get(mid)
        if not md:
            continue
        cid = md.component_after or md.component_before or "comp_unassigned"
        comp_to_visible_mods.setdefault(cid, []).append(md)
    return comp_to_visible_mods


def _sorted_lane_ids(
    diff_result: ChangesetDiffResult,
    comp_by_id: dict[str, ComponentDiff],
    comp_to_visible_mods: dict[str, list[ModuleDiff]],
) -> list[str]:
    """Container lanes ordered by topological layer, changed-first, then id."""
    c3_graph = _component_dag(comp_to_visible_mods, diff_result.component_edge_diffs)
    active_comp_objs = [comp_by_id[cid] for cid in comp_to_visible_mods if cid in comp_by_id]
    comp_layers = _assign_topological_layers(c3_graph, active_comp_objs)
    return sorted(
        comp_to_visible_mods.keys(),
        key=lambda cid: (
            comp_layers.get(cid, 1),
            0 if cid in comp_by_id and comp_by_id[cid].status != ChangeStatus.UNCHANGED else 1,
            cid,
        ),
    )


def _lane_specs(
    diff_result: ChangesetDiffResult,
    comp_by_id: dict[str, ComponentDiff],
    comp_to_visible_mods: dict[str, list[ModuleDiff]],
) -> list[_LaneSpec]:
    """Pre-calculate swimlane titles/subtitles so lane widths never clip header text."""
    lane_specs: list[_LaneSpec] = []
    for cid in _sorted_lane_ids(diff_result, comp_by_id, comp_to_visible_mods):
        mods = comp_to_visible_mods[cid]
        c_meta = comp_by_id.get(cid)
        c_title = f"{c_meta.name} ({cid})" if c_meta else cid
        total_in_comp = (
            len(set(c_meta.modules_after) | set(c_meta.removed_modules)) if c_meta else len(mods)
        )
        mech_hidden = c_meta.mechanical_hidden_count if c_meta else 0
        unchanged_hidden = max(0, total_in_comp - len(mods) - mech_hidden)
        sub_parts = [c_meta.technology] if c_meta and c_meta.technology else []
        if mech_hidden > 0:
            sub_parts.append(f"+{mech_hidden} mechanical edit(s) hidden")
        if unchanged_hidden > 0:
            sub_parts.append(f"+{unchanged_hidden} unchanged collapsed")
        sub_str = " · ".join(sub_parts)
        cols = min(MAX_COLS, len(mods))
        cards_w = cols * MOD_W + max(0, cols - 1) * MOD_H_GAP + LANE_PAD_X * 2
        text_min_w = (
            len(c_title) * LANE_TITLE_CHAR_PX + len(sub_str) * LANE_SUBTITLE_CHAR_PX + LANE_TEXT_PAD
        )
        req_lane_w = max(LANE_MIN_W, cards_w, text_min_w)
        lane_specs.append(
            _LaneSpec(cid, c_title, sub_str, unchanged_hidden + mech_hidden, cols, req_lane_w)
        )
    return lane_specs


def _place_swimlanes(
    diff_result: ChangesetDiffResult,
    lane_specs: list[_LaneSpec],
    comp_by_id: dict[str, ComponentDiff],
    comp_to_visible_mods: dict[str, list[ModuleDiff]],
    canvas_w: float,
    swimlanes: list[CanvasSwimlane],
    nodes: list[CanvasNode],
    node_box: dict[str, CanvasNode],
) -> float:
    """Stack one centered swimlane per container with its module cards; return the next free y."""
    violating_mods = _violating_endpoint_ids(diff_result.edge_diffs)
    curr_y = HEADER_HEIGHT + CONTENT_TOP_GAP
    for spec in lane_specs:
        mods = comp_to_visible_mods[spec.cid]
        mods.sort(key=lambda m: (_module_order_key(m), m.id))
        c_meta = comp_by_id.get(spec.cid)
        c_status = c_meta.status.value if c_meta else ChangeStatus.MODIFIED.value
        cols = spec.cols
        lane_w = spec.width

        rows = (len(mods) + cols - 1) // cols
        lane_h = LANE_HEADER_H + rows * MOD_H + max(0, rows - 1) * MOD_V_GAP + LANE_PAD_BOTTOM
        lane_x = (canvas_w - lane_w) / 2.0

        lane_fill, lane_stroke = _swimlane_colors(c_status)
        swimlanes.append(
            CanvasSwimlane(
                id=spec.cid,
                title=spec.title,
                subtitle=spec.subtitle,
                status=c_status,
                hidden_count=spec.hidden_count,
                x=lane_x,
                y=curr_y,
                width=lane_w,
                height=lane_h,
                fill=lane_fill,
                stroke=lane_stroke,
            )
        )

        for idx, md in enumerate(mods):
            r = idx // cols
            c_idx = idx % cols
            items_in_this_row = min(cols, len(mods) - r * cols)
            row_content_w = items_in_this_row * MOD_W + max(0, items_in_this_row - 1) * MOD_H_GAP
            row_start_x = lane_x + (lane_w - row_content_w) / 2.0
            mx = row_start_x + c_idx * (MOD_W + MOD_H_GAP)
            my = curr_y + LANE_HEADER_H + r * (MOD_H + MOD_V_GAP)
            m_node = _module_node(md, mx, my, violating_mods)
            nodes.append(m_node)
            node_box[md.id] = m_node

        curr_y += lane_h + LANE_GAP
    return curr_y


def _module_node(md: ModuleDiff, x: float, y: float, violating_mods: set[str]) -> CanvasNode:
    is_contract_mut = md.change_classification == ChangeClassification.CONTRACT_MUTATING or bool(
        md.mutated_contracts
    )
    detail = _format_module_symbol_delta(md)
    if md.is_utility_sink_after and md.in_degree_after >= BUNDLED_SINK_MIN_IN_DEGREE:
        detail = f"Bundled sink (in={md.in_degree_after}) · {detail}"
    churn_str = (
        f"+{md.lines_added}/-{md.lines_removed} LOC"
        if md.status in CHANGED_STATUSES
        else f"{md.loc_after} LOC · in={md.in_degree_after} out={md.out_degree_after}"
    )

    if is_contract_mut:
        m_badge = "CONTRACT Δ"
        st_key = "contract_mutating"
    else:
        m_badge = _badge_label(md.status)
        st_key = md.status.value

    max_m_chars = max(14, int((MOD_W - (len(m_badge) * 7 + 36)) / 7.8))
    return CanvasNode(
        id=md.id,
        entity_id=md.id,
        kind="module",
        title=_truncate(md.name, max_m_chars),
        subtitle=_truncate(f"{md.relative_path} ({churn_str})", 39),
        detail_line=_truncate(detail, 39),
        badge_text=m_badge,
        status_key=st_key,
        x=x,
        y=y,
        width=MOD_W,
        height=MOD_H,
        has_violation=md.id in violating_mods or bool(md.stub_functions),
    )


def _c4_pair_groups(
    diff_result: ChangesetDiffResult, node_box: dict[str, CanvasNode], visible_set: set[str]
) -> dict[tuple[str, str], list[EdgeDiff]]:
    """Group drawable module edges by (source, target), dropping noisy bundled-sink fan-in."""
    pair_groups: dict[tuple[str, str], list[EdgeDiff]] = {}
    for ed in diff_result.edge_diffs:
        if ed.source in node_box and ed.target in node_box and ed.source != ed.target:
            s_md = diff_result.module_diffs[ed.source]
            d_md = diff_result.module_diffs[ed.target]
            s_changed = s_md.status in CHANGED_STATUSES
            d_changed = d_md.status in CHANGED_STATUSES
            is_viol = ed.is_cycle_edge or ed.is_layer_inversion or ed.is_policy_violation
            has_taint = bool(ed.tainted_contracts)
            if (
                not is_viol
                and d_md.is_utility_sink_after
                and d_md.in_degree_after >= BUNDLED_SINK_MIN_IN_DEGREE
                and s_md.component_after != d_md.component_after
                and len(visible_set) > SINK_EDGE_PRUNE_MIN_VISIBLE
            ):
                continue
            if s_changed or d_changed or is_viol or has_taint:
                pair_groups.setdefault((ed.source, ed.target), []).append(ed)
    return pair_groups


def _c4_edges(
    diff_result: ChangesetDiffResult,
    node_box: dict[str, CanvasNode],
    visible_set: set[str],
    canvas_w: float,
) -> list[CanvasEdge]:
    pair_groups = _c4_pair_groups(diff_result, node_box, visible_set)
    show_c4_edge_labels = len(pair_groups) <= MAX_LABELLED_EDGE_PAIRS
    edges: list[CanvasEdge] = []
    for (src_id, dst_id), eds in sorted(pair_groups.items()):
        is_viol = any(e.is_cycle_edge or e.is_layer_inversion or e.is_policy_violation for e in eds)
        color, width, dashed, label = _module_edge_style(eds, is_viol, show_c4_edge_labels)
        edges.append(
            _route_directed_edge(
                src=node_box[src_id],
                dst=node_box[dst_id],
                label=_truncate(label, EDGE_LABEL_MAX_CHARS),
                color=color,
                width=width,
                dashed=dashed,
                is_violation=is_viol,
                canvas_w=canvas_w,
            )
        )
    return edges


def _module_edge_style(
    eds: list[EdgeDiff], is_viol: bool, show_labels: bool
) -> tuple[str, float, bool, str]:
    """(color, width, dashed, label) for one grouped module dependency edge."""
    tainted: list[str] = []
    syms: list[str] = []
    for e in eds:
        for tc in e.tainted_contracts:
            if tc not in tainted:
                tainted.append(tc)
        for s in e.symbols:
            short_s = s.split(".")[-1]
            if short_s and short_s not in syms:
                syms.append(short_s)

    if is_viol:
        v_tag = (
            "CYCLE"
            if any(e.is_cycle_edge for e in eds)
            else "POLICY"
            if any(e.is_policy_violation for e in eds)
            else "INVERSION"
        )
        label = f"! {v_tag}: {syms[0]}" if syms else f"! {v_tag}"
        return EDGE_VIOLATION_COLOR, 3.0, False, label
    if tainted:
        return EDGE_CONTRACT_TAINT_COLOR, 2.5, False, f"Δ {tainted[0]}"
    if any(e.status == ChangeStatus.ADDED for e in eds):
        label = (f"+{syms[0]}" if syms else f"+{eds[0].kind.value}") if show_labels else ""
        return EDGE_ADDED_COLOR, 2.3, False, label
    if all(e.status == ChangeStatus.REMOVED for e in eds):
        return EDGE_REMOVED_COLOR, 1.9, True, f"-{eds[0].kind.value}" if show_labels else ""
    return EDGE_NEUTRAL_COLOR, 1.4, False, ""
