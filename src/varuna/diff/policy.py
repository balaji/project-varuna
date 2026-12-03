"""Optional `.varuna.yaml` policy loading and rule evaluation (layers, forbidden dependencies, allowed external callers, max fan-out)."""

from __future__ import annotations

import fnmatch
import logging
from pathlib import Path

import yaml

from varuna.diff.alignment_rules import C3EdgeLookup, _append_unique, _c3_pair_edge
from varuna.diff.scoring import (
    MAX_FAN_OUT_EXCEEDED_POINTS,
    POLICY_FORBIDDEN_DEPENDENCY_POINTS,
    POLICY_LAYER_VIOLATION_POINTS,
    POLICY_UNAUTHORIZED_EXTERNAL_CALLER_POINTS,
)
from varuna.models.diff_schema import (
    AlignmentScoreItem,
    ChangeStatus,
    EdgeDiff,
    ForbiddenDependencyRule,
    ModuleDiff,
    VarunaPolicy,
)
from varuna.models.graph_schema import AnalysisResult

logger = logging.getLogger(__name__)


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


def _evaluate_policy_rules(
    policy: VarunaPolicy,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    c3_edge_lookup: C3EdgeLookup,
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

        _check_layer_order(
            ed, src_md, dst_md, ns_to_layer, c3_edge_lookup, seen_policy_hits, ledger
        )
        for rule in policy.forbid_dependencies:
            _check_forbidden_dependency(
                rule, ed, src_md, dst_md, c3_edge_lookup, seen_policy_hits, ledger
            )

    _check_allowed_external_callers(policy, head_result, module_diffs, ledger)


def _check_layer_order(
    ed: EdgeDiff,
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    ns_to_layer: dict[str, tuple[int, str]],
    c3_edge_lookup: C3EdgeLookup,
    seen_policy_hits: set[tuple[str, str, str]],
    ledger: list[AlignmentScoreItem],
) -> None:
    src_ns = src_md.directory_namespace.lower()
    dst_ns = dst_md.directory_namespace.lower()
    if src_ns not in ns_to_layer or dst_ns not in ns_to_layer:
        return
    src_idx, src_layer = ns_to_layer[src_ns]
    dst_idx, dst_layer = ns_to_layer[dst_ns]
    if src_idx <= dst_idx:
        return

    hit_key = ("POLICY_LAYER", ed.source, ed.target)
    ed.is_policy_violation = True
    ed.is_layer_inversion = True
    _append_unique(ed.violation_reasons, f"Policy layer violation ({src_layer} -> {dst_layer})")
    _flag_c3_policy_violation(
        src_md, dst_md, c3_edge_lookup, f"Layer violation: {src_layer} -> {dst_layer}"
    )
    if hit_key in seen_policy_hits:
        return
    seen_policy_hits.add(hit_key)
    ledger.append(
        AlignmentScoreItem(
            rule_id="POLICY_LAYER_VIOLATION",
            severity="CRITICAL",
            points_delta=POLICY_LAYER_VIOLATION_POINTS,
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


def _check_forbidden_dependency(
    rule: ForbiddenDependencyRule,
    ed: EdgeDiff,
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    c3_edge_lookup: C3EdgeLookup,
    seen_policy_hits: set[tuple[str, str, str]],
    ledger: list[AlignmentScoreItem],
) -> None:
    src_ns = src_md.directory_namespace.lower()
    dst_ns = dst_md.directory_namespace.lower()
    if not (
        _matches_policy_target(rule.from_namespace, src_ns, ed.source)
        and _matches_policy_target(rule.to_namespace, dst_ns, ed.target)
    ):
        return
    if src_ns == dst_ns and rule.to_namespace == "*":
        return

    hit_key = (f"FORBID:{rule.from_namespace}->{rule.to_namespace}", ed.source, ed.target)
    ed.is_policy_violation = True
    _append_unique(ed.violation_reasons, rule.reason or "Forbidden by .varuna.yaml")
    _flag_c3_policy_violation(
        src_md, dst_md, c3_edge_lookup, rule.reason or "Policy forbidden edge"
    )
    if hit_key in seen_policy_hits:
        return
    seen_policy_hits.add(hit_key)
    sev = (
        rule.severity.upper()
        if rule.severity.upper() in POLICY_FORBIDDEN_DEPENDENCY_POINTS
        else "CRITICAL"
    )
    reason_suffix = f" Reason: {rule.reason}" if rule.reason else ""
    ledger.append(
        AlignmentScoreItem(
            rule_id="POLICY_FORBIDDEN_DEPENDENCY",
            severity=sev,
            points_delta=POLICY_FORBIDDEN_DEPENDENCY_POINTS[sev],
            title=f"Forbidden Dependency (`{rule.from_namespace}` -> `{rule.to_namespace}`)",
            description=f"`{ed.source}` depends on `{ed.target}`.{reason_suffix}",
            source=ed.source,
            target=ed.target,
            remediation=rule.reason
            or f"Remove dependency from `{ed.source}` to `{ed.target}` per `.varuna.yaml`.",
        )
    )


def _check_allowed_external_callers(
    policy: VarunaPolicy,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    ledger: list[AlignmentScoreItem],
) -> None:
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
                        points_delta=POLICY_UNAUTHORIZED_EXTERNAL_CALLER_POINTS,
                        title=f"Unauthorized External Boundary Access (`{boundary.name}`)",
                        description=(
                            f"`{mod_id}` (`{md.directory_namespace}`) directly uses `{boundary.name}`, "
                            f"which `.varuna.yaml` restricts to `{', '.join(allowed_namespaces) or '(no namespaces)'}`."
                        ),
                        source=mod_id,
                        target=boundary_id,
                        remediation=(
                            f"Delegate `{boundary.name}` access through `{allowed_namespaces[0]}`."
                            if allowed_namespaces
                            else f"Remove direct use of `{boundary.name}`; `.varuna.yaml` allows no callers."
                        ),
                    )
                )


def evaluate_policy_fan_out(
    policy: VarunaPolicy,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    ledger: list[AlignmentScoreItem],
) -> None:
    """Append `MAX_FAN_OUT_EXCEEDED` for touched modules that newly cross the policy fan-out limit."""
    limit = policy.thresholds.max_module_fan_out
    for mid, md in module_diffs.items():
        if md.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED):
            head_node = head_result.nodes.get(mid)
            if (
                head_node
                and not head_node.is_utility_sink
                and not head_node.is_topological_entrypoint
                and md.out_degree_after > limit
                and md.out_degree_before <= limit
            ):
                ledger.append(
                    AlignmentScoreItem(
                        rule_id="MAX_FAN_OUT_EXCEEDED",
                        severity="MEDIUM",
                        points_delta=MAX_FAN_OUT_EXCEEDED_POINTS,
                        title="Module Exceeded Policy Max Fan-Out",
                        description=(
                            f"`{mid}` outbound dependencies grew from {md.out_degree_before} to "
                            f"{md.out_degree_after} (policy limit: {limit})."
                        ),
                        source=mid,
                        remediation=f"Decompose `{mid}` so outbound dependencies stay <= {limit}.",
                    )
                )


def _matches_policy_target(pattern: str, namespace: str, module_id: str) -> bool:
    pat = pattern.strip().lower()
    return fnmatch.fnmatch(namespace.lower(), pat) or fnmatch.fnmatch(module_id.lower(), pat)


def _flag_c3_policy_violation(
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    c3_edge_lookup: C3EdgeLookup,
    reason: str,
) -> None:
    comp_edge = _c3_pair_edge(src_md, dst_md, c3_edge_lookup)
    if comp_edge is not None:
        comp_edge.is_policy_violation = True
        _append_unique(comp_edge.violation_reasons, reason)
