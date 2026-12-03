"""Deterministic 0-100 architectural alignment engine, baseline precedent mining, and optional `.varuna.yaml` policy evaluator."""

from __future__ import annotations

import fnmatch
import logging
from collections import Counter
from pathlib import Path

import networkx as nx
import yaml

from varuna.models.diff_schema import (
    AlignmentReport,
    AlignmentScoreItem,
    AlignmentVerdict,
    BoundaryDiff,
    ChangeStatus,
    ComponentDiff,
    ComponentEdgeDiff,
    EdgeDiff,
    FitnessGateStatus,
    ModuleDiff,
    PrecedentViolation,
    VarunaPolicy,
)
from varuna.models.graph_schema import AnalysisResult, CodeNode, NodeKind, RouteEndpoint

logger = logging.getLogger(__name__)

EMBEDDED_RUNTIME_BOUNDARY_IDS: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}
NON_GUARD_DECORATORS: set[str] = {
    "staticmethod",
    "classmethod",
    "property",
    "dataclass",
    "dataclasses.dataclass",
    "lru_cache",
    "functools.lru_cache",
    "cache",
    "abstractmethod",
    "abc.abstractmethod",
    "overload",
    "typing.overload",
}
ADAPTER_MODULE_SUFFIXES: tuple[str, ...] = (
    "_repo",
    "_repository",
    "_dao",
    "_store",
    "_gateway",
    "_adapter",
)
CRITICAL_GATE_RULE_IDS: set[str] = {
    "NEW_C3_CYCLE",
    "NEW_C4_CYCLE",
    "POLICY_LAYER_VIOLATION",
    "POLICY_FORBIDDEN_DEPENDENCY",
    "SINK_CONTAMINATION",
    "UPWARD_LAYER_INVERSION",
}


def load_varuna_policy(
    repo_root: Path,
    explicit_policy_path: Path | None = None,
) -> tuple[VarunaPolicy, str, bool]:
    """Load `.varuna.yaml` / `.varuna.yml` if present; otherwise return default zero-config thresholds."""
    candidates: list[Path] = []
    if explicit_policy_path:
        candidates.append(explicit_policy_path)
    else:
        candidates.extend([repo_root / ".varuna.yaml", repo_root / ".varuna.yml"])

    for path in candidates:
        if path.is_file():
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace")) or {}
                if isinstance(raw, dict):
                    policy = VarunaPolicy.model_validate(raw)
                    rel = (
                        path.relative_to(repo_root).as_posix()
                        if path.is_relative_to(repo_root)
                        else str(path)
                    )
                    logger.info("Loaded architectural policy from %s", rel)
                    return policy, rel, True
            except Exception as exc:
                logger.warning("Failed to parse policy file %s (%s); using defaults.", path, exc)

    return VarunaPolicy(), "", False


