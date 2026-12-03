"""Deterministic 2x Retina PNG (Pillow) rasterizers for V2 Matrix, Sequence Flow, C3 and C4 diagrams."""

from __future__ import annotations

import math
from collections.abc import Sequence

from PIL import Image, ImageDraw

from varuna.emitters.diff_png_elements import (
    _draw_centered_text,
    _pil_draw_arrowhead,
    _pil_draw_dsm_cell,
    _pil_draw_dsm_headers,
    _pil_draw_dsm_panels,
    _pil_draw_surface_card,
    _pil_draw_trace_panel,
)
from varuna.emitters.render_common import (
    BACKGROUND_COLOR,
    BANNER_HEIGHT,
    BANNER_TEXT_X,
    C3C4_PNG_LEGEND,
    GATE_BADGE_BOTTOM,
    GATE_BADGE_RIGHT,
    GATE_BADGE_RIGHT_MARGIN,
    GATE_BADGE_Y,
    LEGEND_PNG_TEXT_Y,
    LEGEND_STRIP_BOTTOM,
    LEGEND_SWATCH_SIZE,
    LEGEND_SWATCH_Y,
    LEGEND_X0,
    NODE_VIOLATION_TEXT,
    PNG_METRICS_Y,
    PNG_SUBTITLE_Y,
    PNG_TITLE_Y,
    SURFACE_MATRIX_LEGEND,
    TEMPORAL_FLOW_LEGEND,
    BannerScene,
    LegendItem,
    _cubic_midpoint,
    _sample_cubic_bezier,
)
from varuna.emitters.render_fonts import FontT, _load_font
from varuna.emitters.visual_layout import (
    STATUS_STYLES,
    VERDICT_COLORS,
    CanvasEdge,
    CanvasNode,
    CanvasSwimlane,
    VisualScene,
    build_surface_matrix_scene,
    build_temporal_flow_scene,
)
from varuna.models.diff_schema import ChangesetDiffResult, FitnessGateStatus


def _new_canvas(scene: BannerScene, scale: int) -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
    w = math.ceil(scene.width * scale)
    h = math.ceil(scene.height * scale)
    img = Image.new("RGB", (w, h), BACKGROUND_COLOR)
    return img, ImageDraw.Draw(img), w


def _pil_draw_header(
    draw: ImageDraw.ImageDraw,
    w: int,
    scale: int,
    scene: BannerScene,
    fitness_gate: FitnessGateStatus | None,
    legend: Sequence[LegendItem],
) -> None:
    """Dark title banner, verdict badge and legend strip shared by every PNG diagram."""
    f_small_b = _load_font(11 * scale, bold=True)
    _pil_draw_top_banner(
        draw=draw,
        w=w,
        scale=scale,
        scene=scene,
        fitness_gate=fitness_gate,
        f_title=_load_font(20 * scale, bold=True),
        f_sub=_load_font(13 * scale, bold=False),
        f_small=_load_font(11 * scale, bold=False),
        f_small_b=f_small_b,
        f_card_title=_load_font(14 * scale, bold=True),
    )
    _pil_draw_legend_strip(draw, w, scale, legend, f_small_b)


def render_scene_pil_image(scene: VisualScene, scale: int = 2) -> Image.Image:
    """Rasterize `VisualScene` directly using Pillow at 2x Retina DPI."""
    img, draw, w = _new_canvas(scene, scale)

    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_header(draw, w, scale, scene, None, C3C4_PNG_LEGEND)

    for lane in scene.swimlanes:
        _pil_draw_swimlane(draw, lane, scale)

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


