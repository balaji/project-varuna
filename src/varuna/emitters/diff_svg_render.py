"""Deterministic standalone / HTML-embeddable SVG renderers for V2 Matrix, Sequence Flow, C3 and C4 diagrams."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from varuna.emitters.diff_svg_elements import (
    _svg_dsm_cell,
    _svg_edge_elements,
    _svg_node_elements,
    _svg_surface_card,
    _svg_trace_panel,
)
from varuna.emitters.render_common import (
    BACKGROUND_COLOR,
    BANNER_HEIGHT,
    BANNER_TEXT_X,
    C3C4_SVG_LEGEND,
    DET_BADGE_BOTTOM_TEXT_Y,
    DET_BADGE_CENTER,
    DET_BADGE_H,
    DET_BADGE_RIGHT,
    DET_BADGE_TOP_TEXT_Y,
    DET_BADGE_W,
    DET_BADGE_Y,
    GATE_BADGE_BOTTOM_TEXT_Y,
    GATE_BADGE_CENTER,
    GATE_BADGE_H,
    GATE_BADGE_RIGHT,
    GATE_BADGE_TOP_TEXT_Y,
    GATE_BADGE_W,
    GATE_BADGE_Y,
    LEGEND_STRIP_HEIGHT,
    LEGEND_SVG_TEXT_Y,
    LEGEND_SWATCH_SIZE,
    LEGEND_SWATCH_Y,
    LEGEND_X0,
    SURFACE_MATRIX_LEGEND,
    SVG_METRICS_Y,
    SVG_SUBTITLE_Y,
    SVG_TITLE_Y,
    TEMPORAL_FLOW_LEGEND,
    BannerScene,
    LegendItem,
    _esc,
    _marker_id,
)
from varuna.emitters.visual_layout import (
    VERDICT_COLORS,
    SurfaceMatrixScene,
    VisualScene,
    build_surface_matrix_scene,
    build_temporal_flow_scene,
)
from varuna.models.diff_schema import AlignmentVerdict, ChangesetDiffResult, FitnessGateStatus


@dataclass(frozen=True)
class _SvgShadowFilter:
    """`<feDropShadow>` filter definition emitted in each diagram's `<defs>`."""

    filter_id: str
    x: str
    y: str
    width: str
    height: str
    opacity: str

    def lines(self) -> list[str]:
        return [
            f'    <filter id="{self.filter_id}" x="{self.x}" y="{self.y}" width="{self.width}" height="{self.height}">',
            f'      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0F172A" flood-opacity="{self.opacity}"/>',
            "    </filter>",
        ]


_CARD_SHADOW = _SvgShadowFilter("cardShadow", "-6%", "-6%", "112%", "116%", "0.07")
_DSM_SHADOW = _SvgShadowFilter("dsmShadow", "-4%", "-4%", "108%", "110%", "0.06")
_SEQ_SHADOW = _SvgShadowFilter("seqShadow", "-4%", "-4%", "108%", "110%", "0.06")

_SCENE_DEFAULT_MARKER_COLORS = {"#64748B", "#DC2626", "#059669", "#A21CAF"}
_FLOW_DEFAULT_MARKER_COLORS = {"#334155", "#059669", "#D97706", "#EF4444", "#DC2626"}


def _c3c4_legend_advance(text: str) -> int:
    return 34 + len(text) * 7 + 18


def _matrix_legend_advance(text: str) -> int:
    return 34 + int(len(text) * 7.4) + 20


def _flow_legend_advance(text: str) -> int:
    return 34 + int(len(text) * 7.2) + 18


def _svg_marker_defs(colors: Iterable[str]) -> list[str]:
    out: list[str] = []
    for col in colors:
        out.extend(
            [
                f'    <marker id="{_marker_id(col)}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
                f'      <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="{col}"/>',
                "    </marker>",
            ]
        )
    return out


