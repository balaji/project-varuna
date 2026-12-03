"""Pipeline orchestration for Project Varuna: repository analysis and changeset diff."""

from __future__ import annotations

import logging
from pathlib import Path

from varuna.app.analysis_pipeline import run_analysis
from varuna.app.console_render import configure_logging
from varuna.app.diff_artifacts import emit_diff_artifacts
from varuna.diff.engine import compute_changeset_diff
from varuna.diff.goal_evaluator import evaluate_goal_deterministically
from varuna.diff.views import populate_architectural_views
from varuna.enrichment.heuristic_namer import enrich_components_heuristically
from varuna.models.diff_schema import ChangesetDiffResult, ViewLens

__all__ = ["run_analysis", "run_diff"]

logger = logging.getLogger(__name__)


def run_diff(
    repo_path: Path,
    output_dir: Path | None = None,
    ref_spec: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
    commit: str | None = None,
    pr: str | None = None,
    goal: str | None = None,
    goal_file: Path | None = None,
    policy_path: Path | None = None,
    openapi_path: Path | None = None,
    view: ViewLens = ViewLens.ALL,
    resolution: float = 1.0,
    use_llm: bool = False,
    include_tests: bool = False,
    verbose: bool = False,
) -> tuple[ChangesetDiffResult, dict[str, Path]]:
    """
    Execute the end-to-end deterministic Changeset Architecture Diff v2 pipeline and emit
    Surface/Layer Matrix, Temporal Sequence Flow, C3/C4 SVG/PNG diagrams, interactive HTML,
    LikeC4 diff DSL, Markdown report, and JSON.
    """
    configure_logging(verbose=verbose)

    diff_result, base_result, head_result, base_graph, head_graph = compute_changeset_diff(
        repo_root=repo_path,
        ref_spec=ref_spec,
        base_ref=base_ref,
        head_ref=head_ref,
        commit=commit,
        pr=pr,
        openapi_path=openapi_path,
        policy_path=policy_path,
        resolution=resolution,
        include_tests=include_tests,
        enrich_fn=enrich_components_heuristically,
    )

    logger.info("[Diff 4/4] Computing architectural views and behavioral goal evaluation...")
    populate_architectural_views(diff_result, base_result, head_result, base_graph, head_graph)
    diff_result.goal_evaluation = evaluate_goal_deterministically(
        diff_result=diff_result,
        base_result=base_result,
        head_result=head_result,
        explicit_goal=goal,
        goal_file=goal_file,
    )

    artifacts: dict[str, Path] = {}
    if output_dir is not None:
        artifacts = emit_diff_artifacts(diff_result, output_dir, view, use_llm)

    return diff_result, artifacts
