"""Deterministic layout engine for V2 Surface/Layer DSM, Temporal Sequence Flow, C3 Containers, and C4 Blast Radius."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field

import networkx as nx

from varuna.models.diff_schema import (
    AlignmentVerdict,
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    ComponentDiff,
    FitnessGateStatus,
    FlowStep,
    MatrixCell,
    ModuleDiff,
    TemporalFlowTrace,
)


@dataclass
class VisualStyle:
    fill: str
    stroke: str
    badge_bg: str
    badge_fg: str
    text_primary: str = "#0F172A"
    text_secondary: str = "#475569"
    dashed: bool = False
    stroke_width: float = 2.0


STATUS_STYLES: dict[str, VisualStyle] = {
    ChangeStatus.ADDED.value: VisualStyle(
        fill="#ECFDF5",
        stroke="#10B981",
        badge_bg="#059669",
        badge_fg="#FFFFFF",
        stroke_width=2.5,
    ),
    ChangeStatus.MODIFIED.value: VisualStyle(
        fill="#FFFBEB",
        stroke="#F59E0B",
        badge_bg="#D97706",
        badge_fg="#FFFFFF",
        stroke_width=2.5,
    ),
    ChangeStatus.REMOVED.value: VisualStyle(
        fill="#FEF2F2",
        stroke="#EF4444",
        badge_bg="#DC2626",
        badge_fg="#FFFFFF",
        dashed=True,
        stroke_width=2.2,
    ),
    ChangeStatus.BLAST_CALLER.value: VisualStyle(
        fill="#EFF6FF",
        stroke="#3B82F6",
        badge_bg="#2563EB",
        badge_fg="#FFFFFF",
        stroke_width=1.8,
    ),
    ChangeStatus.BLAST_CALLEE.value: VisualStyle(
        fill="#F0F9FF",
        stroke="#0EA5E9",
        badge_bg="#0284C7",
        badge_fg="#FFFFFF",
        stroke_width=1.8,
    ),
    ChangeStatus.UNCHANGED.value: VisualStyle(
        fill="#F8FAFC",
        stroke="#94A3B8",
        badge_bg="#64748B",
        badge_fg="#FFFFFF",
        stroke_width=1.5,
    ),
    "contract_mutating": VisualStyle(
        fill="#FDF4FF",
        stroke="#C026D3",
        badge_bg="#A21CAF",
        badge_fg="#FFFFFF",
        stroke_width=2.6,
    ),
    "actor": VisualStyle(
        fill="#F0FDF4",
        stroke="#16A34A",
        badge_bg="#15803D",
        badge_fg="#FFFFFF",
        stroke_width=2.0,
    ),
    "boundary": VisualStyle(
        fill="#EEF2FF",
        stroke="#6366F1",
        badge_bg="#4F46E5",
        badge_fg="#FFFFFF",
        dashed=True,
        stroke_width=1.8,
    ),
}

VERDICT_COLORS: dict[AlignmentVerdict, tuple[str, str]] = {
    AlignmentVerdict.ALIGNED: ("#059669", "#ECFDF5"),
    AlignmentVerdict.DRIFTING: ("#D97706", "#FFFBEB"),
    AlignmentVerdict.DEVIATED: ("#DC2626", "#FEF2F2"),
}

FITNESS_GATE_COLORS: dict[FitnessGateStatus, tuple[str, str]] = {
    FitnessGateStatus.PASS: ("#059669", "#ECFDF5"),
    FitnessGateStatus.NEW_DEVIATION: ("#D97706", "#FFFBEB"),
    FitnessGateStatus.CRITICAL_VIOLATION: ("#DC2626", "#FEF2F2"),
}


@dataclass
class CanvasSwimlane:
    id: str
    title: str
    subtitle: str
    status: str
    hidden_count: int
    x: float
    y: float
    width: float
    height: float
    fill: str = "#F1F5F9"
    stroke: str = "#CBD5E1"


@dataclass
class CanvasNode:
    id: str
    entity_id: str
    kind: str  # "component" | "module" | "actor" | "boundary" | "notice"
    title: str
    subtitle: str
    detail_line: str
    badge_text: str
    status_key: str
    x: float
    y: float
    width: float
    height: float
    has_violation: bool = False


@dataclass
class CanvasEdge:
    source_id: str
    target_id: str
    points: list[tuple[float, float]]
    label: str = ""
    color: str = "#64748B"
    width: float = 1.8
    dashed: bool = False
    is_violation: bool = False
    is_upward: bool = False


@dataclass
class VisualScene:
    scene_id: str
    title: str
    subtitle: str
    verdict: AlignmentVerdict
    score: float
    metrics_banner: str
    width: float
    height: float
    swimlanes: list[CanvasSwimlane] = field(default_factory=list)
    nodes: list[CanvasNode] = field(default_factory=list)
    edges: list[CanvasEdge] = field(default_factory=list)


# --- V2 Surface & Layer Matrix Scene Dataclasses ---


@dataclass
class DsmHeaderBox:
    index: int
    code: str
    label: str
    sublabel: str
    x: float
    y: float
    width: float
    height: float
    is_row: bool
    entity_id: str = ""


@dataclass
class DsmCellBox:
    row_idx: int
    col_idx: int
    x: float
    y: float
    width: float
    height: float
    kind: str
    line1: str
    line2: str
    fill: str
    stroke: str
    stroke_width: float
    text1_color: str
    text2_color: str
    pill_bg: str = ""
    pill_fg: str = ""
    dashed: bool = False


@dataclass
class SurfaceDeltaCard:
    x: float
    y: float
    width: float
    height: float
    title: str
    subtitle: str
    detail: str
    badge_text: str
    fill: str
    stroke: str
    badge_bg: str
    badge_fg: str
    text_primary: str = "#0F172A"
    text_secondary: str = "#475569"
    entity_id: str = ""
    entity_kind: str = ""


@dataclass
class SurfaceMatrixScene:
    scene_id: str
    title: str
    subtitle: str
    verdict: AlignmentVerdict
    score: float
    fitness_gate: FitnessGateStatus
    metrics_banner: str
    width: float
    height: float
    left_panel_rect: tuple[float, float, float, float]
    left_panel_title: str
    left_panel_subtitle: str
    right_panel_rect: tuple[float, float, float, float]
    right_panel_title: str
    right_panel_subtitle: str
    corner_box: tuple[float, float, float, float]
    col_headers: list[DsmHeaderBox] = field(default_factory=list)
    row_headers: list[DsmHeaderBox] = field(default_factory=list)
    cells: list[DsmCellBox] = field(default_factory=list)
    matrix_footer_lines: list[str] = field(default_factory=list)
    matrix_footer_pos: tuple[float, float] = (0.0, 0.0)
    right_section_headers: list[tuple[float, float, str]] = field(default_factory=list)
    right_cards: list[SurfaceDeltaCard] = field(default_factory=list)


# --- V2 Temporal Sequence Flow Scene Dataclasses ---


@dataclass
class LifelineColumnBox:
    col_idx: int
    role_title: str
    instance_subtitle: str
    center_x: float
    header_x: float
    header_y: float
    header_w: float
    header_h: float
    stem_top_y: float
    stem_bottom_y: float
    fill: str
    stroke: str


@dataclass
class SequenceActivationBox:
    x: float
    y: float
    width: float
    height: float
    fill: str
    stroke: str
    is_violation: bool = False


@dataclass
class SequenceCallArrow:
    step_num: int
    from_x: float
    to_x: float
    y: float
    is_self_call: bool
    label: str
    color: str
    dashed: bool = False
    is_violation: bool = False
    contract_pill: str = ""
    side_effect_pill: str = ""
    violation_pill: str = ""
    entity_id: str = ""


@dataclass
class TracePanelLayout:
    trace_idx: int
    title: str
    trigger_badge: str
    x: float
    y: float
    width: float
    height: float
    lifelines: list[LifelineColumnBox] = field(default_factory=list)
    activations: list[SequenceActivationBox] = field(default_factory=list)
    calls: list[SequenceCallArrow] = field(default_factory=list)
    is_empty_placeholder: bool = False
    empty_title: str = ""
    empty_subtitle: str = ""


@dataclass
class TemporalFlowScene:
    scene_id: str
    title: str
    subtitle: str
    verdict: AlignmentVerdict
    score: float
    fitness_gate: FitnessGateStatus
    metrics_banner: str
    width: float
    height: float
    trace_panels: list[TracePanelLayout] = field(default_factory=list)
    footer_banner: str = ""
    footer_y: float = 0.0


HEADER_HEIGHT = 128.0

LIFELINE_ROLES: list[tuple[str, str, str]] = [
    ("Actor / Trigger", "#F0FDF4", "#16A34A"),
    ("Entrypoint", "#EFF6FF", "#2563EB"),
    ("Service", "#F8FAFC", "#475569"),
    ("Repository / Contract", "#FDF4FF", "#9333EA"),
    ("External Boundary", "#EEF2FF", "#4F46E5"),
]


def build_surface_matrix_scene(diff_result: ChangesetDiffResult) -> SurfaceMatrixScene:
    """Build executive V2 Surface & Layer Dependency Structure Matrix (DSM) + Surface Delta scene."""
    cs = diff_result.changeset
    al = diff_result.alignment
    sm = diff_result.surface_matrix
    comp_by_id = {c.id: c for c in diff_result.component_diffs}
    comp_by_ns = {
        c.dominant_namespace: c for c in diff_result.component_diffs if c.dominant_namespace
    }

    # Determine ordered layers (fallback to topological component order if view not populated yet)
    raw_layers = list(sm.layer_order)
    cell_lookup: dict[tuple[str, str], MatrixCell] = {
        (mc.row_layer, mc.col_layer): mc for mc in sm.matrix_cells
    }
    if not raw_layers and diff_result.component_diffs:
        c3_dag = nx.DiGraph()
        for c in diff_result.component_diffs:
            c3_dag.add_node(c.id)
        for ced in diff_result.component_edge_diffs:
            if (
                ced.status != ChangeStatus.REMOVED
                and ced.source in comp_by_id
                and ced.target in comp_by_id
                and not ced.is_cycle_edge
                and not ced.is_layer_inversion
            ):
                c3_dag.add_edge(ced.source, ced.target)
        lyr_map = _assign_topological_layers(c3_dag, diff_result.component_diffs)
        raw_layers = sorted(
            comp_by_id.keys(),
            key=lambda cid: (lyr_map.get(cid, 0), cid),
        )
        idx_map = {cid: i for i, cid in enumerate(raw_layers)}
        for ced in diff_result.component_edge_diffs:
            if ced.source in idx_map and ced.target in idx_map and ced.source != ced.target:
                is_up = (
                    idx_map[ced.source] > idx_map[ced.target]
                    or ced.is_layer_inversion
                    or ced.is_cycle_edge
                )
                cell_lookup[(ced.source, ced.target)] = MatrixCell(
                    row_layer=ced.source,
                    col_layer=ced.target,
                    weight_before=ced.weight_before,
                    weight_after=ced.weight_after,
                    weight_delta=ced.weight_delta,
                    added_edge_count=1 if ced.status == ChangeStatus.ADDED else 0,
                    is_upward_violation=is_up,
                    is_zero_precedent=(ced.weight_before == 0 and ced.weight_after > 0),
                )

    if not raw_layers:
        raw_layers = ["root"]

    # Cap displayed matrix rows/cols to 12 in huge monorepos while keeping all active/violating layers
    total_layer_count = len(raw_layers)
    if len(raw_layers) > 12:
        must_keep: set[str] = set()
        for (rl, cl), mc in cell_lookup.items():
            if mc.is_upward_violation or mc.is_zero_precedent or abs(mc.weight_delta) > 0:
                must_keep.add(rl)
                must_keep.add(cl)
        kept = [l_id for l_id in raw_layers if l_id in must_keep]
        for l_id in raw_layers:
            if len(kept) >= 12:
                break
            if l_id not in kept:
                kept.append(l_id)
        order_pos = {l_id: idx for idx, l_id in enumerate(raw_layers)}
        raw_layers = sorted(kept, key=lambda x: order_pos[x])

    n_layers = len(raw_layers)
    row_hdr_w = 186.0
    cell_w = 78.0
    cell_h = 52.0
    cell_gap = 4.0
    col_hdr_h = 46.0
    grid_pad = 20.0

    grid_w = row_hdr_w + 8.0 + n_layers * cell_w + max(0, n_layers - 1) * cell_gap
    left_w = max(568.0, grid_pad * 2 + grid_w)
    right_w = 492.0
    margin_x = 28.0
    pane_gap = 24.0
    canvas_w = max(1140.0, margin_x * 2 + left_w + pane_gap + right_w)
    # Expand right_w slightly if canvas_w had slack
    right_w = canvas_w - margin_x * 2 - left_w - pane_gap

    panel_top_y = HEADER_HEIGHT + 22.0
    left_x = margin_x
    right_x = left_x + left_w + pane_gap

    # Build Left Pane: Ordered Layer DSM Grid
    grid_start_x = left_x + (left_w - grid_w) / 2.0
    grid_top_y = panel_top_y + 64.0
    corner_box = (grid_start_x, grid_top_y, row_hdr_w, col_hdr_h)

    col_headers: list[DsmHeaderBox] = []
    row_headers: list[DsmHeaderBox] = []
    cells: list[DsmCellBox] = []

    for idx, l_id in enumerate(raw_layers):
        disp = _display_layer_name(l_id, comp_by_id)
        code = f"L{idx + 1}"
        cx = grid_start_x + row_hdr_w + 8.0 + idx * (cell_w + cell_gap)
        c_meta = comp_by_id.get(l_id) or comp_by_id.get(f"comp_{l_id}") or comp_by_ns.get(l_id)
        ent_id = c_meta.id if c_meta else ""
        col_headers.append(
            DsmHeaderBox(
                index=idx,
                code=code,
                label=_truncate(disp, 9),
                sublabel="",
                x=cx,
                y=grid_top_y,
                width=cell_w,
                height=col_hdr_h,
                is_row=False,
                entity_id=ent_id,
            )
        )

        ry = grid_top_y + col_hdr_h + 6.0 + idx * (cell_h + cell_gap)
        if c_meta and c_meta.is_entrypoint_component:
            role_sub = f"Entrypoint · {len(c_meta.modules_after)} mod"
        elif c_meta and c_meta.is_utility_sink_component:
            role_sub = f"Foundational Sink · {len(c_meta.modules_after)} mod"
        elif c_meta:
            role_sub = f"Container · {len(c_meta.modules_after)} mod"
        elif idx == 0:
            role_sub = "Top Entry Layer"
        elif idx == n_layers - 1 and n_layers > 1:
            role_sub = "Base Sink Layer"
        else:
            role_sub = f"Layer {idx + 1} of {n_layers}"

        row_headers.append(
            DsmHeaderBox(
                index=idx,
                code=code,
                label=_truncate(f"{code} · {disp}", 22),
                sublabel=_truncate(role_sub, 28),
                x=grid_start_x,
                y=ry,
                width=row_hdr_w,
                height=cell_h,
                is_row=True,
                entity_id=ent_id,
            )
        )

    for r_idx, r_layer in enumerate(raw_layers):
        ry = grid_top_y + col_hdr_h + 6.0 + r_idx * (cell_h + cell_gap)
        for c_idx, c_layer in enumerate(raw_layers):
            cx = grid_start_x + row_hdr_w + 8.0 + c_idx * (cell_w + cell_gap)
            if r_idx == c_idx:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="diagonal",
                        line1="LAYER",
                        line2=f"L{r_idx + 1}",
                        fill="#E2E8F0",
                        stroke="#94A3B8",
                        stroke_width=1.6,
                        text1_color="#334155",
                        text2_color="#475569",
                    )
                )
                continue

            mc = cell_lookup.get((r_layer, c_layer))
            has_after = mc is not None and mc.weight_after > 0
            has_before = mc is not None and mc.weight_before > 0

            if mc is not None and (mc.is_upward_violation or (r_idx > c_idx and has_after)):
                w_txt = (
                    f"+{mc.weight_delta:.1f} Δ"
                    if mc.weight_delta > 0 and abs(mc.weight_after - mc.weight_delta) < 0.05
                    else f"w={mc.weight_after:.1f}"
                )
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="upward_violation",
                        line1="! UPWARD",
                        line2=_truncate(w_txt, 11),
                        fill="#DC2626",
                        stroke="#7F1D1D",
                        stroke_width=2.4,
                        text1_color="#FFFFFF",
                        text2_color="#FEE2E2",
                    )
                )
            elif mc is not None and has_after and mc.is_zero_precedent:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="zero_precedent",
                        line1=f"w={mc.weight_after:.1f}",
                        line2="0-PREC",
                        fill="#FFFBEB",
                        stroke="#F59E0B",
                        stroke_width=2.2,
                        text1_color="#92400E",
                        text2_color="#FFFFFF",
                        pill_bg="#D97706",
                        pill_fg="#FFFFFF",
                    )
                )
            elif mc is not None and has_after and (mc.weight_delta > 0 or mc.added_edge_count > 0):
                d_val = mc.weight_delta if mc.weight_delta > 0 else mc.weight_after
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="added_downward",
                        line1=f"w={mc.weight_after:.1f}",
                        line2=f"+{d_val:.1f} Δ",
                        fill="#ECFDF5",
                        stroke="#10B981",
                        stroke_width=2.2,
                        text1_color="#065F46",
                        text2_color="#FFFFFF",
                        pill_bg="#059669",
                        pill_fg="#FFFFFF",
                    )
                )
            elif mc is not None and not has_after and has_before:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="removed_downward",
                        line1=f"-{mc.weight_before:.1f}",
                        line2="REMOVED",
                        fill="#FEF2F2",
                        stroke="#FCA5A5",
                        stroke_width=1.6,
                        text1_color="#DC2626",
                        text2_color="#B91C1C",
                        dashed=True,
                    )
                )
            elif mc is not None and has_after:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="existing_downward",
                        line1=f"w={mc.weight_after:.1f}",
                        line2="Downward",
                        fill="#F8FAFC",
                        stroke="#CBD5E1",
                        stroke_width=1.5,
                        text1_color="#0F172A",
                        text2_color="#64748B",
                    )
                )
            elif r_idx < c_idx:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="empty_upper",
                        line1="·",
                        line2="",
                        fill="#FFFFFF",
                        stroke="#E2E8F0",
                        stroke_width=1.0,
                        text1_color="#CBD5E1",
                        text2_color="#CBD5E1",
                    )
                )
            else:
                cells.append(
                    DsmCellBox(
                        row_idx=r_idx,
                        col_idx=c_idx,
                        x=cx,
                        y=ry,
                        width=cell_w,
                        height=cell_h,
                        kind="empty_lower",
                        line1="—",
                        line2="",
                        fill="#FFFBFB",
                        stroke="#F1F5F9",
                        stroke_width=1.0,
                        text1_color="#E2E8F0",
                        text2_color="#E2E8F0",
                    )
                )

    grid_bottom_y = (
        grid_top_y + col_hdr_h + 6.0 + n_layers * cell_h + max(0, n_layers - 1) * cell_gap
    )
    footer_y = grid_bottom_y + 18.0
    summary_raw = (
        sm.cycle_and_layer_summary
        or sm.executive_summary
        or ("Zero upward layer inversions or new cycles detected across fixed containers.")
    )
    if total_layer_count > n_layers:
        summary_raw = f"[Showing {n_layers}/{total_layer_count} active layers] {summary_raw}"
    wrap_chars = max(48, int((left_w - 40.0) / 6.7))
    footer_lines = textwrap.wrap(summary_raw, width=wrap_chars)[:3]
    left_bottom_y = footer_y + len(footer_lines) * 18.0 + 18.0

    # Build Right Pane: Fitness Gate, Precedent Outliers, & Public Surface Delta Cards
    right_cards: list[SurfaceDeltaCard] = []
    right_headers: list[tuple[float, float, str]] = []
    card_x = right_x + 18.0
    card_w = right_w - 36.0
    ry_cursor = panel_top_y + 64.0

    fg_fg, fg_bg = FITNESS_GATE_COLORS[al.fitness_gate]
    mech_cnt = len(diff_result.collapsed_mechanical_modules)
    right_cards.append(
        SurfaceDeltaCard(
            x=card_x,
            y=ry_cursor,
            width=card_w,
            height=74.0,
            title=f"Fitness Gate: {al.fitness_gate.value}",
            subtitle=_truncate(
                f"Mechanical Noise Collapsed: {mech_cnt} file(s) · Precedent Outliers: {len(al.precedent_violations)}",
                int((card_w - 28) / 6.5),
            ),
            detail=_truncate(
                f"Surface Deltas: {len(sm.surface_changes)} · Risk Hotspots: {len(sm.hotspots)} · Policy: {'Loaded' if al.policy_loaded else 'Zero-Config'}",
                int((card_w - 28) / 6.5),
            ),
            badge_text=al.fitness_gate.value,
            fill=fg_bg,
            stroke=fg_fg,
            badge_bg=fg_fg,
            badge_fg="#FFFFFF",
        )
    )
    ry_cursor += 90.0

    right_headers.append((card_x, ry_cursor, "STATISTICAL PRECEDENT & GUARD OUTLIERS"))
    ry_cursor += 10.0

    max_card_title = max(24, int((card_w - 122.0) / 7.5))
    max_card_line = max(36, int((card_w - 28.0) / 6.5))

    if al.precedent_violations:
        for pv in al.precedent_violations[:3]:
            ns_span = (
                f"{pv.source_namespace} -> {pv.target_namespace}"
                if pv.target_namespace
                else pv.source_namespace
            )
            is_zero = "ZERO" in pv.outlier_kind.upper()
            right_cards.append(
                SurfaceDeltaCard(
                    x=card_x,
                    y=ry_cursor,
                    width=card_w,
                    height=72.0,
                    title=_truncate(f"{pv.outlier_kind} ({ns_span})", max_card_title),
                    subtitle=_truncate(pv.description, max_card_line),
                    detail=_truncate(
                        pv.remediation or f"Subject: {pv.subject or ns_span}",
                        max_card_line,
                    ),
                    badge_text="0-PRECEDENT" if is_zero else "OUTLIER",
                    fill="#FEF2F2" if not is_zero else "#FFFBEB",
                    stroke="#DC2626" if not is_zero else "#F59E0B",
                    badge_bg="#DC2626" if not is_zero else "#D97706",
                    badge_fg="#FFFFFF",
                )
            )
            ry_cursor += 82.0
    else:
        right_cards.append(
            SurfaceDeltaCard(
                x=card_x,
                y=ry_cursor,
                width=card_w,
                height=56.0,
                title="Zero Precedent or Peer Guard Outliers",
                subtitle=_truncate(
                    "All cross-namespace edges & route guards conform to repository history.",
                    max_card_line,
                ),
                detail="",
                badge_text="PASS",
                fill="#F8FAFC",
                stroke="#CBD5E1",
                badge_bg="#059669",
                badge_fg="#FFFFFF",
            )
        )
        ry_cursor += 70.0

    right_headers.append((card_x, ry_cursor + 4.0, "PUBLIC SURFACE, CONTRACT & SIDE-EFFECT DELTAS"))
    ry_cursor += 14.0

    if sm.surface_changes:
        for item in sm.surface_changes[:5]:
            st = STATUS_STYLES.get(item.status.value, STATUS_STYLES["modified"])
            meta_bits: list[str] = []
            if item.guards_or_decorators:
                meta_bits.append(f"Guards: {', '.join(item.guards_or_decorators[:2])}")
            if item.side_effects:
                meta_bits.append(f"FX: {', '.join(item.side_effects[:2])}")
            if item.notes and not meta_bits:
                meta_bits.append(item.notes)
            detail_txt = " · ".join(meta_bits) if meta_bits else "Public architectural surface"
            right_cards.append(
                SurfaceDeltaCard(
                    x=card_x,
                    y=ry_cursor,
                    width=card_w,
                    height=74.0,
                    title=_truncate(f"[{item.kind}] {item.symbol}", max_card_title),
                    subtitle=_truncate(f"Module: {item.module_id}", max_card_line),
                    detail=_truncate(detail_txt, max_card_line),
                    badge_text=_badge_label(item.status),
                    fill=st.fill,
                    stroke=st.stroke,
                    badge_bg=st.badge_bg,
                    badge_fg=st.badge_fg,
                    entity_id=item.module_id,
                    entity_kind="module",
                )
            )
            ry_cursor += 84.0
        if len(sm.surface_changes) > 5:
            extra_n = len(sm.surface_changes) - 5
            right_headers.append(
                (
                    card_x,
                    ry_cursor + 6.0,
                    f"+{extra_n} additional surface delta(s) available in HTML & Markdown report",
                )
            )
            ry_cursor += 24.0
    else:
        right_cards.append(
            SurfaceDeltaCard(
                x=card_x,
                y=ry_cursor,
                width=card_w,
                height=60.0,
                title="Zero Public Surface or Contract Deltas",
                subtitle=_truncate(
                    "No HTTP endpoints, CLI verbs, exported schemas, or external boundaries changed.",
                    max_card_line,
                ),
                detail="",
                badge_text="STABLE",
                fill="#F8FAFC",
                stroke="#CBD5E1",
                badge_bg="#64748B",
                badge_fg="#FFFFFF",
            )
        )
        ry_cursor += 72.0

    panel_bottom_y = max(left_bottom_y, ry_cursor + 12.0)
    panel_h = panel_bottom_y - panel_top_y
    canvas_h = max(620.0, panel_bottom_y + 28.0)

    ref_label = (
        f"{cs.base_ref[:10]} -> {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    )
    banner = (
        f"Fitness Gate: {al.fitness_gate.value}  |  Score: {al.score:.0f}/100  |  "
        f"Layers: {n_layers}  |  Precedent Outliers: {len(al.precedent_violations)}  |  "
        f"Changed: {len(diff_result.changed_module_ids)} (+{mech_cnt} mechanical hidden)"
    )

    return SurfaceMatrixScene(
        scene_id="surface_layer_matrix",
        title=f"Surface & Layer Dependency Matrix — {diff_result.project_name}",
        subtitle=f"Changeset: {ref_label} · Fixed Structural Containers & Statistical Precedent DSM",
        verdict=al.verdict,
        score=al.score,
        fitness_gate=al.fitness_gate,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        left_panel_rect=(left_x, panel_top_y, left_w, panel_h),
        left_panel_title="Ordered Layer Dependency Structure Matrix (DSM)",
        left_panel_subtitle="Rows = Source · Cols = Target · Upper = Valid Downward · Lower = ! Upward",
        right_panel_rect=(right_x, panel_top_y, right_w, panel_h),
        right_panel_title="Fitness Gate, Precedent & Public Surface Deltas",
        right_panel_subtitle="Zero-config baseline outliers, contracts & external side effects",
        corner_box=corner_box,
        col_headers=col_headers,
        row_headers=row_headers,
        cells=cells,
        matrix_footer_lines=footer_lines,
        matrix_footer_pos=(left_x + 20.0, footer_y),
        right_section_headers=right_headers,
        right_cards=right_cards,
    )


def build_temporal_flow_scene(diff_result: ChangesetDiffResult) -> TemporalFlowScene:
    """Build deterministic V2 Temporal Runtime Sequence & Data-Flow Diagram (up to top 3 traces)."""
    cs = diff_result.changeset
    al = diff_result.alignment
    tf = diff_result.temporal_flow

    canvas_w = 1180.0
    margin_x = 28.0
    panel_w = canvas_w - margin_x * 2
    curr_y = HEADER_HEIGHT + 24.0

    traces_to_render = tf.traces[:3]
    trace_panels: list[TracePanelLayout] = []

    if not traces_to_render:
        # Clean empty-state sequence diagram panel with all 5 canonical lifelines
        panel_h = 264.0
        lifelines = _build_lifeline_columns(
            panel_x=margin_x,
            panel_y=curr_y,
            panel_w=panel_w,
            stem_bottom_y=curr_y + panel_h - 22.0,
            col_instances={},
        )
        trace_panels.append(
            TracePanelLayout(
                trace_idx=1,
                title="Runtime Execution Sequence — Baseline Unchanged",
                trigger_badge="0 Modified Traces",
                x=margin_x,
                y=curr_y,
                width=panel_w,
                height=panel_h,
                lifelines=lifelines,
                is_empty_placeholder=True,
                empty_title="Zero Modified Runtime Execution Traces in Changeset",
                empty_subtitle="No entrypoint-to-sink call chains or data contracts were altered relative to baseline.",
            )
        )
        curr_y += panel_h + 22.0
    else:
        for t_idx, trace in enumerate(traces_to_render, start=1):
            panel = _layout_single_trace_panel(
                trace=trace,
                trace_idx=t_idx,
                panel_x=margin_x,
                panel_y=curr_y,
                panel_w=panel_w,
            )
            trace_panels.append(panel)
            curr_y += panel.height + 24.0

    footer_banner = ""
    footer_y = curr_y
    extra_parts: list[str] = []
    if len(tf.traces) > 3:
        extra_parts.append(f"+{len(tf.traces) - 3} additional trace(s) in HTML/Markdown")
    if tf.caller_watchlist:
        extra_parts.append(f"Upstream Caller Watchlist: {len(tf.caller_watchlist)} caller(s)")
    if tf.remediation_playbook:
        extra_parts.append(f"Remediation Steps: {len(tf.remediation_playbook)}")
    if tf.flow_summary:
        extra_parts.append(tf.flow_summary)
    if extra_parts:
        footer_banner = _truncate("  |  ".join(extra_parts), 148)
        curr_y += 34.0

    canvas_h = max(520.0, curr_y + 18.0)
    ref_label = (
        f"{cs.base_ref[:10]} -> {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    )
    banner = (
        f"Fitness Gate: {al.fitness_gate.value}  |  Traces: {len(tf.traces)}  |  "
        f"Caller Watchlist: {len(tf.caller_watchlist)}  |  "
        f"Hollow Stubs: {len(diff_result.goal_evaluation.hollow_stubs_detected)}"
    )

    return TemporalFlowScene(
        scene_id="temporal_sequence_flow",
        title=f"Temporal Runtime Sequence & Data-Flow — {diff_result.project_name}",
        subtitle=f"Changeset: {ref_label} · Ordered Runtime Call Chains, Contracts & Side Effects",
        verdict=al.verdict,
        score=al.score,
        fitness_gate=al.fitness_gate,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        trace_panels=trace_panels,
        footer_banner=footer_banner,
        footer_y=footer_y,
    )


def _layout_single_trace_panel(
    trace: TemporalFlowTrace,
    trace_idx: int,
    panel_x: float,
    panel_y: float,
    panel_w: float,
) -> TracePanelLayout:
    steps = list(trace.steps)
    col_instances: dict[int, list[str]] = {}
    for st in steps:
        c_idx = _role_to_lifeline_col(st.lifeline_role)
        lbl = st.lifeline_label.strip()
        if lbl and lbl not in col_instances.get(c_idx, []):
            col_instances.setdefault(c_idx, []).append(lbl)
    if trace.trigger_label and 0 not in col_instances:
        col_instances[0] = [trace.trigger_label]
    if trace.terminal_boundary and 4 not in col_instances:
        col_instances[4] = [trace.terminal_boundary]

    # Build call transitions from step list
    transitions: list[tuple[int, int, FlowStep]] = []
    if not steps:
        dummy = FlowStep(
            step_index=1,
            lifeline_id="entrypoint",
            lifeline_label=trace.trigger_label or "Handler",
            lifeline_role="entrypoint",
            action_label=trace.trigger_label or "invoke()",
            status=ChangeStatus.MODIFIED,
        )
        transitions.append((0, 1, dummy))
    else:
        first_col = _role_to_lifeline_col(steps[0].lifeline_role)
        if first_col == 0 and len(steps) >= 2:
            for idx in range(1, len(steps)):
                prev_col = _role_to_lifeline_col(steps[idx - 1].lifeline_role)
                curr_col = _role_to_lifeline_col(steps[idx].lifeline_role)
                transitions.append((prev_col, curr_col, steps[idx]))
        elif first_col == 0 and len(steps) == 1:
            transitions.append((0, 1, steps[0]))
        else:
            transitions.append((0, first_col, steps[0]))
            for idx in range(1, len(steps)):
                prev_col = _role_to_lifeline_col(steps[idx - 1].lifeline_role)
                curr_col = _role_to_lifeline_col(steps[idx].lifeline_role)
                transitions.append((prev_col, curr_col, steps[idx]))

    row_stride = 64.0
    header_band_h = 40.0
    lifeline_hdr_h = 46.0
    first_call_offset = 44.0
    bottom_pad = 34.0

    panel_h = (
        header_band_h
        + 12.0
        + lifeline_hdr_h
        + first_call_offset
        + max(1, len(transitions)) * row_stride
        + bottom_pad
    )
    stem_bottom_y = panel_y + panel_h - 18.0
    lifelines = _build_lifeline_columns(
        panel_x=panel_x,
        panel_y=panel_y,
        panel_w=panel_w,
        stem_bottom_y=stem_bottom_y,
        col_instances=col_instances,
    )
    col_cx = {ll.col_idx: ll.center_x for ll in lifelines}

    activations: list[SequenceActivationBox] = []
    calls: list[SequenceCallArrow] = []

    # Initial actor origin bar at first row
    first_row_y = panel_y + header_band_h + 12.0 + lifeline_hdr_h + first_call_offset
    activations.append(
        SequenceActivationBox(
            x=col_cx[0] - 6.0,
            y=first_row_y - 14.0,
            width=12.0,
            height=28.0,
            fill="#DCFCE7",
            stroke="#16A34A",
        )
    )

    for call_idx, (src_col, dst_col, step) in enumerate(transitions, start=1):
        cy = first_row_y + (call_idx - 1) * row_stride
        sx = col_cx[src_col]
        dx = col_cx[dst_col]
        is_self = src_col == dst_col
        is_upward_call = dst_col < src_col
        is_viol = step.is_stub_or_violation or is_upward_call

        if is_viol:
            act_fill, act_stroke = ("#FEE2E2", "#DC2626")
            arr_col = "#DC2626"
        elif step.status == ChangeStatus.ADDED:
            act_fill, act_stroke = ("#D1FAE5", "#059669")
            arr_col = "#059669"
        elif step.status == ChangeStatus.MODIFIED:
            act_fill, act_stroke = ("#FEF3C7", "#D97706")
            arr_col = "#D97706"
        elif step.status == ChangeStatus.REMOVED:
            act_fill, act_stroke = ("#FEE2E2", "#EF4444")
            arr_col = "#EF4444"
        else:
            act_fill, act_stroke = ("#E0F2FE", "#0284C7")
            arr_col = "#334155"

        activations.append(
            SequenceActivationBox(
                x=dx - 7.0,
                y=cy - 18.0,
                width=14.0,
                height=36.0,
                fill=act_fill,
                stroke=act_stroke,
                is_violation=is_viol,
            )
        )

        # Build concise action label bounded to horizontal span
        span_px = abs(dx - sx) if not is_self else 180.0
        max_lbl_chars = max(22, int((span_px - 26.0) / 6.6))
        target_hint = ""
        if step.lifeline_label and len(col_instances.get(dst_col, [])) > 1:
            target_hint = f" [{step.lifeline_label}]"
        raw_lbl = f"{call_idx}. {step.action_label}{target_hint}"

        viol_pill = ""
        if step.is_stub_or_violation:
            viol_pill = (
                "! STUB"
                if "stub" in step.action_label.lower() or "stub" in step.side_effect.lower()
                else "! STUB / VIOLATION"
            )
        elif is_upward_call:
            viol_pill = "! VIOLATION"

        from_edge_x = sx + 7.0 if dx >= sx else sx - 7.0
        to_edge_x = dx - 7.0 if dx > sx else dx + 7.0

        calls.append(
            SequenceCallArrow(
                step_num=call_idx,
                from_x=from_edge_x,
                to_x=to_edge_x,
                y=cy,
                is_self_call=is_self,
                label=_truncate(raw_lbl, max_lbl_chars),
                color=arr_col,
                dashed=(step.status == ChangeStatus.REMOVED),
                is_violation=is_viol,
                contract_pill=_truncate(f"Contract: {step.contract_payload}", 28)
                if step.contract_payload
                else "",
                side_effect_pill=_truncate(f"FX: {step.side_effect}", 26)
                if step.side_effect
                else "",
                violation_pill=viol_pill,
                entity_id=step.lifeline_id,
            )
        )

    return TracePanelLayout(
        trace_idx=trace_idx,
        title=_truncate(f"Trace #{trace_idx}: {trace.title}", 74),
        trigger_badge=_truncate(f"Trigger: {trace.trigger_label or 'Entrypoint'}", 36),
        x=panel_x,
        y=panel_y,
        width=panel_w,
        height=panel_h,
        lifelines=lifelines,
        activations=activations,
        calls=calls,
    )


def _build_lifeline_columns(
    panel_x: float,
    panel_y: float,
    panel_w: float,
    stem_bottom_y: float,
    col_instances: dict[int, list[str]],
) -> list[LifelineColumnBox]:
    n_cols = len(LIFELINE_ROLES)
    hdr_w = 192.0
    hdr_h = 46.0
    hdr_y = panel_y + 52.0
    usable_w = panel_w - 48.0
    step_x = (usable_w - hdr_w) / float(max(1, n_cols - 1))

    cols: list[LifelineColumnBox] = []
    for idx, (role_title, fill_c, stroke_c) in enumerate(LIFELINE_ROLES):
        hx = panel_x + 24.0 + idx * step_x
        cx = hx + hdr_w / 2.0
        inst_list = col_instances.get(idx, [])
        if inst_list:
            inst_sub = ", ".join(inst_list[:2])
            if len(inst_list) > 2:
                inst_sub += f" +{len(inst_list) - 2}"
        else:
            inst_sub = "—"
        cols.append(
            LifelineColumnBox(
                col_idx=idx,
                role_title=role_title,
                instance_subtitle=_truncate(inst_sub, 25),
                center_x=cx,
                header_x=hx,
                header_y=hdr_y,
                header_w=hdr_w,
                header_h=hdr_h,
                stem_top_y=hdr_y + hdr_h,
                stem_bottom_y=stem_bottom_y,
                fill=fill_c,
                stroke=stroke_c,
            )
        )
    return cols


def _role_to_lifeline_col(role: str) -> int:
    r = role.strip().lower()
    if any(k in r for k in ("actor", "trigger", "client", "consumer", "user")):
        return 0
    if any(k in r for k in ("entry", "route", "cli", "controller", "handler", "endpoint", "api")):
        return 1
    if any(k in r for k in ("repo", "adapter", "contract", "model", "schema", "sink", "dto")):
        return 3
    if any(k in r for k in ("ext", "bound", "db", "database", "store", "queue", "http")):
        return 4
    return 2


def build_c3_diff_scene(diff_result: ChangesetDiffResult) -> VisualScene:
    """Build deterministic top-to-bottom layered C3 Structural Container Impact Map."""
    comps = diff_result.component_diffs
    comp_by_id = {c.id: c for c in comps}

    c3_graph = nx.DiGraph()
    for c in comps:
        c3_graph.add_node(c.id)
    for ced in diff_result.component_edge_diffs:
        if (
            ced.status != ChangeStatus.REMOVED
            and ced.source in comp_by_id
            and ced.target in comp_by_id
            and not ced.is_cycle_edge
            and not ced.is_layer_inversion
        ):
            c3_graph.add_edge(ced.source, ced.target)

    layer_map = _assign_topological_layers(c3_graph, comps)
    max_comp_layer = max(layer_map.values(), default=0)

    layers: dict[int, list[str]] = {}
    for cid, lyr in layer_map.items():
        layers.setdefault(lyr, []).append(cid)
    for lyr in sorted(layers):
        layers[lyr].sort(key=lambda cid: (_status_sort_rank(comp_by_id[cid].status), cid))

    _barycenter_sweep(layers, c3_graph)

    active_boundaries = [
        b
        for b in diff_result.boundary_diffs.values()
        if b.components_after or b.status != ChangeStatus.UNCHANGED
    ]
    active_boundaries.sort(key=lambda b: (_status_sort_rank(b.status), b.id))

    card_w = 328.0
    card_h = 108.0
    h_gap = 44.0
    v_gap = 96.0
    margin_x = 64.0

    max_row_items = max(
        [1]
        + [len(v) for v in layers.values()]
        + ([min(4, len(active_boundaries))] if active_boundaries else [])
    )
    canvas_w = max(
        1120.0, margin_x * 2 + max_row_items * card_w + max(0, max_row_items - 1) * h_gap
    )

    nodes: list[CanvasNode] = []
    node_box: dict[str, CanvasNode] = {}

    curr_y = HEADER_HEIGHT + 30.0

    actor_w = 240.0
    actor_h = 68.0
    actor_node = CanvasNode(
        id="actor_consumer",
        entity_id="actor_consumer",
        kind="actor",
        title="Developer / Consumer",
        subtitle="CLI / HTTP / Worker Entry",
        detail_line="",
        badge_text="ACTOR",
        status_key="actor",
        x=(canvas_w - actor_w) / 2.0,
        y=curr_y,
        width=actor_w,
        height=actor_h,
    )
    nodes.append(actor_node)
    node_box[actor_node.id] = actor_node
    curr_y += actor_h + 72.0

    violating_comps: set[str] = set()
    for ced in diff_result.component_edge_diffs:
        if ced.is_cycle_edge or ced.is_layer_inversion or ced.is_policy_violation:
            violating_comps.add(ced.source)
            violating_comps.add(ced.target)

    for lyr in range(max_comp_layer + 1):
        row_ids = layers.get(lyr, [])
        if not row_ids:
            continue
        row_total_w = len(row_ids) * card_w + (len(row_ids) - 1) * h_gap
        start_x = (canvas_w - row_total_w) / 2.0
        for idx, cid in enumerate(row_ids):
            c = comp_by_id[cid]
            x = start_x + idx * (card_w + h_gap)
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
            max_title_chars = max(16, int((card_w - (len(badge_txt) * 7 + 38)) / 7.8))
            c_node = CanvasNode(
                id=c.id,
                entity_id=c.id,
                kind="component",
                title=_truncate(c.name, max_title_chars),
                subtitle=_truncate(f"{c.technology} · {coh_str}", 40),
                detail_line=_truncate(mod_summary, 42),
                badge_text=badge_txt,
                status_key=c.status.value,
                x=x,
                y=curr_y,
                width=card_w,
                height=card_h,
                has_violation=c.id in violating_comps,
            )
            nodes.append(c_node)
            node_box[c.id] = c_node

        curr_y += card_h + v_gap

    if active_boundaries:
        per_row = 4
        b_w = 284.0
        b_h = 84.0
        for r_start in range(0, len(active_boundaries), per_row):
            chunk = active_boundaries[r_start : r_start + per_row]
            row_w = len(chunk) * b_w + (len(chunk) - 1) * 36.0
            sx = (canvas_w - row_w) / 2.0
            for idx, b in enumerate(chunk):
                bx = sx + idx * (b_w + 36.0)
                st_key = b.status.value if b.status != ChangeStatus.UNCHANGED else "boundary"
                badge = (
                    f"EXT {_badge_label(b.status)}"
                    if b.status != ChangeStatus.UNCHANGED
                    else "EXTERNAL"
                )
                max_b_chars = max(14, int((b_w - (len(badge) * 7 + 36)) / 7.8))
                b_node = CanvasNode(
                    id=f"ext_{b.id}",
                    entity_id=b.id,
                    kind="boundary",
                    title=_truncate(b.name, max_b_chars),
                    subtitle=_truncate(b.technology, 34),
                    detail_line=f"Used by {len(b.components_after)} container(s)",
                    badge_text=badge,
                    status_key=st_key,
                    x=bx,
                    y=curr_y,
                    width=b_w,
                    height=b_h,
                )
                nodes.append(b_node)
                node_box[b_node.id] = b_node
            curr_y += b_h + 48.0

    canvas_h = max(620.0, curr_y + 28.0)
    edges: list[CanvasEdge] = []

    entry_comps = [c for c in comps if c.is_entrypoint_component and c.id in node_box]
    if not entry_comps and comps:
        first_id = comps[0].id
        if first_id in node_box:
            entry_comps = [comps[0]]

    for ec in entry_comps:
        edges.append(
            _route_directed_edge(
                src=actor_node,
                dst=node_box[ec.id],
                label="invokes",
                color="#16A34A",
                width=2.0,
                dashed=False,
                is_violation=False,
                canvas_w=canvas_w,
            )
        )

    for ced in diff_result.component_edge_diffs:
        if ced.source not in node_box or ced.target not in node_box:
            continue
        src_n = node_box[ced.source]
        dst_n = node_box[ced.target]
        is_viol = ced.is_cycle_edge or ced.is_layer_inversion or ced.is_policy_violation

        if is_viol:
            color = "#DC2626"
            width = 3.2
            dashed = False
            tag = "CYCLE" if ced.is_cycle_edge else "VIOLATION"
            label = f"! {tag} (w={ced.weight_after:.1f})"
        elif ced.status == ChangeStatus.ADDED:
            color = "#059669"
            width = 2.6
            dashed = False
            label = f"+NEW w={ced.weight_after:.1f}"
        elif ced.status == ChangeStatus.REMOVED:
            color = "#EF4444"
            width = 2.0
            dashed = True
            label = f"-DEL (was {ced.weight_before:.1f})"
        elif abs(ced.weight_delta) >= 0.5:
            color = "#D97706"
            width = 2.2
            dashed = False
            label = f"w={ced.weight_after:.1f} ({ced.weight_delta:+.1f})"
        else:
            color = "#94A3B8"
            width = 1.6
            dashed = False
            label = f"w={ced.weight_after:.1f}"

        edges.append(
            _route_directed_edge(
                src=src_n,
                dst=dst_n,
                label=label,
                color=color,
                width=width,
                dashed=dashed,
                is_violation=is_viol,
                canvas_w=canvas_w,
            )
        )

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
                    color="#059669" if is_new_link else "#CBD5E1",
                    width=2.2 if is_new_link else 1.3,
                    dashed=True,
                    is_violation=False,
                    canvas_w=canvas_w,
                )
            )

    cs = diff_result.changeset
    ref_label = (
        f"{cs.base_ref[:10]} -> {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    )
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
        subtitle=f"Changeset: {ref_label} · Fixed Structural Containers",
        verdict=al.verdict,
        score=al.score,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        nodes=nodes,
        edges=edges,
    )


def build_c4_blast_radius_scene(
    diff_result: ChangesetDiffResult,
    hop_level: int = 1,
) -> VisualScene:
    """
    Build deterministic C4 Module Blast-Radius Diagram grouped into Fixed C3 Container Swimlanes,
    showing mechanical hidden counts and clearly tagging CONTRACT_MUTATING modules.
    """
    cs = diff_result.changeset
    al = diff_result.alignment
    ref_label = (
        f"{cs.base_ref[:10]} -> {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    )
    hop_label = (
        "0-Hop (Changed Modules Only)"
        if hop_level == 0
        else "1-Hop Blast Radius (Changed + Direct Callers/Callees)"
        if hop_level == 1
        else "2-Hop Extended Neighborhood"
    )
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

    if not visible_set:
        canvas_w = 1040.0
        canvas_h = 400.0
        sub_msg = (
            f"{mech_total} mechanical-only edit(s) collapsed out of blast radius."
            if mech_total > 0
            else "Working tree / commit range matches architectural baseline."
        )
        notice = CanvasNode(
            id="clean_changeset_notice",
            entity_id="clean_changeset_notice",
            kind="notice",
            title="Zero Architectural Module Deltas in Blast Radius",
            subtitle=sub_msg,
            detail_line=f"{diff_result.head_summary.module_count} modules across {diff_result.head_summary.component_count} structural containers verified.",
            badge_text="CLEAN",
            status_key=ChangeStatus.ADDED.value,
            x=(canvas_w - 560.0) / 2.0,
            y=HEADER_HEIGHT + 70.0,
            width=560.0,
            height=115.0,
        )
        return VisualScene(
            scene_id=f"c4_blast_hop{hop_level}",
            title=f"C4 Changeset Blast Radius — {diff_result.project_name}",
            subtitle=f"Changeset: {ref_label} · {hop_label}",
            verdict=al.verdict,
            score=al.score,
            metrics_banner=banner,
            width=canvas_w,
            height=canvas_h,
            nodes=[notice],
        )

    comp_by_id = {c.id: c for c in diff_result.component_diffs}
    comp_to_visible_mods: dict[str, list[ModuleDiff]] = {}
    for mid in sorted(visible_set):
        md = diff_result.module_diffs.get(mid)
        if not md:
            continue
        cid = md.component_after or md.component_before or "comp_unassigned"
        comp_to_visible_mods.setdefault(cid, []).append(md)

    c3_graph = nx.DiGraph()
    for cid in comp_to_visible_mods:
        c3_graph.add_node(cid)
    for ced in diff_result.component_edge_diffs:
        if (
            ced.status != ChangeStatus.REMOVED
            and ced.source in comp_to_visible_mods
            and ced.target in comp_to_visible_mods
            and not ced.is_cycle_edge
            and not ced.is_layer_inversion
        ):
            c3_graph.add_edge(ced.source, ced.target)

    active_comp_objs = [comp_by_id[cid] for cid in comp_to_visible_mods if cid in comp_by_id]
    comp_layers = _assign_topological_layers(c3_graph, active_comp_objs)
    sorted_comp_ids = sorted(
        comp_to_visible_mods.keys(),
        key=lambda cid: (
            comp_layers.get(cid, 1),
            0 if cid in comp_by_id and comp_by_id[cid].status != ChangeStatus.UNCHANGED else 1,
            cid,
        ),
    )

    violating_mods: set[str] = set()
    for ed in diff_result.edge_diffs:
        if ed.is_cycle_edge or ed.is_layer_inversion or ed.is_policy_violation:
            violating_mods.add(ed.source)
            violating_mods.add(ed.target)

    mod_w = 290.0
    mod_h = 100.0
    mod_h_gap = 28.0
    mod_v_gap = 28.0
    lane_pad_x = 26.0
    lane_header_h = 54.0
    lane_pad_bottom = 44.0
    max_cols = 4

    # Pre-calculate swimlane titles/subtitles so lane widths never clip header text
    lane_specs: list[tuple[str, str, str, int, int, float]] = []
    for cid in sorted_comp_ids:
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
        cols = min(max_cols, len(mods))
        cards_w = cols * mod_w + max(0, cols - 1) * mod_h_gap + lane_pad_x * 2
        text_min_w = len(c_title) * 8.2 + len(sub_str) * 6.8 + 64.0
        req_lane_w = max(580.0, cards_w, text_min_w)
        lane_specs.append((cid, c_title, sub_str, unchanged_hidden + mech_hidden, cols, req_lane_w))

    max_lane_w = max((sp[5] for sp in lane_specs), default=640.0)
    canvas_w = max(1160.0, max_lane_w + 140.0)

    swimlanes: list[CanvasSwimlane] = []
    nodes: list[CanvasNode] = []
    node_box: dict[str, CanvasNode] = {}

    curr_y = HEADER_HEIGHT + 30.0
    for cid, c_title, sub_str, hidden_cnt, cols, lane_w in lane_specs:
        mods = comp_to_visible_mods[cid]
        mods.sort(key=lambda m: (_module_order_key(m), m.id))
        c_meta = comp_by_id.get(cid)
        c_status = c_meta.status.value if c_meta else ChangeStatus.MODIFIED.value

        rows = (len(mods) + cols - 1) // cols
        lane_h = lane_header_h + rows * mod_h + max(0, rows - 1) * mod_v_gap + lane_pad_bottom
        lane_x = (canvas_w - lane_w) / 2.0

        lane_fill, lane_stroke = _swimlane_colors(c_status)
        swimlanes.append(
            CanvasSwimlane(
                id=cid,
                title=c_title,
                subtitle=sub_str,
                status=c_status,
                hidden_count=hidden_cnt,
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
            row_content_w = items_in_this_row * mod_w + max(0, items_in_this_row - 1) * mod_h_gap
            row_start_x = lane_x + (lane_w - row_content_w) / 2.0
            mx = row_start_x + c_idx * (mod_w + mod_h_gap)
            my = curr_y + lane_header_h + r * (mod_h + mod_v_gap)

            is_contract_mut = (
                md.change_classification == ChangeClassification.CONTRACT_MUTATING
                or bool(md.mutated_contracts)
            )
            detail = _format_module_symbol_delta(md)
            if md.is_utility_sink_after and md.in_degree_after >= 5:
                detail = f"Bundled sink (in={md.in_degree_after}) · {detail}"
            churn_str = (
                f"+{md.lines_added}/-{md.lines_removed} LOC"
                if md.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED, ChangeStatus.REMOVED)
                else f"{md.loc_after} LOC · in={md.in_degree_after} out={md.out_degree_after}"
            )

            if is_contract_mut:
                m_badge = "CONTRACT Δ"
                st_key = "contract_mutating"
            else:
                m_badge = _badge_label(md.status)
                st_key = md.status.value

            max_m_chars = max(14, int((mod_w - (len(m_badge) * 7 + 36)) / 7.8))
            m_node = CanvasNode(
                id=md.id,
                entity_id=md.id,
                kind="module",
                title=_truncate(md.name, max_m_chars),
                subtitle=_truncate(f"{md.relative_path} ({churn_str})", 39),
                detail_line=_truncate(detail, 39),
                badge_text=m_badge,
                status_key=st_key,
                x=mx,
                y=my,
                width=mod_w,
                height=mod_h,
                has_violation=md.id in violating_mods or bool(md.stub_functions),
            )
            nodes.append(m_node)
            node_box[md.id] = m_node

        curr_y += lane_h + 52.0

    canvas_h = max(620.0, curr_y + 24.0)

    pair_groups: dict[tuple[str, str], list] = {}
    for ed in diff_result.edge_diffs:
        if ed.source in node_box and ed.target in node_box and ed.source != ed.target:
            s_md = diff_result.module_diffs[ed.source]
            d_md = diff_result.module_diffs[ed.target]
            s_changed = s_md.status in (
                ChangeStatus.ADDED,
                ChangeStatus.MODIFIED,
                ChangeStatus.REMOVED,
            )
            d_changed = d_md.status in (
                ChangeStatus.ADDED,
                ChangeStatus.MODIFIED,
                ChangeStatus.REMOVED,
            )
            is_viol = ed.is_cycle_edge or ed.is_layer_inversion or ed.is_policy_violation
            has_taint = bool(ed.tainted_contracts)
            if (
                not is_viol
                and d_md.is_utility_sink_after
                and d_md.in_degree_after >= 5
                and s_md.component_after != d_md.component_after
                and len(visible_set) > 8
            ):
                continue
            if s_changed or d_changed or is_viol or has_taint:
                pair_groups.setdefault((ed.source, ed.target), []).append(ed)

    show_c4_edge_labels = len(pair_groups) <= 14
    edges: list[CanvasEdge] = []
    for (src_id, dst_id), eds in sorted(pair_groups.items()):
        is_viol = any(e.is_cycle_edge or e.is_layer_inversion or e.is_policy_violation for e in eds)
        has_added = any(e.status == ChangeStatus.ADDED for e in eds)
        all_removed = all(e.status == ChangeStatus.REMOVED for e in eds)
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
            color = "#DC2626"
            width = 3.0
            dashed = False
            v_tag = (
                "CYCLE"
                if any(e.is_cycle_edge for e in eds)
                else "POLICY"
                if any(e.is_policy_violation for e in eds)
                else "INVERSION"
            )
            label = f"! {v_tag}: {syms[0]}" if syms else f"! {v_tag}"
        elif tainted:
            color = "#A21CAF"
            width = 2.5
            dashed = False
            label = f"Δ {tainted[0]}"
        elif has_added:
            color = "#059669"
            width = 2.3
            dashed = False
            label = (
                (f"+{syms[0]}" if syms else f"+{eds[0].kind.value}") if show_c4_edge_labels else ""
            )
        elif all_removed:
            color = "#EF4444"
            width = 1.9
            dashed = True
            label = f"-{eds[0].kind.value}" if show_c4_edge_labels else ""
        else:
            color = "#94A3B8"
            width = 1.4
            dashed = False
            label = ""

        edges.append(
            _route_directed_edge(
                src=node_box[src_id],
                dst=node_box[dst_id],
                label=_truncate(label, 24),
                color=color,
                width=width,
                dashed=dashed,
                is_violation=is_viol,
                canvas_w=canvas_w,
            )
        )

    return VisualScene(
        scene_id=f"c4_blast_hop{hop_level}",
        title=f"C4 Changeset Blast Radius — {diff_result.project_name}",
        subtitle=f"Changeset: {ref_label} · {hop_label}",
        verdict=al.verdict,
        score=al.score,
        metrics_banner=banner,
        width=canvas_w,
        height=canvas_h,
        swimlanes=swimlanes,
        nodes=nodes,
        edges=edges,
    )


def _display_layer_name(raw_layer: str, comp_by_id: dict[str, ComponentDiff]) -> str:
    if raw_layer in comp_by_id:
        ns = comp_by_id[raw_layer].dominant_namespace.strip("/")
        if ns:
            parts = ns.split("/")
            return parts[-1] if len(parts[-1]) >= 2 else ns
    cleaned = raw_layer.removeprefix("comp_").strip("/")
    if "/" in cleaned:
        cleaned = cleaned.split("/")[-1]
    return cleaned or raw_layer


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
            avg = sum(preds) / float(len(preds)) if preds else 999.0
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
    src_cx = src.x + src.width / 2.0
    dst_cx = dst.x + dst.width / 2.0
    src_cy = src.y + src.height / 2.0
    dst_cy = dst.y + dst.height / 2.0

    dx_norm = max(-1.0, min(1.0, (dst_cx - src_cx) / 400.0))
    port_shift = dx_norm * (src.width * 0.22)

    if dst.y >= src.y + src.height - 8.0:
        p0 = (src_cx + port_shift, src.y + src.height)
        p3 = (dst_cx - port_shift * 0.6, dst.y)
        vert_span = p3[1] - p0[1]
        if vert_span > 210.0 and abs(src_cx - dst_cx) < 180.0:
            side = -1.0 if src_cx < canvas_w / 2.0 else 1.0
            bow_x = src_cx + side * 155.0
            pts = [
                p0,
                (bow_x, p0[1] + vert_span * 0.28),
                (bow_x, p0[1] + vert_span * 0.72),
                p3,
            ]
        else:
            mid_y = (p0[1] + p3[1]) / 2.0
            pts = [p0, (p0[0], mid_y), (p3[0], mid_y), p3]
        return CanvasEdge(
            source_id=src.id,
            target_id=dst.id,
            points=pts,
            label=label,
            color=color,
            width=width,
            dashed=dashed,
            is_violation=is_violation,
            is_upward=False,
        )

    if abs(dst_cy - src_cy) < src.height * 0.75:
        going_right = dst_cx > src_cx
        horiz_span = abs(dst_cx - src_cx)
        if horiz_span <= src.width + 64.0 and not is_violation:
            p0 = (src.x + src.width if going_right else src.x, src_cy)
            p3 = (dst.x if going_right else dst.x + dst.width, dst_cy)
            pts = [p0, ((p0[0] + p3[0]) / 2.0, src_cy), ((p0[0] + p3[0]) / 2.0, dst_cy), p3]
        elif going_right:
            p0 = (src_cx + 18.0, src.y)
            p3 = (dst_cx - 18.0, dst.y)
            arch_y = min(src.y, dst.y) - 34.0
            pts = [p0, (p0[0], arch_y), (p3[0], arch_y), p3]
        else:
            p0 = (src_cx - 18.0, src.y + src.height)
            p3 = (dst_cx + 18.0, dst.y + dst.height)
            arch_y = max(src.y + src.height, dst.y + dst.height) + 38.0
            pts = [p0, (p0[0], arch_y), (p3[0], arch_y), p3]
        return CanvasEdge(
            source_id=src.id,
            target_id=dst.id,
            points=pts,
            label=label,
            color=color,
            width=width,
            dashed=dashed,
            is_violation=is_violation,
            is_upward=is_violation or not going_right,
        )

    use_right = src_cx >= canvas_w / 2.0
    p0 = (src.x + src.width if use_right else src.x, src_cy)
    p3 = (dst.x + dst.width if use_right else dst.x, dst_cy)
    outer_x = (
        min(canvas_w - 28.0, max(src.x + src.width, dst.x + dst.width) + 64.0)
        if use_right
        else max(28.0, min(src.x, dst.x) - 64.0)
    )
    pts = [p0, (outer_x, p0[1]), (outer_x, p3[1]), p3]
    return CanvasEdge(
        source_id=src.id,
        target_id=dst.id,
        points=pts,
        label=label,
        color=color,
        width=width,
        dashed=dashed,
        is_violation=is_violation,
        is_upward=True,
    )


def _status_sort_rank(status: ChangeStatus) -> int:
    order = {
        ChangeStatus.ADDED: 0,
        ChangeStatus.MODIFIED: 1,
        ChangeStatus.REMOVED: 2,
        ChangeStatus.BLAST_CALLER: 3,
        ChangeStatus.BLAST_CALLEE: 4,
        ChangeStatus.UNCHANGED: 5,
    }
    return order.get(status, 5)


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


def _badge_label(status: ChangeStatus) -> str:
    mapping = {
        ChangeStatus.ADDED: "+ ADDED",
        ChangeStatus.MODIFIED: "~ MODIFIED",
        ChangeStatus.REMOVED: "- REMOVED",
        ChangeStatus.BLAST_CALLER: "1-HOP CALLER",
        ChangeStatus.BLAST_CALLEE: "1-HOP CALLEE",
        ChangeStatus.UNCHANGED: "UNCHANGED",
    }
    return mapping.get(status, status.value.upper())


def _swimlane_colors(status_val: str) -> tuple[str, str]:
    if status_val == ChangeStatus.ADDED.value:
        return ("#F0FDF4", "#86EFAC")
    if status_val == ChangeStatus.MODIFIED.value:
        return ("#FEFCE8", "#FCD34D")
    if status_val == ChangeStatus.REMOVED.value:
        return ("#FEF2F2", "#FCA5A5")
    return ("#F1F5F9", "#CBD5E1")


def _format_module_symbol_delta(md: ModuleDiff) -> str:
    parts: list[str] = []
    if md.mutated_contracts:
        parts.append(f"Contract Δ: {', '.join(md.mutated_contracts[:2])}")
    if md.stub_functions:
        parts.append(f"! Stub: {md.stub_functions[0]}")
    if md.added_routes:
        parts.append(f"+{len(md.added_routes)} route")
    if md.added_entrypoints and not md.added_routes:
        parts.append(f"+{len(md.added_entrypoints)} entry")
    if md.added_classes:
        parts.append(f"+{len(md.added_classes)} cls")
    if md.removed_classes:
        parts.append(f"-{len(md.removed_classes)} cls")
    if md.added_functions:
        parts.append(f"+{len(md.added_functions)} fn")
    if md.removed_functions:
        parts.append(f"-{len(md.removed_functions)} fn")
    if parts:
        return ", ".join(parts)
    if md.docstring:
        return md.docstring
    return f"PR={md.pagerank_after:.3f} · ns={md.directory_namespace}"


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"