def _svg_verdict_badge(
    w: int,
    verdict: AlignmentVerdict,
    score: float,
    fitness_gate: FitnessGateStatus | None,
) -> list[str]:
    v_fg, v_bg = VERDICT_COLORS[verdict]
    if fitness_gate is None:
        cx = w - DET_BADGE_CENTER
        return [
            f'  <rect x="{w - DET_BADGE_RIGHT}" y="{DET_BADGE_Y}" width="{DET_BADGE_W}" height="{DET_BADGE_H}" rx="10" fill="{v_bg}" stroke="{v_fg}" stroke-width="2"/>',
            f'  <text x="{cx}" y="{DET_BADGE_TOP_TEXT_Y}" text-anchor="middle" fill="{v_fg}" font-size="14" font-weight="800">{verdict.value}</text>',
            f'  <text x="{cx}" y="{DET_BADGE_BOTTOM_TEXT_Y}" text-anchor="middle" fill="#334155" font-size="11" font-weight="600">Deterministic: {score:.0f}/100</text>',
        ]
    cx = w - GATE_BADGE_CENTER
    return [
        f'  <rect x="{w - GATE_BADGE_RIGHT}" y="{GATE_BADGE_Y}" width="{GATE_BADGE_W}" height="{GATE_BADGE_H}" rx="10" fill="{v_bg}" stroke="{v_fg}" stroke-width="2"/>',
        f'  <text x="{cx}" y="{GATE_BADGE_TOP_TEXT_Y}" text-anchor="middle" fill="{v_fg}" font-size="13.5" font-weight="800">{verdict.value} ({score:.0f}/100)</text>',
        f'  <text x="{cx}" y="{GATE_BADGE_BOTTOM_TEXT_Y}" text-anchor="middle" fill="#334155" font-size="11" font-weight="700">Gate: {fitness_gate.value}</text>',
    ]


def _svg_legend_strip(
    w: int, legend: Sequence[LegendItem], advance: Callable[[str], int]
) -> list[str]:
    out = [
        f'  <rect x="0" y="{BANNER_HEIGHT}" width="{w}" height="{LEGEND_STRIP_HEIGHT}" fill="#F1F5F9" stroke="#E2E8F0" stroke-width="1"/>'
    ]
    lx = LEGEND_X0
    for stroke_c, fill_c, l_text in legend:
        out.append(
            f'  <rect x="{lx}" y="{LEGEND_SWATCH_Y}" width="{LEGEND_SWATCH_SIZE}" height="{LEGEND_SWATCH_SIZE}" rx="3" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2"/>'
        )
        out.append(
            f'  <text x="{lx + 21}" y="{LEGEND_SVG_TEXT_Y}" fill="#334155" font-size="12" font-weight="600">{_esc(l_text)}</text>'
        )
        lx += advance(l_text)
    return out


def _svg_header(
    scene: BannerScene,
    *,
    shadow: _SvgShadowFilter,
    marker_colors: Iterable[str],
    fitness_gate: FitnessGateStatus | None,
    legend: Sequence[LegendItem],
    legend_advance: Callable[[str], int],
) -> list[str]:
    """Opening `<svg>`, `<defs>`, dark title banner, verdict badge and legend strip."""
    w = math.ceil(scene.width)
    h = math.ceil(scene.height)
    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f"style=\"font-family: 'Segoe UI', Inter, -apple-system, Arial, sans-serif; background: {BACKGROUND_COLOR};\">",
        "  <defs>",
        *shadow.lines(),
        *_svg_marker_defs(marker_colors),
        "  </defs>",
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="{BACKGROUND_COLOR}"/>',
        f'  <rect x="0" y="0" width="{w}" height="{BANNER_HEIGHT}" fill="#0F172A"/>',
        f'  <text x="{BANNER_TEXT_X}" y="{SVG_TITLE_Y}" fill="#F8FAFC" font-size="20" font-weight="700">{_esc(scene.title)}</text>',
        f'  <text x="{BANNER_TEXT_X}" y="{SVG_SUBTITLE_Y}" fill="#94A3B8" font-size="13">{_esc(scene.subtitle)}</text>',
        f'  <text x="{BANNER_TEXT_X}" y="{SVG_METRICS_Y}" fill="#CBD5E1" font-size="12">{_esc(scene.metrics_banner)}</text>',
    ]
    lines.extend(_svg_verdict_badge(w, scene.verdict, scene.score, fitness_gate))
    lines.extend(_svg_legend_strip(w, legend, legend_advance))
    return lines


def render_scene_svg(scene: VisualScene, interactive_attrs: bool = True) -> str:
    """Render a `VisualScene` (C3 or C4) into crisp standalone or HTML-embeddable SVG markup."""
    lines = _svg_header(
        scene,
        shadow=_CARD_SHADOW,
        marker_colors=sorted({e.color for e in scene.edges} | _SCENE_DEFAULT_MARKER_COLORS),
        fitness_gate=None,
        legend=C3C4_SVG_LEGEND,
        legend_advance=_c3c4_legend_advance,
    )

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


