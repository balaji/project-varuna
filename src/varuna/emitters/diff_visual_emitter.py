"""Zero-Node deterministic SVG and 2x Retina PNG visual renderer for V2 Matrix, Sequence Flow, C3, and C4 diagrams.

Public entry point: the SVG builders live in `diff_svg_render`, the Pillow rasterizers in
`diff_png_render`; this module re-exports them and provides the combined `.svg` + `.png` writers.
"""

from __future__ import annotations

import logging
from pathlib import Path

from varuna.emitters.diff_png_render import (
    render_scene_pil_image,
    render_surface_matrix_pil_image,
    render_temporal_flow_pil_image,
)
from varuna.emitters.diff_svg_render import (
    render_scene_svg,
    render_surface_matrix_svg,
    render_temporal_flow_svg,
)
from varuna.emitters.visual_layout import VisualScene
from varuna.models.diff_schema import ChangesetDiffResult

logger = logging.getLogger(__name__)

__all__ = [
    "emit_scene_svg_and_png",
    "render_scene_pil_image",
    "render_scene_svg",
    "render_surface_matrix_pil_image",
    "render_surface_matrix_svg",
    "render_surface_matrix_svg_and_png",
    "render_temporal_flow_pil_image",
    "render_temporal_flow_svg",
    "render_temporal_flow_svg_and_png",
]


def emit_scene_svg_and_png(
    scene: VisualScene,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and high-DPI `.png` (via Pillow) for a `VisualScene`."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_scene_svg(scene, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_scene_pil_image(scene, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path


def render_surface_matrix_svg_and_png(
    diff_result: ChangesetDiffResult,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and 2x Retina `.png` for the V2 Surface & Layer DSM diagram."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_surface_matrix_svg(diff_result, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_surface_matrix_pil_image(diff_result, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path


def render_temporal_flow_svg_and_png(
    diff_result: ChangesetDiffResult,
    svg_path: Path,
    png_path: Path,
    scale: int = 2,
) -> tuple[Path, Path]:
    """Write both `.svg` and 2x Retina `.png` for the V2 Temporal Sequence Flow diagram."""
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    png_path.parent.mkdir(parents=True, exist_ok=True)

    svg_text = render_temporal_flow_svg(diff_result, interactive_attrs=True)
    svg_path.write_text(svg_text, encoding="utf-8")

    img = render_temporal_flow_pil_image(diff_result, scale=scale)
    img.save(png_path, format="PNG")
    return svg_path, png_path
