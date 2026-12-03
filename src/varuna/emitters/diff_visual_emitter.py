"""Zero-Node deterministic SVG and 2x Retina PNG visual renderer for V2 Matrix, Sequence Flow, C3, and C4 diagrams."""

from __future__ import annotations

import html
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from varuna.emitters.visual_layout import (
    STATUS_STYLES,
    VERDICT_COLORS,
    CanvasEdge,
    CanvasNode,
    CanvasSwimlane,
    DsmCellBox,
    SequenceCallArrow,
    SurfaceDeltaCard,
    TracePanelLayout,
    VisualScene,
    build_surface_matrix_scene,
    build_temporal_flow_scene,
)
from varuna.models.diff_schema import AlignmentVerdict, ChangesetDiffResult, FitnessGateStatus


def render_scene_svg(scene: VisualScene, interactive_attrs: bool = True) -> str:
    """Render a `VisualScene` (C3 or C4) into crisp standalone or HTML-embeddable SVG markup."""
    w = math.ceil(scene.width)
    h = math.ceil(scene.height)
    v_fg, v_bg = VERDICT_COLORS[scene.verdict]

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f"style=\"font-family: 'Segoe UI', Inter, -apple-system, Arial, sans-serif; background: #F8FAFC;\">",
        "  <defs>",
        '    <filter id="cardShadow" x="-6%" y="-6%" width="112%" height="116%">',
        '      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0F172A" flood-opacity="0.07"/>',
        "    </filter>",
    ]

    edge_colors = sorted(
        {e.color for e in scene.edges} | {"#64748B", "#DC2626", "#059669", "#A21CAF"}
    )
    for col in edge_colors:
        marker_id = _marker_id(col)
        lines.extend(
            [
                f'    <marker id="{marker_id}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
                f'      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="{col}"/>',
                "    </marker>",
            ]
        )
    lines.append("  </defs>")

    lines.extend(
        [
            f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#F8FAFC"/>',
            f'  <rect x="0" y="0" width="{w}" height="88" fill="#0F172A"/>',
            f'  <text x="28" y="34" fill="#F8FAFC" font-size="20" font-weight="700">{_esc(scene.title)}</text>',
            f'  <text x="28" y="58" fill="#94A3B8" font-size="13">{_esc(scene.subtitle)}</text>',
            f'  <text x="28" y="77" fill="#CBD5E1" font-size="12">{_esc(scene.metrics_banner)}</text>',
            f'  <rect x="{w - 228}" y="20" width="200" height="46" rx="10" fill="{v_bg}" stroke="{v_fg}" stroke-width="2"/>',
            f'  <text x="{w - 128}" y="41" text-anchor="middle" fill="{v_fg}" font-size="14" font-weight="800">{scene.verdict.value}</text>',
            f'  <text x="{w - 128}" y="58" text-anchor="middle" fill="#334155" font-size="11" font-weight="600">Deterministic: {scene.score:.0f}/100</text>',
        ]
    )

    lines.append(
        f'  <rect x="0" y="88" width="{w}" height="36" fill="#F1F5F9" stroke="#E2E8F0" stroke-width="1"/>'
    )
    legend_items = [
        ("#10B981", "#ECFDF5", "+ Added"),
        ("#F59E0B", "#FFFBEB", "~ Modified"),
        ("#C026D3", "#FDF4FF", "Contract Δ"),
        ("#EF4444", "#FEF2F2", "- Removed"),
        ("#3B82F6", "#EFF6FF", "1-Hop Neighbor"),
        ("#DC2626", "#FEE2E2", "! Cycle / Violation"),
    ]
    lx = 28
    for stroke_c, fill_c, l_text in legend_items:
        lines.append(
            f'  <rect x="{lx}" y="99" width="14" height="14" rx="3" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2"/>'
        )
        lines.append(
            f'  <text x="{lx + 21}" y="111" fill="#334155" font-size="12" font-weight="600">{_esc(l_text)}</text>'
        )
        lx += 34 + len(l_text) * 7 + 18

    for lane in scene.swimlanes:
        extra = (
            f' data-entity-id="{_esc(lane.id)}" data-entity-kind="component"'
            if interactive_attrs
            else ""
        )
        lines.extend(
            [
                f'  <g class="v-swimlane"{extra}>',
                f'    <rect x="{lane.x:.1f}" y="{lane.y:.1f}" width="{lane.width:.1f}" height="{lane.height:.1f}" '
                f'rx="12" fill="{lane.fill}" stroke="{lane.stroke}" stroke-width="1.8" stroke-dasharray="6,4"/>',
                "  </g>",
            ]
        )

    normal_edges = [e for e in scene.edges if not e.is_violation]
    violation_edges = [e for e in scene.edges if e.is_violation]

    for edge in normal_edges:
        lines.extend(_svg_edge_elements(edge))

    for lane in scene.swimlanes:
        t_bg_w = len(lane.title) * 8.1 + 16.0
        lines.extend(
            [
                f'  <rect x="{lane.x + 12:.1f}" y="{lane.y + 8:.1f}" width="{t_bg_w:.1f}" height="24" rx="5" fill="{lane.fill}"/>',
                f'  <text x="{lane.x + 18:.1f}" y="{lane.y + 26:.1f}" fill="#0F172A" font-size="14" font-weight="700">{_esc(lane.title)}</text>',
            ]
        )
        if lane.subtitle:
            s_bg_w = len(lane.subtitle) * 6.7 + 16.0
            lines.extend(
                [
                    f'  <rect x="{lane.x + lane.width - 12 - s_bg_w:.1f}" y="{lane.y + 9:.1f}" width="{s_bg_w:.1f}" height="22" rx="5" fill="{lane.fill}"/>',
                    f'  <text x="{lane.x + lane.width - 18:.1f}" y="{lane.y + 26:.1f}" text-anchor="end" fill="#475569" font-size="11.5" font-weight="600">{_esc(lane.subtitle)}</text>',
                ]
            )

    for node in scene.nodes:
        lines.extend(_svg_node_elements(node, interactive_attrs=interactive_attrs))

    for edge in violation_edges:
        lines.extend(_svg_edge_elements(edge))

    lines.append("</svg>")
    return "\n".join(lines)


