"""Deterministic priority goal discovery, behavioral evidence slicing, and hollow-stub verification."""

from __future__ import annotations

import re
from pathlib import Path

from varuna.models.diff_schema import (
    BehavioralEvidenceSlice,
    ChangeClassification,
    ChangesetDiffResult,
    ChangesetMetadata,
    ChangeStatus,
    EdgeSemantics,
    GoalEvaluation,
    GoalRequirementItem,
    GoalSource,
    GoalVerdict,
    ModuleDiff,
    WiringCheckItem,
)
from varuna.models.graph_schema import AnalysisResult, CodeNode

NOISE_COMMIT_PATTERN = re.compile(
    r"^(wip|fixup!?|squash!?|lint|ruff|format|formatting|typo|chore:\s*lint|merge\s+branch\b|merge\s+pull\s+request\b)\s*$",
    re.IGNORECASE,
)
STOP_GOAL_WORDS: set[str] = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "into",
    "when",
    "should",
    "must",
    "add",
    "added",
    "adding",
    "update",
    "updated",
    "implement",
    "implemented",
    "create",
    "created",
    "support",
    "make",
    "use",
    "using",
    "via",
    "new",
    "code",
    "file",
    "files",
    "module",
    "modules",
    "feature",
    "change",
    "changes",
    "changeset",
    "refactor",
}
EMBEDDED_RUNTIME_BOUNDARIES: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}


def discover_changeset_goal(
    changeset: ChangesetMetadata,
    explicit_goal: str | None = None,
    goal_file: Path | None = None,
) -> tuple[str, GoalSource]:
    """
    Resolve the changeset's intended goal in strict priority order:
    1. `--goal` CLI text
    2. `--goal-file` markdown/text file
    3. `--pr` title + body metadata
    4. Meaningful commit messages in `base..head`
    5. Empty (`GoalSource.NONE`)
    """
    if explicit_goal and explicit_goal.strip():
        return explicit_goal.strip(), GoalSource.CLI_FLAG

    if goal_file and goal_file.is_file():
        content = goal_file.read_text(encoding="utf-8", errors="replace").strip()
        if content:
            return content[:4000], GoalSource.GOAL_FILE

    if changeset.pr_title.strip() or changeset.pr_body.strip():
        combined = f"{changeset.pr_title.strip()}\n\n{changeset.pr_body.strip()}".strip()
        return combined[:4000], GoalSource.PULL_REQUEST

    meaningful_commits: list[str] = []
    for c in changeset.commits:
        subj = c.subject.strip()
        body = c.body.strip()
        if len(subj) < 6 and not body:
            continue
        if NOISE_COMMIT_PATTERN.match(subj) and not body:
            continue
        if subj.lower().startswith("merge pull request") and body:
            meaningful_commits.append(body)
        elif body:
            meaningful_commits.append(f"{subj}: {body}")
        else:
            meaningful_commits.append(subj)

    if meaningful_commits:
        return "\n".join(f"- {m}" for m in meaningful_commits)[:4000], GoalSource.COMMIT_MESSAGES

    return "", GoalSource.NONE


