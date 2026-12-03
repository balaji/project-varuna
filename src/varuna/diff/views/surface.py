"""Public surface diff items (routes, CLI/workers, contracts, external effects) and helpers."""

from __future__ import annotations

import networkx as nx

from varuna.diff.views.constants import EMBEDDED_RUNTIME_BOUNDARIES
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    ModuleDiff,
    SurfaceDiffItem,
)
from varuna.models.graph_schema import (
    AnalysisResult,
    CodeNode,
    EntrypointKind,
)

# Output caps (identical to the original inline literals).
MAX_GUARDS_PER_SYMBOL = 6
MAX_SIDE_EFFECTS = 4
DOWNSTREAM_EFFECT_HOPS = 2
MAX_CONTRACT_FIELDS_SHOWN = 3
MAX_NEW_REFERENCING_MODULES_SHOWN = 3

_SURFACE_ENTRYPOINT_KINDS = (EntrypointKind.CLI_COMMAND, EntrypointKind.BACKGROUND_WORKER)


def _compute_surface_changes(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    base_graph: nx.DiGraph,
    head_graph: nx.DiGraph,
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []
    decorator_outliers_by_mod = _decorator_outliers_by_module(diff_result)
    tainted_caller_counts = _tainted_caller_counts(diff_result)

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if md.change_classification == ChangeClassification.MECHANICAL:
            continue
        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)
        head_effects = _downstream_external_effects(head_result, head_graph, mid)
        base_effects = _downstream_external_effects(base_result, base_graph, mid)

        items.extend(
            _route_surface_items(
                mid, md, b_node, h_node, head_effects, base_effects, decorator_outliers_by_mod
            )
        )
        # CLI commands and background workers
        items.extend(_entrypoint_surface_items(mid, b_node, h_node, head_effects, base_effects))
        # Mutated CONTRACT_SCHEMA items
        items.extend(
            _contract_surface_items(mid, md, b_node, h_node, head_effects, tainted_caller_counts)
        )

    # External boundaries newly added or newly referenced
    items.extend(_boundary_surface_items(diff_result, base_result, head_result))
    return items


def _decorator_outliers_by_module(diff_result: ChangesetDiffResult) -> dict[str, list[str]]:
    decorator_outliers_by_mod: dict[str, list[str]] = {}
    for pv in diff_result.alignment.precedent_violations:
        if pv.outlier_kind == "PEER_DECORATOR_OUTLIER":
            decorator_outliers_by_mod.setdefault(pv.subject, []).append(pv.description)
            decorator_outliers_by_mod.setdefault(pv.source_namespace, []).append(pv.description)
    return decorator_outliers_by_mod


def _tainted_caller_counts(diff_result: ChangesetDiffResult) -> dict[tuple[str, str], int]:
    tainted_caller_counts: dict[tuple[str, str], int] = {}
    for ed in diff_result.edge_diffs:
        for contract in ed.tainted_contracts:
            key = (ed.target, contract)
            tainted_caller_counts[key] = tainted_caller_counts.get(key, 0) + 1
    return tainted_caller_counts