def emit_scene_svg_and_png(
    scene: VisualScene,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and high-DPI `.png` (via Pillow) for a `VisualScene`."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_scene_svg(scene, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_scene_pil_image(scene, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path


def render_scene_pil_image(scene: VisualScene, scale: int = 2) -> Image.Image:
    """Rasterize `VisualScene` directly using Pillow at 2x Retina DPI."""
    w = math.ceil(scene.width * scale)
    h = math.ceil(scene.height * scale)
    img = Image.new("RGB", (w, h), "#F8FAFC")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(20 * scale, bold=True)
    f_sub = _load_font(13 * scale, bold=False)
    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_top_banner(
        draw=draw,
        w=w,
        scale=scale,
        title=scene.title,
        subtitle=scene.subtitle,
        metrics_banner=scene.metrics_banner,
        verdict=scene.verdict,
        score=scene.score,
        fitness_gate=None,
        f_title=f_title,
        f_sub=f_sub,
        f_small=f_small,
        f_small_b=f_small_b,
        f_card_title=f_card_title,
    )

    legend_items = [
        ("#10B981", "#ECFDF5", "+ Added"),
        ("#F59E0B", "#FFFBEB", "~ Modified"),
        ("#C026D3", "#FDF4FF", "Contract Δ"),
        ("#EF4444", "#FEF2F2", "- Removed"),
        ("#3B82F6", "#EFF6FF", "1-Hop Neighbor"),
        ("#DC2626", "#FEE2E2", "! Violation / Cycle"),
    ]
    _pil_draw_legend_strip(draw, w, scale, legend_items, f_small_b)

    for lane in scene.swimlanes:
        _pil_draw_swimlane(draw, lane, scale, f_card_title, f_small_b)

    for edge in scene.edges:
        if not edge.is_violation:
            _pil_draw_edge(draw, edge, scale, f_badge)

    for lane in scene.swimlanes:
        _pil_draw_swimlane_labels(draw, lane, scale, f_card_title, f_small_b)

    for node in scene.nodes:
        _pil_draw_node(draw, node, scale, f_card_title, f_small, f_badge)

    for edge in scene.edges:
        if edge.is_violation:
            _pil_draw_edge(draw, edge, scale, f_badge)

    return img


# ==============================================================================
# V2 Dedicated Renderer 1: Surface & Layer Dependency Structure Matrix (DSM)
# ==============================================================================


def render_surface_matrix_svg(
    diff_result: ChangesetDiffResult,
    interactive_attrs: bool = True,
) -> str:
    """Render the executive V2 Surface & Layer DSM + Public Surface Delta diagram as SVG."""
    scene = build_surface_matrix_scene(diff_result)
    w = math.ceil(scene.width)
    h = math.ceil(scene.height)
    v_fg, v_bg = VERDICT_COLORS[scene.verdict]

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f"style=\"font-family: 'Segoe UI', Inter, -apple-system, Arial, sans-serif; background: #F8FAFC;\">",
        "  <defs>",
        '    <filter id="dsmShadow" x="-4%" y="-4%" width="108%" height="110%">',
        '      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0F172A" flood-opacity="0.06"/>',
        "    </filter>",
        "  </defs>",
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#F8FAFC"/>',
        f'  <rect x="0" y="0" width="{w}" height="88" fill="#0F172A"/>',
        f'  <text x="28" y="34" fill="#F8FAFC" font-size="20" font-weight="700">{_esc(scene.title)}</text>',
        f'  <text x="28" y="58" fill="#94A3B8" font-size="13">{_esc(scene.subtitle)}</text>',
        f'  <text x="28" y="77" fill="#CBD5E1" font-size="12">{_esc(scene.metrics_banner)}</text>',
        f'  <rect x="{w - 246}" y="18" width="218" height="52" rx="10" fill="{v_bg}" stroke="{v_fg}" stroke-width="2"/>',
        f'  <text x="{w - 137}" y="39" text-anchor="middle" fill="{v_fg}" font-size="13.5" font-weight="800">{scene.verdict.value} ({scene.score:.0f}/100)</text>',
        f'  <text x="{w - 137}" y="58" text-anchor="middle" fill="#334155" font-size="11" font-weight="700">Gate: {scene.fitness_gate.value}</text>',
    ]

    # Legend Strip
    lines.append(
        f'  <rect x="0" y="88" width="{w}" height="36" fill="#F1F5F9" stroke="#E2E8F0" stroke-width="1"/>'
    )
    legend_items = [
        ("#94A3B8", "#E2E8F0", "LAYER Diagonal"),
        ("#10B981", "#ECFDF5", "+Δ Added Downward"),
        ("#CBD5E1", "#F8FAFC", "Valid Downward"),
        ("#F59E0B", "#FFFBEB", "0-Precedent Shortcut"),
        ("#7F1D1D", "#DC2626", "! UPWARD Layer Inversion"),
    ]
    lx = 28
    for stroke_c, fill_c, l_text in legend_items:
        lines.append(
            f'  <rect x="{lx}" y="99" width="14" height="14" rx="3" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2"/>'
        )
        lines.append(
            f'  <text x="{lx + 21}" y="111" fill="#334155" font-size="12" font-weight="600">{_esc(l_text)}</text>'
        )
        lx += 34 + int(len(l_text) * 7.4) + 20

    # Left & Right Outer Panels
    lx0, ly0, lw, lh = scene.left_panel_rect
    rx0, ry0, rw, rh = scene.right_panel_rect
    lines.extend(
        [
            f'  <rect x="{lx0:.1f}" y="{ly0:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" filter="url(#dsmShadow)"/>',
            f'  <text x="{lx0 + 20:.1f}" y="{ly0 + 26:.1f}" fill="#0F172A" font-size="14.5" font-weight="700">{_esc(scene.left_panel_title)}</text>',
            f'  <text x="{lx0 + 20:.1f}" y="{ly0 + 45:.1f}" fill="#64748B" font-size="11.5">{_esc(scene.left_panel_subtitle)}</text>',
            f'  <rect x="{rx0:.1f}" y="{ry0:.1f}" width="{rw:.1f}" height="{rh:.1f}" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" filter="url(#dsmShadow)"/>',
            f'  <text x="{rx0 + 18:.1f}" y="{ry0 + 26:.1f}" fill="#0F172A" font-size="14.5" font-weight="700">{_esc(scene.right_panel_title)}</text>',
            f'  <text x="{rx0 + 18:.1f}" y="{ry0 + 45:.1f}" fill="#64748B" font-size="11.5">{_esc(scene.right_panel_subtitle)}</text>',
        ]
    )

    # DSM Corner Box
    cx0, cy0, cw, ch = scene.corner_box
    lines.extend(
        [
            f'  <rect x="{cx0:.1f}" y="{cy0:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="6" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>',
            f'  <text x="{cx0 + cw / 2.0:.1f}" y="{cy0 + ch / 2.0 + 4:.1f}" text-anchor="middle" fill="#475569" font-size="10.5" font-weight="700">SOURCE \\ TARGET</text>',
        ]
    )

    # DSM Column Headers
    for col_h in scene.col_headers:
        attr = (
            f' class="v-node" data-entity-id="{_esc(col_h.entity_id)}" data-entity-kind="component" style="cursor:pointer;"'
            if interactive_attrs and col_h.entity_id
            else ""
        )
        lines.extend(
            [
                f"  <g{attr}>",
                f'    <rect x="{col_h.x:.1f}" y="{col_h.y:.1f}" width="{col_h.width:.1f}" height="{col_h.height:.1f}" rx="6" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>',
                f'    <text x="{col_h.x + col_h.width / 2.0:.1f}" y="{col_h.y + 18:.1f}" text-anchor="middle" fill="#0F172A" font-size="12" font-weight="800">{_esc(col_h.code)}</text>',
                f'    <text x="{col_h.x + col_h.width / 2.0:.1f}" y="{col_h.y + 35:.1f}" text-anchor="middle" fill="#475569" font-size="10.5" font-weight="600">{_esc(col_h.label)}</text>',
                "  </g>",
            ]
        )

    # DSM Row Headers
    for row_h in scene.row_headers:
        attr = (
            f' class="v-node" data-entity-id="{_esc(row_h.entity_id)}" data-entity-kind="component" style="cursor:pointer;"'
            if interactive_attrs and row_h.entity_id
            else ""
        )
        lines.extend(
            [
                f"  <g{attr}>",
                f'    <rect x="{row_h.x:.1f}" y="{row_h.y:.1f}" width="{row_h.width:.1f}" height="{row_h.height:.1f}" rx="6" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>',
                f'    <text x="{row_h.x + 12:.1f}" y="{row_h.y + 21:.1f}" fill="#0F172A" font-size="12" font-weight="700">{_esc(row_h.label)}</text>',
                f'    <text x="{row_h.x + 12:.1f}" y="{row_h.y + 39:.1f}" fill="#64748B" font-size="10.5">{_esc(row_h.sublabel)}</text>',
                "  </g>",
            ]
        )

    # DSM Grid Cells
    for cell in scene.cells:
        lines.extend(_svg_dsm_cell(cell))

    # Left Footer Summary Lines
    fx, fy = scene.matrix_footer_pos
    for idx, f_line in enumerate(scene.matrix_footer_lines):
        lines.append(
            f'  <text x="{fx:.1f}" y="{fy + 13 + idx * 18:.1f}" fill="#334155" font-size="11.5" font-weight="600">{_esc(f_line)}</text>'
        )

    # Right Pane Section Headers & Surface Delta Cards
    for sx, sy, s_text in scene.right_section_headers:
        lines.append(
            f'  <text x="{sx:.1f}" y="{sy:.1f}" fill="#475569" font-size="11" font-weight="800">{_esc(s_text)}</text>'
        )

    for card in scene.right_cards:
        lines.extend(_svg_surface_card(card, interactive_attrs=interactive_attrs))

    lines.append("</svg>")
    return "\n".join(lines)


