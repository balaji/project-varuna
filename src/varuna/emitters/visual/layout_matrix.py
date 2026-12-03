"""Layout for the V2 Surface & Layer Dependency Structure Matrix (DSM) + Surface Delta scene."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass

from varuna.emitters.visual.graph_layout import _assign_topological_layers, _component_dag
from varuna.emitters.visual.layout_matrix_cards import _build_right_pane
from varuna.emitters.visual.palette import DSM_CELL_STYLES
from varuna.emitters.visual.scene import (
    HEADER_HEIGHT,
    DsmCellBox,
    DsmHeaderBox,
    SurfaceMatrixScene,
)
from varuna.emitters.visual.text import _display_layer_name, _ref_label, _truncate
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    ChangeStatus,
    ComponentDiff,
    MatrixCell,
    SurfaceLayerMatrixView,
)

# --- DSM grid geometry ---
MAX_MATRIX_LAYERS = 12
ROW_HDR_W = 186.0
ROW_HDR_GAP = 8.0
CELL_W = 78.0
CELL_H = 52.0
CELL_GAP = 4.0
COL_HDR_H = 46.0
COL_HDR_GAP = 6.0
GRID_PAD = 20.0

# --- Canvas & panes ---
LEFT_MIN_W = 568.0
RIGHT_MIN_W = 492.0
MARGIN_X = 28.0
PANE_GAP = 24.0
CANVAS_MIN_W = 1140.0
CANVAS_MIN_H = 620.0
CANVAS_BOTTOM_PAD = 28.0
PANEL_TOP_GAP = 22.0
PANEL_CONTENT_TOP = 64.0  # panel title/subtitle band above the grid and the first card
PANEL_BOTTOM_PAD = 12.0
RIGHT_CARD_INSET = 18.0

# --- Matrix footer ---
FOOTER_GAP = 18.0
FOOTER_LINE_H = 18.0
FOOTER_TEXT_PAD = 40.0
FOOTER_CHAR_PX = 6.7
FOOTER_MIN_WRAP = 48
FOOTER_MAX_LINES = 3
FOOTER_TEXT_X = 20.0

# Matrix cells: (row source layer, col target layer) -> cell.
CellLookup = dict[tuple[str, str], MatrixCell]


@dataclass(frozen=True)
class _MatrixGeometry:
    n_layers: int
    grid_w: float
    left_w: float
    right_w: float
    canvas_w: float
    panel_top_y: float
    left_x: float
    right_x: float
    grid_start_x: float
    grid_top_y: float

    def col_x(self, idx: int) -> float:
        return self.grid_start_x + ROW_HDR_W + ROW_HDR_GAP + idx * (CELL_W + CELL_GAP)

    def row_y(self, idx: int) -> float:
        return self.grid_top_y + COL_HDR_H + COL_HDR_GAP + idx * (CELL_H + CELL_GAP)


def build_surface_matrix_scene(diff_result: ChangesetDiffResult) -> SurfaceMatrixScene:
    """Build executive V2 Surface & Layer Dependency Structure Matrix (DSM) + Surface Delta scene."""
    al = diff_result.alignment
    sm = diff_result.surface_matrix
    comp_by_id = {c.id: c for c in diff_result.component_diffs}
    comp_by_ns = {
        c.dominant_namespace: c for c in diff_result.component_diffs if c.dominant_namespace
    }

    raw_layers, cell_lookup = _resolve_matrix_layers(diff_result, comp_by_id)
    total_layer_count = len(raw_layers)
    raw_layers = _cap_matrix_layers(raw_layers, cell_lookup)

    geom = _matrix_geometry(len(raw_layers))
    n_layers = geom.n_layers
    col_headers, row_headers = _build_dsm_headers(raw_layers, geom, comp_by_id, comp_by_ns)
    cells = _build_dsm_cells(raw_layers, cell_lookup, geom)
    footer_y, footer_lines = _matrix_footer(sm, geom, total_layer_count)
    left_bottom_y = footer_y + len(footer_lines) * FOOTER_LINE_H + FOOTER_GAP

    right_cards, right_headers, ry_cursor = _build_right_pane(
        diff_result,
        card_x=geom.right_x + RIGHT_CARD_INSET,
        card_w=geom.right_w - RIGHT_CARD_INSET * 2,
        ry_cursor=geom.panel_top_y + PANEL_CONTENT_TOP,
    )

    panel_bottom_y = max(left_bottom_y, ry_cursor + PANEL_BOTTOM_PAD)
    panel_h = panel_bottom_y - geom.panel_top_y
    canvas_h = max(CANVAS_MIN_H, panel_bottom_y + CANVAS_BOTTOM_PAD)

    mech_cnt = len(diff_result.collapsed_mechanical_modules)
    banner = (
        f"Fitness Gate: {al.fitness_gate.value}  |  Score: {al.score:.0f}/100  |  "
        f"Layers: {n_layers}  |  Precedent Outliers: {len(al.precedent_violations)}  |  "
        f"Changed: {len(diff_result.changed_module_ids)} (+{mech_cnt} mechanical hidden)"
    )

    return SurfaceMatrixScene(
        scene_id="surface_layer_matrix",
        title=f"Surface & Layer Dependency Matrix — {diff_result.project_name}",
        subtitle=(
            f"Changeset: {_ref_label(diff_result.changeset)} · "
            "Fixed Structural Containers & Statistical Precedent DSM"
        ),
        verdict=al.verdict,
        score=al.score,
        fitness_gate=al.fitness_gate,
        metrics_banner=banner,
        width=geom.canvas_w,
        height=canvas_h,
        left_panel_rect=(geom.left_x, geom.panel_top_y, geom.left_w, panel_h),
        left_panel_title="Ordered Layer Dependency Structure Matrix (DSM)",
        left_panel_subtitle="Rows = Source · Cols = Target · Upper = Valid Downward · Lower = ! Upward",
        right_panel_rect=(geom.right_x, geom.panel_top_y, geom.right_w, panel_h),
        right_panel_title="Fitness Gate, Precedent & Public Surface Deltas",
        right_panel_subtitle="Zero-config baseline outliers, contracts & external side effects",
        corner_box=(geom.grid_start_x, geom.grid_top_y, ROW_HDR_W, COL_HDR_H),
        col_headers=col_headers,
        row_headers=row_headers,
        cells=cells,
        matrix_footer_lines=footer_lines,
        matrix_footer_pos=(geom.left_x + FOOTER_TEXT_X, footer_y),
        right_section_headers=right_headers,
        right_cards=right_cards,
    )


def _resolve_matrix_layers(
    diff_result: ChangesetDiffResult, comp_by_id: dict[str, ComponentDiff]
) -> tuple[list[str], CellLookup]:
    """Ordered layers (fallback to topological component order if view not populated yet)."""
    sm = diff_result.surface_matrix
    raw_layers = list(sm.layer_order)
    cell_lookup: CellLookup = {(mc.row_layer, mc.col_layer): mc for mc in sm.matrix_cells}
    if not raw_layers and diff_result.component_diffs:
        raw_layers = _fallback_component_layers(diff_result, comp_by_id, cell_lookup)
    if not raw_layers:
        raw_layers = ["root"]
    return raw_layers, cell_lookup


def _fallback_component_layers(
    diff_result: ChangesetDiffResult,
    comp_by_id: dict[str, ComponentDiff],
    cell_lookup: CellLookup,
) -> list[str]:
    """Order components topologically and synthesize matrix cells from component edges."""
    c3_dag = _component_dag(
        (c.id for c in diff_result.component_diffs), diff_result.component_edge_diffs
    )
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
    return raw_layers


def _cap_matrix_layers(raw_layers: list[str], cell_lookup: CellLookup) -> list[str]:
    """Cap displayed matrix rows/cols to 12 in huge monorepos while keeping all active/violating layers."""
    if len(raw_layers) <= MAX_MATRIX_LAYERS:
        return raw_layers
    must_keep: set[str] = set()
    for (rl, cl), mc in cell_lookup.items():
        if mc.is_upward_violation or mc.is_zero_precedent or abs(mc.weight_delta) > 0:
            must_keep.add(rl)
            must_keep.add(cl)
    kept = [l_id for l_id in raw_layers if l_id in must_keep]
    for l_id in raw_layers:
        if len(kept) >= MAX_MATRIX_LAYERS:
            break
        if l_id not in kept:
            kept.append(l_id)
    order_pos = {l_id: idx for idx, l_id in enumerate(raw_layers)}
    return sorted(kept, key=lambda x: order_pos[x])


def _matrix_geometry(n_layers: int) -> _MatrixGeometry:
    grid_w = ROW_HDR_W + ROW_HDR_GAP + n_layers * CELL_W + max(0, n_layers - 1) * CELL_GAP
    left_w = max(LEFT_MIN_W, GRID_PAD * 2 + grid_w)
    canvas_w = max(CANVAS_MIN_W, MARGIN_X * 2 + left_w + PANE_GAP + RIGHT_MIN_W)
    # Expand right_w slightly if canvas_w had slack
    right_w = canvas_w - MARGIN_X * 2 - left_w - PANE_GAP
    panel_top_y = HEADER_HEIGHT + PANEL_TOP_GAP
    left_x = MARGIN_X
    return _MatrixGeometry(
        n_layers=n_layers,
        grid_w=grid_w,
        left_w=left_w,
        right_w=right_w,
        canvas_w=canvas_w,
        panel_top_y=panel_top_y,
        left_x=left_x,
        right_x=left_x + left_w + PANE_GAP,
        grid_start_x=left_x + (left_w - grid_w) / 2.0,
        grid_top_y=panel_top_y + PANEL_CONTENT_TOP,
    )


def _build_dsm_headers(
    raw_layers: list[str],
    geom: _MatrixGeometry,
    comp_by_id: dict[str, ComponentDiff],
    comp_by_ns: dict[str, ComponentDiff],
) -> tuple[list[DsmHeaderBox], list[DsmHeaderBox]]:
    col_headers: list[DsmHeaderBox] = []
    row_headers: list[DsmHeaderBox] = []
    for idx, l_id in enumerate(raw_layers):
        disp = _display_layer_name(l_id, comp_by_id)
        code = f"L{idx + 1}"
        c_meta = comp_by_id.get(l_id) or comp_by_id.get(f"comp_{l_id}") or comp_by_ns.get(l_id)
        ent_id = c_meta.id if c_meta else ""
        col_headers.append(
            DsmHeaderBox(
                index=idx,
                code=code,
                label=_truncate(disp, 9),
                sublabel="",
                x=geom.col_x(idx),
                y=geom.grid_top_y,
                width=CELL_W,
                height=COL_HDR_H,
                is_row=False,
                entity_id=ent_id,
            )
        )
        row_headers.append(
            DsmHeaderBox(
                index=idx,
                code=code,
                label=_truncate(f"{code} · {disp}", 22),
                sublabel=_truncate(_row_role_subtitle(c_meta, idx, geom.n_layers), 28),
                x=geom.grid_start_x,
                y=geom.row_y(idx),
                width=ROW_HDR_W,
                height=CELL_H,
                is_row=True,
                entity_id=ent_id,
            )
        )
    return col_headers, row_headers


def _row_role_subtitle(c_meta: ComponentDiff | None, idx: int, n_layers: int) -> str:
    if c_meta and c_meta.is_entrypoint_component:
        return f"Entrypoint · {len(c_meta.modules_after)} mod"
    if c_meta and c_meta.is_utility_sink_component:
        return f"Foundational Sink · {len(c_meta.modules_after)} mod"
    if c_meta:
        return f"Container · {len(c_meta.modules_after)} mod"
    if idx == 0:
        return "Top Entry Layer"
    if idx == n_layers - 1 and n_layers > 1:
        return "Base Sink Layer"
    return f"Layer {idx + 1} of {n_layers}"


def _build_dsm_cells(
    raw_layers: list[str], cell_lookup: CellLookup, geom: _MatrixGeometry
) -> list[DsmCellBox]:
    cells: list[DsmCellBox] = []
    for r_idx, r_layer in enumerate(raw_layers):
        ry = geom.row_y(r_idx)
        for c_idx, c_layer in enumerate(raw_layers):
            kind, line1, line2 = _classify_dsm_cell(
                cell_lookup.get((r_layer, c_layer)), r_idx, c_idx
            )
            style = DSM_CELL_STYLES[kind]
            cells.append(
                DsmCellBox(
                    row_idx=r_idx,
                    col_idx=c_idx,
                    x=geom.col_x(c_idx),
                    y=ry,
                    width=CELL_W,
                    height=CELL_H,
                    kind=kind,
                    line1=line1,
                    line2=line2,
                    fill=style.fill,
                    stroke=style.stroke,
                    stroke_width=style.stroke_width,
                    text1_color=style.text1_color,
                    text2_color=style.text2_color,
                    pill_bg=style.pill_bg,
                    pill_fg=style.pill_fg,
                    dashed=style.dashed,
                )
            )
    return cells


def _classify_dsm_cell(mc: MatrixCell | None, r_idx: int, c_idx: int) -> tuple[str, str, str]:
    """Return (cell kind, line1, line2) for one DSM cell; kind keys `DSM_CELL_STYLES`."""
    if r_idx == c_idx:
        return "diagonal", "LAYER", f"L{r_idx + 1}"
    if mc is None:
        return ("empty_upper", "·", "") if r_idx < c_idx else ("empty_lower", "—", "")

    has_after = mc.weight_after > 0
    has_before = mc.weight_before > 0
    if mc.is_upward_violation or (r_idx > c_idx and has_after):
        w_txt = (
            f"+{mc.weight_delta:.1f} Δ"
            if mc.weight_delta > 0 and abs(mc.weight_after - mc.weight_delta) < 0.05
            else f"w={mc.weight_after:.1f}"
        )
        return "upward_violation", "! UPWARD", _truncate(w_txt, 11)
    if has_after and mc.is_zero_precedent:
        return "zero_precedent", f"w={mc.weight_after:.1f}", "0-PREC"
    if has_after and (mc.weight_delta > 0 or mc.added_edge_count > 0):
        d_val = mc.weight_delta if mc.weight_delta > 0 else mc.weight_after
        return "added_downward", f"w={mc.weight_after:.1f}", f"+{d_val:.1f} Δ"
    if not has_after and has_before:
        return "removed_downward", f"-{mc.weight_before:.1f}", "REMOVED"
    if has_after:
        return "existing_downward", f"w={mc.weight_after:.1f}", "Downward"
    if r_idx < c_idx:
        return "empty_upper", "·", ""
    return "empty_lower", "—", ""


def _matrix_footer(
    sm: SurfaceLayerMatrixView, geom: _MatrixGeometry, total_layer_count: int
) -> tuple[float, list[str]]:
    """Footer y position and wrapped summary lines below the DSM grid."""
    n_layers = geom.n_layers
    grid_bottom_y = (
        geom.grid_top_y
        + COL_HDR_H
        + COL_HDR_GAP
        + n_layers * CELL_H
        + max(0, n_layers - 1) * CELL_GAP
    )
    footer_y = grid_bottom_y + FOOTER_GAP
    summary_raw = (
        sm.cycle_and_layer_summary
        or sm.executive_summary
        or ("Zero upward layer inversions or new cycles detected across fixed containers.")
    )
    if total_layer_count > n_layers:
        summary_raw = f"[Showing {n_layers}/{total_layer_count} active layers] {summary_raw}"
    wrap_chars = max(FOOTER_MIN_WRAP, int((geom.left_w - FOOTER_TEXT_PAD) / FOOTER_CHAR_PX))
    footer_lines = textwrap.wrap(summary_raw, width=wrap_chars)[:FOOTER_MAX_LINES]
    return footer_y, footer_lines
