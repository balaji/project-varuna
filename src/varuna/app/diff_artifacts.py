"""Table-driven emission of changeset diff artifacts (SVG/PNG, HTML, LikeC4, Markdown, JSON)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from varuna.emitters.diff_html_emitter import emit_interactive_diff_html
from varuna.emitters.diff_report_emitter import (
    emit_likec4_diff_dsl,
    emit_markdown_diff_report,
)
from varuna.emitters.diff_visual_emitter import (
    emit_scene_svg_and_png,
    render_surface_matrix_svg_and_png,
    render_temporal_flow_svg_and_png,
)
from varuna.emitters.visual_layout import build_c3_diff_scene, build_c4_blast_radius_scene
from varuna.enrichment.llm_agent import enrich_diff_with_vlm
from varuna.models.diff_schema import ChangesetDiffResult, ViewLens

_SvgPngRenderer = Callable[[ChangesetDiffResult, Path, Path], tuple[Path, Path]]

# (artifact key prefix, renderer, file stem) for diff-derived SVG/PNG pairs.
_DIFF_VISUALS: tuple[tuple[str, _SvgPngRenderer, str], ...] = (
    ("matrix", render_surface_matrix_svg_and_png, "surface-layer-matrix"),
    ("flow", render_temporal_flow_svg_and_png, "temporal-sequence-flow"),
)

# (artifact key prefix, file stem) for C3/C4 scene SVG/PNG pairs, in emission order.
_SCENE_VISUALS: tuple[tuple[str, str], ...] = (
    ("c3", "c3-diff-map"),
    ("c4", "c4-blast-radius"),
)


def _emit_visual_artifacts(diff_result: ChangesetDiffResult, output_dir: Path) -> dict[str, Path]:
    """Render the Surface Matrix, Temporal Flow, C3 and C4 SVG/PNG diagrams."""
    rendered: dict[str, tuple[Path, Path]] = {}
    for prefix, renderer, stem in _DIFF_VISUALS:
        rendered[prefix] = renderer(
            diff_result, output_dir / f"{stem}.svg", output_dir / f"{stem}.png"
        )

    # Both scenes are built before either is emitted, matching the original call order.
    scenes = {
        "c3": build_c3_diff_scene(diff_result),
        "c4": build_c4_blast_radius_scene(diff_result, hop_level=1),
    }
    for prefix, stem in _SCENE_VISUALS:
        rendered[prefix] = emit_scene_svg_and_png(
            scenes[prefix], output_dir / f"{stem}.svg", output_dir / f"{stem}.png"
        )

    artifacts: dict[str, Path] = {}
    for prefix, (svg_path, png_path) in rendered.items():
        artifacts[f"{prefix}_svg"] = svg_path
        artifacts[f"{prefix}_png"] = png_path
    return artifacts


def _emit_document_artifacts(
    diff_result: ChangesetDiffResult, output_dir: Path, view: ViewLens
) -> dict[str, Path]:
    """Emit the interactive HTML, LikeC4 diff DSL, Markdown report and JSON payload."""
    html_file = emit_interactive_diff_html(
        diff_result,
        output_dir / "varuna-diff.html",
        default_view=view,
    )
    c4_dsl_file = emit_likec4_diff_dsl(diff_result, output_dir / "architecture-diff.c4")
    md_file = emit_markdown_diff_report(diff_result, output_dir / "varuna-diff.md", view=view)
    json_file = output_dir / "varuna-diff.json"
    json_file.write_text(diff_result.model_dump_json(indent=2), encoding="utf-8")

    return {
        "html": html_file,
        "likec4": c4_dsl_file,
        "markdown": md_file,
        "json": json_file,
    }


def emit_diff_artifacts(
    diff_result: ChangesetDiffResult,
    output_dir: Path,
    view: ViewLens,
    use_llm: bool,
) -> dict[str, Path]:
    """Write every diff artifact into `output_dir` and return them keyed by artifact kind."""
    output_dir.mkdir(parents=True, exist_ok=True)

    artifacts = _emit_visual_artifacts(diff_result, output_dir)

    if use_llm:
        enrich_diff_with_vlm(diff_result, [], use_llm=True)

    artifacts.update(_emit_document_artifacts(diff_result, output_dir, view))
    return artifacts
