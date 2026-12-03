"""Mechanical-edit collapsing and 0/1/2-hop blast-radius scoping over base and head graphs."""

from __future__ import annotations

import logging

import networkx as nx

from varuna.models.diff_schema import (
    AlignmentReport,
    ChangeClassification,
    ChangeStatus,
    EdgeDiff,
    ModuleDiff,
)

logger = logging.getLogger(__name__)


def _collapse_mechanical_modules(
    alignment: AlignmentReport,
    edge_diffs: list[EdgeDiff],
    changed_module_ids: list[str],
    module_diffs: dict[str, ModuleDiff],
) -> list[str]:
    """Identify collapsed mechanical modules (excluding any module with alignment/edge violations)."""
    violating_modules: set[str] = {
        item.source for item in alignment.ledger if item.points_delta < 0 and item.source
    }
    for ed in edge_diffs:
        if (
            ed.is_cycle_edge
            or ed.is_layer_inversion
            or ed.is_policy_violation
            or ed.is_cross_boundary_drift
        ):
            violating_modules.add(ed.source)
            violating_modules.add(ed.target)

    return sorted(
        mid
        for mid in changed_module_ids
        if module_diffs[mid].change_classification == ChangeClassification.MECHANICAL
        and mid not in violating_modules
    )


def _compute_blast_radius_sets(
    changed_module_ids: list[str],
    collapsed_mechanical_set: set[str],
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
    module_diffs: dict[str, ModuleDiff],
) -> tuple[list[str], list[str], list[str]]:
    hop0 = {mid for mid in changed_module_ids if mid not in collapsed_mechanical_set}
    callers_1: set[str] = set()
    callees_1: set[str] = set()

    for mid in hop0:
        if mid in head_graph:
            callers_1.update(head_graph.predecessors(mid))
            callees_1.update(head_graph.successors(mid))
        if mid in base_graph:
            callers_1.update(base_graph.predecessors(mid))
            callees_1.update(base_graph.successors(mid))

    callers_1 -= hop0 | collapsed_mechanical_set
    callees_1 -= hop0 | collapsed_mechanical_set

    # Tag direct 1-hop neighbors on ModuleDiff (callers take priority over callees if bidirectional)
    for cid in callers_1:
        if cid in module_diffs and module_diffs[cid].status == ChangeStatus.UNCHANGED:
            module_diffs[cid].status = ChangeStatus.BLAST_CALLER
    for cid in callees_1 - callers_1:
        if cid in module_diffs and module_diffs[cid].status == ChangeStatus.UNCHANGED:
            module_diffs[cid].status = ChangeStatus.BLAST_CALLEE

    hop1 = hop0 | callers_1 | callees_1
    hop2 = set(hop1)
    for mid in list(hop1):
        if mid in head_graph:
            hop2.update(head_graph.predecessors(mid))
            hop2.update(head_graph.successors(mid))
        if mid in base_graph:
            hop2.update(base_graph.predecessors(mid))
            hop2.update(base_graph.successors(mid))
    hop2 -= collapsed_mechanical_set

    return sorted(hop0), sorted(hop1), sorted(hop2)
