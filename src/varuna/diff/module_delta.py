"""Module-level before/after deltas, mechanical-edit detection, change classification, and contract tainting."""

from __future__ import annotations

import logging

from varuna.models.diff_schema import (
    ChangeClassification,
    ChangeStatus,
    EdgeDiff,
    EdgeSemantics,
    FileDiffRecord,
    ModuleDiff,
)
from varuna.models.graph_schema import AnalysisResult, CodeNode

logger = logging.getLogger(__name__)


def _compute_module_diffs(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    file_diff_by_path: dict[str, FileDiffRecord],
) -> tuple[dict[str, ModuleDiff], list[str]]:
    all_ids = sorted(set(base_result.nodes.keys()) | set(head_result.nodes.keys()))
    diffs: dict[str, ModuleDiff] = {}
    changed_ids: list[str] = []

    for mid in all_ids:
        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)
        primary = h_node if h_node is not None else b_node
        assert primary is not None
        f_rec = file_diff_by_path.get(primary.relative_path)

        status = _module_change_status(b_node, h_node, f_rec)
        if status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED, ChangeStatus.REMOVED):
            changed_ids.append(mid)

        diffs[mid] = _build_module_diff(mid, b_node, h_node, primary, f_rec, status)

    return diffs, changed_ids


def _module_change_status(
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    f_rec: FileDiffRecord | None,
) -> ChangeStatus:
    if b_node is None and h_node is not None:
        return ChangeStatus.ADDED
    if h_node is None and b_node is not None:
        return ChangeStatus.REMOVED
    assert b_node is not None and h_node is not None
    ast_changed = _has_ast_or_loc_change(b_node, h_node)
    git_touched = f_rec is not None
    return ChangeStatus.MODIFIED if (ast_changed or git_touched) else ChangeStatus.UNCHANGED


def _symbol_surface(
    node: CodeNode | None,
) -> tuple[set[str], set[str], set[str], set[str]]:
    """Return (classes, functions, `METHOD path` routes, non-topological entrypoint names)."""
    if node is None:
        return set(), set(), set(), set()
    return (
        set(node.classes),
        set(node.functions),
        {f"{r.method} {r.path}" for r in node.routes},
        {ep.name for ep in node.entrypoints if ep.kind.value != "topological_source"},
    )


def _build_module_diff(
    mid: str,
    b_node: CodeNode | None,
    h_node: CodeNode | None,
    primary: CodeNode,
    f_rec: FileDiffRecord | None,
    status: ChangeStatus,
) -> ModuleDiff:
    b_classes, b_fns, b_routes, b_eps = _symbol_surface(b_node)
    h_classes, h_fns, h_routes, h_eps = _symbol_surface(h_node)

    comp_before = b_node.community_id if b_node else None
    comp_after = h_node.community_id if h_node else None
    migrated = bool(
        b_node
        and h_node
        and comp_before
        and comp_after
        and comp_before != comp_after
        and b_node.directory_namespace != h_node.directory_namespace
    )

    loc_before = b_node.lines_of_code if b_node else 0
    loc_after = h_node.lines_of_code if h_node else 0

    return ModuleDiff(
        id=mid,
        name=primary.name,
        relative_path=primary.relative_path,
        language=primary.language,
        directory_namespace=primary.directory_namespace,
        status=status,
        component_before=comp_before,
        component_after=comp_after,
        community_migrated=migrated,
        lines_added=f_rec.lines_added if f_rec else max(0, loc_after - loc_before),
        lines_removed=f_rec.lines_removed if f_rec else max(0, loc_before - loc_after),
        loc_before=loc_before,
        loc_after=loc_after,
        loc_delta=loc_after - loc_before,
        in_degree_before=b_node.in_degree if b_node else 0,
        in_degree_after=h_node.in_degree if h_node else 0,
        out_degree_before=b_node.out_degree if b_node else 0,
        out_degree_after=h_node.out_degree if h_node else 0,
        pagerank_before=b_node.pagerank if b_node else 0.0,
        pagerank_after=h_node.pagerank if h_node else 0.0,
        is_utility_sink_before=b_node.is_utility_sink if b_node else False,
        is_utility_sink_after=h_node.is_utility_sink if h_node else False,
        is_entrypoint_before=bool(
            b_node and (b_node.is_topological_entrypoint or b_node.routes or b_node.entrypoints)
        ),
        is_entrypoint_after=bool(
            h_node and (h_node.is_topological_entrypoint or h_node.routes or h_node.entrypoints)
        ),
        added_classes=sorted(h_classes - b_classes),
        removed_classes=sorted(b_classes - h_classes),
        added_functions=sorted(h_fns - b_fns),
        removed_functions=sorted(b_fns - h_fns),
        added_routes=sorted(h_routes - b_routes),
        removed_routes=sorted(b_routes - h_routes),
        added_entrypoints=sorted(h_eps - b_eps),
        removed_entrypoints=sorted(b_eps - h_eps),
        stub_functions=sorted(h_node.stub_symbols) if h_node else [],
        docstring=(h_node.docstring if h_node else b_node.docstring if b_node else ""),
        patch_excerpt=f_rec.patch_excerpt if f_rec else "",
    )


