"""Changeset architectural diff, alignment scoring, behavioral goal verification, architectural views, and skill installer."""

from varuna.diff.alignment import evaluate_architectural_alignment, load_varuna_policy
from varuna.diff.engine import build_snapshot_analysis, compute_changeset_diff
from varuna.diff.git_loader import GitDiffError, materialize_git_snapshot, resolve_changeset_refs
from varuna.diff.goal_evaluator import (
    discover_changeset_goal,
    evaluate_goal_deterministically,
)
from varuna.diff.skill_installer import (
    SkillAgentTarget,
    SkillInstallScope,
    install_varuna_skill,
    resolve_skill_target_dirs,
)
from varuna.diff.views import (
    build_surface_layer_matrix_view,
    build_temporal_sequence_flow_view,
    populate_architectural_views,
)

__all__ = [
    "GitDiffError",
    "SkillAgentTarget",
    "SkillInstallScope",
    "build_snapshot_analysis",
    "build_surface_layer_matrix_view",
    "build_temporal_sequence_flow_view",
    "compute_changeset_diff",
    "discover_changeset_goal",
    "evaluate_architectural_alignment",
    "evaluate_goal_deterministically",
    "install_varuna_skill",
    "load_varuna_policy",
    "materialize_git_snapshot",
    "populate_architectural_views",
    "resolve_changeset_refs",
    "resolve_skill_target_dirs",
]
