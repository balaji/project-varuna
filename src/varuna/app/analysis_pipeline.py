"""Repository analysis pipeline for Project Varuna (graph build, clustering, enrichment)."""

from __future__ import annotations

import logging
from pathlib import Path

from varuna.app.console_render import configure_logging
from varuna.enrichment.llm_agent import enrich_components_with_llm
from varuna.graph.builder import GraphBuilder
from varuna.models.graph_schema import AnalysisResult

logger = logging.getLogger(__name__)


def run_analysis(
    repo_path: Path,
    openapi_path: Path | None = None,
    resolution: float = 1.0,
    use_llm: bool = False,
    include_tests: bool = False,
    verbose: bool = False,
) -> AnalysisResult:
    """Execute the full Project Varuna 5-stage analysis pipeline on a repository."""
    configure_logging(verbose=verbose)

    repo_root = repo_path.resolve()
    project_name = repo_root.name

    logger.info(
        "Starting Project Varuna analysis for '%s' at %s (resolution=%.2f, llm=%s, include_tests=%s)",
        project_name,
        repo_root,
        resolution,
        use_llm,
        include_tests,
    )

    builder = GraphBuilder(
        repo_root=repo_root,
        openapi_path=openapi_path,
        include_tests=include_tests,
    )
    (
        _graph,
        nodes,
        edges,
        external_boundaries,
        unmatched_routes,
        utility_sinks,
        topological_entrypoints,
        components,
        modularity_score,
        alignment_score,
        drift_issues,
    ) = builder.analyze_graph(resolution=resolution)

    enrich_components_with_llm(components, nodes, use_llm=use_llm)

    languages_detected = sorted(
        {n.language for n in nodes.values()},
        key=lambda lang: lang.value,
    )

    logger.info(
        "Analysis pipeline finished for '%s': %d modules, %d edges, %d C3 components (Q=%.4f, alignment=%.1f%%).",
        project_name,
        len(nodes),
        len(edges),
        len(components),
        modularity_score,
        alignment_score * 100,
    )

    return AnalysisResult(
        project_name=project_name,
        root_path=str(repo_root),
        languages_detected=languages_detected,
        nodes=nodes,
        edges=edges,
        external_boundaries=external_boundaries,
        utility_sinks=utility_sinks,
        topological_entrypoints=topological_entrypoints,
        components=components,
        unmatched_openapi_routes=unmatched_routes,
        modularity_score=modularity_score,
        namespace_alignment_score=alignment_score,
        drift_issues=drift_issues,
    )
