"""Behavioral evidence slicing (call chains, side effects, contracts, reaching tests) and hollow-stub detection."""

from __future__ import annotations

from varuna.diff.goal_matching import _tokenize_identifier
from varuna.diff.wiring_checks import _is_test_path
from varuna.models.diff_schema import (
    BehavioralEvidenceSlice,
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    EdgeSemantics,
    FileDiffRecord,
    ModuleDiff,
)
from varuna.models.graph_schema import AnalysisResult, CodeNode

EMBEDDED_RUNTIME_BOUNDARIES: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}


def _extract_behavioral_slices_and_stubs(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
) -> tuple[list[BehavioralEvidenceSlice], list[str], dict[str, list[str]]]:
    mechanical_set = set(diff_result.collapsed_mechanical_modules)
    test_records = [
        f
        for f in diff_result.changeset.files_changed
        if _is_test_path(f.path) and f.status != ChangeStatus.REMOVED
    ]
    outgoing_by_src, tainted_by_mod = _index_outgoing_and_tainted_edges(diff_result)

    slices: list[BehavioralEvidenceSlice] = []
    hollow_stubs_detected: list[str] = []
    stub_tokens_map: dict[str, list[str]] = {}

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if md.status == ChangeStatus.REMOVED:
            continue

        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)

        new_stubs = _detect_new_stubs(md, b_node, h_node)
        _register_stubs(md, new_stubs, hollow_stubs_detected, stub_tokens_map)

        if md.change_classification == ChangeClassification.MECHANICAL or mid in mechanical_set:
            continue

        call_chain = _downstream_call_chain(mid, outgoing_by_src)

        mutated_contracts = list(md.mutated_contracts)
        for tc in tainted_by_mod.get(mid, []):
            if tc not in mutated_contracts:
                mutated_contracts.append(tc)

        slices.append(
            BehavioralEvidenceSlice(
                subject=_slice_subject(md, h_node),
                module_id=mid,
                call_chain=call_chain,
                external_side_effects=_external_side_effects(mid, call_chain, head_result),
                mutated_contracts=mutated_contracts,
                reaching_test_files=_reaching_test_files(md, h_node, test_records),
                is_hollow_stub=bool(new_stubs),
            )
        )

    return slices, hollow_stubs_detected, stub_tokens_map


def _index_outgoing_and_tainted_edges(
    diff_result: ChangesetDiffResult,
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Index live non-type-only edges by source: (outgoing targets, tainted contracts)."""
    outgoing_by_src: dict[str, list[str]] = {}
    tainted_by_mod: dict[str, list[str]] = {}
    for ed in diff_result.edge_diffs:
        if ed.status != ChangeStatus.REMOVED and ed.semantics != EdgeSemantics.TYPE_ONLY:
            outgoing_by_src.setdefault(ed.source, [])
            if ed.target not in outgoing_by_src[ed.source]:
                outgoing_by_src[ed.source].append(ed.target)
            for tc in ed.tainted_contracts:
                tainted_by_mod.setdefault(ed.source, [])
                if tc not in tainted_by_mod[ed.source]:
                    tainted_by_mod[ed.source].append(tc)
    return outgoing_by_src, tainted_by_mod


def _detect_new_stubs(
    md: ModuleDiff,
    b_node: CodeNode | None,
    h_node: CodeNode | None,
) -> list[str]:
    """Newly added functions that are stubs OR existing functions newly turned into stubs."""
    base_stubs = set(b_node.stub_symbols) if b_node else set()
    head_stubs = set(h_node.stub_symbols) if h_node else set()
    md_stubs = set(md.stub_functions)
    return sorted(
        (set(md.added_functions) & (md_stubs | head_stubs)) | ((md_stubs | head_stubs) - base_stubs)
    )


def _register_stubs(
    md: ModuleDiff,
    new_stubs: list[str],
    hollow_stubs_detected: list[str],
    stub_tokens_map: dict[str, list[str]],
) -> None:
    for fn in new_stubs:
        stub_ref = f"{md.relative_path}:{fn}"
        if stub_ref not in hollow_stubs_detected:
            hollow_stubs_detected.append(stub_ref)
        for tok in _tokenize_identifier(fn) + _tokenize_identifier(md.name):
            stub_tokens_map.setdefault(tok, [])
            if stub_ref not in stub_tokens_map[tok]:
                stub_tokens_map[tok].append(stub_ref)


def _downstream_call_chain(mid: str, outgoing_by_src: dict[str, list[str]]) -> list[str]:
    """Build downstream 2-hop call chain."""
    call_chain: list[str] = []
    visited = {mid}
    frontier = list(outgoing_by_src.get(mid, []))
    for callee in frontier:
        if callee not in visited:
            visited.add(callee)
            call_chain.append(callee)
    for hop1_id in list(call_chain):
        for callee2 in outgoing_by_src.get(hop1_id, []):
            if callee2 not in visited and len(call_chain) < 8:
                visited.add(callee2)
                call_chain.append(callee2)
    return call_chain


def _external_side_effects(
    mid: str,
    call_chain: list[str],
    head_result: AnalysisResult,
) -> list[str]:
    """External side effects across module + downstream callees."""
    reachable_mods = {mid, *call_chain}
    ext_effects: list[str] = []
    for bid, b in sorted(head_result.external_boundaries.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if reachable_mods & set(b.referenced_by_modules):
            lbl = f"{b.name} ({b.technology})" if b.technology else b.name
            if lbl not in ext_effects:
                ext_effects.append(lbl)
    return ext_effects


def _reaching_test_files(
    md: ModuleDiff,
    h_node: CodeNode | None,
    test_records: list[FileDiffRecord],
) -> list[str]:
    """Match reaching test files by module stem or added/exported symbols in test patch/path."""
    candidate_terms = {
        md.name.lower(),
        *(fn.lower() for fn in md.added_functions),
        *(cls.lower() for cls in md.added_classes),
        *(c.lower() for c in md.mutated_contracts),
    }
    if h_node:
        candidate_terms.update(fn.lower() for fn in h_node.functions[:6] if len(fn) >= 4)
        candidate_terms.update(cls.lower() for cls in h_node.classes[:6] if len(cls) >= 4)
    candidate_terms = {t for t in candidate_terms if len(t) >= 3 and t != "__init__"}

    reaching_tests: list[str] = []
    for t_rec in test_records:
        haystack = f"{t_rec.path}\n{t_rec.patch_excerpt}".lower()
        if any(term in haystack for term in candidate_terms):
            reaching_tests.append(t_rec.path)
    return reaching_tests


def _slice_subject(md: ModuleDiff, h_node: CodeNode | None) -> str:
    if md.added_routes:
        return f"{md.added_routes[0]} ({md.relative_path})"
    if h_node is not None and h_node.routes:
        r = h_node.routes[0]
        return f"{r.method} {r.path} ({md.relative_path})"
    if md.added_entrypoints:
        return f"{md.added_entrypoints[0]} ({md.relative_path})"
    focus = (md.added_functions[:2] + md.added_classes[:2] + md.mutated_contracts[:2])[:2]
    if focus:
        return f"{md.relative_path} [{', '.join(focus)}]"
    return md.relative_path