def render_surface_matrix_pil_image(
    diff_result: ChangesetDiffResult,
    scale: int = 2,
) -> Image.Image:
    """Rasterize the V2 Surface & Layer DSM diagram at 2x Retina DPI via Pillow."""
    scene = build_surface_matrix_scene(diff_result)
    w = math.ceil(scene.width * scale)
    h = math.ceil(scene.height * scale)
    img = Image.new("RGB", (w, h), "#F8FAFC")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(20 * scale, bold=True)
    f_sub = _load_font(13 * scale, bold=False)
    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_cell_b = _load_font(12 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_top_banner(
        draw=draw,
        w=w,
        scale=scale,
        title=scene.title,
        subtitle=scene.subtitle,
        metrics_banner=scene.metrics_banner,
        verdict=scene.verdict,
        score=scene.score,
        fitness_gate=scene.fitness_gate,
        f_title=f_title,
        f_sub=f_sub,
        f_small=f_small,
        f_small_b=f_small_b,
        f_card_title=f_card_title,
    )

    legend_items = [
        ("#94A3B8", "#E2E8F0", "LAYER Diagonal"),
        ("#10B981", "#ECFDF5", "+Δ Added Downward"),
        ("#CBD5E1", "#F8FAFC", "Valid Downward"),
        ("#F59E0B", "#FFFBEB", "0-Precedent Shortcut"),
        ("#7F1D1D", "#DC2626", "! UPWARD Layer Inversion"),
    ]
    _pil_draw_legend_strip(draw, w, scale, legend_items, f_small_b)

    # Outer Left & Right Panels
    for px, py, pw, ph, p_title, p_sub in (
        (*scene.left_panel_rect, scene.left_panel_title, scene.left_panel_subtitle),
        (*scene.right_panel_rect, scene.right_panel_title, scene.right_panel_subtitle),
    ):
        draw.rounded_rectangle(
            ((px + 2) * scale, (py + 3) * scale, (px + pw + 2) * scale, (py + ph + 3) * scale),
            radius=12 * scale,
            fill="#E2E8F0",
        )
        draw.rounded_rectangle(
            (px * scale, py * scale, (px + pw) * scale, (py + ph) * scale),
            radius=12 * scale,
            fill="#FFFFFF",
            outline="#CBD5E1",
            width=max(1, round(1.5 * scale)),
        )
        draw.text(
            ((px + 18) * scale, (py + 12) * scale), p_title, fill="#0F172A", font=f_card_title
        )
        draw.text(((px + 18) * scale, (py + 34) * scale), p_sub, fill="#64748B", font=f_small)

    # Corner box
    cx0, cy0, cw, ch = scene.corner_box
    draw.rounded_rectangle(
        (cx0 * scale, cy0 * scale, (cx0 + cw) * scale, (cy0 + ch) * scale),
        radius=6 * scale,
        fill="#F1F5F9",
        outline="#CBD5E1",
        width=max(1, scale),
    )
    _draw_centered_text(
        draw,
        (cx0 + cw / 2.0) * scale,
        (cy0 + ch / 2.0) * scale,
        "SOURCE \\ TARGET",
        f_badge,
        "#475569",
    )

    # Column Headers
    for col_h in scene.col_headers:
        x0, y0 = col_h.x * scale, col_h.y * scale
        x1, y1 = (col_h.x + col_h.width) * scale, (col_h.y + col_h.height) * scale
        draw.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=6 * scale,
            fill="#F1F5F9",
            outline="#CBD5E1",
            width=max(1, scale),
        )
        _draw_centered_text(draw, (x0 + x1) / 2.0, y0 + 14 * scale, col_h.code, f_cell_b, "#0F172A")
        _draw_centered_text(draw, (x0 + x1) / 2.0, y0 + 32 * scale, col_h.label, f_badge, "#475569")

    # Row Headers
    for row_h in scene.row_headers:
        x0, y0 = row_h.x * scale, row_h.y * scale
        x1, y1 = (row_h.x + row_h.width) * scale, (row_h.y + row_h.height) * scale
        draw.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=6 * scale,
            fill="#F1F5F9",
            outline="#CBD5E1",
            width=max(1, scale),
        )
        draw.text((x0 + 12 * scale, y0 + 8 * scale), row_h.label, fill="#0F172A", font=f_cell_b)
        draw.text((x0 + 12 * scale, y0 + 28 * scale), row_h.sublabel, fill="#64748B", font=f_badge)

    # Cells
    for cell in scene.cells:
        _pil_draw_dsm_cell(draw, cell, scale, f_cell_b, f_badge)

    # Matrix Footer
    fx, fy = scene.matrix_footer_pos
    for idx, f_line in enumerate(scene.matrix_footer_lines):
        draw.text(
            (fx * scale, (fy + idx * 18) * scale),
            f_line,
            fill="#334155",
            font=f_small_b,
        )

    # Right Section Headers & Cards
    for sx, sy, s_text in scene.right_section_headers:
        draw.text((sx * scale, (sy - 10) * scale), s_text, fill="#475569", font=f_badge)

    for card in scene.right_cards:
        _pil_draw_surface_card(draw, card, scale, f_cell_b, f_small, f_badge)

    return img


def render_surface_matrix_svg_and_png(
    diff_result: ChangesetDiffResult,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and 2x Retina `.png` for the V2 Surface & Layer DSM diagram."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_surface_matrix_svg(diff_result, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_surface_matrix_pil_image(diff_result, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path


# ==============================================================================
# V2 Dedicated Renderer 2: Temporal Runtime Sequence & Data-Flow Diagram
# ==============================================================================


def render_temporal_flow_svg(
    diff_result: ChangesetDiffResult,
    interactive_attrs: bool = True,
) -> str:
    """Render the V2 Temporal Runtime Sequence & Data-Flow diagram as standalone/embeddable SVG."""
    scene = build_temporal_flow_scene(diff_result)
    w = math.ceil(scene.width)
    h = math.ceil(scene.height)
    v_fg, v_bg = VERDICT_COLORS[scene.verdict]

    arrow_colors = {"#334155", "#059669", "#D97706", "#EF4444", "#DC2626"}
    for p in scene.trace_panels:
        for c in p.calls:
            arrow_colors.add(c.color)

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f"style=\"font-family: 'Segoe UI', Inter, -apple-system, Arial, sans-serif; background: #F8FAFC;\">",
        "  <defs>",
        '    <filter id="seqShadow" x="-4%" y="-4%" width="108%" height="110%">',
        '      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0F172A" flood-opacity="0.06"/>',
        "    </filter>",
    ]
    for col in sorted(arrow_colors):
        m_id = _marker_id(col)
        lines.extend(
            [
                f'    <marker id="{m_id}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
                f'      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="{col}"/>',
                "    </marker>",
            ]
        )
    lines.extend(
        [
            "  </defs>",
            f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#F8FAFC"/>',
            f'  <rect x="0" y="0" width="{w}" height="88" fill="#0F172A"/>',
            f'  <text x="28" y="34" fill="#F8FAFC" font-size="20" font-weight="700">{_esc(scene.title)}</text>',
            f'  <text x="28" y="58" fill="#94A3B8" font-size="13">{_esc(scene.subtitle)}</text>',
            f'  <text x="28" y="77" fill="#CBD5E1" font-size="12">{_esc(scene.metrics_banner)}</text>',
            f'  <rect x="{w - 246}" y="18" width="218" height="52" rx="10" fill="{v_bg}" stroke="{v_fg}" stroke-width="2"/>',
            f'  <text x="{w - 137}" y="39" text-anchor="middle" fill="{v_fg}" font-size="13.5" font-weight="800">{scene.verdict.value} ({scene.score:.0f}/100)</text>',
            f'  <text x="{w - 137}" y="58" text-anchor="middle" fill="#334155" font-size="11" font-weight="700">Gate: {scene.fitness_gate.value}</text>',
            f'  <rect x="0" y="88" width="{w}" height="36" fill="#F1F5F9" stroke="#E2E8F0" stroke-width="1"/>',
        ]
    )

    legend_items = [
        ("#059669", "#D1FAE5", "+ Added Step"),
        ("#D97706", "#FEF3C7", "~ Modified Step"),
        ("#0284C7", "#E0F2FE", "Existing Step"),
        ("#9333EA", "#F3E8FF", "Contract Payload"),
        ("#0891B2", "#ECFEFF", "External Side-Effect"),
        ("#DC2626", "#FEE2E2", "! Stub / Violation"),
    ]
    lx = 28
    for stroke_c, fill_c, l_text in legend_items:
        lines.append(
            f'  <rect x="{lx}" y="99" width="14" height="14" rx="3" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2"/>'
        )
        lines.append(
            f'  <text x="{lx + 21}" y="111" fill="#334155" font-size="12" font-weight="600">{_esc(l_text)}</text>'
        )
        lx += 34 + int(len(l_text) * 7.2) + 18

    for panel in scene.trace_panels:
        lines.extend(_svg_trace_panel(panel, interactive_attrs=interactive_attrs))

    if scene.footer_banner:
        lines.append(
            f'  <text x="28" y="{scene.footer_y + 14:.1f}" fill="#475569" font-size="12" font-weight="600">{_esc(scene.footer_banner)}</text>'
        )

    lines.append("</svg>")
    return "\n".join(lines)