def evaluate_goal_deterministically(
    diff_result: ChangesetDiffResult,
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    explicit_goal: str | None = None,
    goal_file: Path | None = None,
) -> GoalEvaluation:
    """
    Run deterministic structural wiring checks, extract behavioral evidence slices, detect hollow
    stub implementations, and trace discrete goal clauses against AST symbols, routes, and call chains.
    """
    goal_text, goal_source = discover_changeset_goal(
        diff_result.changeset,
        explicit_goal=explicit_goal,
        goal_file=goal_file,
    )

    wiring_checks: list[WiringCheckItem] = []
    unwired_modules: list[str] = []

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if (
            md.status == ChangeStatus.ADDED
            and md.in_degree_after == 0
            and not md.is_entrypoint_after
        ):
            unwired_modules.append(mid)
            wiring_checks.append(
                WiringCheckItem(
                    kind="UNWIRED_ADDITION",
                    status="WARN",
                    subject=mid,
                    detail=f"`{md.relative_path}` has 0 inbound callers and no route/CLI/worker entrypoint.",
                )
            )

    if not unwired_modules and any(
        diff_result.module_diffs[m].status == ChangeStatus.ADDED
        for m in diff_result.changed_module_ids
    ):
        wiring_checks.append(
            WiringCheckItem(
                kind="WIRING_COMPLETE",
                status="PASS",
                detail="All newly added source modules are wired into the dependency graph or expose public entrypoints.",
            )
        )

    behavioral_slices, hollow_stubs_detected, stub_tokens_map = (
        _extract_behavioral_slices_and_stubs(
            diff_result=diff_result,
            base_result=base_result,
            head_result=head_result,
        )
    )

    for stub_ref in hollow_stubs_detected:
        wiring_checks.append(
            WiringCheckItem(
                kind="HOLLOW_STUB",
                status="WARN",
                subject=stub_ref,
                detail=f"Hollow stub implementation detected in `{stub_ref}` (`pass` / `...` / `NotImplementedError`).",
            )
        )

    test_files = [
        f.path
        for f in diff_result.changeset.files_changed
        if _is_test_path(f.path) and f.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
    ]
    if test_files:
        wiring_checks.append(
            WiringCheckItem(
                kind="TEST_TOUCHPOINT",
                status="PASS",
                detail=f"{len(test_files)} test/spec file(s) added or updated alongside source changes.",
            )
        )
    elif diff_result.changed_module_ids:
        wiring_checks.append(
            WiringCheckItem(
                kind="TEST_TOUCHPOINT",
                status="INFO",
                detail="No test/spec files were modified in this changeset.",
            )
        )

    base_unmatched = {f"{r.method} {r.path}" for r in base_result.unmatched_openapi_routes}
    head_unmatched = {f"{r.method} {r.path}" for r in head_result.unmatched_openapi_routes}
    newly_unmatched = sorted(head_unmatched - base_unmatched)
    for route_sig in newly_unmatched:
        wiring_checks.append(
            WiringCheckItem(
                kind="UNMATCHED_OPENAPI_ROUTE",
                status="WARN",
                subject=route_sig,
                detail=f"OpenAPI route `{route_sig}` has no matching AST handler implementation.",
            )
        )

    if goal_source == GoalSource.NONE or not goal_text:
        summary = (
            "No explicit goal, PR description, or non-trivial commit message was provided; "
            f"ran {len(wiring_checks)} deterministic structural wiring check(s) across "
            f"{len(behavioral_slices)} behavioral slice(s)."
        )
        return GoalEvaluation(
            goal_text="",
            goal_source=GoalSource.NONE,
            verdict=GoalVerdict.NO_GOAL_SPECIFIED,
            evaluated_by_llm=False,
            unwired_modules=unwired_modules,
            test_files_touched=test_files,
            wiring_checks=wiring_checks,
            behavioral_slices=behavioral_slices,
            hollow_stubs_detected=hollow_stubs_detected,
            summary=summary,
        )

    corpus_tokens, evidence_index = _build_changed_ast_index(diff_result)
    clauses = _split_goal_into_clauses(goal_text)

    requirements: list[GoalRequirementItem] = []
    all_matched: list[str] = []

    for clause in clauses:
        kw_tokens = _extract_goal_keywords(clause)
        if not kw_tokens:
            continue
        matched_ev: list[str] = []
        matched_stubs: list[str] = []
        hit_count = 0

        for tok in kw_tokens:
            if tok in corpus_tokens:
                hit_count += 1
                for ev in evidence_index.get(tok, [])[:2]:
                    if ev not in matched_ev:
                        matched_ev.append(ev)
                    if ev not in all_matched:
                        all_matched.append(ev)
            if tok in stub_tokens_map:
                for s_ref in stub_tokens_map[tok]:
                    if s_ref not in matched_stubs:
                        matched_stubs.append(s_ref)

        ratio = hit_count / float(len(kw_tokens))
        if matched_stubs:
            req_status = "PARTIAL"
            stub_str = ", ".join(matched_stubs[:3])
            note = f"Hollow stub implementation detected ({stub_str})."
            for s_ref in matched_stubs[:2]:
                tag = f"stub:{s_ref}"
                if tag not in matched_ev:
                    matched_ev.insert(0, tag)
        elif hit_count >= 1 and (ratio >= 0.35 or hit_count >= 2):
            req_status = "MET"
            note = f"Matched {hit_count}/{len(kw_tokens)} domain token(s) in behavioral slices and AST symbols."
        elif hit_count >= 1 or diff_result.changed_module_ids:
            req_status = "PARTIAL"
            note = f"Partial structural overlap ({hit_count}/{len(kw_tokens)} goal token(s) matched directly in AST)."
        else:
            req_status = "MISSING"
            note = "No matching AST symbols, routes, or touched behavioral slices found for this requirement."

        requirements.append(
            GoalRequirementItem(
                requirement=clause,
                status=req_status,
                evidence=matched_ev[:5],
                notes=note,
            )
        )

    substantive_changed = [
        mid
        for mid in diff_result.changed_module_ids
        if diff_result.module_diffs[mid].change_classification != ChangeClassification.MECHANICAL
        and mid not in diff_result.collapsed_mechanical_modules
    ]

    # CRITICAL RULE: If hollow stubs were added anywhere in a single-goal changeset where no specific
    # token overlapped by name, still mark the matching requirement PARTIAL and NEVER allow ACHIEVED.
    if hollow_stubs_detected and requirements and all(r.status == "MET" for r in requirements):
        stub_str = ", ".join(hollow_stubs_detected[:3])
        requirements[0].status = "PARTIAL"
        requirements[0].notes = f"Hollow stub implementation detected ({stub_str})."

    if not substantive_changed and not test_files:
        verdict = GoalVerdict.NOT_ACHIEVED
    elif not requirements:
        verdict = (
            GoalVerdict.PARTIALLY_ACHIEVED
            if (unwired_modules or hollow_stubs_detected)
            else GoalVerdict.ACHIEVED
        )
    else:
        met_cnt = sum(1 for r in requirements if r.status == "MET")
        missing_cnt = sum(1 for r in requirements if r.status == "MISSING")
        if (
            met_cnt == len(requirements)
            and not unwired_modules
            and not newly_unmatched
            and not hollow_stubs_detected
        ):
            verdict = GoalVerdict.ACHIEVED
        elif met_cnt == 0 and missing_cnt == len(requirements):
            verdict = GoalVerdict.NOT_ACHIEVED
        else:
            verdict = GoalVerdict.PARTIALLY_ACHIEVED

    # Hard cap: hollow stubs can NEVER achieve GoalVerdict.ACHIEVED
    if hollow_stubs_detected and verdict == GoalVerdict.ACHIEVED:
        verdict = GoalVerdict.PARTIALLY_ACHIEVED

    stub_suffix = (
        f", {len(hollow_stubs_detected)} hollow stub(s) detected" if hollow_stubs_detected else ""
    )
    summary = (
        f"Goal resolved from `{goal_source.value}` -> Verdict: **{verdict.value}** "
        f"({sum(1 for r in requirements if r.status == 'MET')}/{len(requirements)} requirement clause(s) verified, "
        f"{len(unwired_modules)} unwired addition(s){stub_suffix})."
    )

    return GoalEvaluation(
        goal_text=goal_text,
        goal_source=goal_source,
        verdict=verdict,
        evaluated_by_llm=False,
        matched_symbols_and_routes=all_matched[:12],
        unwired_modules=unwired_modules,
        test_files_touched=test_files,
        wiring_checks=wiring_checks,
        requirements=requirements,
        behavioral_slices=behavioral_slices,
        hollow_stubs_detected=hollow_stubs_detected,
        summary=summary,
    )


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

    slices: list[BehavioralEvidenceSlice] = []
    hollow_stubs_detected: list[str] = []
    stub_tokens_map: dict[str, list[str]] = {}

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if md.status == ChangeStatus.REMOVED:
            continue

        b_node = base_result.nodes.get(mid)
        h_node = head_result.nodes.get(mid)

        base_stubs = set(b_node.stub_symbols) if b_node else set()
        head_stubs = set(h_node.stub_symbols) if h_node else set()
        md_stubs = set(md.stub_functions)

        # Newly added functions that are stubs OR existing functions newly turned into stubs
        new_stubs = sorted(
            (set(md.added_functions) & (md_stubs | head_stubs))
            | ((md_stubs | head_stubs) - base_stubs)
        )
        for fn in new_stubs:
            stub_ref = f"{md.relative_path}:{fn}"
            if stub_ref not in hollow_stubs_detected:
                hollow_stubs_detected.append(stub_ref)
            for tok in _tokenize_identifier(fn) + _tokenize_identifier(md.name):
                stub_tokens_map.setdefault(tok, [])
                if stub_ref not in stub_tokens_map[tok]:
                    stub_tokens_map[tok].append(stub_ref)

        if md.change_classification == ChangeClassification.MECHANICAL or mid in mechanical_set:
            continue

        # Build downstream 2-hop call chain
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

        # External side effects across module + downstream callees
        reachable_mods = {mid, *call_chain}
        ext_effects: list[str] = []
        for bid, b in sorted(head_result.external_boundaries.items()):
            if bid in EMBEDDED_RUNTIME_BOUNDARIES:
                continue
            if reachable_mods & set(b.referenced_by_modules):
                lbl = f"{b.name} ({b.technology})" if b.technology else b.name
                if lbl not in ext_effects:
                    ext_effects.append(lbl)

        mutated_contracts = list(md.mutated_contracts)
        for tc in tainted_by_mod.get(mid, []):
            if tc not in mutated_contracts:
                mutated_contracts.append(tc)

        # Match reaching test files by module stem or added/exported symbols in test patch/path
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

        subject = _slice_subject(md, h_node)
        is_stub = bool(new_stubs)

        slices.append(
            BehavioralEvidenceSlice(
                subject=subject,
                module_id=mid,
                call_chain=call_chain,
                external_side_effects=ext_effects,
                mutated_contracts=mutated_contracts,
                reaching_test_files=reaching_tests,
                is_hollow_stub=is_stub,
            )
        )

    return slices, hollow_stubs_detected, stub_tokens_map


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


