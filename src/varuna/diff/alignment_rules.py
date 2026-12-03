"""Zero-config structural alignment rules: new C3/C4 cycles, sink contamination & layer inversion, boundary leaks, drift, unwired modules, and modularity signals."""

from __future__ import annotations

import logging

from varuna.diff.cycles import find_new_cycles, nontrivial_scc_pairs
from varuna.diff.scoring import (
    BONUS_POINTS,
    BOUNDARY_ENCAPSULATION_LEAK_POINTS,
    GOD_MODULE_GROWTH_POINTS,
    LAYER_INVERSION_CAP,
    LAYER_INVERSION_POINTS,
    NEW_C3_CYCLE_CAP,
    NEW_C3_CYCLE_POINTS,
    NEW_C4_CYCLE_CAP,
    NEW_C4_CYCLE_POINTS,
    UNWIRED_NEW_MODULE_CAP,
    UNWIRED_NEW_MODULE_POINTS,
)
from varuna.models.diff_schema import (
    AlignmentScoreItem,
    BoundaryDiff,
    ChangeStatus,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    ModuleDiff,
)
from varuna.models.graph_schema import AnalysisResult, NodeKind

logger = logging.getLogger(__name__)

EMBEDDED_RUNTIME_BOUNDARY_IDS: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}
# Upper bounds on how many witness cycles are reported (and marked) per changeset.
MAX_REPORTED_C3_CYCLES = 12
MAX_REPORTED_C4_CYCLES = 8
# Modularity Q signals only apply when both graphs have at least this many modules.
MODULARITY_MIN_NODES = 6
MODULARITY_DROP_THRESHOLD = -0.08
MODULARITY_IMPROVED_THRESHOLD = 0.03

C4EdgeLookup = dict[tuple[str, str], list[EdgeDiff]]
C3EdgeLookup = dict[tuple[str, str], ComponentEdgeDiff]


def build_edge_lookups(
    edge_diffs: list[EdgeDiff],
    component_edge_diffs: list[ComponentEdgeDiff],
) -> tuple[C4EdgeLookup, C3EdgeLookup]:
    c4_edge_lookup: C4EdgeLookup = {}
    for ed in edge_diffs:
        c4_edge_lookup.setdefault((ed.source, ed.target), []).append(ed)
    c3_edge_lookup: C3EdgeLookup = {(ced.source, ced.target): ced for ced in component_edge_diffs}
    return c4_edge_lookup, c3_edge_lookup


def score_new_c3_cycles(
    base_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    component_diffs: list[ComponentDiff],
    component_edge_diffs: list[ComponentEdgeDiff],
    c4_edge_lookup: C4EdgeLookup,
    c3_edge_lookup: C3EdgeLookup,
    ledger: list[AlignmentScoreItem],
) -> list[list[str]]:
    """Detect new inter-component cycles, mark their C3/C4 edges, and append `NEW_C3_CYCLE` items."""
    base_c3_pairs = nontrivial_scc_pairs(
        [(c.id, dst) for c in base_result.components for dst in c.outbound_component_deps]
    )
    head_to_base_comp: dict[str, str] = {
        cd.id: (cd.base_id or cd.id) for cd in component_diffs if cd.status != ChangeStatus.REMOVED
    }
    head_c3_edges = [
        (ced.source, ced.target)
        for ced in component_edge_diffs
        if ced.status != ChangeStatus.REMOVED
    ]
    new_c3_cycles = find_new_cycles(
        head_c3_edges,
        base_c3_pairs,
        max_cycles=MAX_REPORTED_C3_CYCLES,
        head_to_base_id=head_to_base_comp,
    )

    c3_cycle_deduction = 0.0
    for cyc in new_c3_cycles:
        for idx in range(len(cyc)):
            u = cyc[idx]
            v = cyc[(idx + 1) % len(cyc)]
            if (u, v) in c3_edge_lookup:
                c3_edge_lookup[(u, v)].is_cycle_edge = True
                _append_unique(c3_edge_lookup[(u, v)].violation_reasons, "New C3 component cycle")
            _mark_underlying_c4_edges_cycle(u, v, module_diffs, c4_edge_lookup)

        if c3_cycle_deduction > NEW_C3_CYCLE_CAP:
            pts = NEW_C3_CYCLE_POINTS
            c3_cycle_deduction += pts
            chain_str = " -> ".join([*cyc, cyc[0]])
            ledger.append(
                AlignmentScoreItem(
                    rule_id="NEW_C3_CYCLE",
                    severity="CRITICAL",
                    points_delta=pts,
                    title="New C3 Component Dependency Cycle",
                    description=f"Changeset introduces a macro-architectural cycle across containers: `{chain_str}`.",
                    source=cyc[0],
                    target=cyc[-1],
                    remediation=(
                        f"Break the `{cyc[-1]} -> {cyc[0]}` back-edge by extracting shared contracts/DTOs "
                        "into a foundational models/interfaces package or inverting via callbacks/events."
                    ),
                )
            )
    return new_c3_cycles


