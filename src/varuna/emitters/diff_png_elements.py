"""Pillow drawing helpers for DSM panels/headers/cells, surface cards and sequence trace panels."""

from __future__ import annotations

import math

from PIL import ImageDraw

from varuna.emitters.render_common import sequence_sub_pills
from varuna.emitters.render_fonts import FontT
from varuna.emitters.visual_layout import (
    DsmCellBox,
    SequenceCallArrow,
    SurfaceDeltaCard,
    SurfaceMatrixScene,
    TracePanelLayout,
)


def _pil_draw_dsm_panels(
    draw: ImageDraw.ImageDraw,
    scene: SurfaceMatrixScene,
    scale: int,
    f_card_title: FontT,
    f_small: FontT,
    f_badge: FontT,
) -> None:
    """Outer left & right panels plus the DSM corner box."""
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


def _pil_draw_dsm_headers(
    draw: ImageDraw.ImageDraw,
    scene: SurfaceMatrixScene,
    scale: int,
    f_cell_b: FontT,
    f_badge: FontT,
) -> None:
    """DSM column and row header boxes."""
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


def _pil_draw_dsm_cell(
    draw: ImageDraw.ImageDraw,
    cell: DsmCellBox,
    scale: int,
    f_cell_b: FontT,
    f_badge: FontT,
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


def _pil_draw_surface_card(
    draw: ImageDraw.ImageDraw,
    card: SurfaceDeltaCard,
    scale: int,
    f_title: FontT,
    f_small: FontT,
    f_badge: FontT,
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


def _pil_draw_trace_panel(
    draw: ImageDraw.ImageDraw,
    panel: TracePanelLayout,
    scale: int,
    f_card_title: FontT,
    f_hdr_b: FontT,
    f_small: FontT,
    f_badge: FontT,
) -> None:
    _pil_draw_trace_panel_frame(draw, panel, scale, f_card_title, f_badge)
    _pil_draw_lifelines(draw, panel, scale, f_hdr_b, f_badge)

    if panel.is_empty_placeholder:
        _pil_draw_empty_trace_placeholder(draw, panel, scale, f_card_title, f_small)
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


def _pil_draw_trace_panel_frame(
    draw: ImageDraw.ImageDraw,
    panel: TracePanelLayout,
    scale: int,
    f_card_title: FontT,
    f_badge: FontT,
) -> None:
    """Panel drop shadow, card, dark header band, title and trigger badge."""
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


def _pil_draw_lifelines(
    draw: ImageDraw.ImageDraw,
    panel: TracePanelLayout,
    scale: int,
    f_hdr_b: FontT,
    f_badge: FontT,
) -> None:
    """Dashed lifeline stems, then lifeline header boxes."""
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


def _pil_draw_empty_trace_placeholder(
    draw: ImageDraw.ImageDraw,
    panel: TracePanelLayout,
    scale: int,
    f_card_title: FontT,
    f_small: FontT,
) -> None:
    x0, y0 = panel.x * scale, panel.y * scale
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


def _pil_draw_sequence_call(
    draw: ImageDraw.ImageDraw,
    call: SequenceCallArrow,
    scale: int,
    panel_left: float,
    panel_right: float,
    f_badge: FontT,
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

    _pil_draw_call_label_pill(
        draw, call, scale, anchor_cx, lbl_cy, panel_left, panel_right, f_badge
    )
    _pil_draw_call_sub_pills(
        draw, call, scale, anchor_cx, pill_cy, panel_left, panel_right, f_badge
    )


def _pil_draw_call_label_pill(
    draw: ImageDraw.ImageDraw,
    call: SequenceCallArrow,
    scale: int,
    anchor_cx: float,
    lbl_cy: float,
    panel_left: float,
    panel_right: float,
    f_badge: FontT,
) -> None:
    """Action label pill above the arrow."""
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


def _pil_draw_call_sub_pills(
    draw: ImageDraw.ImageDraw,
    call: SequenceCallArrow,
    scale: int,
    anchor_cx: float,
    pill_cy: float,
    panel_left: float,
    panel_right: float,
    f_badge: FontT,
) -> None:
    """Contract / side-effect / violation pills below the arrow."""
    sub_pills = sequence_sub_pills(call.contract_pill, call.side_effect_pill, call.violation_pill)
    if not sub_pills:
        return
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


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: FontT,
    fill: str,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw / 2.0, cy - th / 2.0 - bbox[1] * 0.5), text, fill=fill, font=font)
