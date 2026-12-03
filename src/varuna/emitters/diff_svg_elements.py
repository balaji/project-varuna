"""SVG element builders (cards, cells, nodes, edges, sequence calls) for the diff visual renderers."""

from __future__ import annotations

from varuna.emitters.render_common import (
    NODE_VIOLATION_TEXT,
    _cubic_midpoint,
    _esc,
    _marker_id,
    sequence_sub_pills,
)
from varuna.emitters.visual_layout import (
    STATUS_STYLES,
    CanvasEdge,
    CanvasNode,
    DsmCellBox,
    SequenceCallArrow,
    SurfaceDeltaCard,
    TracePanelLayout,
)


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

    out.extend(_svg_call_label_pill(call, anchor_cx, lbl_y, panel_left, panel_right))
    out.extend(_svg_call_sub_pills(call, anchor_cx, pill_row_y, panel_left, panel_right))
    out.append("  </g>")
    return out


def _svg_call_label_pill(
    call: SequenceCallArrow,
    anchor_cx: float,
    lbl_y: float,
    panel_left: float,
    panel_right: float,
) -> list[str]:
    """Call action label pill above the arrow."""
    lbl_w = max(72.0, len(call.label) * 6.6 + 16.0)
    lbl_cx = max(panel_left + lbl_w / 2.0, min(panel_right - lbl_w / 2.0, anchor_cx))
    lbl_bg = "#FEF2F2" if call.is_violation else "#FFFFFF"
    lbl_fg = "#DC2626" if call.is_violation else "#0F172A"
    lbl_stroke = "#DC2626" if call.is_violation else "#CBD5E1"
    return [
        f'    <rect x="{lbl_cx - lbl_w / 2.0:.1f}" y="{lbl_y - 10:.1f}" width="{lbl_w:.1f}" height="19" rx="5" '
        f'fill="{lbl_bg}" stroke="{lbl_stroke}" stroke-width="1.1"/>',
        f'    <text x="{lbl_cx:.1f}" y="{lbl_y + 3.5:.1f}" text-anchor="middle" fill="{lbl_fg}" font-size="10.5" font-weight="700">{_esc(call.label)}</text>',
    ]


def _svg_call_sub_pills(
    call: SequenceCallArrow,
    anchor_cx: float,
    pill_row_y: float,
    panel_left: float,
    panel_right: float,
) -> list[str]:
    """Metadata pills below the arrow (contract payload, side effect, stub/violation)."""
    sub_pills = sequence_sub_pills(call.contract_pill, call.side_effect_pill, call.violation_pill)
    if not sub_pills:
        return []
    out: list[str] = []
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
    return out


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
            f'    <text x="{node.x + 14:.1f}" y="{node.y + node.height - 9:.1f}" fill="#DC2626" font-size="10" font-weight="700">{NODE_VIOLATION_TEXT}</text>'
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
