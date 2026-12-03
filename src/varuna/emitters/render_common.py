"""Shared constants, legends and geometry helpers for the deterministic SVG / PNG diff renderers."""

from __future__ import annotations

import html
from typing import TYPE_CHECKING, Protocol, TypeAlias

if TYPE_CHECKING:
    from varuna.models.diff_schema import AlignmentVerdict

# (stroke colour, fill colour, label)
LegendItem: TypeAlias = tuple[str, str, str]


class BannerScene(Protocol):
    """Scene fields read by the shared title banner (C3/C4, Matrix and Flow scenes all satisfy it)."""

    title: str
    subtitle: str
    metrics_banner: str
    verdict: AlignmentVerdict
    score: float
    width: float
    height: float


# ==============================================================================
# Banner & legend-strip geometry (unscaled px; PNG renderers multiply by `scale`)
# ==============================================================================

BACKGROUND_COLOR = "#F8FAFC"
BANNER_HEIGHT = 88
BANNER_TEXT_X = 28
LEGEND_STRIP_HEIGHT = 36
LEGEND_STRIP_BOTTOM = BANNER_HEIGHT + LEGEND_STRIP_HEIGHT  # 124
LEGEND_X0 = 28
LEGEND_SWATCH_Y = 99
LEGEND_SWATCH_SIZE = 14
LEGEND_SVG_TEXT_Y = 111
LEGEND_PNG_TEXT_Y = 98

# SVG banner text baselines
SVG_TITLE_Y = 34
SVG_SUBTITLE_Y = 58
SVG_METRICS_Y = 77

# PNG banner text top offsets
PNG_TITLE_Y = 14
PNG_SUBTITLE_Y = 43
PNG_METRICS_Y = 64

# Verdict badge, "Deterministic" style (C3 / C4 SVG): offsets measured from the right edge `w`.
DET_BADGE_RIGHT = 228
DET_BADGE_CENTER = 128
DET_BADGE_Y = 20
DET_BADGE_W = 200
DET_BADGE_H = 46
DET_BADGE_TOP_TEXT_Y = 41
DET_BADGE_BOTTOM_TEXT_Y = 58

# Verdict badge, "Gate" style (Matrix / Flow SVG, and every PNG banner).
GATE_BADGE_RIGHT = 246
GATE_BADGE_CENTER = 137
GATE_BADGE_Y = 18
GATE_BADGE_W = 218
GATE_BADGE_H = 52
GATE_BADGE_TOP_TEXT_Y = 39
GATE_BADGE_BOTTOM_TEXT_Y = 58
GATE_BADGE_RIGHT_MARGIN = 28
GATE_BADGE_BOTTOM = GATE_BADGE_Y + GATE_BADGE_H  # 70

# ==============================================================================
# Per-diagram legends. The SVG and PNG C3/C4 legends have drifted apart and are
# kept separate on purpose so rendered output stays byte / pixel identical.
# ==============================================================================

C3C4_SVG_LEGEND: tuple[LegendItem, ...] = (
    ("#10B981", "#ECFDF5", "+ Added"),
    ("#F59E0B", "#FFFBEB", "~ Modified"),
    ("#C026D3", "#FDF4FF", "Contract Δ"),
    ("#EF4444", "#FEF2F2", "- Removed"),
    ("#3B82F6", "#EFF6FF", "1-Hop Neighbor"),
    ("#DC2626", "#FEE2E2", "! Cycle / Violation"),
)

C3C4_PNG_LEGEND: tuple[LegendItem, ...] = (
    *C3C4_SVG_LEGEND[:-1],
    ("#DC2626", "#FEE2E2", "! Violation / Cycle"),
)

SURFACE_MATRIX_LEGEND: tuple[LegendItem, ...] = (
    ("#94A3B8", "#E2E8F0", "LAYER Diagonal"),
    ("#10B981", "#ECFDF5", "+Δ Added Downward"),
    ("#CBD5E1", "#F8FAFC", "Valid Downward"),
    ("#F59E0B", "#FFFBEB", "0-Precedent Shortcut"),
    ("#7F1D1D", "#DC2626", "! UPWARD Layer Inversion"),
)

TEMPORAL_FLOW_LEGEND: tuple[LegendItem, ...] = (
    ("#059669", "#D1FAE5", "+ Added Step"),
    ("#D97706", "#FEF3C7", "~ Modified Step"),
    ("#0284C7", "#E0F2FE", "Existing Step"),
    ("#9333EA", "#F3E8FF", "Contract Payload"),
    ("#0891B2", "#ECFEFF", "External Side-Effect"),
    ("#DC2626", "#FEE2E2", "! Stub / Violation"),
)

# Sequence-call metadata pill palettes: (background, stroke, foreground)
CONTRACT_PILL_COLORS = ("#F3E8FF", "#9333EA", "#6B21A8")
SIDE_EFFECT_PILL_COLORS = ("#ECFEFF", "#0891B2", "#0E7490")
VIOLATION_PILL_COLORS = ("#DC2626", "#7F1D1D", "#FFFFFF")

NODE_VIOLATION_TEXT = "! Violation / Hollow Stub Attached"


def sequence_sub_pills(
    contract_pill: str | None,
    side_effect_pill: str | None,
    violation_pill: str | None,
) -> list[tuple[str, str, str, str]]:
    """Return the (text, bg, stroke, fg) metadata pills drawn below a sequence call arrow."""
    sub_pills: list[tuple[str, str, str, str]] = []
    if contract_pill:
        sub_pills.append((contract_pill, *CONTRACT_PILL_COLORS))
    if side_effect_pill:
        sub_pills.append((side_effect_pill, *SIDE_EFFECT_PILL_COLORS))
    if violation_pill:
        sub_pills.append((violation_pill, *VIOLATION_PILL_COLORS))
    return sub_pills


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


def _marker_id(hex_color: str) -> str:
    return "arr_" + hex_color.lstrip("#").lower()


def _esc(text: str) -> str:
    return html.escape(text, quote=True)
