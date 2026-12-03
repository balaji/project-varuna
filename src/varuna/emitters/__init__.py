"""LikeC4 DSL, Structurizr DSL, V2 visual SVG/PNG/HTML diff, and Markdown report emitters."""

from enum import Enum

from varuna.emitters.diff_html_emitter import (
    emit_interactive_diff_html,
    generate_interactive_diff_html,
)
from varuna.emitters.diff_report_emitter import (
    emit_likec4_diff_dsl,
    emit_markdown_diff_report,
    generate_likec4_diff_string,
    generate_markdown_diff_report_string,
)
from varuna.emitters.diff_visual_emitter import (
    emit_scene_svg_and_png,
    render_scene_pil_image,
    render_scene_svg,
    render_surface_matrix_pil_image,
    render_surface_matrix_svg,
    render_surface_matrix_svg_and_png,
    render_temporal_flow_pil_image,
    render_temporal_flow_svg,
    render_temporal_flow_svg_and_png,
)
from varuna.emitters.likec4_emitter import emit_likec4_dsl, generate_likec4_string
from varuna.emitters.report_emitter import emit_markdown_report, generate_markdown_report_string
from varuna.emitters.structurizr_emitter import (
    emit_structurizr_dsl,
    generate_structurizr_string,
)
from varuna.emitters.visual_layout import (
    build_c3_diff_scene,
    build_c4_blast_radius_scene,
    build_surface_matrix_scene,
    build_temporal_flow_scene,
)


class OutputEngine(str, Enum):
    LIKEC4 = "likec4"
    STRUCTURIZR = "structurizr"
    BOTH = "both"


__all__ = [
    "OutputEngine",
    "build_c3_diff_scene",
    "build_c4_blast_radius_scene",
    "build_surface_matrix_scene",
    "build_temporal_flow_scene",
    "emit_interactive_diff_html",
    "emit_likec4_diff_dsl",
    "emit_likec4_dsl",
    "emit_markdown_diff_report",
    "emit_markdown_report",
    "emit_scene_svg_and_png",
    "emit_structurizr_dsl",
    "generate_interactive_diff_html",
    "generate_likec4_diff_string",
    "generate_likec4_string",
    "generate_markdown_diff_report_string",
    "generate_markdown_report_string",
    "generate_structurizr_string",
    "render_scene_pil_image",
    "render_scene_svg",
    "render_surface_matrix_pil_image",
    "render_surface_matrix_svg",
    "render_surface_matrix_svg_and_png",
    "render_temporal_flow_pil_image",
    "render_temporal_flow_svg",
    "render_temporal_flow_svg_and_png",
]
