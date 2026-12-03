"""Right pane of the Surface & Layer Matrix scene: fitness gate, precedent outliers, surface deltas."""

from __future__ import annotations

from varuna.emitters.visual.palette import (
    CARD_BADGE_FG,
    CARD_NEUTRAL_FILL,
    CARD_NEUTRAL_STROKE,
    CARD_PASS_BADGE_BG,
    CARD_STABLE_BADGE_BG,
    FITNESS_GATE_COLORS,
    PRECEDENT_OUTLIER_COLORS,
    PRECEDENT_ZERO_COLORS,
    STATUS_STYLES,
)
from varuna.emitters.visual.scene import SurfaceDeltaCard
from varuna.emitters.visual.text import _badge_label, _truncate
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    PrecedentViolation,
    SurfaceDiffItem,
)

# --- Card heights and the vertical advance after each card / section header ---
FITNESS_CARD_H = 74.0
FITNESS_CARD_ADVANCE = 90.0
SECTION_HEADER_ADVANCE = 10.0
PRECEDENT_CARD_H = 72.0
PRECEDENT_CARD_ADVANCE = 82.0
PRECEDENT_EMPTY_H = 56.0
PRECEDENT_EMPTY_ADVANCE = 70.0
SURFACE_HEADER_OFFSET = 4.0
SURFACE_HEADER_ADVANCE = 14.0
SURFACE_CARD_H = 74.0
SURFACE_CARD_ADVANCE = 84.0
SURFACE_OVERFLOW_OFFSET = 6.0
SURFACE_OVERFLOW_ADVANCE = 24.0
SURFACE_EMPTY_H = 60.0
SURFACE_EMPTY_ADVANCE = 72.0

MAX_PRECEDENT_CARDS = 3
MAX_SURFACE_CARDS = 5

# --- Text fitting: characters per card line ---
CARD_TEXT_PAD = 28
CARD_LINE_CHAR_PX = 6.5
CARD_TITLE_PAD = 122.0
CARD_TITLE_CHAR_PX = 7.5
CARD_TITLE_MIN_CHARS = 24
CARD_LINE_MIN_CHARS = 36

SectionHeaders = list[tuple[float, float, str]]


def _build_right_pane(
    diff_result: ChangesetDiffResult,
    card_x: float,
    card_w: float,
    ry_cursor: float,
) -> tuple[list[SurfaceDeltaCard], SectionHeaders, float]:
    """Build Right Pane: Fitness Gate, Precedent Outliers, & Public Surface Delta Cards.

    Returns the cards, the section headers, and the y cursor below the last card.
    """
    al = diff_result.alignment
    right_cards: list[SurfaceDeltaCard] = [
        _fitness_gate_card(diff_result, card_x, card_w, ry_cursor)
    ]
    right_headers: SectionHeaders = []
    ry_cursor += FITNESS_CARD_ADVANCE

    right_headers.append((card_x, ry_cursor, "STATISTICAL PRECEDENT & GUARD OUTLIERS"))
    ry_cursor += SECTION_HEADER_ADVANCE

    max_card_title = max(CARD_TITLE_MIN_CHARS, int((card_w - CARD_TITLE_PAD) / CARD_TITLE_CHAR_PX))
    max_card_line = max(CARD_LINE_MIN_CHARS, int((card_w - CARD_TEXT_PAD) / CARD_LINE_CHAR_PX))

    if al.precedent_violations:
        for pv in al.precedent_violations[:MAX_PRECEDENT_CARDS]:
            right_cards.append(
                _precedent_card(pv, card_x, card_w, ry_cursor, max_card_title, max_card_line)
            )
            ry_cursor += PRECEDENT_CARD_ADVANCE
    else:
        right_cards.append(
            SurfaceDeltaCard(
                x=card_x,
                y=ry_cursor,
                width=card_w,
                height=PRECEDENT_EMPTY_H,
                title="Zero Precedent or Peer Guard Outliers",
                subtitle=_truncate(
                    "All cross-namespace edges & route guards conform to repository history.",
                    max_card_line,
                ),
                detail="",
                badge_text="PASS",
                fill=CARD_NEUTRAL_FILL,
                stroke=CARD_NEUTRAL_STROKE,
                badge_bg=CARD_PASS_BADGE_BG,
                badge_fg=CARD_BADGE_FG,
            )
        )
        ry_cursor += PRECEDENT_EMPTY_ADVANCE

    right_headers.append(
        (
            card_x,
            ry_cursor + SURFACE_HEADER_OFFSET,
            "PUBLIC SURFACE, CONTRACT & SIDE-EFFECT DELTAS",
        )
    )
    ry_cursor += SURFACE_HEADER_ADVANCE

    ry_cursor = _append_surface_cards(
        diff_result.surface_matrix.surface_changes,
        right_cards,
        right_headers,
        card_x,
        card_w,
        ry_cursor,
        max_card_title,
        max_card_line,
    )
    return right_cards, right_headers, ry_cursor


