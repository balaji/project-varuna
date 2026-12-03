"""Colour palette, status styles, legend lists, and status lookup tables for visual scenes."""

from __future__ import annotations

from dataclasses import dataclass

from varuna.models.diff_schema import AlignmentVerdict, ChangeStatus, FitnessGateStatus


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


# Sequence-diagram lifeline roles: (role title, header fill, header stroke), left to right.
LIFELINE_ROLES: list[tuple[str, str, str]] = [
    ("Actor / Trigger", "#F0FDF4", "#16A34A"),
    ("Entrypoint", "#EFF6FF", "#2563EB"),
    ("Service", "#F8FAFC", "#475569"),
    ("Repository / Contract", "#FDF4FF", "#9333EA"),
    ("External Boundary", "#EEF2FF", "#4F46E5"),
]

# Sort rank of each change status (lower renders first); unknown statuses rank last.
STATUS_SORT_RANK: dict[ChangeStatus, int] = {
    ChangeStatus.ADDED: 0,
    ChangeStatus.MODIFIED: 1,
    ChangeStatus.REMOVED: 2,
    ChangeStatus.BLAST_CALLER: 3,
    ChangeStatus.BLAST_CALLEE: 4,
    ChangeStatus.UNCHANGED: 5,
}
STATUS_SORT_RANK_DEFAULT = 5

# Badge text shown on cards for each change status.
BADGE_LABELS: dict[ChangeStatus, str] = {
    ChangeStatus.ADDED: "+ ADDED",
    ChangeStatus.MODIFIED: "~ MODIFIED",
    ChangeStatus.REMOVED: "- REMOVED",
    ChangeStatus.BLAST_CALLER: "1-HOP CALLER",
    ChangeStatus.BLAST_CALLEE: "1-HOP CALLEE",
    ChangeStatus.UNCHANGED: "UNCHANGED",
}

# C4 swimlane (fill, stroke) keyed by container status value.
SWIMLANE_COLORS: dict[str, tuple[str, str]] = {
    ChangeStatus.ADDED.value: ("#F0FDF4", "#86EFAC"),
    ChangeStatus.MODIFIED.value: ("#FEFCE8", "#FCD34D"),
    ChangeStatus.REMOVED.value: ("#FEF2F2", "#FCA5A5"),
}
SWIMLANE_DEFAULT_COLORS: tuple[str, str] = ("#F1F5F9", "#CBD5E1")

# --- Surface & Layer DSM cell styles, keyed by cell kind ---


@dataclass(frozen=True)
class DsmCellStyle:
    fill: str
    stroke: str
    stroke_width: float
    text1_color: str
    text2_color: str
    pill_bg: str = ""
    pill_fg: str = ""
    dashed: bool = False


DSM_CELL_STYLES: dict[str, DsmCellStyle] = {
    "diagonal": DsmCellStyle("#E2E8F0", "#94A3B8", 1.6, "#334155", "#475569"),
    "upward_violation": DsmCellStyle("#DC2626", "#7F1D1D", 2.4, "#FFFFFF", "#FEE2E2"),
    "zero_precedent": DsmCellStyle(
        "#FFFBEB", "#F59E0B", 2.2, "#92400E", "#FFFFFF", pill_bg="#D97706", pill_fg="#FFFFFF"
    ),
    "added_downward": DsmCellStyle(
        "#ECFDF5", "#10B981", 2.2, "#065F46", "#FFFFFF", pill_bg="#059669", pill_fg="#FFFFFF"
    ),
    "removed_downward": DsmCellStyle("#FEF2F2", "#FCA5A5", 1.6, "#DC2626", "#B91C1C", dashed=True),
    "existing_downward": DsmCellStyle("#F8FAFC", "#CBD5E1", 1.5, "#0F172A", "#64748B"),
    "empty_upper": DsmCellStyle("#FFFFFF", "#E2E8F0", 1.0, "#CBD5E1", "#CBD5E1"),
    "empty_lower": DsmCellStyle("#FFFBFB", "#F1F5F9", 1.0, "#E2E8F0", "#E2E8F0"),
}

# --- Temporal sequence call colours: (activation fill, activation stroke, arrow colour) ---

SEQUENCE_ORIGIN_COLORS: tuple[str, str] = ("#DCFCE7", "#16A34A")
SEQUENCE_VIOLATION_COLORS: tuple[str, str, str] = ("#FEE2E2", "#DC2626", "#DC2626")
SEQUENCE_STATUS_COLORS: dict[ChangeStatus, tuple[str, str, str]] = {
    ChangeStatus.ADDED: ("#D1FAE5", "#059669", "#059669"),
    ChangeStatus.MODIFIED: ("#FEF3C7", "#D97706", "#D97706"),
    ChangeStatus.REMOVED: ("#FEE2E2", "#EF4444", "#EF4444"),
}
SEQUENCE_DEFAULT_COLORS: tuple[str, str, str] = ("#E0F2FE", "#0284C7", "#334155")

# --- C3 / C4 edge colours ---

EDGE_VIOLATION_COLOR = "#DC2626"
EDGE_ADDED_COLOR = "#059669"
EDGE_REMOVED_COLOR = "#EF4444"
EDGE_WEIGHT_SHIFT_COLOR = "#D97706"
EDGE_NEUTRAL_COLOR = "#94A3B8"
EDGE_CONTRACT_TAINT_COLOR = "#A21CAF"
EDGE_ACTOR_COLOR = "#16A34A"
EDGE_BOUNDARY_IDLE_COLOR = "#CBD5E1"

# --- Surface delta card colours ---

CARD_NEUTRAL_FILL = "#F8FAFC"
CARD_NEUTRAL_STROKE = "#CBD5E1"
CARD_BADGE_FG = "#FFFFFF"
CARD_PASS_BADGE_BG = "#059669"
CARD_STABLE_BADGE_BG = "#64748B"
# (fill, stroke, badge_bg) for precedent-outlier cards.
PRECEDENT_OUTLIER_COLORS: tuple[str, str, str] = ("#FEF2F2", "#DC2626", "#DC2626")
PRECEDENT_ZERO_COLORS: tuple[str, str, str] = ("#FFFBEB", "#F59E0B", "#D97706")


def _swimlane_colors(status_val: str) -> tuple[str, str]:
    return SWIMLANE_COLORS.get(status_val, SWIMLANE_DEFAULT_COLORS)