# ==============================================================================
# V2 Dedicated Renderer 1: Surface & Layer Dependency Structure Matrix (DSM)
# ==============================================================================


def render_surface_matrix_svg(
    diff_result: ChangesetDiffResult,
    interactive_attrs: bool = True,
) -> str:
    """Render the executive V2 Surface & Layer DSM + Public Surface Delta diagram as SVG."""
    scene = build_surface_matrix_scene(diff_result)
    lines = _svg_header(
        scene,
        shadow=_DSM_SHADOW,
        marker_colors=(),
        fitness_gate=scene.fitness_gate,
        legend=SURFACE_MATRIX_LEGEND,
        legend_advance=_matrix_legend_advance,
    )
    lines.extend(_svg_dsm_panels(scene))
    lines.extend(_svg_dsm_headers(scene, interactive_attrs))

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


def _svg_dsm_panels(scene: SurfaceMatrixScene) -> list[str]:
    """Left & right outer panels plus the DSM corner box."""
    lx0, ly0, lw, lh = scene.left_panel_rect
    rx0, ry0, rw, rh = scene.right_panel_rect
    cx0, cy0, cw, ch = scene.corner_box
    return [
        f'  <rect x="{lx0:.1f}" y="{ly0:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" filter="url(#dsmShadow)"/>',
        f'  <text x="{lx0 + 20:.1f}" y="{ly0 + 26:.1f}" fill="#0F172A" font-size="14.5" font-weight="700">{_esc(scene.left_panel_title)}</text>',
        f'  <text x="{lx0 + 20:.1f}" y="{ly0 + 45:.1f}" fill="#64748B" font-size="11.5">{_esc(scene.left_panel_subtitle)}</text>',
        f'  <rect x="{rx0:.1f}" y="{ry0:.1f}" width="{rw:.1f}" height="{rh:.1f}" rx="12" fill="#FFFFFF" stroke="#CBD5E1" stroke-width="1.5" filter="url(#dsmShadow)"/>',
        f'  <text x="{rx0 + 18:.1f}" y="{ry0 + 26:.1f}" fill="#0F172A" font-size="14.5" font-weight="700">{_esc(scene.right_panel_title)}</text>',
        f'  <text x="{rx0 + 18:.1f}" y="{ry0 + 45:.1f}" fill="#64748B" font-size="11.5">{_esc(scene.right_panel_subtitle)}</text>',
        f'  <rect x="{cx0:.1f}" y="{cy0:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="6" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.2"/>',
        f'  <text x="{cx0 + cw / 2.0:.1f}" y="{cy0 + ch / 2.0 + 4:.1f}" text-anchor="middle" fill="#475569" font-size="10.5" font-weight="700">SOURCE \\ TARGET</text>',
    ]


def _svg_dsm_headers(scene: SurfaceMatrixScene, interactive_attrs: bool) -> list[str]:
    """DSM column and row header boxes."""
    lines: list[str] = []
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
    return lines


# ==============================================================================
# V2 Dedicated Renderer 2: Temporal Runtime Sequence & Data-Flow Diagram
# ==============================================================================


def render_temporal_flow_svg(
    diff_result: ChangesetDiffResult,
    interactive_attrs: bool = True,
) -> str:
    """Render the V2 Temporal Runtime Sequence & Data-Flow diagram as standalone/embeddable SVG."""
    scene = build_temporal_flow_scene(diff_result)

    arrow_colors = set(_FLOW_DEFAULT_MARKER_COLORS)
    for p in scene.trace_panels:
        for c in p.calls:
            arrow_colors.add(c.color)

    lines = _svg_header(
        scene,
        shadow=_SEQ_SHADOW,
        marker_colors=sorted(arrow_colors),
        fitness_gate=scene.fitness_gate,
        legend=TEMPORAL_FLOW_LEGEND,
        legend_advance=_flow_legend_advance,
    )

    for panel in scene.trace_panels:
        lines.extend(_svg_trace_panel(panel, interactive_attrs=interactive_attrs))

    if scene.footer_banner:
        lines.append(
            f'  <text x="28" y="{scene.footer_y + 14:.1f}" fill="#475569" font-size="12" font-weight="600">{_esc(scene.footer_banner)}</text>'
        )

    lines.append("</svg>")
    return "\n".join(lines)