def render_surface_matrix_pil_image(
    diff_result: ChangesetDiffResult,
    scale: int = 2,
) -> Image.Image:
    """Rasterize the V2 Surface & Layer DSM diagram at 2x Retina DPI via Pillow."""
    scene = build_surface_matrix_scene(diff_result)
    img, draw, w = _new_canvas(scene, scale)

    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_cell_b = _load_font(12 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_header(draw, w, scale, scene, scene.fitness_gate, SURFACE_MATRIX_LEGEND)
    _pil_draw_dsm_panels(draw, scene, scale, f_card_title, f_small, f_badge)
    _pil_draw_dsm_headers(draw, scene, scale, f_cell_b, f_badge)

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


# ==============================================================================
# V2 Dedicated Renderer 2: Temporal Runtime Sequence & Data-Flow Diagram
# ==============================================================================


def render_temporal_flow_pil_image(
    diff_result: ChangesetDiffResult,
    scale: int = 2,
) -> Image.Image:
    """Rasterize the V2 Temporal Runtime Sequence & Data-Flow diagram at 2x Retina DPI via Pillow."""
    scene = build_temporal_flow_scene(diff_result)
    img, draw, w = _new_canvas(scene, scale)

    f_small = _load_font(11 * scale, bold=False)
    f_small_b = _load_font(11 * scale, bold=True)
    f_card_title = _load_font(14 * scale, bold=True)
    f_hdr_b = _load_font(12 * scale, bold=True)
    f_badge = _load_font(10 * scale, bold=True)

    _pil_draw_header(draw, w, scale, scene, scene.fitness_gate, TEMPORAL_FLOW_LEGEND)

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


# ==============================================================================
# Shared banner / legend and C3 / C4 element painters
# ==============================================================================


def _pil_draw_top_banner(
    draw: ImageDraw.ImageDraw,
    w: int,
    scale: int,
    scene: BannerScene,
    fitness_gate: FitnessGateStatus | None,
    f_title: FontT,
    f_sub: FontT,
    f_small: FontT,
    f_small_b: FontT,
    f_card_title: FontT,
) -> None:
    verdict, score = scene.verdict, scene.score
    draw.rectangle((0, 0, w, BANNER_HEIGHT * scale), fill="#0F172A")
    draw.text(
        (BANNER_TEXT_X * scale, PNG_TITLE_Y * scale), scene.title, fill="#F8FAFC", font=f_title
    )
    draw.text(
        (BANNER_TEXT_X * scale, PNG_SUBTITLE_Y * scale), scene.subtitle, fill="#94A3B8", font=f_sub
    )
    draw.text(
        (BANNER_TEXT_X * scale, PNG_METRICS_Y * scale),
        scene.metrics_banner,
        fill="#CBD5E1",
        font=f_small,
    )

    v_fg, v_bg = VERDICT_COLORS[verdict]
    vx0 = w - GATE_BADGE_RIGHT * scale
    vy0 = GATE_BADGE_Y * scale
    vx1 = w - GATE_BADGE_RIGHT_MARGIN * scale
    vy1 = GATE_BADGE_BOTTOM * scale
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
    legend_items: Sequence[LegendItem],
    f_small_b: FontT,
) -> None:
    draw.rectangle(
        (0, BANNER_HEIGHT * scale, w, LEGEND_STRIP_BOTTOM * scale),
        fill="#F1F5F9",
        outline="#E2E8F0",
        width=max(1, scale),
    )
    lx = LEGEND_X0 * scale
    for stroke_c, fill_c, l_text in legend_items:
        draw.rounded_rectangle(
            (
                lx,
                LEGEND_SWATCH_Y * scale,
                lx + LEGEND_SWATCH_SIZE * scale,
                (LEGEND_SWATCH_Y + LEGEND_SWATCH_SIZE) * scale,
            ),
            radius=3 * scale,
            fill=fill_c,
            outline=stroke_c,
            width=2 * scale,
        )
        draw.text(
            (lx + 20 * scale, LEGEND_PNG_TEXT_Y * scale), l_text, fill="#334155", font=f_small_b
        )
        tb = draw.textbbox((0, 0), l_text, font=f_small_b)
        lx += 20 * scale + (tb[2] - tb[0]) + 24 * scale


def _pil_draw_swimlane(
    draw: ImageDraw.ImageDraw,
    lane: CanvasSwimlane,
    scale: int,
) -> None:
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
    f_title: FontT,
    f_sub: FontT,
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
    f_title: FontT,
    f_small: FontT,
    f_badge: FontT,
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
            NODE_VIOLATION_TEXT,
            fill="#DC2626",
            font=f_badge,
        )


def _pil_draw_edge(
    draw: ImageDraw.ImageDraw,
    edge: CanvasEdge,
    scale: int,
    f_badge: FontT,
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
