"""Scene and canvas dataclasses produced by the layout engine and consumed by the SVG/PNG renderers."""

from __future__ import annotations

from dataclasses import dataclass, field

from varuna.models.diff_schema import AlignmentVerdict, FitnessGateStatus

# Height reserved at the top of every canvas for the title / metrics banner.
HEADER_HEIGHT = 128.0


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
