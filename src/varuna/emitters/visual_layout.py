"""Deterministic layout engine for V2 Surface/Layer DSM, Temporal Sequence Flow, C3 Containers, and C4 Blast Radius.

Thin facade: the implementation lives in `varuna.emitters.visual`. Every name historically
defined here is re-exported so existing imports keep working.
"""

from __future__ import annotations

from varuna.emitters.visual.graph_layout import (
    _assign_topological_layers,
    _barycenter_sweep,
    _module_order_key,
    _route_directed_edge,
    _status_sort_rank,
)
from varuna.emitters.visual.layout_c3 import build_c3_diff_scene
from varuna.emitters.visual.layout_c4 import build_c4_blast_radius_scene
from varuna.emitters.visual.layout_matrix import build_surface_matrix_scene
from varuna.emitters.visual.layout_sequence import (
    _build_lifeline_columns,
    _layout_single_trace_panel,
    _role_to_lifeline_col,
    build_temporal_flow_scene,
)
from varuna.emitters.visual.palette import (
    FITNESS_GATE_COLORS,
    LIFELINE_ROLES,
    STATUS_STYLES,
    VERDICT_COLORS,
    VisualStyle,
    _swimlane_colors,
)
from varuna.emitters.visual.scene import (
    HEADER_HEIGHT,
    CanvasEdge,
    CanvasNode,
    CanvasSwimlane,
    DsmCellBox,
    DsmHeaderBox,
    LifelineColumnBox,
    SequenceActivationBox,
    SequenceCallArrow,
    SurfaceDeltaCard,
    SurfaceMatrixScene,
    TemporalFlowScene,
    TracePanelLayout,
    VisualScene,
)
from varuna.emitters.visual.text import (
    _badge_label,
    _display_layer_name,
    _format_module_symbol_delta,
    _truncate,
)

__all__ = [
    "FITNESS_GATE_COLORS",
    "HEADER_HEIGHT",
    "LIFELINE_ROLES",
    "STATUS_STYLES",
    "VERDICT_COLORS",
    "CanvasEdge",
    "CanvasNode",
    "CanvasSwimlane",
    "DsmCellBox",
    "DsmHeaderBox",
    "LifelineColumnBox",
    "SequenceActivationBox",
    "SequenceCallArrow",
    "SurfaceDeltaCard",
    "SurfaceMatrixScene",
    "TemporalFlowScene",
    "TracePanelLayout",
    "VisualScene",
    "VisualStyle",
    "_assign_topological_layers",
    "_badge_label",
    "_barycenter_sweep",
    "_build_lifeline_columns",
    "_display_layer_name",
    "_format_module_symbol_delta",
    "_layout_single_trace_panel",
    "_module_order_key",
    "_role_to_lifeline_col",
    "_route_directed_edge",
    "_status_sort_rank",
    "_swimlane_colors",
    "_truncate",
    "build_c3_diff_scene",
    "build_c4_blast_radius_scene",
    "build_surface_matrix_scene",
    "build_temporal_flow_scene",
]