def evaluate_architectural_alignment(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    component_diffs: list[ComponentDiff],
    component_edge_diffs: list[ComponentEdgeDiff],
    boundary_diffs: dict[str, BoundaryDiff],
    policy: VarunaPolicy,
    policy_path: str = "",
    policy_loaded: bool = False,
) -> AlignmentReport:
    """
    Compute a 100% deterministic 0-100 alignment score, verdict (`ALIGNED`, `DRIFTING`, `DEVIATED`),
    `FitnessGateStatus`, and zero-config statistical `PrecedentViolation`s by auditing structural
    invariants between `base` and `head` plus optional `.varuna.yaml` rules.
    """
    ledger: list[AlignmentScoreItem] = []
    precedent_violations: list[PrecedentViolation] = []
    louvain_advisory_smells: list[str] = []

    c4_edge_lookup: dict[tuple[str, str], list[EdgeDiff]] = {}
    for ed in edge_diffs:
        c4_edge_lookup.setdefault((ed.source, ed.target), []).append(ed)

    c3_edge_lookup: dict[tuple[str, str], ComponentEdgeDiff] = {
        (ced.source, ced.target): ced for ced in component_edge_diffs
    }

    # 1. Detect New C3 Inter-Component Cycles
    base_c3_cycles = _extract_canonical_cycles(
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
    raw_head_c3_cycles = _extract_canonical_cycles(head_c3_edges)

    new_c3_cycles: list[list[str]] = []
    c3_cycle_deduction = 0.0
    for cyc in raw_head_c3_cycles:
        mapped_cyc = _canonicalize_cycle([head_to_base_comp.get(cid, cid) for cid in cyc])
        if mapped_cyc not in base_c3_cycles:
            new_c3_cycles.append(list(cyc))
            for idx in range(len(cyc)):
                u = cyc[idx]
                v = cyc[(idx + 1) % len(cyc)]
                if (u, v) in c3_edge_lookup:
                    c3_edge_lookup[(u, v)].is_cycle_edge = True
                    _append_unique(
                        c3_edge_lookup[(u, v)].violation_reasons, "New C3 component cycle"
                    )
                _mark_underlying_c4_edges_cycle(u, v, module_diffs, c4_edge_lookup)

            if c3_cycle_deduction > -50.0:
                pts = -25.0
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

    # 2. Detect New C4 Module-Level Cycles
    base_c4_sccs = _nontrivial_scc_pairs([(e.source, e.target) for e in base_result.edges])
    head_active_c4_edges = [
        (ed.source, ed.target) for ed in edge_diffs if ed.status != ChangeStatus.REMOVED
    ]
    new_c4_cycles = _find_new_module_cycles(head_active_c4_edges, base_c4_sccs)
    c4_cycle_deduction = 0.0
    for mod_cyc in new_c4_cycles:
        for idx in range(len(mod_cyc)):
            u = mod_cyc[idx]
            v = mod_cyc[(idx + 1) % len(mod_cyc)]
            for ed in c4_edge_lookup.get((u, v), []):
                ed.is_cycle_edge = True
                _append_unique(ed.violation_reasons, "New C4 module cycle")
        if c4_cycle_deduction > -30.0:
            pts = -15.0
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

    # 3. Optional `.varuna.yaml` Policy Rules (Layers, Forbidden Dependencies, Allowed External Callers)
    if policy_loaded:
        _evaluate_policy_rules(
            policy=policy,
            head_result=head_result,
            module_diffs=module_diffs,
            edge_diffs=edge_diffs,
            c3_edge_lookup=c3_edge_lookup,
            ledger=ledger,
        )

    # 4. Zero-Config Sink Contamination & Upward Layer Inversion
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

        if is_sink_contamination or is_upward_entrypoint_import:
            seen_inversion_pairs.add((ed.source, ed.target))
            for sibling_ed in c4_edge_lookup.get((ed.source, ed.target), []):
                sibling_ed.is_layer_inversion = True
                reason = (
                    "Utility sink outbound dependency"
                    if is_sink_contamination
                    else "Upward import into entrypoint"
                )
                _append_unique(sibling_ed.violation_reasons, reason)

            if (
                src_md.component_after
                and dst_md.component_after
                and src_md.component_after != dst_md.component_after
            ):
                comp_pair = (src_md.component_after, dst_md.component_after)
                if comp_pair in c3_edge_lookup:
                    c3_edge_lookup[comp_pair].is_layer_inversion = True
                    _append_unique(c3_edge_lookup[comp_pair].violation_reasons, "Layer inversion")

            if inversion_deduction > -40.0:
                pts = -20.0
                inversion_deduction += pts
                if is_sink_contamination:
                    ledger.append(
                        AlignmentScoreItem(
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
                    )
                else:
                    ledger.append(
                        AlignmentScoreItem(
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
                    )

    # 5. Zero-Config Baseline Precedent & Peer Outlier Mining
    _mine_zero_precedent_edges(
        base_result=base_result,
        module_diffs=module_diffs,
        edge_diffs=edge_diffs,
        c4_edge_lookup=c4_edge_lookup,
        c3_edge_lookup=c3_edge_lookup,
        seen_inversion_pairs=seen_inversion_pairs,
        precedent_violations=precedent_violations,
        ledger=ledger,
    )
    _mine_peer_route_decorator_outliers(
        base_result=base_result,
        head_result=head_result,
        precedent_violations=precedent_violations,
        ledger=ledger,
    )

    # 6. External Boundary Encapsulation Leak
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
                    points_delta=-12.0,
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

    # 7. Record Louvain Drift Issues as Advisory Smells (non-destabilizing)
    base_drift_keys = {(d.kind, d.source_module) for d in base_result.drift_issues}
    for issue in head_result.drift_issues:
        if (issue.kind, issue.source_module) not in base_drift_keys:
            _append_unique(louvain_advisory_smells, f"{issue.kind}: {issue.description}")
            if issue.kind == "HIGH_FAN_OUT_HUB":
                ledger.append(
                    AlignmentScoreItem(
                        rule_id="GOD_MODULE_GROWTH",
                        severity="LOW",
                        points_delta=-8.0,
                        title="New High Fan-Out Hub (God Module Risk)",
                        description=issue.description,
                        source=issue.source_module,
                        remediation=(
                            f"Split `{issue.source_module}` responsibilities or introduce facade/registry "
                            "indirection to reduce outbound coupling across namespaces."
                        ),
                    )
                )

    # Enforce policy max_module_fan_out if configured
    if policy_loaded:
        for mid, md in module_diffs.items():
            if md.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED):
                head_node = head_result.nodes.get(mid)
                if (
                    head_node
                    and not head_node.is_utility_sink
                    and not head_node.is_topological_entrypoint
                    and md.out_degree_after > policy.thresholds.max_module_fan_out
                    and md.out_degree_before <= policy.thresholds.max_module_fan_out
                ):
                    ledger.append(
                        AlignmentScoreItem(
                            rule_id="MAX_FAN_OUT_EXCEEDED",
                            severity="MEDIUM",
                            points_delta=-8.0,
                            title="Module Exceeded Policy Max Fan-Out",
                            description=(
                                f"`{mid}` outbound dependencies grew from {md.out_degree_before} to "
                                f"{md.out_degree_after} (policy limit: {policy.thresholds.max_module_fan_out})."
                            ),
                            source=mid,
                            remediation=f"Decompose `{mid}` so outbound dependencies stay <= {policy.thresholds.max_module_fan_out}.",
                        )
                    )

    # 8. Modularity Q & Folder Alignment Metrics
    mod_delta = round(head_result.modularity_score - base_result.modularity_score, 4)
    align_delta = round(
        head_result.namespace_alignment_score - base_result.namespace_alignment_score, 4
    )
    if len(head_result.nodes) >= 6 and len(base_result.nodes) >= 6 and mod_delta <= -0.08:
        _append_unique(
            louvain_advisory_smells,
            f"MODULARITY_DROP: Modularity Q shifted by {mod_delta:+.4f} ({base_result.modularity_score:.4f} -> {head_result.modularity_score:.4f}).",
        )

    # 9. Unwired New Modules (Dead/Orphan Code Risk)
    unwired_deduction = 0.0
    for mid, md in sorted(module_diffs.items()):
        if (
            md.status == ChangeStatus.ADDED
            and md.in_degree_after == 0
            and not md.is_entrypoint_after
            and unwired_deduction > -15.0
        ):
            pts = -5.0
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

    # 10. Positive Architectural Improvements (Informational / Bonus)
    head_drift_keys = {(d.kind, d.source_module) for d in head_result.drift_issues}
    resolved_drifts = base_drift_keys - head_drift_keys
    if resolved_drifts:
        ledger.append(
            AlignmentScoreItem(
                rule_id="DRIFT_RESOLVED",
                severity="BONUS",
                points_delta=0.0,
                title=f"Resolved {len(resolved_drifts)} Pre-Existing Drift Issue(s)",
                description=(
                    "Eliminated baseline drift in: "
                    + ", ".join(f"`{src}` ({kind})" for kind, src in sorted(resolved_drifts))
                ),
            )
        )
    if len(head_result.nodes) >= 6 and len(base_result.nodes) >= 6 and mod_delta >= 0.03:
        ledger.append(
            AlignmentScoreItem(
                rule_id="MODULARITY_IMPROVED",
                severity="BONUS",
                points_delta=0.0,
                title="Modularity Cohesion Improved",
                description=(
                    f"Newman-Girvan Modularity Q increased by `{mod_delta:+.4f}` "
                    f"(`{base_result.modularity_score:.4f}` -> `{head_result.modularity_score:.4f}`)."
                ),
            )
        )

    raw_score = 100.0 + sum(item.points_delta for item in ledger if item.points_delta < 0)
    final_score = round(max(0.0, min(100.0, raw_score)), 1)

    has_critical = any(item.severity == "CRITICAL" for item in ledger)
    if has_critical or final_score < policy.thresholds.drifting_min_score:
        verdict = AlignmentVerdict.DEVIATED
    elif final_score < policy.thresholds.aligned_min_score or precedent_violations:
        verdict = AlignmentVerdict.DRIFTING
    else:
        verdict = AlignmentVerdict.ALIGNED

    has_critical_gate_rule = any(
        item.severity == "CRITICAL" or item.rule_id in CRITICAL_GATE_RULE_IDS for item in ledger
    )
    if verdict == AlignmentVerdict.DEVIATED or has_critical_gate_rule:
        fitness_gate = FitnessGateStatus.CRITICAL_VIOLATION
    elif verdict == AlignmentVerdict.DRIFTING or bool(precedent_violations):
        fitness_gate = FitnessGateStatus.NEW_DEVIATION
    else:
        fitness_gate = FitnessGateStatus.PASS

    return AlignmentReport(
        score=final_score,
        verdict=verdict,
        fitness_gate=fitness_gate,
        modularity_before=base_result.modularity_score,
        modularity_after=head_result.modularity_score,
        modularity_delta=mod_delta,
        folder_alignment_before=base_result.namespace_alignment_score,
        folder_alignment_after=head_result.namespace_alignment_score,
        folder_alignment_delta=align_delta,
        policy_loaded=policy_loaded,
        policy_path=policy_path,
        new_c3_cycles=new_c3_cycles,
        new_c4_cycles=new_c4_cycles,
        precedent_violations=precedent_violations,
        louvain_advisory_smells=louvain_advisory_smells,
        ledger=ledger,
    )


def _mine_zero_precedent_edges(
    base_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    c4_edge_lookup: dict[tuple[str, str], list[EdgeDiff]],
    c3_edge_lookup: dict[tuple[str, str], ComponentEdgeDiff],
    seen_inversion_pairs: set[tuple[str, str]],
    precedent_violations: list[PrecedentViolation],
    ledger: list[AlignmentScoreItem],
) -> None:
    """
    Mine `base_result` directional namespace matrix and mediated service-to-adapter topology:
    flag newly added layer-skipping shortcuts (`src_ns -> dst_ns` with 0 precedent in `base`
    where `src_ns` had >=2 outbound edges to an intermediate mediator calling `dst`, or
    Sink -> Entrypoint inversions) with zero `.varuna.yaml` configuration required.
    """
    base_ns_edge_counts: Counter[tuple[str, str]] = Counter()
    base_ns_to_mod_counts: Counter[tuple[str, str]] = Counter()
    base_mod_adj: dict[str, set[str]] = {}

    for be in base_result.edges:
        s_node = base_result.nodes.get(be.source)
        d_node = base_result.nodes.get(be.target)
        if not s_node or not d_node:
            continue
        base_mod_adj.setdefault(be.source, set()).add(be.target)
        base_ns_to_mod_counts[(s_node.directory_namespace, be.target)] += 1
        if s_node.directory_namespace != d_node.directory_namespace:
            base_ns_edge_counts[(s_node.directory_namespace, d_node.directory_namespace)] += 1

    base_adapter_modules: set[str] = set()
    for bid, b_ext in base_result.external_boundaries.items():
        if bid in EMBEDDED_RUNTIME_BOUNDARY_IDS:
            continue
        if b_ext.kind in (NodeKind.DATABASE, NodeKind.EXTERNAL_SYSTEM, NodeKind.QUEUE):
            base_adapter_modules.update(b_ext.referenced_by_modules)
    for mid, bn in base_result.nodes.items():
        if bn.name.lower().endswith(ADAPTER_MODULE_SUFFIXES):
            base_adapter_modules.add(mid)

    seen_precedent_pairs: set[tuple[str, str]] = set()
    deduction_cap = 0.0

    for ed in edge_diffs:
        if ed.status != ChangeStatus.ADDED:
            continue
        src_md = module_diffs.get(ed.source)
        dst_md = module_diffs.get(ed.target)
        if not src_md or not dst_md:
            continue
        src_ns = src_md.directory_namespace
        dst_ns = dst_md.directory_namespace
        if src_ns == dst_ns:
            continue
        if (ed.source, ed.target) in seen_precedent_pairs:
            continue

        ns_prec = base_ns_edge_counts.get((src_ns, dst_ns), 0)

        # Case A: Zero-precedent cross-namespace shortcut bypassing an intermediate namespace `mid_ns`
        mediating_ns = ""
        mediator_count = 0
        if ns_prec == 0:
            all_base_ns = sorted({n.directory_namespace for n in base_result.nodes.values()})
            for cand_mid_ns in all_base_ns:
                if cand_mid_ns in (src_ns, dst_ns):
                    continue
                c_src_mid = base_ns_edge_counts.get((src_ns, cand_mid_ns), 0)
                c_mid_dst = base_ns_edge_counts.get((cand_mid_ns, dst_ns), 0)
                if c_src_mid >= 2 and c_mid_dst >= 1:
                    mediating_ns = cand_mid_ns
                    mediator_count = c_src_mid
                    break

            # Also flag Sink -> Entrypoint zero-precedent upward shortcuts
            if not mediating_ns and (ed.source, ed.target) in seen_inversion_pairs:
                mediating_ns = "entrypoint_inversion"
                mediator_count = max(1, src_md.in_degree_before)

        # Case B: Cross-namespace shortcut directly into an existing repository/gateway adapter
        # when `src_ns` had 0 baseline edges to `ed.target` and >=2 baseline edges to a service calling `ed.target`
        mediating_mod = ""
        if (
            not mediating_ns
            and ed.target in base_result.nodes
            and ed.target in base_adapter_modules
            and base_ns_to_mod_counts.get((src_ns, ed.target), 0) == 0
        ):
            for cand_mod, callees in sorted(base_mod_adj.items()):
                if cand_mod in (ed.source, ed.target):
                    continue
                if ed.target in callees:
                    c_src_mod = base_ns_to_mod_counts.get((src_ns, cand_mod), 0)
                    if c_src_mod >= 2:
                        mediating_mod = cand_mod
                        mediator_count = c_src_mod
                        break

        if not mediating_ns and not mediating_mod:
            continue

        seen_precedent_pairs.add((ed.source, ed.target))
        if mediating_ns == "entrypoint_inversion":
            desc = (
                f"Zero-precedent upward dependency `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
                f"0 baseline `{src_ns} -> {dst_ns}` edges existed."
            )
            remed = f"Remove upward dependency from `{ed.source}` into `{ed.target}`."
        elif mediating_ns:
            desc = (
                f"Zero-precedent layer-skipping shortcut `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
                f"0 baseline `{src_ns} -> {dst_ns}` edges existed, whereas `{src_ns}` routed {mediator_count} "
                f"baseline dependency edge(s) through `{mediating_ns}`."
            )
            remed = f"Route `{ed.source}` through `{mediating_ns}` rather than coupling `{src_ns}` directly to `{dst_ns}`."
        else:
            desc = (
                f"Zero-precedent adapter shortcut `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
                f"`{src_ns}` had 0 baseline edges to `{ed.target}` and previously routed {mediator_count} "
                f"edge(s) via mediator `{mediating_mod}`."
            )
            remed = f"Call `{mediating_mod}` from `{ed.source}` instead of bypassing the service layer to `{ed.target}`."

        precedent_violations.append(
            PrecedentViolation(
                outlier_kind="ZERO_PRECEDENT_EDGE",
                source_namespace=src_ns,
                target_namespace=dst_ns,
                subject=f"{ed.source} -> {ed.target}",
                base_precedent_count=0,
                peer_total=mediator_count,
                description=desc,
                remediation=remed,
            )
        )

        for sibling_ed in c4_edge_lookup.get((ed.source, ed.target), []):
            sibling_ed.is_cross_boundary_drift = True
            sibling_ed.is_layer_inversion = True
            _append_unique(sibling_ed.violation_reasons, "Zero-precedent shortcut")

        if (
            src_md.component_after
            and dst_md.component_after
            and src_md.component_after != dst_md.component_after
        ):
            comp_pair = (src_md.component_after, dst_md.component_after)
            if comp_pair in c3_edge_lookup:
                c3_edge_lookup[comp_pair].is_layer_inversion = True
                _append_unique(
                    c3_edge_lookup[comp_pair].violation_reasons, "Zero-precedent shortcut"
                )

        if (ed.source, ed.target) not in seen_inversion_pairs and deduction_cap > -36.0:
            pts = -18.0
            deduction_cap += pts
            ledger.append(
                AlignmentScoreItem(
                    rule_id="ZERO_PRECEDENT_EDGE",
                    severity="HIGH",
                    points_delta=pts,
                    title=f"Zero-Precedent Architectural Shortcut (`{src_ns}` -> `{dst_ns}`)",
                    description=desc,
                    source=ed.source,
                    target=ed.target,
                    remediation=remed,
                )
            )


def _mine_peer_route_decorator_outliers(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    precedent_violations: list[PrecedentViolation],
    ledger: list[AlignmentScoreItem],
) -> None:
    """
    Mine baseline route guard/DI conventions per namespace: if >=2 existing routes in `base`
    share a guard decorator or `Depends(...)` symbol (>=80% prevalence in that namespace) and
    a newly added route in `head` omits it, record `PEER_DECORATOR_OUTLIER`.
    """
    base_routes_by_ns: dict[str, list[tuple[CodeNode, RouteEndpoint]]] = {}
    all_base_routes: list[tuple[CodeNode, RouteEndpoint]] = []
    for bn in base_result.nodes.values():
        for br in bn.routes:
            base_routes_by_ns.setdefault(bn.directory_namespace, []).append((bn, br))
            all_base_routes.append((bn, br))

    head_routes_by_ns: dict[str, list[tuple[CodeNode, RouteEndpoint]]] = {}
    for hn in head_result.nodes.values():
        for hr in hn.routes:
            head_routes_by_ns.setdefault(hn.directory_namespace, []).append((hn, hr))

    deduction_cap = 0.0

    for ns, h_routes in sorted(head_routes_by_ns.items()):
        peer_pool = base_routes_by_ns.get(ns, [])
        if len(peer_pool) < 2 and len(all_base_routes) >= 2:
            peer_pool = all_base_routes
        peer_total = len(peer_pool)
        if peer_total < 2:
            continue

        guard_counts: Counter[str] = Counter()
        for bn, br in peer_pool:
            for g in _extract_route_guards(bn, br):
                guard_counts[g] += 1

        dominant_guards = sorted(
            (g, cnt)
            for g, cnt in guard_counts.items()
            if cnt >= 2 and (cnt / float(peer_total)) >= 0.8
        )
        if not dominant_guards:
            continue

        base_keys_in_ns = {(br.method, br.path) for _, br in base_routes_by_ns.get(ns, [])}
        for hn, hr in h_routes:
            if (hr.method, hr.path) in base_keys_in_ns:
                continue
            hr_guards = _extract_route_guards(hn, hr)
            for guard_name, cnt in dominant_guards:
                if guard_name not in hr_guards:
                    subj = f"{hr.method} {hr.path}"
                    desc = (
                        f"New route `{subj}` (`{hn.id}`) omits guard/dependency `{guard_name}`, "
                        f"which is enforced on {cnt}/{peer_total} ({cnt / peer_total:.0%}) baseline peer routes."
                    )
                    remed = (
                        f"Apply `{guard_name}` to handler `{hr.handler_symbol or hn.name}` "
                        f"on `{subj}`, or explicitly isolate unauthenticated public routes."
                    )
                    precedent_violations.append(
                        PrecedentViolation(
                            outlier_kind="PEER_DECORATOR_OUTLIER",
                            source_namespace=ns,
                            target_namespace="",
                            subject=subj,
                            base_precedent_count=cnt,
                            peer_total=peer_total,
                            description=desc,
                            remediation=remed,
                        )
                    )
                    if deduction_cap > -32.0:
                        pts = -16.0
                        deduction_cap += pts
                        ledger.append(
                            AlignmentScoreItem(
                                rule_id="PEER_DECORATOR_OUTLIER",
                                severity="HIGH",
                                points_delta=pts,
                                title=f"Missing Peer Route Guard (`{guard_name}` on `{subj}`)",
                                description=desc,
                                source=hn.id,
                                target=subj,
                                remediation=remed,
                            )
                        )


def _extract_route_guards(node: CodeNode, route: RouteEndpoint) -> set[str]:
    guards: set[str] = set()
    raw_decs = node.symbol_decorators.get(route.handler_symbol, [])
    for d in raw_decs:
        if d in NON_GUARD_DECORATORS:
            continue
        # Normalize `Depends(foo)` -> `foo` so `@require_auth` and `Depends(require_auth)` match cleanly
        if d.startswith("Depends(") and d.endswith(")"):
            guards.add(d[8:-1].strip())
        else:
            guards.add(d)

    # Single-route modules with module/controller-level DI guards
    if len(node.routes) == 1:
        for di_sym in node.di_dependencies:
            guards.add(di_sym)
    return guards


def _evaluate_policy_rules(
    policy: VarunaPolicy,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    c3_edge_lookup: dict[tuple[str, str], ComponentEdgeDiff],
    ledger: list[AlignmentScoreItem],
) -> None:
    ns_to_layer: dict[str, tuple[int, str]] = {}
    for idx, layer in enumerate(policy.layers):
        for ns in layer.namespaces:
            ns_to_layer[ns.lower()] = (idx, layer.name)

    seen_policy_hits: set[tuple[str, str, str]] = set()

    for ed in edge_diffs:
        if ed.status == ChangeStatus.REMOVED:
            continue
        src_md = module_diffs.get(ed.source)
        dst_md = module_diffs.get(ed.target)
        if not src_md or not dst_md:
            continue

        is_touched_edge = ed.status == ChangeStatus.ADDED or src_md.status in (
            ChangeStatus.ADDED,
            ChangeStatus.MODIFIED,
        )
        if not is_touched_edge:
            continue

        src_ns = src_md.directory_namespace.lower()
        dst_ns = dst_md.directory_namespace.lower()

        if src_ns in ns_to_layer and dst_ns in ns_to_layer:
            src_idx, src_layer = ns_to_layer[src_ns]
            dst_idx, dst_layer = ns_to_layer[dst_ns]
            if src_idx > dst_idx:
                hit_key = ("POLICY_LAYER", ed.source, ed.target)
                ed.is_policy_violation = True
                ed.is_layer_inversion = True
                _append_unique(
                    ed.violation_reasons, f"Policy layer violation ({src_layer} -> {dst_layer})"
                )
                _flag_c3_policy_violation(
                    src_md, dst_md, c3_edge_lookup, f"Layer violation: {src_layer} -> {dst_layer}"
                )
                if hit_key not in seen_policy_hits:
                    seen_policy_hits.add(hit_key)
                    ledger.append(
                        AlignmentScoreItem(
                            rule_id="POLICY_LAYER_VIOLATION",
                            severity="CRITICAL",
                            points_delta=-25.0,
                            title=f"Policy Layer Violation (`{src_layer}` -> `{dst_layer}`)",
                            description=(
                                f"`{ed.source}` (layer `{src_layer}`) depends upward on `{ed.target}` "
                                f"(higher layer `{dst_layer}`), violating `.varuna.yaml` layer ordering."
                            ),
                            source=ed.source,
                            target=ed.target,
                            remediation=(
                                f"Invert the dependency so `{dst_layer}` calls `{src_layer}`, or extract shared "
                                "types to a lower foundation layer."
                            ),
                        )
                    )

        for rule in policy.forbid_dependencies:
            if _matches_policy_target(
                rule.from_namespace, src_ns, ed.source
            ) and _matches_policy_target(rule.to_namespace, dst_ns, ed.target):
                if src_ns == dst_ns and rule.to_namespace == "*":
                    continue
                hit_key = (
                    f"FORBID:{rule.from_namespace}->{rule.to_namespace}",
                    ed.source,
                    ed.target,
                )
                ed.is_policy_violation = True
                _append_unique(ed.violation_reasons, rule.reason or "Forbidden by .varuna.yaml")
                _flag_c3_policy_violation(
                    src_md, dst_md, c3_edge_lookup, rule.reason or "Policy forbidden edge"
                )
                if hit_key not in seen_policy_hits:
                    seen_policy_hits.add(hit_key)
                    sev = (
                        rule.severity.upper()
                        if rule.severity.upper() in ("CRITICAL", "HIGH", "MEDIUM")
                        else "CRITICAL"
                    )
                    pts = -25.0 if sev == "CRITICAL" else -15.0 if sev == "HIGH" else -10.0
                    reason_suffix = f" Reason: {rule.reason}" if rule.reason else ""
                    ledger.append(
                        AlignmentScoreItem(
                            rule_id="POLICY_FORBIDDEN_DEPENDENCY",
                            severity=sev,
                            points_delta=pts,
                            title=f"Forbidden Dependency (`{rule.from_namespace}` -> `{rule.to_namespace}`)",
                            description=f"`{ed.source}` depends on `{ed.target}`.{reason_suffix}",
                            source=ed.source,
                            target=ed.target,
                            remediation=rule.reason
                            or f"Remove dependency from `{ed.source}` to `{ed.target}` per `.varuna.yaml`.",
                        )
                    )

    for boundary_id, allowed_namespaces in policy.allowed_external_callers.items():
        boundary = head_result.external_boundaries.get(boundary_id)
        if not boundary:
            continue
        allowed_lower = {ns.lower() for ns in allowed_namespaces}
        for mod_id in boundary.referenced_by_modules:
            md = module_diffs.get(mod_id)
            if not md or md.status not in (ChangeStatus.ADDED, ChangeStatus.MODIFIED):
                continue
            if md.directory_namespace.lower() not in allowed_lower:
                ledger.append(
                    AlignmentScoreItem(
                        rule_id="POLICY_UNAUTHORIZED_EXTERNAL_CALLER",
                        severity="HIGH",
                        points_delta=-15.0,
                        title=f"Unauthorized External Boundary Access (`{boundary.name}`)",
                        description=(
                            f"`{mod_id}` (`{md.directory_namespace}`) directly uses `{boundary.name}`, "
                            f"which `.varuna.yaml` restricts to `{', '.join(allowed_namespaces)}`."
                        ),
                        source=mod_id,
                        target=boundary_id,
                        remediation=f"Delegate `{boundary.name}` access through `{allowed_namespaces[0]}`.",
                    )
                )


def _matches_policy_target(pattern: str, namespace: str, module_id: str) -> bool:
    pat = pattern.strip().lower()
    return fnmatch.fnmatch(namespace.lower(), pat) or fnmatch.fnmatch(module_id.lower(), pat)


def _flag_c3_policy_violation(
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    c3_edge_lookup: dict[tuple[str, str], ComponentEdgeDiff],
    reason: str,
) -> None:
    if (
        src_md.component_after
        and dst_md.component_after
        and src_md.component_after != dst_md.component_after
    ):
        pair = (src_md.component_after, dst_md.component_after)
        if pair in c3_edge_lookup:
            c3_edge_lookup[pair].is_policy_violation = True
            _append_unique(c3_edge_lookup[pair].violation_reasons, reason)


def _extract_canonical_cycles(
    edges: list[tuple[str, str]], max_cycles: int = 12
) -> set[tuple[str, ...]]:
    g = nx.DiGraph()
    g.add_edges_from((u, v) for u, v in edges if u != v)
    cycles: set[tuple[str, ...]] = set()
    for scc in nx.strongly_connected_components(g):
        if len(scc) < 2:
            continue
        sub = g.subgraph(scc)
        for cyc in nx.simple_cycles(sub):
            cycles.add(_canonicalize_cycle(list(cyc)))
            if len(cycles) >= max_cycles:
                return cycles
    return cycles


def _canonicalize_cycle(cyc: list[str]) -> tuple[str, ...]:
    if not cyc:
        return ()
    min_idx = min(range(len(cyc)), key=lambda i: cyc[i])
    return tuple(cyc[min_idx:] + cyc[:min_idx])


def _nontrivial_scc_pairs(edges: list[tuple[str, str]]) -> set[tuple[str, str]]:
    g = nx.DiGraph()
    g.add_edges_from((u, v) for u, v in edges if u != v)
    pairs: set[tuple[str, str]] = set()
    for scc in nx.strongly_connected_components(g):
        if len(scc) >= 2:
            for u in scc:
                for v in scc:
                    if u != v:
                        pairs.add((u, v))
    return pairs


def _find_new_module_cycles(
    head_edges: list[tuple[str, str]],
    base_scc_pairs: set[tuple[str, str]],
) -> list[list[str]]:
    g = nx.DiGraph()
    g.add_edges_from((u, v) for u, v in head_edges if u != v)
    found: list[list[str]] = []
    seen_canon: set[tuple[str, ...]] = set()
    for scc in sorted(nx.strongly_connected_components(g), key=lambda s: sorted(s)[0]):
        if len(scc) < 2:
            continue
        sub = g.subgraph(scc)
        for cyc in nx.simple_cycles(sub):
            if any(
                (cyc[i], cyc[(i + 1) % len(cyc)]) not in base_scc_pairs for i in range(len(cyc))
            ):
                canon = _canonicalize_cycle(list(cyc))
                if canon not in seen_canon:
                    seen_canon.add(canon)
                    found.append(list(canon))
                if len(found) >= 8:
                    return found
    return found


def _mark_underlying_c4_edges_cycle(
    comp_u: str,
    comp_v: str,
    module_diffs: dict[str, ModuleDiff],
    c4_edge_lookup: dict[tuple[str, str], list[EdgeDiff]],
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