def score_new_c4_cycles(
    base_result: AnalysisResult,
    edge_diffs: list[EdgeDiff],
    c4_edge_lookup: C4EdgeLookup,
    ledger: list[AlignmentScoreItem],
) -> list[list[str]]:
    """Detect new module-level cycles, mark their edges, and append `NEW_C4_CYCLE` items."""
    base_c4_sccs = nontrivial_scc_pairs([(e.source, e.target) for e in base_result.edges])
    head_active_c4_edges = [
        (ed.source, ed.target) for ed in edge_diffs if ed.status != ChangeStatus.REMOVED
    ]
    new_c4_cycles = find_new_cycles(
        head_active_c4_edges, base_c4_sccs, max_cycles=MAX_REPORTED_C4_CYCLES
    )
    c4_cycle_deduction = 0.0
    for mod_cyc in new_c4_cycles:
        for idx in range(len(mod_cyc)):
            u = mod_cyc[idx]
            v = mod_cyc[(idx + 1) % len(mod_cyc)]
            for ed in c4_edge_lookup.get((u, v), []):
                ed.is_cycle_edge = True
                _append_unique(ed.violation_reasons, "New C4 module cycle")
        if c4_cycle_deduction > NEW_C4_CYCLE_CAP:
            pts = NEW_C4_CYCLE_POINTS
            c4_cycle_deduction += pts
            chain_str = " -> ".join([*mod_cyc, mod_cyc[0]])
            ledger.append(
                AlignmentScoreItem(
                    rule_id="NEW_C4_CYCLE",
                    severity="HIGH",
                    points_delta=pts,
                    title="New Module-Level Circular Import/Call",
                    description=f"Introduced circular module dependency: `{chain_str}`.",
                    source=mod_cyc[0],
                    target=mod_cyc[-1],
                    remediation=(
                        f"Move shared types/helpers imported by both `{mod_cyc[0]}` and `{mod_cyc[-1]}` "
                        "into a lower-level leaf module."
                    ),
                )
            )
    return new_c4_cycles


def score_layer_inversions(
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    c4_edge_lookup: C4EdgeLookup,
    c3_edge_lookup: C3EdgeLookup,
    ledger: list[AlignmentScoreItem],
) -> set[tuple[str, str]]:
    """
    Flag added edges that contaminate a utility sink or import upward into an entrypoint,
    append `SINK_CONTAMINATION` / `UPWARD_LAYER_INVERSION` items, and return the flagged pairs.
    """
    inversion_deduction = 0.0
    seen_inversion_pairs: set[tuple[str, str]] = set()
    for ed in edge_diffs:
        if ed.status != ChangeStatus.ADDED:
            continue
        if (ed.source, ed.target) in seen_inversion_pairs:
            continue

        src_md = module_diffs.get(ed.source)
        dst_md = module_diffs.get(ed.target)
        if not src_md or not dst_md:
            continue

        is_sink_contamination = src_md.is_utility_sink_before and not dst_md.is_utility_sink_after
        is_upward_entrypoint_import = (
            not src_md.is_entrypoint_before
            and not src_md.is_entrypoint_after
            and dst_md.is_entrypoint_after
            and dst_md.in_degree_before == 0
            and src_md.directory_namespace != dst_md.directory_namespace
        )
        if not (is_sink_contamination or is_upward_entrypoint_import):
            continue

        seen_inversion_pairs.add((ed.source, ed.target))
        for sibling_ed in c4_edge_lookup.get((ed.source, ed.target), []):
            sibling_ed.is_layer_inversion = True
            reason = (
                "Utility sink outbound dependency"
                if is_sink_contamination
                else "Upward import into entrypoint"
            )
            _append_unique(sibling_ed.violation_reasons, reason)

        comp_edge = _c3_pair_edge(src_md, dst_md, c3_edge_lookup)
        if comp_edge is not None:
            comp_edge.is_layer_inversion = True
            _append_unique(comp_edge.violation_reasons, "Layer inversion")

        if inversion_deduction > LAYER_INVERSION_CAP:
            pts = LAYER_INVERSION_POINTS
            inversion_deduction += pts
            ledger.append(_layer_inversion_item(ed, src_md, dst_md, is_sink_contamination, pts))
    return seen_inversion_pairs