def render_temporal_flow_pil_image(
    diff_result: ChangesetDiffResult,
    scale: int = 2,
) -> Image.Image:
    """Rasterize the V2 Temporal Runtime Sequence & Data-Flow diagram at 2x Retina DPI via Pillow."""
    scene = build_temporal_flow_scene(diff_result)
    w = math.ceil(scene.width * scale)
    h = math.ceil(scene.height * scale)
    img = Image.new("RGB", (w, h), "#F8FAFC")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(20 * scale, bold=True)
    f_sub = _load_font(13 * scale, bold=False)
    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_hdr_b = _load_font(12 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_top_banner(
        draw=draw,
        w=w,
        scale=scale,
        title=scene.title,
        subtitle=scene.subtitle,
        metrics_banner=scene.metrics_banner,
        verdict=scene.verdict,
        score=scene.score,
        fitness_gate=scene.fitness_gate,
        f_title=f_title,
        f_sub=f_sub,
        f_small=f_small,
        f_small_b=f_small_b,
        f_card_title=f_card_title,
    )

    legend_items = [
        ("#059669", "#D1FAE5", "+ Added Step"),
        ("#D97706", "#FEF3C7", "~ Modified Step"),
        ("#0284C7", "#E0F2FE", "Existing Step"),
        ("#9333EA", "#F3E8FF", "Contract Payload"),
        ("#0891B2", "#ECFEFF", "External Side-Effect"),
        ("#DC2626", "#FEE2E2", "! Stub / Violation"),
    ]
    _pil_draw_legend_strip(draw, w, scale, legend_items, f_small_b)

    for panel in scene.trace_panels:
        _pil_draw_trace_panel(draw, panel, scale, f_card_title, f_hdr_b, f_small, f_badge)

    if scene.footer_banner:
        draw.text(
            (28 * scale, scene.footer_y * scale),
            scene.footer_banner,
            fill="#475569",
            font=f_small_b,
        )

    return img


def render_temporal_flow_svg_and_png(
    diff_result: ChangesetDiffResult,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and 2x Retina `.png` for the V2 Temporal Sequence Flow diagram."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_temporal_flow_svg(diff_result, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_temporal_flow_pil_image(diff_result, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path


# ==============================================================================
# Shared SVG & Pillow Element Helpers
# ==============================================================================


def _svg_dsm_cell(cell: DsmCellBox) -> list[str]:
    dash_attr = ' stroke-dasharray="5,3"' if cell.dashed else ""
    cx = cell.x + cell.width / 2.0
    out = [
        f'  <rect x="{cell.x:.1f}" y="{cell.y:.1f}" width="{cell.width:.1f}" height="{cell.height:.1f}" '
        f'rx="6" fill="{cell.fill}" stroke="{cell.stroke}" stroke-width="{cell.stroke_width:.1f}"{dash_attr}/>'
    ]
    if not cell.line2:
        out.append(
            f'  <text x="{cx:.1f}" y="{cell.y + cell.height / 2.0 + 4:.1f}" text-anchor="middle" '
            f'fill="{cell.text1_color}" font-size="13" font-weight="700">{_esc(cell.line1)}</text>'
        )
    elif cell.pill_bg:
        pw = min(cell.width - 10.0, max(48.0, len(cell.line2) * 6.4 + 12.0))
        out.extend(
            [
                f'  <text x="{cx:.1f}" y="{cell.y + 19:.1f}" text-anchor="middle" fill="{cell.text1_color}" font-size="11.5" font-weight="800">{_esc(cell.line1)}</text>',
                f'  <rect x="{cx - pw / 2.0:.1f}" y="{cell.y + 27:.1f}" width="{pw:.1f}" height="17" rx="4" fill="{cell.pill_bg}"/>',
                f'  <text x="{cx:.1f}" y="{cell.y + 39:.1f}" text-anchor="middle" fill="{cell.pill_fg}" font-size="9.5" font-weight="800">{_esc(cell.line2)}</text>',
            ]
        )
    else:
        out.extend(
            [
                f'  <text x="{cx:.1f}" y="{cell.y + 20:.1f}" text-anchor="middle" fill="{cell.text1_color}" font-size="11.5" font-weight="800">{_esc(cell.line1)}</text>',
                f'  <text x="{cx:.1f}" y="{cell.y + 38:.1f}" text-anchor="middle" fill="{cell.text2_color}" font-size="10" font-weight="700">{_esc(cell.line2)}</text>',
            ]
        )
    return out


def _pil_draw_dsm_cell(
    draw: ImageDraw.ImageDraw,
    cell: DsmCellBox,
    scale: int,
    f_cell_b: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    x0, y0 = cell.x * scale, cell.y * scale
    x1, y1 = (cell.x + cell.width) * scale, (cell.y + cell.height) * scale
    cx = (x0 + x1) / 2.0
    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=6 * scale,
        fill=cell.fill,
        outline=cell.stroke,
        width=max(1, round(cell.stroke_width * scale)),
    )
    if not cell.line2:
        _draw_centered_text(draw, cx, (y0 + y1) / 2.0, cell.line1, f_cell_b, cell.text1_color)
    elif cell.pill_bg:
        _draw_centered_text(draw, cx, y0 + 15 * scale, cell.line1, f_cell_b, cell.text1_color)
        bbox = draw.textbbox((0, 0), cell.line2, font=f_badge)
        tw = bbox[2] - bbox[0]
        pw = min((cell.width - 8) * scale, max(48 * scale, tw + 12 * scale))
        py0 = y0 + 27 * scale
        py1 = py0 + 17 * scale
        draw.rounded_rectangle(
            (cx - pw / 2.0, py0, cx + pw / 2.0, py1),
            radius=4 * scale,
            fill=cell.pill_bg,
        )
        _draw_centered_text(draw, cx, (py0 + py1) / 2.0, cell.line2, f_badge, cell.pill_fg)
    else:
        _draw_centered_text(draw, cx, y0 + 16 * scale, cell.line1, f_cell_b, cell.text1_color)
        _draw_centered_text(draw, cx, y0 + 35 * scale, cell.line2, f_badge, cell.text2_color)


def _svg_surface_card(card: SurfaceDeltaCard, interactive_attrs: bool) -> list[str]:
    attr = (
        f' class="v-node" data-entity-id="{_esc(card.entity_id)}" data-entity-kind="{_esc(card.entity_kind)}" style="cursor:pointer;"'
        if interactive_attrs and card.entity_id
        else ""
    )
    badge_w = max(62.0, len(card.badge_text) * 6.8 + 16.0)
    bx = card.x + card.width - badge_w - 10.0
    by = card.y + 10.0
    out = [
        f"  <g{attr}>",
        f'    <rect x="{card.x:.1f}" y="{card.y:.1f}" width="{card.width:.1f}" height="{card.height:.1f}" '
        f'rx="8" fill="{card.fill}" stroke="{card.stroke}" stroke-width="1.8"/>',
        f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{badge_w:.1f}" height="20" rx="5" fill="{card.badge_bg}"/>',
        f'    <text x="{bx + badge_w / 2.0:.1f}" y="{by + 14:.1f}" text-anchor="middle" fill="{card.badge_fg}" font-size="9.5" font-weight="800">{_esc(card.badge_text)}</text>',
        f'    <text x="{card.x + 12:.1f}" y="{card.y + 24:.1f}" fill="{card.text_primary}" font-size="12.5" font-weight="700">{_esc(card.title)}</text>',
        f'    <text x="{card.x + 12:.1f}" y="{card.y + 44:.1f}" fill="{card.text_secondary}" font-size="11">{_esc(card.subtitle)}</text>',
    ]
    if card.detail:
        out.append(
            f'    <text x="{card.x + 12:.1f}" y="{card.y + 62:.1f}" fill="#334155" font-size="10.5" font-weight="600">{_esc(card.detail)}</text>'
        )
    out.append("  </g>")
    return out


def _pil_draw_surface_card(
    draw: ImageDraw.ImageDraw,
    card: SurfaceDeltaCard,
    scale: int,
    f_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_small: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    x0, y0 = card.x * scale, card.y * scale
    x1, y1 = (card.x + card.width) * scale, (card.y + card.height) * scale
    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=8 * scale,
        fill=card.fill,
        outline=card.stroke,
        width=max(1, round(1.8 * scale)),
    )
    bbox = draw.textbbox((0, 0), card.badge_text, font=f_badge)
    tw = bbox[2] - bbox[0]
    bw = max(62 * scale, tw + 16 * scale)
    bx0 = x1 - bw - 10 * scale
    by0 = y0 + 10 * scale
    bx1 = x1 - 10 * scale
    by1 = by0 + 20 * scale
    draw.rounded_rectangle((bx0, by0, bx1, by1), radius=5 * scale, fill=card.badge_bg)
    _draw_centered_text(
        draw, (bx0 + bx1) / 2.0, (by0 + by1) / 2.0, card.badge_text, f_badge, card.badge_fg
    )

    draw.text((x0 + 12 * scale, y0 + 10 * scale), card.title, fill=card.text_primary, font=f_title)
    draw.text(
        (x0 + 12 * scale, y0 + 32 * scale), card.subtitle, fill=card.text_secondary, font=f_small
    )
    if card.detail:
        draw.text((x0 + 12 * scale, y0 + 51 * scale), card.detail, fill="#334155", font=f_badge)


def _svg_trace_panel(panel: TracePanelLayout, interactive_attrs: bool) -> list[str]:
    px, py, pw, ph = panel.x, panel.y, panel.width, panel.height
    trig_w = max(120.0, len(panel.trigger_badge) * 6.8 + 20.0)
    tx = px + pw - trig_w - 14.0

    out = [
        f'  <rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" filter="url(#seqShadow)"/>',
        f'  <rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="40" rx="12" fill="#1E293B"/>',
        f'  <rect x="{px:.1f}" y="{py + 24:.1f}" width="{pw:.1f}" height="16" fill="#1E293B"/>',
        f'  <text x="{px + 18:.1f}" y="{py + 25:.1f}" fill="#F8FAFC" font-size="13.5" font-weight="700">{_esc(panel.title)}</text>',
        f'  <rect x="{tx:.1f}" y="{py + 9:.1f}" width="{trig_w:.1f}" height="22" rx="6" fill="#334155" stroke="#64748B" stroke-width="1"/>',
        f'  <text x="{tx + trig_w / 2.0:.1f}" y="{py + 24:.1f}" text-anchor="middle" fill="#E2E8F0" font-size="10.5" font-weight="700">{_esc(panel.trigger_badge)}</text>',
    ]

    # Lifeline stems first, then lifeline header boxes
    for ll in panel.lifelines:
        out.append(
            f'  <line x1="{ll.center_x:.1f}" y1="{ll.stem_top_y:.1f}" x2="{ll.center_x:.1f}" y2="{ll.stem_bottom_y:.1f}" '
            f'stroke="#CBD5E1" stroke-width="1.6" stroke-dasharray="6,5"/>'
        )
    for ll in panel.lifelines:
        out.extend(
            [
                f'  <rect x="{ll.header_x:.1f}" y="{ll.header_y:.1f}" width="{ll.header_w:.1f}" height="{ll.header_h:.1f}" '
                f'rx="8" fill="{ll.fill}" stroke="{ll.stroke}" stroke-width="1.8"/>',
                f'  <text x="{ll.center_x:.1f}" y="{ll.header_y + 19:.1f}" text-anchor="middle" fill="#0F172A" font-size="12" font-weight="800">{_esc(ll.role_title)}</text>',
                f'  <text x="{ll.center_x:.1f}" y="{ll.header_y + 36:.1f}" text-anchor="middle" fill="#475569" font-size="10.5" font-weight="600">{_esc(ll.instance_subtitle)}</text>',
            ]
        )

    if panel.is_empty_placeholder:
        bw = 660.0
        bx = px + (pw - bw) / 2.0
        by = py + 132.0
        out.extend(
            [
                f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="88" rx="10" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1.6"/>',
                f'  <text x="{bx + bw / 2.0:.1f}" y="{by + 36:.1f}" text-anchor="middle" fill="#0F172A" font-size="14" font-weight="700">{_esc(panel.empty_title)}</text>',
                f'  <text x="{bx + bw / 2.0:.1f}" y="{by + 60:.1f}" text-anchor="middle" fill="#475569" font-size="11.5">{_esc(panel.empty_subtitle)}</text>',
            ]
        )
        return out

    # Activation bars
    for act in panel.activations:
        sw = 2.2 if act.is_violation else 1.6
        out.append(
            f'  <rect x="{act.x:.1f}" y="{act.y:.1f}" width="{act.width:.1f}" height="{act.height:.1f}" '
            f'rx="4" fill="{act.fill}" stroke="{act.stroke}" stroke-width="{sw:.1f}"/>'
        )

    # Numbered horizontal call arrows + contract / side-effect / violation pills
    panel_right = px + pw - 16.0
    panel_left = px + 16.0
    for call in panel.calls:
        out.extend(
            _svg_sequence_call(
                call,
                panel_left=panel_left,
                panel_right=panel_right,
                interactive_attrs=interactive_attrs,
            )
        )

    return out


def _svg_sequence_call(
    call: SequenceCallArrow,
    panel_left: float,
    panel_right: float,
    interactive_attrs: bool,
) -> list[str]:
    m_id = _marker_id(call.color)
    dash_attr = ' stroke-dasharray="6,4"' if call.dashed else ""
    sw = 2.6 if call.is_violation else 2.0
    attr = (
        f' class="v-node" data-entity-id="{_esc(call.entity_id)}" data-entity-kind="module" style="cursor:pointer;"'
        if interactive_attrs and call.entity_id
        else ""
    )
    out = [f"  <g{attr}>"]

    if call.is_self_call:
        loop_x = min(panel_right - 14.0, call.from_x + 48.0)
        d_str = (
            f"M {call.from_x:.1f} {call.y - 7:.1f} "
            f"L {loop_x:.1f} {call.y - 7:.1f} "
            f"L {loop_x:.1f} {call.y + 8:.1f} "
            f"L {call.to_x:.1f} {call.y + 8:.1f}"
        )
        out.append(
            f'    <path d="{d_str}" fill="none" stroke="{call.color}" stroke-width="{sw:.1f}"{dash_attr} marker-end="url(#{m_id})"/>'
        )
        anchor_cx = (call.from_x + loop_x) / 2.0
        lbl_y = call.y - 19.0
        pill_row_y = call.y + 21.0
    else:
        out.append(
            f'    <line x1="{call.from_x:.1f}" y1="{call.y:.1f}" x2="{call.to_x:.1f}" y2="{call.y:.1f}" '
            f'stroke="{call.color}" stroke-width="{sw:.1f}"{dash_attr} marker-end="url(#{m_id})"/>'
        )
        anchor_cx = (call.from_x + call.to_x) / 2.0
        lbl_y = call.y - 14.0
        pill_row_y = call.y + 15.0

    # Call action label pill above arrow
    lbl_w = max(72.0, len(call.label) * 6.6 + 16.0)
    lbl_cx = max(panel_left + lbl_w / 2.0, min(panel_right - lbl_w / 2.0, anchor_cx))
    lbl_bg = "#FEF2F2" if call.is_violation else "#FFFFFF"
    lbl_fg = "#DC2626" if call.is_violation else "#0F172A"
    lbl_stroke = "#DC2626" if call.is_violation else "#CBD5E1"
    out.extend(
        [
            f'    <rect x="{lbl_cx - lbl_w / 2.0:.1f}" y="{lbl_y - 10:.1f}" width="{lbl_w:.1f}" height="19" rx="5" '
            f'fill="{lbl_bg}" stroke="{lbl_stroke}" stroke-width="1.1"/>',
            f'    <text x="{lbl_cx:.1f}" y="{lbl_y + 3.5:.1f}" text-anchor="middle" fill="{lbl_fg}" font-size="10.5" font-weight="700">{_esc(call.label)}</text>',
        ]
    )

    # Metadata pills below arrow (contract payload, side effect, stub/violation)
    sub_pills: list[tuple[str, str, str, str]] = []
    if call.contract_pill:
        sub_pills.append((call.contract_pill, "#F3E8FF", "#9333EA", "#6B21A8"))
    if call.side_effect_pill:
        sub_pills.append((call.side_effect_pill, "#ECFEFF", "#0891B2", "#0E7490"))
    if call.violation_pill:
        sub_pills.append((call.violation_pill, "#DC2626", "#7F1D1D", "#FFFFFF"))

    if sub_pills:
        widths = [max(56.0, len(txt) * 6.2 + 14.0) for txt, _, _, _ in sub_pills]
        total_pw = sum(widths) + max(0, len(widths) - 1) * 6.0
        start_px = max(panel_left, min(panel_right - total_pw, anchor_cx - total_pw / 2.0))
        cur_px = start_px
        for (txt, p_bg, p_st, p_fg), pw_item in zip(sub_pills, widths, strict=True):
            out.extend(
                [
                    f'    <rect x="{cur_px:.1f}" y="{pill_row_y - 8:.1f}" width="{pw_item:.1f}" height="17" rx="4" '
                    f'fill="{p_bg}" stroke="{p_st}" stroke-width="1.1"/>',
                    f'    <text x="{cur_px + pw_item / 2.0:.1f}" y="{pill_row_y + 4:.1f}" text-anchor="middle" '
                    f'fill="{p_fg}" font-size="9.5" font-weight="800">{_esc(txt)}</text>',
                ]
            )
            cur_px += pw_item + 6.0

    out.append("  </g>")
    return out


def _pil_draw_trace_panel(
    draw: ImageDraw.ImageDraw,
    panel: TracePanelLayout,
    scale: int,
    f_card_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_hdr_b: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_small: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    x0, y0 = panel.x * scale, panel.y * scale
    x1, y1 = (panel.x + panel.width) * scale, (panel.y + panel.height) * scale
    draw.rounded_rectangle(
        (x0 + 2 * scale, y0 + 3 * scale, x1 + 2 * scale, y1 + 3 * scale),
        radius=12 * scale,
        fill="#E2E8F0",
    )
    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=12 * scale,
        fill="#FFFFFF",
        outline="#CBD5E1",
        width=max(1, round(1.5 * scale)),
    )
    # Dark header band
    draw.rounded_rectangle((x0, y0, x1, y0 + 40 * scale), radius=12 * scale, fill="#1E293B")
    draw.rectangle((x0, y0 + 24 * scale, x1, y0 + 40 * scale), fill="#1E293B")
    draw.text((x0 + 18 * scale, y0 + 10 * scale), panel.title, fill="#F8FAFC", font=f_card_title)

    tbbox = draw.textbbox((0, 0), panel.trigger_badge, font=f_badge)
    tw = tbbox[2] - tbbox[0]
    trig_w = max(120 * scale, tw + 22 * scale)
    tx0 = x1 - trig_w - 14 * scale
    ty0 = y0 + 9 * scale
    tx1 = x1 - 14 * scale
    ty1 = ty0 + 22 * scale
    draw.rounded_rectangle(
        (tx0, ty0, tx1, ty1),
        radius=6 * scale,
        fill="#334155",
        outline="#64748B",
        width=max(1, scale),
    )
    _draw_centered_text(
        draw, (tx0 + tx1) / 2.0, (ty0 + ty1) / 2.0, panel.trigger_badge, f_badge, "#E2E8F0"
    )

    # Dashed lifeline stems
    for ll in panel.lifelines:
        cx = ll.center_x * scale
        sy = ll.stem_top_y * scale
        ey = ll.stem_bottom_y * scale
        step_px = 10 * scale
        cur = sy
        while cur < ey:
            seg_end = min(ey, cur + 6 * scale)
            draw.line([(cx, cur), (cx, seg_end)], fill="#CBD5E1", width=max(1, round(1.6 * scale)))
            cur += step_px

    # Lifeline header boxes
    for ll in panel.lifelines:
        hx0, hy0 = ll.header_x * scale, ll.header_y * scale
        hx1, hy1 = (ll.header_x + ll.header_w) * scale, (ll.header_y + ll.header_h) * scale
        draw.rounded_rectangle(
            (hx0, hy0, hx1, hy1),
            radius=8 * scale,
            fill=ll.fill,
            outline=ll.stroke,
            width=max(1, round(1.8 * scale)),
        )
        _draw_centered_text(
            draw, ll.center_x * scale, hy0 + 15 * scale, ll.role_title, f_hdr_b, "#0F172A"
        )
        _draw_centered_text(
            draw, ll.center_x * scale, hy0 + 33 * scale, ll.instance_subtitle, f_badge, "#475569"
        )

    if panel.is_empty_placeholder:
        bw = 660 * scale
        bx0 = x0 + (panel.width * scale - bw) / 2.0
        by0 = y0 + 132 * scale
        bx1 = bx0 + bw
        by1 = by0 + 88 * scale
        draw.rounded_rectangle(
            (bx0, by0, bx1, by1),
            radius=10 * scale,
            fill="#F8FAFC",
            outline="#94A3B8",
            width=max(1, round(1.6 * scale)),
        )
        _draw_centered_text(
            draw, (bx0 + bx1) / 2.0, by0 + 30 * scale, panel.empty_title, f_card_title, "#0F172A"
        )
        _draw_centered_text(
            draw, (bx0 + bx1) / 2.0, by0 + 56 * scale, panel.empty_subtitle, f_small, "#475569"
        )
        return

    # Activation bars
    for act in panel.activations:
        ax0, ay0 = act.x * scale, act.y * scale
        ax1, ay1 = (act.x + act.width) * scale, (act.y + act.height) * scale
        draw.rounded_rectangle(
            (ax0, ay0, ax1, ay1),
            radius=4 * scale,
            fill=act.fill,
            outline=act.stroke,
            width=max(1, round((2.2 if act.is_violation else 1.6) * scale)),
        )

    panel_left = (panel.x + 16.0) * scale
    panel_right = (panel.x + panel.width - 16.0) * scale
    for call in panel.calls:
        _pil_draw_sequence_call(draw, call, scale, panel_left, panel_right, f_badge)


def _pil_draw_sequence_call(
    draw: ImageDraw.ImageDraw,
    call: SequenceCallArrow,
    scale: int,
    panel_left: float,
    panel_right: float,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    fx = call.from_x * scale
    tx = call.to_x * scale
    cy = call.y * scale
    lw = max(1, round((2.6 if call.is_violation else 2.0) * scale))

    if call.is_self_call:
        loop_x = min(panel_right - 14 * scale, fx + 48 * scale)
        p_top_l = (fx, cy - 7 * scale)
        p_top_r = (loop_x, cy - 7 * scale)
        p_bot_r = (loop_x, cy + 8 * scale)
        p_bot_l = (tx, cy + 8 * scale)
        draw.line([p_top_l, p_top_r, p_bot_r, p_bot_l], fill=call.color, width=lw)
        _pil_draw_arrowhead(draw, p_bot_r, p_bot_l, call.color, scale)
        anchor_cx = (fx + loop_x) / 2.0
        lbl_cy = cy - 19 * scale
        pill_cy = cy + 21 * scale
    else:
        if call.dashed:
            cur = fx
            step_len = 10 * scale if tx >= fx else -10 * scale
            while (cur < tx) if tx >= fx else (cur > tx):
                nxt = min(tx, cur + 6 * scale) if tx >= fx else max(tx, cur - 6 * scale)
                draw.line([(cur, cy), (nxt, cy)], fill=call.color, width=lw)
                cur += step_len
        else:
            draw.line([(fx, cy), (tx, cy)], fill=call.color, width=lw)
        _pil_draw_arrowhead(draw, (fx, cy), (tx, cy), call.color, scale)
        anchor_cx = (fx + tx) / 2.0
        lbl_cy = cy - 13 * scale
        pill_cy = cy + 15 * scale

    # Action label pill above arrow
    lbbox = draw.textbbox((0, 0), call.label, font=f_badge)
    ltw = lbbox[2] - lbbox[0]
    lbl_w = max(72 * scale, ltw + 16 * scale)
    lbl_h = 19 * scale
    lbl_cx = max(panel_left + lbl_w / 2.0, min(panel_right - lbl_w / 2.0, anchor_cx))
    lbl_bg = "#FEF2F2" if call.is_violation else "#FFFFFF"
    lbl_fg = "#DC2626" if call.is_violation else "#0F172A"
    lbl_st = "#DC2626" if call.is_violation else "#CBD5E1"
    draw.rounded_rectangle(
        (lbl_cx - lbl_w / 2.0, lbl_cy - lbl_h / 2.0, lbl_cx + lbl_w / 2.0, lbl_cy + lbl_h / 2.0),
        radius=5 * scale,
        fill=lbl_bg,
        outline=lbl_st,
        width=max(1, scale),
    )
    _draw_centered_text(draw, lbl_cx, lbl_cy, call.label, f_badge, lbl_fg)

    # Sub-pills below arrow
    sub_pills: list[tuple[str, str, str, str]] = []
    if call.contract_pill:
        sub_pills.append((call.contract_pill, "#F3E8FF", "#9333EA", "#6B21A8"))
    if call.side_effect_pill:
        sub_pills.append((call.side_effect_pill, "#ECFEFF", "#0891B2", "#0E7490"))
    if call.violation_pill:
        sub_pills.append((call.violation_pill, "#DC2626", "#7F1D1D", "#FFFFFF"))

    if sub_pills:
        widths: list[float] = []
        for txt, _, _, _ in sub_pills:
            pb = draw.textbbox((0, 0), txt, font=f_badge)
            widths.append(max(56 * scale, (pb[2] - pb[0]) + 14 * scale))
        total_pw = sum(widths) + max(0, len(widths) - 1) * (6 * scale)
        cur_px = max(panel_left, min(panel_right - total_pw, anchor_cx - total_pw / 2.0))
        ph = 17 * scale
        for (txt, p_bg, p_st, p_fg), pw_item in zip(sub_pills, widths, strict=True):
            draw.rounded_rectangle(
                (cur_px, pill_cy - ph / 2.0, cur_px + pw_item, pill_cy + ph / 2.0),
                radius=4 * scale,
                fill=p_bg,
                outline=p_st,
                width=max(1, scale),
            )
            _draw_centered_text(draw, cur_px + pw_item / 2.0, pill_cy, txt, f_badge, p_fg)
            cur_px += pw_item + 6 * scale


def _pil_draw_arrowhead(
    draw: ImageDraw.ImageDraw,
    src_pt: tuple[float, float],
    tip_pt: tuple[float, float],
    color: str,
    scale: int,
) -> None:
    angle = math.atan2(tip_pt[1] - src_pt[1], tip_pt[0] - src_pt[0])
    arr_len = 9.5 * scale
    arr_half_w = 4.6 * scale
    left = (
        tip_pt[0] - arr_len * math.cos(angle) + arr_half_w * math.sin(angle),
        tip_pt[1] - arr_len * math.sin(angle) - arr_half_w * math.cos(angle),
    )
    right = (
        tip_pt[0] - arr_len * math.cos(angle) - arr_half_w * math.sin(angle),
        tip_pt[1] - arr_len * math.sin(angle) + arr_half_w * math.cos(angle),
    )
    draw.polygon([tip_pt, left, right], fill=color)


def _pil_draw_top_banner(
    draw: ImageDraw.ImageDraw,
    w: int,
    scale: int,
    title: str,
    subtitle: str,
    metrics_banner: str,
    verdict: AlignmentVerdict,
    score: float,
    fitness_gate: FitnessGateStatus | None,
    f_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_sub: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_small: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_small_b: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_card_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    draw.rectangle((0, 0, w, 88 * scale), fill="#0F172A")
    draw.text((28 * scale, 14 * scale), title, fill="#F8FAFC", font=f_title)
    draw.text((28 * scale, 43 * scale), subtitle, fill="#94A3B8", font=f_sub)
    draw.text((28 * scale, 64 * scale), metrics_banner, fill="#CBD5E1", font=f_small)

    v_fg, v_bg = VERDICT_COLORS[verdict]
    vx0 = w - 246 * scale
    vy0 = 18 * scale
    vx1 = w - 28 * scale
    vy1 = 70 * scale
    draw.rounded_rectangle(
        (vx0, vy0, vx1, vy1), radius=10 * scale, fill=v_bg, outline=v_fg, width=2 * scale
    )
    top_txt = f"{verdict.value} ({score:.0f}/100)" if fitness_gate else verdict.value
    bot_txt = f"Gate: {fitness_gate.value}" if fitness_gate else f"Deterministic: {score:.0f}/100"
    _draw_centered_text(draw, (vx0 + vx1) / 2.0, vy0 + 16 * scale, top_txt, f_card_title, v_fg)
    _draw_centered_text(draw, (vx0 + vx1) / 2.0, vy0 + 37 * scale, bot_txt, f_small_b, "#334155")


def _pil_draw_legend_strip(
    draw: ImageDraw.ImageDraw,
    w: int,
    scale: int,
    legend_items: list[tuple[str, str, str]],
    f_small_b: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    draw.rectangle(
        (0, 88 * scale, w, 124 * scale), fill="#F1F5F9", outline="#E2E8F0", width=max(1, scale)
    )
    lx = 28 * scale
    for stroke_c, fill_c, l_text in legend_items:
        draw.rounded_rectangle(
            (lx, 99 * scale, lx + 14 * scale, 113 * scale),
            radius=3 * scale,
            fill=fill_c,
            outline=stroke_c,
            width=2 * scale,
        )
        draw.text((lx + 20 * scale, 98 * scale), l_text, fill="#334155", font=f_small_b)
        tb = draw.textbbox((0, 0), l_text, font=f_small_b)
        lx += 20 * scale + (tb[2] - tb[0]) + 24 * scale


def _svg_node_elements(node: CanvasNode, interactive_attrs: bool) -> list[str]:
    style = STATUS_STYLES.get(node.status_key, STATUS_STYLES["unchanged"])
    stroke_col = "#DC2626" if node.has_violation else style.stroke
    stroke_w = 2.8 if node.has_violation else style.stroke_width
    dash_attr = ' stroke-dasharray="6,4"' if style.dashed else ""
    cursor_style = "cursor: pointer;" if interactive_attrs else ""
    extra = (
        f' data-entity-id="{_esc(node.entity_id)}" data-entity-kind="{_esc(node.kind)}" style="{cursor_style}"'
        if interactive_attrs
        else ""
    )

    badge_w = max(62, len(node.badge_text) * 7 + 14)
    bx = node.x + node.width - badge_w - 10
    by = node.y + 10

    out = [
        f'  <g class="v-node"{extra}>',
        f'    <rect x="{node.x:.1f}" y="{node.y:.1f}" width="{node.width:.1f}" height="{node.height:.1f}" '
        f'rx="10" fill="{style.fill}" stroke="{stroke_col}" stroke-width="{stroke_w:.1f}"{dash_attr} filter="url(#cardShadow)"/>',
        f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{badge_w}" height="20" rx="5" fill="{style.badge_bg}"/>',
        f'    <text x="{bx + badge_w / 2.0:.1f}" y="{by + 14:.1f}" text-anchor="middle" fill="{style.badge_fg}" font-size="10" font-weight="700">{_esc(node.badge_text)}</text>',
        f'    <text x="{node.x + 14:.1f}" y="{node.y + 26:.1f}" fill="{style.text_primary}" font-size="13.5" font-weight="700">{_esc(node.title)}</text>',
        f'    <text x="{node.x + 14:.1f}" y="{node.y + 49:.1f}" fill="{style.text_secondary}" font-size="11.5">{_esc(node.subtitle)}</text>',
    ]
    if node.detail_line:
        out.append(
            f'    <text x="{node.x + 14:.1f}" y="{node.y + 73:.1f}" fill="#334155" font-size="11" font-weight="600">{_esc(node.detail_line)}</text>'
        )
    if node.has_violation:
        out.append(
            f'    <text x="{node.x + 14:.1f}" y="{node.y + node.height - 9:.1f}" fill="#DC2626" font-size="10" font-weight="700">! Violation / Hollow Stub Attached</text>'
        )
    out.append("  </g>")
    return out


def _svg_edge_elements(edge: CanvasEdge) -> list[str]:
    p0, p1, p2, p3 = edge.points
    d_str = f"M {p0[0]:.1f} {p0[1]:.1f} C {p1[0]:.1f} {p1[1]:.1f}, {p2[0]:.1f} {p2[1]:.1f}, {p3[0]:.1f} {p3[1]:.1f}"
    dash_attr = ' stroke-dasharray="6,4"' if edge.dashed else ""
    m_id = _marker_id(edge.color)
    out = [
        f'  <path d="{d_str}" fill="none" stroke="{edge.color}" stroke-width="{edge.width:.1f}"{dash_attr} marker-end="url(#{m_id})"/>'
    ]
    if edge.label:
        mx, my = _cubic_midpoint(p0, p1, p2, p3)
        pill_w = max(54, len(edge.label) * 6.5 + 14)
        pill_bg = "#FEF2F2" if edge.is_violation else "#FFFFFF"
        pill_fg = "#DC2626" if edge.is_violation else "#334155"
        pill_stroke = "#DC2626" if edge.is_violation else "#CBD5E1"
        out.extend(
            [
                f'  <rect x="{mx - pill_w / 2.0:.1f}" y="{my - 10:.1f}" width="{pill_w:.1f}" height="19" rx="5" '
                f'fill="{pill_bg}" stroke="{pill_stroke}" stroke-width="1.2"/>',
                f'  <text x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle" fill="{pill_fg}" font-size="10" font-weight="700">{_esc(edge.label)}</text>',
            ]
        )
    return out


def _pil_draw_swimlane(
    draw: ImageDraw.ImageDraw,
    lane: CanvasSwimlane,
    scale: int,
    f_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_sub: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    _ = (f_title, f_sub)
    x0 = lane.x * scale
    y0 = lane.y * scale
    x1 = (lane.x + lane.width) * scale
    y1 = (lane.y + lane.height) * scale
    draw.rounded_rectangle(
        (x0, y0, x1, y1), radius=12 * scale, fill=lane.fill, outline=lane.stroke, width=2 * scale
    )


def _pil_draw_swimlane_labels(
    draw: ImageDraw.ImageDraw,
    lane: CanvasSwimlane,
    scale: int,
    f_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_sub: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    x0 = lane.x * scale
    y0 = lane.y * scale
    x1 = (lane.x + lane.width) * scale
    tb = draw.textbbox((0, 0), lane.title, font=f_title)
    ttw = tb[2] - tb[0]
    draw.rounded_rectangle(
        (x0 + 12 * scale, y0 + 8 * scale, x0 + 24 * scale + ttw, y0 + 32 * scale),
        radius=5 * scale,
        fill=lane.fill,
    )
    draw.text((x0 + 18 * scale, y0 + 11 * scale), lane.title, fill="#0F172A", font=f_title)
    if lane.subtitle:
        bbox = draw.textbbox((0, 0), lane.subtitle, font=f_sub)
        tw = bbox[2] - bbox[0]
        draw.rounded_rectangle(
            (x1 - tw - 24 * scale, y0 + 9 * scale, x1 - 12 * scale, y0 + 31 * scale),
            radius=5 * scale,
            fill=lane.fill,
        )
        draw.text(
            (x1 - tw - 18 * scale, y0 + 13 * scale), lane.subtitle, fill="#475569", font=f_sub
        )


def _pil_draw_node(
    draw: ImageDraw.ImageDraw,
    node: CanvasNode,
    scale: int,
    f_title: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_small: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    style = STATUS_STYLES.get(node.status_key, STATUS_STYLES["unchanged"])
    stroke_col = "#DC2626" if node.has_violation else style.stroke
    stroke_w = max(1, round((2.8 if node.has_violation else style.stroke_width) * scale))

    x0 = node.x * scale
    y0 = node.y * scale
    x1 = (node.x + node.width) * scale
    y1 = (node.y + node.height) * scale

    draw.rounded_rectangle(
        (x0 + 2 * scale, y0 + 3 * scale, x1 + 2 * scale, y1 + 3 * scale),
        radius=10 * scale,
        fill="#E2E8F0",
    )
    draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=10 * scale,
        fill=style.fill,
        outline=stroke_col,
        width=stroke_w,
    )

    bb = draw.textbbox((0, 0), node.badge_text, font=f_badge)
    badge_w = max(64 * scale, (bb[2] - bb[0]) + 16 * scale)
    bx0 = x1 - badge_w - 10 * scale
    by0 = y0 + 10 * scale
    bx1 = x1 - 10 * scale
    by1 = by0 + 20 * scale
    draw.rounded_rectangle((bx0, by0, bx1, by1), radius=5 * scale, fill=style.badge_bg)
    _draw_centered_text(
        draw, (bx0 + bx1) / 2, by0 + 10 * scale, node.badge_text, f_badge, style.badge_fg
    )

    draw.text((x0 + 14 * scale, y0 + 12 * scale), node.title, fill=style.text_primary, font=f_title)
    draw.text(
        (x0 + 14 * scale, y0 + 37 * scale), node.subtitle, fill=style.text_secondary, font=f_small
    )
    if node.detail_line:
        draw.text(
            (x0 + 14 * scale, y0 + 60 * scale), node.detail_line, fill="#334155", font=f_small
        )
    if node.has_violation:
        draw.text(
            (x0 + 14 * scale, y1 - 18 * scale),
            "! Violation / Hollow Stub Attached",
            fill="#DC2626",
            font=f_badge,
        )


def _pil_draw_edge(
    draw: ImageDraw.ImageDraw,
    edge: CanvasEdge,
    scale: int,
    f_badge: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    p0, p1, p2, p3 = [(x * scale, y * scale) for x, y in edge.points]
    samples = _sample_cubic_bezier(p0, p1, p2, p3, steps=28)
    line_w = max(1, round(edge.width * scale))

    if edge.dashed:
        for i in range(0, len(samples) - 1, 2):
            draw.line([samples[i], samples[i + 1]], fill=edge.color, width=line_w)
    else:
        draw.line(samples, fill=edge.color, width=line_w, joint="curve")

    prev = samples[-3] if len(samples) >= 3 else p0
    _pil_draw_arrowhead(draw, prev, p3, edge.color, scale)

    if edge.label:
        mx, my = _cubic_midpoint(p0, p1, p2, p3)
        bbox = draw.textbbox((0, 0), edge.label, font=f_badge)
        tw = bbox[2] - bbox[0]
        pill_w = max(52 * scale, tw + 16 * scale)
        pill_h = 19 * scale
        pill_bg = "#FEF2F2" if edge.is_violation else "#FFFFFF"
        pill_fg = "#DC2626" if edge.is_violation else "#334155"
        pill_stroke = "#DC2626" if edge.is_violation else "#CBD5E1"
        draw.rounded_rectangle(
            (mx - pill_w / 2, my - pill_h / 2, mx + pill_w / 2, my + pill_h / 2),
            radius=5 * scale,
            fill=pill_bg,
            outline=pill_stroke,
            width=max(1, scale),
        )
        _draw_centered_text(draw, mx, my, edge.label, f_badge, pill_fg)


def _sample_cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 28,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / float(steps)
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _cubic_midpoint(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
) -> tuple[float, float]:
    t = 0.34
    mt = 1.0 - t
    x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
    y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
    return (x, y)


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    fill: str,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw / 2.0, cy - th / 2.0 - bbox[1] * 0.5), text, fill=fill, font=font)


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _marker_id(hex_color: str) -> str:
    return "arr_" + hex_color.lstrip("#").lower()


def _esc(text: str) -> str:
    return html.escape(text, quote=True)
