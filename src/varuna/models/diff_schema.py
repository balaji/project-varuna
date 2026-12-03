"""Pydantic schemas for deterministic changeset architectural diffs, alignment scoring, policies, and architectural views."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from varuna.models.graph_schema import EdgeKind, Language, NodeKind


class ChangeStatus(str, Enum):
    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"
    BLAST_CALLER = "blast_caller"
    BLAST_CALLEE = "blast_callee"
    UNCHANGED = "unchanged"


class ChangeClassification(str, Enum):
    BOUNDARY_SHIFTING = "boundary_shifting"
    CONTRACT_MUTATING = "contract_mutating"
    BEHAVIORAL = "behavioral"
    MECHANICAL = "mechanical"
    UNCHANGED = "unchanged"


class EdgeSemantics(str, Enum):
    RUNTIME_CALL = "runtime_call"
    DATA_CONTRACT = "data_contract"
    DI_OR_FRAMEWORK = "di_or_framework"
    MODULE_IMPORT = "module_import"
    TYPE_ONLY = "type_only"


class AlignmentVerdict(str, Enum):
    ALIGNED = "ALIGNED"
    DRIFTING = "DRIFTING"
    DEVIATED = "DEVIATED"


class FitnessGateStatus(str, Enum):
    PASS = "PASS"
    NEW_DEVIATION = "NEW_DEVIATION"
    CRITICAL_VIOLATION = "CRITICAL_VIOLATION"


class GoalVerdict(str, Enum):
    ACHIEVED = "ACHIEVED"
    PARTIALLY_ACHIEVED = "PARTIALLY_ACHIEVED"
    NOT_ACHIEVED = "NOT_ACHIEVED"
    NO_GOAL_SPECIFIED = "NO_GOAL_SPECIFIED"


class GoalSource(str, Enum):
    CLI_FLAG = "cli_flag"
    GOAL_FILE = "goal_file"
    PULL_REQUEST = "pull_request"
    COMMIT_MESSAGES = "commit_messages"
    NONE = "none"


class ViewLens(str, Enum):
    ALL = "all"
    SURFACE_MATRIX = "matrix"
    TEMPORAL_FLOW = "flow"


class FailOnThreshold(str, Enum):
    NONE = "none"
    DEVIATED = "deviated"
    DRIFTING = "drifting"


# --- Optional .varuna.yaml Policy Schema ---


class LayerRule(BaseModel):
    name: str
    namespaces: list[str] = Field(default_factory=list)


class ForbiddenDependencyRule(BaseModel):
    from_namespace: str = Field(alias="from")
    to_namespace: str = Field(alias="to")
    severity: str = "CRITICAL"
    reason: str = ""

    model_config = {"populate_by_name": True}


class AlignmentThresholds(BaseModel):
    aligned_min_score: float = 85.0
    drifting_min_score: float = 65.0
    max_module_fan_out: int = 8


class VarunaPolicy(BaseModel):
    version: int = 1
    layers: list[LayerRule] = Field(default_factory=list)
    forbid_dependencies: list[ForbiddenDependencyRule] = Field(default_factory=list)
    allowed_external_callers: dict[str, list[str]] = Field(default_factory=dict)
    thresholds: AlignmentThresholds = Field(default_factory=AlignmentThresholds)


# --- Git & Changeset Metadata ---


class FileDiffRecord(BaseModel):
    path: str = Field(description="POSIX relative path from repository root")
    old_path: str | None = None
    status: ChangeStatus = ChangeStatus.MODIFIED
    lines_added: int = 0
    lines_removed: int = 0
    patch_excerpt: str = ""


class CommitRecord(BaseModel):
    sha: str
    subject: str
    body: str = ""


class ChangesetMetadata(BaseModel):
    base_ref: str
    head_ref: str
    base_sha: str = ""
    head_sha: str = ""
    is_working_tree: bool = False
    commits: list[CommitRecord] = Field(default_factory=list)
    pr_number: int | None = None
    pr_title: str = ""
    pr_body: str = ""
    pr_url: str = ""
    files_changed: list[FileDiffRecord] = Field(default_factory=list)
    total_lines_added: int = 0
    total_lines_removed: int = 0


# --- Graph & Architectural Deltas ---


class GraphSnapshotSummary(BaseModel):
    module_count: int = 0
    edge_count: int = 0
    component_count: int = 0
    utility_sink_count: int = 0
    entrypoint_count: int = 0
    external_boundary_count: int = 0
    modularity_score: float = 0.0
    namespace_alignment_score: float = 0.0
    total_loc: int = 0


class ModuleDiff(BaseModel):
    id: str
    name: str
    relative_path: str
    language: Language = Language.UNKNOWN
    directory_namespace: str = "root"
    status: ChangeStatus = ChangeStatus.UNCHANGED
    change_classification: ChangeClassification = ChangeClassification.UNCHANGED
    component_before: str | None = None
    component_after: str | None = None
    community_migrated: bool = False
    lines_added: int = 0
    lines_removed: int = 0
    loc_before: int = 0
    loc_after: int = 0
    loc_delta: int = 0
    in_degree_before: int = 0
    in_degree_after: int = 0
    out_degree_before: int = 0
    out_degree_after: int = 0
    pagerank_before: float = 0.0
    pagerank_after: float = 0.0
    is_utility_sink_before: bool = False
    is_utility_sink_after: bool = False
    is_entrypoint_before: bool = False
    is_entrypoint_after: bool = False
    added_classes: list[str] = Field(default_factory=list)
    removed_classes: list[str] = Field(default_factory=list)
    added_functions: list[str] = Field(default_factory=list)
    removed_functions: list[str] = Field(default_factory=list)
    added_routes: list[str] = Field(default_factory=list)
    removed_routes: list[str] = Field(default_factory=list)
    added_entrypoints: list[str] = Field(default_factory=list)
    removed_entrypoints: list[str] = Field(default_factory=list)
    mutated_contracts: list[str] = Field(default_factory=list)
    stub_functions: list[str] = Field(default_factory=list)
    docstring: str = ""
    patch_excerpt: str = ""


class EdgeDiff(BaseModel):
    source: str
    target: str
    kind: EdgeKind
    semantics: EdgeSemantics = EdgeSemantics.MODULE_IMPORT
    status: ChangeStatus = ChangeStatus.UNCHANGED
    weight_before: float = 0.0
    weight_after: float = 0.0
    weight_delta: float = 0.0
    symbols: list[str] = Field(default_factory=list)
    tainted_contracts: list[str] = Field(default_factory=list)
    is_cross_component: bool = False
    is_cycle_edge: bool = False
    is_layer_inversion: bool = False
    is_policy_violation: bool = False
    is_cross_boundary_drift: bool = False
    violation_reasons: list[str] = Field(default_factory=list)


class ComponentDiff(BaseModel):
    id: str
    base_id: str | None = None
    name: str
    technology: str = ""
    description: str = ""
    dominant_namespace: str = ""
    status: ChangeStatus = ChangeStatus.UNCHANGED
    is_structural_container: bool = True
    mechanical_hidden_count: int = 0
    is_entrypoint_component: bool = False
    is_utility_sink_component: bool = False
    modules_before: list[str] = Field(default_factory=list)
    modules_after: list[str] = Field(default_factory=list)
    added_modules: list[str] = Field(default_factory=list)
    modified_modules: list[str] = Field(default_factory=list)
    removed_modules: list[str] = Field(default_factory=list)
    migrated_in_modules: list[str] = Field(default_factory=list)
    migrated_out_modules: list[str] = Field(default_factory=list)
    cohesion_before: float = 0.0
    cohesion_after: float = 0.0
    cohesion_delta: float = 0.0
    external_boundary_ids: list[str] = Field(default_factory=list)
    added_boundary_ids: list[str] = Field(default_factory=list)


class ComponentEdgeDiff(BaseModel):
    source: str
    target: str
    status: ChangeStatus = ChangeStatus.UNCHANGED
    weight_before: float = 0.0
    weight_after: float = 0.0
    weight_delta: float = 0.0
    is_cycle_edge: bool = False
    is_layer_inversion: bool = False
    is_policy_violation: bool = False
    violation_reasons: list[str] = Field(default_factory=list)


class BoundaryDiff(BaseModel):
    id: str
    name: str
    kind: NodeKind = NodeKind.EXTERNAL_SYSTEM
    technology: str = ""
    description: str = ""
    status: ChangeStatus = ChangeStatus.UNCHANGED
    components_before: list[str] = Field(default_factory=list)
    components_after: list[str] = Field(default_factory=list)
    newly_referencing_components: list[str] = Field(default_factory=list)


# --- Alignment Scoring, Fitness Gate, & Precedent Mining ---


class PrecedentViolation(BaseModel):
    outlier_kind: str = Field(
        description="ZERO_PRECEDENT_EDGE | PEER_DECORATOR_OUTLIER | CONTRACT_BREAK"
    )
    source_namespace: str
    target_namespace: str = ""
    subject: str = ""
    base_precedent_count: int = 0
    peer_total: int = 0
    description: str
    remediation: str = ""


class AlignmentScoreItem(BaseModel):
    rule_id: str
    severity: str = Field(description="CRITICAL | HIGH | MEDIUM | LOW | BONUS")
    points_delta: float = 0.0
    title: str
    description: str
    source: str = ""
    target: str = ""
    remediation: str = ""


class AlignmentReport(BaseModel):
    score: float = 100.0
    verdict: AlignmentVerdict = AlignmentVerdict.ALIGNED
    fitness_gate: FitnessGateStatus = FitnessGateStatus.PASS
    modularity_before: float = 0.0
    modularity_after: float = 0.0
    modularity_delta: float = 0.0
    folder_alignment_before: float = 1.0
    folder_alignment_after: float = 1.0
    folder_alignment_delta: float = 0.0
    policy_loaded: bool = False
    policy_path: str = ""
    new_c3_cycles: list[list[str]] = Field(default_factory=list)
    new_c4_cycles: list[list[str]] = Field(default_factory=list)
    precedent_violations: list[PrecedentViolation] = Field(default_factory=list)
    louvain_advisory_smells: list[str] = Field(default_factory=list)
    ledger: list[AlignmentScoreItem] = Field(default_factory=list)

    def breaches(self, threshold: FailOnThreshold) -> bool:
        """Whether this report should fail a CI run gated with `--fail-on threshold`.

        The fitness gate is checked as well as the score verdict: a gate rule such as a
        new module cycle forces CRITICAL_VIOLATION even when the score stays ALIGNED.
        """
        if threshold == FailOnThreshold.DEVIATED:
            return (
                self.verdict == AlignmentVerdict.DEVIATED
                or self.fitness_gate == FitnessGateStatus.CRITICAL_VIOLATION
            )
        if threshold == FailOnThreshold.DRIFTING:
            return (
                self.verdict in (AlignmentVerdict.DRIFTING, AlignmentVerdict.DEVIATED)
                or self.fitness_gate != FitnessGateStatus.PASS
            )
        return False


# --- Behavioral Goal Discovery & Verification ---


class WiringCheckItem(BaseModel):
    kind: str
    status: str = Field(description="PASS | WARN | INFO")
    subject: str = ""
    detail: str


class GoalRequirementItem(BaseModel):
    requirement: str
    status: str = Field(description="MET | PARTIAL | MISSING")
    evidence: list[str] = Field(default_factory=list)
    notes: str = ""


class BehavioralEvidenceSlice(BaseModel):
    subject: str
    module_id: str
    call_chain: list[str] = Field(default_factory=list)
    external_side_effects: list[str] = Field(default_factory=list)
    mutated_contracts: list[str] = Field(default_factory=list)
    reaching_test_files: list[str] = Field(default_factory=list)
    is_hollow_stub: bool = False


class GoalEvaluation(BaseModel):
    goal_text: str = ""
    goal_source: GoalSource = GoalSource.NONE
    verdict: GoalVerdict = GoalVerdict.NO_GOAL_SPECIFIED
    evaluated_by_llm: bool = False
    matched_symbols_and_routes: list[str] = Field(default_factory=list)
    unwired_modules: list[str] = Field(default_factory=list)
    test_files_touched: list[str] = Field(default_factory=list)
    wiring_checks: list[WiringCheckItem] = Field(default_factory=list)
    requirements: list[GoalRequirementItem] = Field(default_factory=list)
    behavioral_slices: list[BehavioralEvidenceSlice] = Field(default_factory=list)
    hollow_stubs_detected: list[str] = Field(default_factory=list)
    summary: str = ""
    visual_observations: list[str] = Field(default_factory=list)


# --- Surface / Layer Matrix & Temporal Sequence Flow Views ---


class ReviewHotspot(BaseModel):
    rank: int
    module_id: str
    relative_path: str
    component_id: str = ""
    status: ChangeStatus
    risk_score: float = Field(description="Deterministic 0-100 review priority score")
    transitive_dependents: int = 0
    pagerank: float = 0.0
    lines_churn: int = 0
    reasons: list[str] = Field(default_factory=list)
    focus_symbols: list[str] = Field(default_factory=list)


class CallerWatchItem(BaseModel):
    caller_module: str
    caller_path: str
    caller_component: str = ""
    modified_target: str
    coupled_symbols: list[str] = Field(default_factory=list)
    advice: str = ""


class RemediationStep(BaseModel):
    rule_id: str
    severity: str
    title: str
    affected_elements: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)


class SurfaceDiffItem(BaseModel):
    kind: str
    status: ChangeStatus
    module_id: str
    symbol: str
    guards_or_decorators: list[str] = Field(default_factory=list)
    side_effects: list[str] = Field(default_factory=list)
    notes: str = ""


class MatrixCell(BaseModel):
    row_layer: str
    col_layer: str
    weight_before: float = 0.0
    weight_after: float = 0.0
    weight_delta: float = 0.0
    base_precedent_edges: int = 0
    added_edge_count: int = 0
    is_upward_violation: bool = False
    is_zero_precedent: bool = False


class SurfaceLayerMatrixView(BaseModel):
    executive_summary: str = ""
    layer_order: list[str] = Field(default_factory=list)
    matrix_cells: list[MatrixCell] = Field(default_factory=list)
    surface_changes: list[SurfaceDiffItem] = Field(default_factory=list)
    hotspots: list[ReviewHotspot] = Field(default_factory=list)
    boundary_shifts: list[str] = Field(default_factory=list)
    cycle_and_layer_summary: str = ""


class FlowStep(BaseModel):
    step_index: int
    lifeline_id: str
    lifeline_label: str
    lifeline_role: str
    action_label: str
    contract_payload: str = ""
    side_effect: str = ""
    status: ChangeStatus = ChangeStatus.UNCHANGED
    is_stub_or_violation: bool = False


class TemporalFlowTrace(BaseModel):
    title: str
    trigger_label: str
    steps: list[FlowStep] = Field(default_factory=list)
    touched_modules: list[str] = Field(default_factory=list)
    terminal_boundary: str = ""


class TemporalSequenceFlowView(BaseModel):
    flow_summary: str = ""
    traces: list[TemporalFlowTrace] = Field(default_factory=list)
    caller_watchlist: list[CallerWatchItem] = Field(default_factory=list)
    remediation_playbook: list[RemediationStep] = Field(default_factory=list)


# --- Root Changeset Diff Result ---


class ChangesetDiffResult(BaseModel):
    project_name: str
    root_path: str
    languages_detected: list[Language] = Field(default_factory=list)
    changeset: ChangesetMetadata
    base_summary: GraphSnapshotSummary
    head_summary: GraphSnapshotSummary
    module_diffs: dict[str, ModuleDiff] = Field(default_factory=dict)
    edge_diffs: list[EdgeDiff] = Field(default_factory=list)
    component_diffs: list[ComponentDiff] = Field(default_factory=list)
    component_edge_diffs: list[ComponentEdgeDiff] = Field(default_factory=list)
    boundary_diffs: dict[str, BoundaryDiff] = Field(default_factory=dict)
    changed_module_ids: list[str] = Field(default_factory=list)
    collapsed_mechanical_modules: list[str] = Field(default_factory=list)
    blast_radius_0hop: list[str] = Field(default_factory=list)
    blast_radius_1hop: list[str] = Field(default_factory=list)
    blast_radius_2hop: list[str] = Field(default_factory=list)
    alignment: AlignmentReport
    goal_evaluation: GoalEvaluation
    surface_matrix: SurfaceLayerMatrixView = Field(default_factory=SurfaceLayerMatrixView)
    temporal_flow: TemporalSequenceFlowView = Field(default_factory=TemporalSequenceFlowView)