def _layer_inversion_item(
    ed: EdgeDiff,
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    is_sink_contamination: bool,
    pts: float,
) -> AlignmentScoreItem:
    if is_sink_contamination:
        return AlignmentScoreItem(
            rule_id="SINK_CONTAMINATION",
            severity="CRITICAL",
            points_delta=pts,
            title="Foundational Utility Sink Contaminated",
            description=(
                f"Cross-cutting schema/utility sink `{ed.source}` added an outbound dependency "
                f"on `{ed.target}` ({', '.join(ed.symbols[:3]) or ed.kind.value}), breaking leaf-sink isolation."
            ),
            source=ed.source,
            target=ed.target,
            remediation=(
                f"Keep `{ed.source}` dependency-free: move orchestration or domain logic into "
                f"`{ed.target}` (or a service module) instead of importing upward from the sink."
            ),
        )
    return AlignmentScoreItem(
        rule_id="UPWARD_LAYER_INVERSION",
        severity="CRITICAL",
        points_delta=pts,
        title="Upward Dependency Into Entrypoint Layer",
        description=(
            f"Lower-level module `{ed.source}` (`{src_md.directory_namespace}`) imports entrypoint "
            f"module `{ed.target}` (`{dst_md.directory_namespace}`), inverting control flow."
        ),
        source=ed.source,
        target=ed.target,
        remediation=(
            f"Extract the shared symbol ({', '.join(ed.symbols[:3]) or 'helper'}) out of entrypoint "
            f"`{ed.target}` into `{src_md.directory_namespace}` or a shared configuration/models module."
        ),
    )


def score_boundary_leaks(
    boundary_diffs: dict[str, BoundaryDiff],
    ledger: list[AlignmentScoreItem],
) -> None:
    """Append `BOUNDARY_ENCAPSULATION_LEAK` when a previously single-owner boundary gains new callers."""
    for b_id, b_diff in boundary_diffs.items():
        if b_id in EMBEDDED_RUNTIME_BOUNDARY_IDS:
            continue
        if (
            len(b_diff.components_before) == 1
            and b_diff.newly_referencing_components
            and b_diff.kind in (NodeKind.EXTERNAL_SYSTEM, NodeKind.DATABASE, NodeKind.QUEUE)
        ):
            orig_comp = b_diff.components_before[0]
            leaked_comps = ", ".join(f"`{c}`" for c in b_diff.newly_referencing_components)
            ledger.append(
                AlignmentScoreItem(
                    rule_id="BOUNDARY_ENCAPSULATION_LEAK",
                    severity="MEDIUM",
                    points_delta=BOUNDARY_ENCAPSULATION_LEAK_POINTS,
                    title=f"External Boundary Sprawl: {b_diff.name}",
                    description=(
                        f"`{b_diff.name}` was previously encapsulated inside `{orig_comp}`, "
                        f"but is now directly accessed by {leaked_comps}."
                    ),
                    source=b_diff.newly_referencing_components[0],
                    target=b_id,
                    remediation=(
                        f"Route `{b_diff.name}` calls through `{orig_comp}` (gateway/adapter pattern) "
                        "rather than scattering direct SDK/client imports across multiple components."
                    ),
                )
            )


def record_new_drift_issues(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    louvain_advisory_smells: list[str],
    ledger: list[AlignmentScoreItem],
) -> None:
    """Record new Louvain drift issues as advisory smells; new fan-out hubs add `GOD_MODULE_GROWTH`."""
    base_drift_keys = {(d.kind, d.source_module) for d in base_result.drift_issues}
    for issue in head_result.drift_issues:
        if (issue.kind, issue.source_module) not in base_drift_keys:
            _append_unique(louvain_advisory_smells, f"{issue.kind}: {issue.description}")
            if issue.kind == "HIGH_FAN_OUT_HUB":
                ledger.append(
                    AlignmentScoreItem(
                        rule_id="GOD_MODULE_GROWTH",
                        severity="LOW",
                        points_delta=GOD_MODULE_GROWTH_POINTS,
                        title="New High Fan-Out Hub (God Module Risk)",
                        description=issue.description,
                        source=issue.source_module,
                        remediation=(
                            f"Split `{issue.source_module}` responsibilities or introduce facade/registry "
                            "indirection to reduce outbound coupling across namespaces."
                        ),
                    )
                )


def _has_modularity_signal(base_result: AnalysisResult, head_result: AnalysisResult) -> bool:
    return (
        len(head_result.nodes) >= MODULARITY_MIN_NODES
        and len(base_result.nodes) >= MODULARITY_MIN_NODES
    )