def _fitness_gate_card(
    diff_result: ChangesetDiffResult, card_x: float, card_w: float, y: float
) -> SurfaceDeltaCard:
    al = diff_result.alignment
    sm = diff_result.surface_matrix
    fg_fg, fg_bg = FITNESS_GATE_COLORS[al.fitness_gate]
    mech_cnt = len(diff_result.collapsed_mechanical_modules)
    fit_chars = int((card_w - CARD_TEXT_PAD) / CARD_LINE_CHAR_PX)
    policy = "Loaded" if al.policy_loaded else "Zero-Config"
    return SurfaceDeltaCard(
        x=card_x,
        y=y,
        width=card_w,
        height=FITNESS_CARD_H,
        title=f"Fitness Gate: {al.fitness_gate.value}",
        subtitle=_truncate(
            f"Mechanical Noise Collapsed: {mech_cnt} file(s) · Precedent Outliers: {len(al.precedent_violations)}",
            fit_chars,
        ),
        detail=_truncate(
            f"Surface Deltas: {len(sm.surface_changes)} · Risk Hotspots: {len(sm.hotspots)} · Policy: {policy}",
            fit_chars,
        ),
        badge_text=al.fitness_gate.value,
        fill=fg_bg,
        stroke=fg_fg,
        badge_bg=fg_fg,
        badge_fg=CARD_BADGE_FG,
    )


def _precedent_card(
    pv: PrecedentViolation,
    card_x: float,
    card_w: float,
    y: float,
    max_card_title: int,
    max_card_line: int,
) -> SurfaceDeltaCard:
    ns_span = (
        f"{pv.source_namespace} -> {pv.target_namespace}"
        if pv.target_namespace
        else pv.source_namespace
    )
    is_zero = "ZERO" in pv.outlier_kind.upper()
    fill, stroke, badge_bg = PRECEDENT_ZERO_COLORS if is_zero else PRECEDENT_OUTLIER_COLORS
    return SurfaceDeltaCard(
        x=card_x,
        y=y,
        width=card_w,
        height=PRECEDENT_CARD_H,
        title=_truncate(f"{pv.outlier_kind} ({ns_span})", max_card_title),
        subtitle=_truncate(pv.description, max_card_line),
        detail=_truncate(
            pv.remediation or f"Subject: {pv.subject or ns_span}",
            max_card_line,
        ),
        badge_text="0-PRECEDENT" if is_zero else "OUTLIER",
        fill=fill,
        stroke=stroke,
        badge_bg=badge_bg,
        badge_fg=CARD_BADGE_FG,
    )


def _append_surface_cards(
    surface_changes: list[SurfaceDiffItem],
    right_cards: list[SurfaceDeltaCard],
    right_headers: SectionHeaders,
    card_x: float,
    card_w: float,
    ry_cursor: float,
    max_card_title: int,
    max_card_line: int,
) -> float:
    """Append public-surface delta cards (or the stable placeholder); return the new y cursor."""
    if not surface_changes:
        right_cards.append(
            SurfaceDeltaCard(
                x=card_x,
                y=ry_cursor,
                width=card_w,
                height=SURFACE_EMPTY_H,
                title="Zero Public Surface or Contract Deltas",
                subtitle=_truncate(
                    "No HTTP endpoints, CLI verbs, exported schemas, or external boundaries changed.",
                    max_card_line,
                ),
                detail="",
                badge_text="STABLE",
                fill=CARD_NEUTRAL_FILL,
                stroke=CARD_NEUTRAL_STROKE,
                badge_bg=CARD_STABLE_BADGE_BG,
                badge_fg=CARD_BADGE_FG,
            )
        )
        return ry_cursor + SURFACE_EMPTY_ADVANCE

    for item in surface_changes[:MAX_SURFACE_CARDS]:
        right_cards.append(
            _surface_card(item, card_x, card_w, ry_cursor, max_card_title, max_card_line)
        )
        ry_cursor += SURFACE_CARD_ADVANCE
    if len(surface_changes) > MAX_SURFACE_CARDS:
        extra_n = len(surface_changes) - MAX_SURFACE_CARDS
        right_headers.append(
            (
                card_x,
                ry_cursor + SURFACE_OVERFLOW_OFFSET,
                f"+{extra_n} additional surface delta(s) available in HTML & Markdown report",
            )
        )
        ry_cursor += SURFACE_OVERFLOW_ADVANCE
    return ry_cursor


def _surface_card(
    item: SurfaceDiffItem,
    card_x: float,
    card_w: float,
    y: float,
    max_card_title: int,
    max_card_line: int,
) -> SurfaceDeltaCard:
    st = STATUS_STYLES.get(item.status.value, STATUS_STYLES["modified"])
    meta_bits: list[str] = []
    if item.guards_or_decorators:
        meta_bits.append(f"Guards: {', '.join(item.guards_or_decorators[:2])}")
    if item.side_effects:
        meta_bits.append(f"FX: {', '.join(item.side_effects[:2])}")
    if item.notes and not meta_bits:
        meta_bits.append(item.notes)
    detail_txt = " · ".join(meta_bits) if meta_bits else "Public architectural surface"
    return SurfaceDeltaCard(
        x=card_x,
        y=y,
        width=card_w,
        height=SURFACE_CARD_H,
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