def _has_ast_or_loc_change(b_node: CodeNode, h_node: CodeNode) -> bool:
    return (
        b_node.lines_of_code != h_node.lines_of_code
        or b_node.classes != h_node.classes
        or b_node.functions != h_node.functions
        or b_node.raw_imports != h_node.raw_imports
        or b_node.type_only_imports != h_node.type_only_imports
        or b_node.di_dependencies != h_node.di_dependencies
        or b_node.class_fields != h_node.class_fields
        or b_node.called_symbols != h_node.called_symbols
        or b_node.routes != h_node.routes
        or b_node.symbol_decorators != h_node.symbol_decorators
        or b_node.stub_symbols != h_node.stub_symbols
    )


def _runtime_imports_normalized(node: CodeNode) -> list[str]:
    ignored_prefixes = ("__future__", "typing.TYPE_CHECKING")
    return sorted(
        {
            imp
            for imp in node.raw_imports
            if imp and not any(imp == p or imp.startswith(p + ".") for p in ignored_prefixes)
        }
    )


def _is_mechanical_edit(b_node: CodeNode, h_node: CodeNode) -> bool:
    """
    Return True when a git-touched module preserves identical runtime surface:
    classes, functions, routes, entrypoints, runtime imports, DI, class_fields,
    decorators, stub status, and called_symbols.
    """
    b_routes = {(r.method, r.path, r.handler_symbol) for r in b_node.routes}
    h_routes = {(r.method, r.path, r.handler_symbol) for r in h_node.routes}
    b_eps = {(e.kind, e.name) for e in b_node.entrypoints if e.kind.value != "topological_source"}
    h_eps = {(e.kind, e.name) for e in h_node.entrypoints if e.kind.value != "topological_source"}

    return (
        set(b_node.classes) == set(h_node.classes)
        and set(b_node.functions) == set(h_node.functions)
        and b_routes == h_routes
        and b_eps == h_eps
        and _runtime_imports_normalized(b_node) == _runtime_imports_normalized(h_node)
        and set(b_node.di_dependencies) == set(h_node.di_dependencies)
        and b_node.class_fields == h_node.class_fields
        and b_node.called_symbols == h_node.called_symbols
        and b_node.symbol_decorators == h_node.symbol_decorators
        and set(b_node.stub_symbols) == set(h_node.stub_symbols)
    )


def _classify_modules_and_taint_edges(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
) -> None:
    """
    Classify each touched ModuleDiff (`MECHANICAL`, `CONTRACT_MUTATING`, `BOUNDARY_SHIFTING`,
    `BEHAVIORAL`) and propagate `EdgeSemantics.DATA_CONTRACT` + `tainted_contracts` strictly
    to caller edges referencing mutated contract symbols.
    """
    added_cross_comp_sources: set[str] = {
        ed.source for ed in edge_diffs if ed.status == ChangeStatus.ADDED and ed.is_cross_component
    }
    base_ext_by_mod = _external_boundaries_by_module(base_result)
    head_ext_by_mod = _external_boundaries_by_module(head_result)

    for mid, md in module_diffs.items():
        if md.status == ChangeStatus.UNCHANGED:
            md.change_classification = ChangeClassification.UNCHANGED
            continue

        if md.status in (ChangeStatus.ADDED, ChangeStatus.REMOVED):
            md.change_classification = ChangeClassification.BOUNDARY_SHIFTING
            continue

        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)
        assert b_node is not None and h_node is not None

        mutated_contracts, has_strict_contract_break_or_field_edit = _collect_mutated_contracts(
            md, b_node, h_node
        )
        md.mutated_contracts = mutated_contracts

        new_ext_bounds = head_ext_by_mod.get(mid, set()) - base_ext_by_mod.get(mid, set())
        has_boundary_shift = bool(
            md.added_routes
            or md.removed_routes
            or md.added_entrypoints
            or md.removed_entrypoints
            or mid in added_cross_comp_sources
            or new_ext_bounds
        )

        if has_strict_contract_break_or_field_edit:
            md.change_classification = ChangeClassification.CONTRACT_MUTATING
        elif has_boundary_shift:
            md.change_classification = ChangeClassification.BOUNDARY_SHIFTING
        elif mutated_contracts:
            md.change_classification = ChangeClassification.CONTRACT_MUTATING
        elif _is_mechanical_edit(b_node, h_node):
            md.change_classification = ChangeClassification.MECHANICAL
        else:
            md.change_classification = ChangeClassification.BEHAVIORAL

    _taint_contract_edges(base_result, head_result, module_diffs, edge_diffs)