def _is_test_path(rel_posix: str) -> bool:
    parts = [p.lower() for p in rel_posix.split("/")]
    fname = parts[-1]
    return (
        any(p in ("tests", "test", "spec", "specs", "__tests__") for p in parts[:-1])
        or fname.startswith("test_")
        or fname.endswith(("_test.py", ".spec.ts", ".test.ts", "_spec.rb"))
    )


def _build_changed_ast_index(
    diff_result: ChangesetDiffResult,
) -> tuple[set[str], dict[str, list[str]]]:
    tokens: set[str] = set()
    evidence: dict[str, list[str]] = {}
    mechanical_set = set(diff_result.collapsed_mechanical_modules)

    def register(raw_symbol: str, label: str) -> None:
        for tok in _tokenize_identifier(raw_symbol):
            tokens.add(tok)
            evidence.setdefault(tok, [])
            if label not in evidence[tok]:
                evidence[tok].append(label)

    for mid in diff_result.changed_module_ids:
        md = diff_result.module_diffs[mid]
        if md.change_classification == ChangeClassification.MECHANICAL or mid in mechanical_set:
            continue
        register(md.name, f"module:{md.relative_path}")
        register(md.directory_namespace, f"namespace:{md.directory_namespace}")
        for cls in md.added_classes:
            register(cls, f"class:{cls} ({md.name})")
        for contract in md.mutated_contracts:
            register(contract, f"contract:{contract} ({md.name})")
        for fn in md.added_functions:
            register(fn, f"fn:{fn} ({md.name})")
        for rt in md.added_routes:
            register(rt, f"route:{rt}")
        for ep in md.added_entrypoints:
            register(ep, f"entrypoint:{ep}")
        if md.patch_excerpt:
            for m in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", md.patch_excerpt):
                for tok in _tokenize_identifier(m):
                    tokens.add(tok)
                    evidence.setdefault(tok, [])
                    if f"diff:{md.name}" not in evidence[tok]:
                        evidence[tok].append(f"diff:{md.name}")

    for b_diff in diff_result.boundary_diffs.values():
        if b_diff.status != ChangeStatus.UNCHANGED:
            register(b_diff.name, f"boundary:{b_diff.name}")

    return tokens, evidence


def _split_goal_into_clauses(goal_text: str) -> list[str]:
    lines = [
        re.sub(r"^[-*•\d.)\s]+", "", ln).strip()
        for ln in goal_text.splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    clauses: list[str] = []
    for ln in lines:
        if len(ln) >= 8:
            clauses.append(ln)
    if not clauses and goal_text.strip():
        clauses.append(goal_text.strip())
    return clauses[:8]


def _extract_goal_keywords(clause: str) -> list[str]:
    out: list[str] = []
    for word in re.findall(r"[A-Za-z0-9_/.-]{3,}", clause):
        for tok in _tokenize_identifier(word):
            if (
                len(tok) >= 3
                and tok not in STOP_GOAL_WORDS
                and not tok.isdigit()
                and tok not in out
            ):
                out.append(tok)
    return out[:10]


def _tokenize_identifier(raw: str) -> list[str]:
    camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw)
    parts = re.split(r"[^a-zA-Z0-9]+", camel_split.lower())
    result: list[str] = []
    for p in parts:
        if len(p) >= 3:
            result.append(p)
            if len(p) >= 5 and p.endswith("s") and not p.endswith("ss"):
                result.append(p[:-1])
    return result