def record_modularity_drop(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    mod_delta: float,
    louvain_advisory_smells: list[str],
) -> None:
    if _has_modularity_signal(base_result, head_result) and mod_delta <= MODULARITY_DROP_THRESHOLD:
        _append_unique(
            louvain_advisory_smells,
            f"MODULARITY_DROP: Modularity Q shifted by {mod_delta:+.4f} ({base_result.modularity_score:.4f} -> {head_result.modularity_score:.4f}).",
        )


def score_unwired_modules(
    module_diffs: dict[str, ModuleDiff],
    ledger: list[AlignmentScoreItem],
) -> None:
    """Append `UNWIRED_NEW_MODULE` for added modules with zero inbound edges and no entrypoint."""
    unwired_deduction = 0.0
    for mid, md in sorted(module_diffs.items()):
        if (
            md.status == ChangeStatus.ADDED
            and md.in_degree_after == 0
            and not md.is_entrypoint_after
            and unwired_deduction > UNWIRED_NEW_MODULE_CAP
        ):
            pts = UNWIRED_NEW_MODULE_POINTS
            unwired_deduction += pts
            ledger.append(
                AlignmentScoreItem(
                    rule_id="UNWIRED_NEW_MODULE",
                    severity="LOW",
                    points_delta=pts,
                    title="Newly Added Module Is Unwired (Zero Inbound Edges)",
                    description=(
                        f"`{md.relative_path}` (`{mid}`) was added with `in_degree=0` and no route, CLI, or worker entrypoint."
                    ),
                    source=mid,
                    remediation=(
                        f"Wire `{mid}` into its caller/orchestrator/registry, decorate its public route/command, "
                        "or remove it if unused."
                    ),
                )
            )


def record_improvements(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    mod_delta: float,
    ledger: list[AlignmentScoreItem],
) -> None:
    """Append informational `DRIFT_RESOLVED` / `MODULARITY_IMPROVED` bonus items (0 points)."""
    base_drift_keys = {(d.kind, d.source_module) for d in base_result.drift_issues}
    head_drift_keys = {(d.kind, d.source_module) for d in head_result.drift_issues}
    resolved_drifts = base_drift_keys - head_drift_keys
    if resolved_drifts:
        ledger.append(
            AlignmentScoreItem(
                rule_id="DRIFT_RESOLVED",
                severity="BONUS",
                points_delta=BONUS_POINTS,
                title=f"Resolved {len(resolved_drifts)} Pre-Existing Drift Issue(s)",
                description=(
                    "Eliminated baseline drift in: "
                    + ", ".join(f"`{src}` ({kind})" for kind, src in sorted(resolved_drifts))
                ),
            )
        )
    if (
        _has_modularity_signal(base_result, head_result)
        and mod_delta >= MODULARITY_IMPROVED_THRESHOLD
    ):
        ledger.append(
            AlignmentScoreItem(
                rule_id="MODULARITY_IMPROVED",
                severity="BONUS",
                points_delta=BONUS_POINTS,
                title="Modularity Cohesion Improved",
                description=(
                    f"Newman-Girvan Modularity Q increased by `{mod_delta:+.4f}` "
                    f"(`{base_result.modularity_score:.4f}` -> `{head_result.modularity_score:.4f}`)."
                ),
            )
        )


def _c3_pair_edge(
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    c3_edge_lookup: C3EdgeLookup,
) -> ComponentEdgeDiff | None:
    """Return the head C3 edge between two modules' (distinct) components, if one exists."""
    if (
        src_md.component_after
        and dst_md.component_after
        and src_md.component_after != dst_md.component_after
    ):
        return c3_edge_lookup.get((src_md.component_after, dst_md.component_after))
    return None


def _mark_underlying_c4_edges_cycle(
    comp_u: str,
    comp_v: str,
    module_diffs: dict[str, ModuleDiff],
    c4_edge_lookup: C4EdgeLookup,
) -> None:
    for (src, dst), eds in c4_edge_lookup.items():
        s_md = module_diffs.get(src)
        d_md = module_diffs.get(dst)
        if s_md and d_md and s_md.component_after == comp_u and d_md.component_after == comp_v:
            for ed in eds:
                if ed.status != ChangeStatus.REMOVED:
                    ed.is_cycle_edge = True
                    _append_unique(
                        ed.violation_reasons, f"Participates in C3 cycle ({comp_u} <-> {comp_v})"
                    )


def _append_unique(items: list[str], value: str) -> None:
    if value not in items:
        items.append(value)