def _external_boundaries_by_module(result: AnalysisResult) -> dict[str, set[str]]:
    ext_by_mod: dict[str, set[str]] = {}
    for bid, boundary in result.external_boundaries.items():
        for m in boundary.referenced_by_modules:
            ext_by_mod.setdefault(m, set()).add(bid)
    return ext_by_mod


def _collect_mutated_contracts(
    md: ModuleDiff,
    b_node: CodeNode,
    h_node: CodeNode,
) -> tuple[list[str], bool]:
    """Return (mutated contract symbols, whether any is a strict break or class-field edit)."""
    mutated_contracts: list[str] = []
    has_strict_contract_break_or_field_edit = False

    # 1. Check `class_fields` mutations on exported classes present in both base and head
    shared_exported_classes = sorted(
        c for c in (set(b_node.classes) & set(h_node.classes)) if not c.startswith("_")
    )
    for cls_name in shared_exported_classes:
        if b_node.class_fields.get(cls_name, []) != h_node.class_fields.get(cls_name, []):
            mutated_contracts.append(cls_name)
            has_strict_contract_break_or_field_edit = True

    # 2. Check exported symbols/routes added or removed on modules with inbound callers (`in_degree > 0`)
    has_inbound = b_node.in_degree > 0 or h_node.in_degree > 0
    if has_inbound:
        for rem_cls in md.removed_classes:
            if not rem_cls.startswith("_") and rem_cls not in mutated_contracts:
                mutated_contracts.append(rem_cls)
                has_strict_contract_break_or_field_edit = True
        for rem_fn in md.removed_functions:
            if not rem_fn.startswith("_") and rem_fn not in mutated_contracts:
                mutated_contracts.append(rem_fn)
                has_strict_contract_break_or_field_edit = True
        for rem_rt in md.removed_routes:
            if rem_rt not in mutated_contracts:
                mutated_contracts.append(rem_rt)
                has_strict_contract_break_or_field_edit = True
        for add_cls in md.added_classes:
            if not add_cls.startswith("_") and add_cls not in mutated_contracts:
                mutated_contracts.append(add_cls)
        for add_fn in md.added_functions:
            if not add_fn.startswith("_") and add_fn not in mutated_contracts:
                mutated_contracts.append(add_fn)
        for add_rt in md.added_routes:
            if add_rt not in mutated_contracts:
                mutated_contracts.append(add_rt)

    return mutated_contracts, has_strict_contract_break_or_field_edit


def _taint_contract_edges(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
) -> None:
    """Propagate contract tainting onto EdgeDiffs ONLY for callers referencing specific mutated symbols."""
    for ed in edge_diffs:
        dst_md = module_diffs.get(ed.target)
        if not dst_md or not dst_md.mutated_contracts:
            continue

        caller_referenced_tokens = _caller_referenced_tokens(
            ed,
            base_result.nodes.get(ed.source),
            head_result.nodes.get(ed.source),
        )

        tainted = sorted(
            contract_sym
            for contract_sym in dst_md.mutated_contracts
            if contract_sym in caller_referenced_tokens
        )
        if tainted:
            ed.tainted_contracts = tainted
            ed.semantics = EdgeSemantics.DATA_CONTRACT


def _caller_referenced_tokens(
    ed: EdgeDiff,
    b_src: CodeNode | None,
    h_src: CodeNode | None,
) -> set[str]:
    caller_referenced_tokens: set[str] = set()
    for sym in ed.symbols:
        caller_referenced_tokens.add(sym)
        caller_referenced_tokens.add(sym.split(".")[-1])
        caller_referenced_tokens.add(sym.split("(")[0].split(".")[-1])

    for src_node in (b_src, h_src):
        if src_node is None:
            continue
        caller_referenced_tokens.update(src_node.referenced_constants)
        for raw_imp in src_node.raw_imports:
            caller_referenced_tokens.add(raw_imp.split(".")[-1])
        for called in src_node.called_symbols:
            for part in called.split("."):
                caller_referenced_tokens.add(part.split("(")[0])
        for parent in src_node.mixins_and_parents:
            caller_referenced_tokens.add(parent.split(".")[-1])
    return caller_referenced_tokens