def _route_surface_items(
    mid: str,
    md: ModuleDiff,
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    head_effects: list[str],
    base_effects: list[str],
    decorator_outliers_by_mod: dict[str, list[str]],
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []
    b_routes = {f"{r.method} {r.path}": r for r in (b_node.routes if b_node else [])}
    h_routes = {f"{r.method} {r.path}": r for r in (h_node.routes if h_node else [])}

    for sig in sorted(set(b_routes.keys()) | set(h_routes.keys())):
        if sig in h_routes and sig not in b_routes:
            r = h_routes[sig]
            guards = _guards_for_symbol(h_node, r.handler_symbol)
            outlier_notes = (
                decorator_outliers_by_mod.get(sig) or decorator_outliers_by_mod.get(mid) or []
            )
            note_parts = [f"Handler `{r.handler_symbol}`"] if r.handler_symbol else []
            if outlier_notes:
                note_parts.append(outlier_notes[0])
            items.append(
                SurfaceDiffItem(
                    kind="HTTP_ROUTE",
                    status=ChangeStatus.ADDED,
                    module_id=mid,
                    symbol=sig,
                    guards_or_decorators=guards,
                    side_effects=head_effects,
                    notes="; ".join(note_parts),
                )
            )
        elif sig in b_routes and sig not in h_routes:
            r = b_routes[sig]
            items.append(
                SurfaceDiffItem(
                    kind="HTTP_ROUTE",
                    status=ChangeStatus.REMOVED,
                    module_id=mid,
                    symbol=sig,
                    guards_or_decorators=_guards_for_symbol(b_node, r.handler_symbol),
                    side_effects=base_effects,
                    notes=f"Removed handler `{r.handler_symbol}`" if r.handler_symbol else "",
                )
            )
        else:
            r_b = b_routes[sig]
            r_h = h_routes[sig]
            g_b = _guards_for_symbol(b_node, r_b.handler_symbol)
            g_h = _guards_for_symbol(h_node, r_h.handler_symbol)
            if g_b != g_h or head_effects != base_effects or md.status == ChangeStatus.MODIFIED:
                note = "Guards/decorators updated" if g_b != g_h else "Handler module modified"
                items.append(
                    SurfaceDiffItem(
                        kind="HTTP_ROUTE",
                        status=ChangeStatus.MODIFIED,
                        module_id=mid,
                        symbol=sig,
                        guards_or_decorators=g_h,
                        side_effects=head_effects,
                        notes=note,
                    )
                )
    return items


def _entrypoint_surface_items(
    mid: str,
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    head_effects: list[str],
    base_effects: list[str],
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []
    b_eps = {
        (ep.kind, ep.name): ep
        for ep in (b_node.entrypoints if b_node else [])
        if ep.kind in _SURFACE_ENTRYPOINT_KINDS
    }
    h_eps = {
        (ep.kind, ep.name): ep
        for ep in (h_node.entrypoints if h_node else [])
        if ep.kind in _SURFACE_ENTRYPOINT_KINDS
    }
    for ep_key in sorted(set(b_eps.keys()) | set(h_eps.keys()), key=lambda k: (k[0].value, k[1])):
        ep_kind, ep_name = ep_key
        surface_kind = (
            "CLI_COMMAND" if ep_kind == EntrypointKind.CLI_COMMAND else "BACKGROUND_WORKER"
        )
        if ep_key in h_eps and ep_key not in b_eps:
            ep = h_eps[ep_key]
            items.append(
                SurfaceDiffItem(
                    kind=surface_kind,
                    status=ChangeStatus.ADDED,
                    module_id=mid,
                    symbol=ep_name,
                    guards_or_decorators=_guards_for_symbol(h_node, ep_name),
                    side_effects=head_effects,
                    notes=ep.detail,
                )
            )
        elif ep_key in b_eps and ep_key not in h_eps:
            ep = b_eps[ep_key]
            items.append(
                SurfaceDiffItem(
                    kind=surface_kind,
                    status=ChangeStatus.REMOVED,
                    module_id=mid,
                    symbol=ep_name,
                    guards_or_decorators=_guards_for_symbol(b_node, ep_name),
                    side_effects=base_effects,
                    notes=ep.detail,
                )
            )
    return items


def _contract_surface_items(
    mid: str,
    md: ModuleDiff,
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    head_effects: list[str],
    tainted_caller_counts: dict[tuple[str, str], int],
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []
    contracts = list(md.mutated_contracts)
    if not contracts and b_node and h_node:
        for cls_name in sorted(set(b_node.class_fields.keys()) | set(h_node.class_fields.keys())):
            if b_node.class_fields.get(cls_name) != h_node.class_fields.get(cls_name):
                contracts.append(cls_name)

    seen_contracts: set[str] = set()
    for contract_sym in contracts:
        if contract_sym in seen_contracts:
            continue
        seen_contracts.add(contract_sym)
        if contract_sym in md.added_classes or contract_sym in md.added_functions:
            c_status = ChangeStatus.ADDED
        elif contract_sym in md.removed_classes or contract_sym in md.removed_functions:
            c_status = ChangeStatus.REMOVED
        else:
            c_status = ChangeStatus.MODIFIED

        field_note = _describe_contract_delta(b_node, h_node, contract_sym)
        tainted_n = tainted_caller_counts.get((mid, contract_sym), 0)
        if tainted_n:
            suffix = f"{tainted_n} caller edge(s) tainted"
            field_note = f"{field_note}; {suffix}" if field_note else suffix

        items.append(
            SurfaceDiffItem(
                kind="CONTRACT_SCHEMA",
                status=c_status,
                module_id=mid,
                symbol=contract_sym,
                guards_or_decorators=_guards_for_symbol(h_node or b_node, contract_sym),
                side_effects=head_effects,
                notes=field_note,
            )
        )
    return items


def _boundary_surface_items(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
) -> list[SurfaceDiffItem]:
    items: list[SurfaceDiffItem] = []
    for bid, b_diff in sorted(diff_result.boundary_diffs.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        hb = head_result.external_boundaries.get(bid)
        bb = base_result.external_boundaries.get(bid)
        if b_diff.status == ChangeStatus.ADDED and hb:
            ref_mod = hb.referenced_by_modules[0] if hb.referenced_by_modules else "external"
            items.append(
                SurfaceDiffItem(
                    kind="EXTERNAL_SIDE_EFFECT",
                    status=ChangeStatus.ADDED,
                    module_id=ref_mod,
                    symbol=b_diff.name,
                    side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                    notes=b_diff.description,
                )
            )
        elif b_diff.status == ChangeStatus.REMOVED and bb:
            ref_mod = bb.referenced_by_modules[0] if bb.referenced_by_modules else "external"
            items.append(
                SurfaceDiffItem(
                    kind="EXTERNAL_SIDE_EFFECT",
                    status=ChangeStatus.REMOVED,
                    module_id=ref_mod,
                    symbol=b_diff.name,
                    side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                    notes="External dependency removed",
                )
            )
        elif hb and bb:
            new_mods = sorted(set(hb.referenced_by_modules) - set(bb.referenced_by_modules))
            if new_mods or b_diff.newly_referencing_components:
                ref_mod = (
                    new_mods[0]
                    if new_mods
                    else (hb.referenced_by_modules[0] if hb.referenced_by_modules else "external")
                )
                comps_note = ", ".join(
                    b_diff.newly_referencing_components
                    or new_mods[:MAX_NEW_REFERENCING_MODULES_SHOWN]
                )
                items.append(
                    SurfaceDiffItem(
                        kind="EXTERNAL_SIDE_EFFECT",
                        status=ChangeStatus.MODIFIED,
                        module_id=ref_mod,
                        symbol=b_diff.name,
                        side_effects=[f"{b_diff.name} ({b_diff.technology})"],
                        notes=f"Newly referenced by `{comps_note}`",
                    )
                )
    return items


def _guards_for_symbol(node: CodeNode | None, symbol: str) -> list[str]:
    if node is None:
        return []
    guards: list[str] = []
    if symbol and symbol in node.symbol_decorators:
        guards.extend(node.symbol_decorators[symbol])
    elif not symbol:
        for decs in node.symbol_decorators.values():
            for d in decs:
                if d not in guards:
                    guards.append(d)
    for di in node.di_dependencies:
        tag = f"Depends({di})" if not di.startswith(("Depends(", "@")) else di
        if tag not in guards:
            guards.append(tag)
    return guards[:MAX_GUARDS_PER_SYMBOL]


def _downstream_external_effects(
    result: AnalysisResult,
    graph: nx.DiGraph,
    mod_id: str,
) -> list[str]:
    reachable = {mod_id}
    if mod_id in graph:
        frontier = {mod_id}
        for _ in range(DOWNSTREAM_EFFECT_HOPS):
            nxt: set[str] = set()
            for cur in frontier:
                if cur in graph:
                    nxt.update(graph.successors(cur))
            nxt -= reachable
            reachable |= nxt
            frontier = nxt

    effects: list[str] = []
    for bid, b in sorted(result.external_boundaries.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if reachable & set(b.referenced_by_modules):
            label = f"{b.name} ({b.technology})" if b.technology else b.name
            if label not in effects:
                effects.append(label)
    return effects[:MAX_SIDE_EFFECTS]


def _describe_contract_delta(
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    contract_sym: str,
) -> str:
    b_fields = set(b_node.class_fields.get(contract_sym, [])) if b_node else set()
    h_fields = set(h_node.class_fields.get(contract_sym, [])) if h_node else set()
    added_f = sorted(h_fields - b_fields)
    removed_f = sorted(b_fields - h_fields)
    parts: list[str] = []
    if added_f:
        parts.append(f"+fields: {', '.join(added_f[:MAX_CONTRACT_FIELDS_SHOWN])}")
    if removed_f:
        parts.append(f"-fields: {', '.join(removed_f[:MAX_CONTRACT_FIELDS_SHOWN])}")
    return "; ".join(parts)
