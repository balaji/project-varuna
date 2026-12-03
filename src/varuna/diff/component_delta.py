"""Structural C3 container anchoring and component-level before/after deltas."""

from __future__ import annotations

import logging

from varuna.models.diff_schema import ChangeStatus, ComponentDiff, ModuleDiff
from varuna.models.graph_schema import AnalysisResult, C3Component

logger = logging.getLogger(__name__)


def _anchor_c3_components(
    base_comps: list[C3Component],
    head_comps: list[C3Component],
) -> tuple[dict[str, str], dict[str, str]]:
    """Anchor deterministic `comp_<ns>` structural containers 1-to-1 by ID and namespace."""
    head_to_base: dict[str, str] = {}
    base_to_head: dict[str, str] = {}
    base_by_id = {b.id: b for b in base_comps}

    for h_comp in head_comps:
        if h_comp.id in base_by_id:
            head_to_base[h_comp.id] = h_comp.id
            base_to_head[h_comp.id] = h_comp.id

    # Fallback namespace match if sanitized IDs ever differed
    for h_comp in head_comps:
        if h_comp.id in head_to_base:
            continue
        for b_comp in base_comps:
            if b_comp.id in base_to_head:
                continue
            if h_comp.dominant_namespace and h_comp.dominant_namespace == b_comp.dominant_namespace:
                head_to_base[h_comp.id] = b_comp.id
                base_to_head[b_comp.id] = h_comp.id
                break

    return head_to_base, base_to_head


def _compute_component_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    head_to_base_comp: dict[str, str],
    base_to_head_comp: dict[str, str],
    module_diffs: dict[str, ModuleDiff],
) -> list[ComponentDiff]:
    base_by_id = {c.id: c for c in base_result.components}
    comp_diffs: list[ComponentDiff] = []

    for h_comp in head_result.components:
        b_id = head_to_base_comp.get(h_comp.id)
        b_comp = base_by_id.get(b_id) if b_id else None
        comp_diffs.append(_head_component_diff(h_comp, b_id, b_comp, module_diffs))

    for b_comp in base_result.components:
        if b_comp.id not in base_to_head_comp:
            comp_diffs.append(_removed_component_diff(b_comp))

    return comp_diffs


def _head_component_diff(
    h_comp: C3Component,
    b_id: str | None,
    b_comp: C3Component | None,
    module_diffs: dict[str, ModuleDiff],
) -> ComponentDiff:
    mods_before = list(b_comp.node_ids) if b_comp else []
    mods_after = list(h_comp.node_ids)
    b_set = set(mods_before)
    h_set = set(mods_after)

    added_mods = [m for m in mods_after if module_diffs[m].status == ChangeStatus.ADDED]
    mod_mods = [m for m in mods_after if module_diffs[m].status == ChangeStatus.MODIFIED]
    removed_mods = [
        m
        for m in mods_before
        if m in module_diffs and module_diffs[m].status == ChangeStatus.REMOVED
    ]
    migrated_in = [
        m
        for m in sorted(h_set - b_set)
        if m in module_diffs and module_diffs[m].status != ChangeStatus.ADDED and b_comp is not None
    ]
    migrated_out = [
        m
        for m in sorted(b_set - h_set)
        if m in module_diffs and module_diffs[m].status != ChangeStatus.REMOVED
    ]

    if b_comp is None:
        status = ChangeStatus.ADDED
    elif added_mods or mod_mods or removed_mods or migrated_in or migrated_out:
        status = ChangeStatus.MODIFIED
    else:
        status = ChangeStatus.UNCHANGED

    b_bounds = set(b_comp.external_boundary_ids) if b_comp else set()
    h_bounds = set(h_comp.external_boundary_ids)
    is_sink_comp = bool(
        mods_after
        and all(module_diffs[m].is_utility_sink_after for m in mods_after if m in module_diffs)
    )

    coh_before = b_comp.internal_cohesion if b_comp else 0.0
    coh_after = h_comp.internal_cohesion

    return ComponentDiff(
        id=h_comp.id,
        base_id=b_id,
        name=h_comp.name,
        technology=h_comp.technology,
        description=h_comp.description,
        dominant_namespace=h_comp.dominant_namespace,
        status=status,
        is_structural_container=True,
        is_entrypoint_component=h_comp.is_entrypoint_component,
        is_utility_sink_component=is_sink_comp,
        modules_before=mods_before,
        modules_after=mods_after,
        added_modules=added_mods,
        modified_modules=mod_mods,
        removed_modules=removed_mods,
        migrated_in_modules=migrated_in,
        migrated_out_modules=migrated_out,
        cohesion_before=coh_before,
        cohesion_after=coh_after,
        cohesion_delta=round(coh_after - coh_before, 3),
        external_boundary_ids=list(h_comp.external_boundary_ids),
        added_boundary_ids=sorted(h_bounds - b_bounds),
    )


def _removed_component_diff(b_comp: C3Component) -> ComponentDiff:
    return ComponentDiff(
        id=b_comp.id,
        base_id=b_comp.id,
        name=b_comp.name,
        technology=b_comp.technology,
        description=b_comp.description,
        dominant_namespace=b_comp.dominant_namespace,
        status=ChangeStatus.REMOVED,
        is_structural_container=True,
        is_entrypoint_component=b_comp.is_entrypoint_component,
        modules_before=list(b_comp.node_ids),
        removed_modules=list(b_comp.node_ids),
        cohesion_before=b_comp.internal_cohesion,
        cohesion_after=0.0,
        cohesion_delta=round(-b_comp.internal_cohesion, 3),
        external_boundary_ids=list(b_comp.external_boundary_ids),
    )
