"""Deterministic before/after graph delta engine, fixed structural C3 containers, contract tainting, and blast-radius scoping."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import networkx as nx

from varuna.diff.alignment import evaluate_architectural_alignment, load_varuna_policy
from varuna.diff.blast_radius import _collapse_mechanical_modules, _compute_blast_radius_sets
from varuna.diff.component_delta import _anchor_c3_components, _compute_component_diffs
from varuna.diff.edge_delta import (
    _compute_boundary_diffs,
    _compute_component_edge_diffs,
    _compute_edge_diffs,
)
from varuna.diff.git_loader import materialize_git_snapshot, resolve_changeset_refs
from varuna.diff.module_delta import _classify_modules_and_taint_edges, _compute_module_diffs
from varuna.diff.snapshot import build_snapshot_analysis
from varuna.models.diff_schema import (
    AlignmentReport,
    BoundaryDiff,
    ChangesetDiffResult,
    ChangesetMetadata,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    FileDiffRecord,
    GoalEvaluation,
    GraphSnapshotSummary,
    ModuleDiff,
    SurfaceLayerMatrixView,
    TemporalSequenceFlowView,
    VarunaPolicy,
)
from varuna.models.graph_schema import AnalysisResult, C3Component, CodeNode

__all__ = ["build_snapshot_analysis", "compute_changeset_diff"]

logger = logging.getLogger(__name__)


class _SnapshotPair(NamedTuple):
    base_result: AnalysisResult
    base_graph: nx.DiGraph
    head_result: AnalysisResult
    head_graph: nx.DiGraph
    policy: VarunaPolicy
    policy_path: str
    policy_loaded: bool


class _StructuralDeltas(NamedTuple):
    module_diffs: dict[str, ModuleDiff]
    changed_module_ids: list[str]
    edge_diffs: list[EdgeDiff]
    component_diffs: list[ComponentDiff]
    component_edge_diffs: list[ComponentEdgeDiff]
    boundary_diffs: dict[str, BoundaryDiff]


def compute_changeset_diff(
    repo_root: Path,
    ref_spec: str | None = None,
    base_ref: str | None = None,
    head_ref: str | None = None,
    commit: str | None = None,
    pr: str | None = None,
    openapi_path: Path | None = None,
    policy_path: Path | None = None,
    resolution: float = 1.0,
    include_tests: bool = False,
    enrich_fn: Callable[[list[C3Component], dict[str, CodeNode]], None] | None = None,
) -> tuple[ChangesetDiffResult, AnalysisResult, AnalysisResult, nx.DiGraph, nx.DiGraph]:
    """
    Execute deterministic before/after graph extraction, fixed structural C3 container anchoring,
    mechanical edit collapsing, contract taint propagation, blast-radius scoping, and alignment scoring.
    """
    repo_root = repo_root.resolve()

    changeset = resolve_changeset_refs(
        repo_root=repo_root,
        ref_spec=ref_spec,
        base_ref=base_ref,
        head_ref=head_ref,
        commit=commit,
        pr=pr,
    )

    logger.info(
        "[Diff 1/4] Analyzing baseline snapshot '%s' (%s) vs head '%s' (%s)...",
        changeset.base_ref,
        changeset.base_sha,
        changeset.head_ref,
        changeset.head_sha,
    )
    snaps = _analyze_base_and_head_snapshots(
        repo_root=repo_root,
        changeset=changeset,
        openapi_path=openapi_path,
        policy_path=policy_path,
        resolution=resolution,
        include_tests=include_tests,
        enrich_fn=enrich_fn,
    )

    logger.info(
        "[Diff 2/4] Anchoring structural containers and computing module/edge/contract deltas..."
    )
    deltas = _compute_structural_deltas(snaps.base_result, snaps.head_result, changeset)

    logger.info(
        "[Diff 3/4] Scoring deterministic architectural alignment, precedent mining, and policy..."
    )
    alignment = evaluate_architectural_alignment(
        base_result=snaps.base_result,
        head_result=snaps.head_result,
        module_diffs=deltas.module_diffs,
        edge_diffs=deltas.edge_diffs,
        component_diffs=deltas.component_diffs,
        component_edge_diffs=deltas.component_edge_diffs,
        boundary_diffs=deltas.boundary_diffs,
        policy=snaps.policy,
        policy_path=snaps.policy_path,
        policy_loaded=snaps.policy_loaded,
    )

    diff_result = _assemble_diff_result(repo_root, changeset, snaps, deltas, alignment)
    return (
        diff_result,
        snaps.base_result,
        snaps.head_result,
        snaps.base_graph,
        snaps.head_graph,
    )


def _assemble_diff_result(
    repo_root: Path,
    changeset: ChangesetMetadata,
    snaps: _SnapshotPair,
    deltas: _StructuralDeltas,
    alignment: AlignmentReport,
) -> ChangesetDiffResult:
    """Collapse mechanical modules, scope the blast radius, and build the `ChangesetDiffResult`."""
    collapsed_mechanical_modules = _collapse_mechanical_modules(
        alignment=alignment,
        edge_diffs=deltas.edge_diffs,
        changed_module_ids=deltas.changed_module_ids,
        module_diffs=deltas.module_diffs,
    )
    collapsed_set = set(collapsed_mechanical_modules)

    for cd in deltas.component_diffs:
        cd.mechanical_hidden_count = sum(1 for m in cd.modules_after if m in collapsed_set)

    blast_0, blast_1, blast_2 = _compute_blast_radius_sets(
        changed_module_ids=deltas.changed_module_ids,
        collapsed_mechanical_set=collapsed_set,
        base_graph=snaps.base_graph,
        head_graph=snaps.head_graph,
        module_diffs=deltas.module_diffs,
    )

    all_langs = sorted(
        set(snaps.base_result.languages_detected) | set(snaps.head_result.languages_detected),
        key=lambda lang: lang.value,
    )

    return ChangesetDiffResult(
        project_name=repo_root.name,
        root_path=str(repo_root),
        languages_detected=all_langs,
        changeset=changeset,
        base_summary=_summarize_snapshot(snaps.base_result),
        head_summary=_summarize_snapshot(snaps.head_result),
        module_diffs=deltas.module_diffs,
        edge_diffs=deltas.edge_diffs,
        component_diffs=deltas.component_diffs,
        component_edge_diffs=deltas.component_edge_diffs,
        boundary_diffs=deltas.boundary_diffs,
        changed_module_ids=deltas.changed_module_ids,
        collapsed_mechanical_modules=collapsed_mechanical_modules,
        blast_radius_0hop=blast_0,
        blast_radius_1hop=blast_1,
        blast_radius_2hop=blast_2,
        alignment=alignment,
        goal_evaluation=GoalEvaluation(),
        surface_matrix=SurfaceLayerMatrixView(),
        temporal_flow=TemporalSequenceFlowView(),
    )


def _analyze_base_and_head_snapshots(
    repo_root: Path,
    changeset: ChangesetMetadata,
    openapi_path: Path | None,
    policy_path: Path | None,
    resolution: float,
    include_tests: bool,
    enrich_fn: Callable[[list[C3Component], dict[str, CodeNode]], None] | None,
) -> _SnapshotPair:
    """Materialize and analyze the base and head refs, loading the policy from the head snapshot."""
    project_name = repo_root.name

    with materialize_git_snapshot(repo_root, changeset.base_ref) as base_dir:
        base_result, base_graph = build_snapshot_analysis(
            snapshot_root=base_dir,
            project_name=project_name,
            openapi_path=openapi_path,
            resolution=resolution,
            include_tests=include_tests,
            enrich_fn=enrich_fn,
        )

    with materialize_git_snapshot(repo_root, changeset.head_ref) as head_dir:
        head_result, head_graph = build_snapshot_analysis(
            snapshot_root=head_dir,
            project_name=project_name,
            openapi_path=openapi_path,
            resolution=resolution,
            include_tests=include_tests,
            enrich_fn=enrich_fn,
        )
        policy, resolved_policy_path, policy_loaded = load_varuna_policy(
            head_dir, explicit_policy_path=policy_path
        )

    return _SnapshotPair(
        base_result=base_result,
        base_graph=base_graph,
        head_result=head_result,
        head_graph=head_graph,
        policy=policy,
        policy_path=resolved_policy_path,
        policy_loaded=policy_loaded,
    )


def _compute_structural_deltas(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    changeset: ChangesetMetadata,
) -> _StructuralDeltas:
    """Anchor containers, then diff modules, edges, components, component edges, and boundaries."""
    head_to_base_comp, base_to_head_comp = _anchor_c3_components(
        base_result.components, head_result.components
    )

    file_diff_by_path: dict[str, FileDiffRecord] = {
        rec.path: rec for rec in changeset.files_changed
    }

    module_diffs, changed_module_ids = _compute_module_diffs(
        base_result=base_result,
        head_result=head_result,
        file_diff_by_path=file_diff_by_path,
    )

    edge_diffs = _compute_edge_diffs(
        base_result=base_result,
        head_result=head_result,
        module_diffs=module_diffs,
    )

    _classify_modules_and_taint_edges(
        base_result=base_result,
        head_result=head_result,
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
    )

    component_diffs = _compute_component_diffs(
        base_result=base_result,
        head_result=head_result,
        head_to_base_comp=head_to_base_comp,
        base_to_head_comp=base_to_head_comp,
        module_diffs=module_diffs,
    )

    component_edge_diffs = _compute_component_edge_diffs(
        base_result=base_result,
        head_result=head_result,
        base_to_head_comp=base_to_head_comp,
    )

    boundary_diffs = _compute_boundary_diffs(
        base_result=base_result,
        head_result=head_result,
        base_to_head_comp=base_to_head_comp,
    )

    return _StructuralDeltas(
        module_diffs=module_diffs,
        changed_module_ids=changed_module_ids,
        edge_diffs=edge_diffs,
        component_diffs=component_diffs,
        component_edge_diffs=component_edge_diffs,
        boundary_diffs=boundary_diffs,
    )


def _summarize_snapshot(res: AnalysisResult) -> GraphSnapshotSummary:
    return GraphSnapshotSummary(
        module_count=len(res.nodes),
        edge_count=len(res.edges),
        component_count=len(res.components),
        utility_sink_count=len(res.utility_sinks),
        entrypoint_count=len(res.topological_entrypoints),
        external_boundary_count=len(res.external_boundaries),
        modularity_score=res.modularity_score,
        namespace_alignment_score=res.namespace_alignment_score,
        total_loc=sum(n.lines_of_code for n in res.nodes.values()),
    )
