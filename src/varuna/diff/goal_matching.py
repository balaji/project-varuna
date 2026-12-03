"""Goal clause tokenizing, changed-AST evidence indexing, per-clause requirement verdicts, and overall goal verdicts."""

from __future__ import annotations

import re

from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    GoalRequirementItem,
    GoalVerdict,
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


def _evaluate_goal_clauses(
    goal_text: str,
    diff_result: ChangesetDiffResult,
    stub_tokens_map: dict[str, list[str]],
) -> tuple[list[GoalRequirementItem], list[str]]:
    """Trace each goal clause against the changed-AST index; return (requirements, all matched evidence)."""
    corpus_tokens, evidence_index = _build_changed_ast_index(diff_result)
    clauses = _split_goal_into_clauses(goal_text)

    requirements: list[GoalRequirementItem] = []
    all_matched: list[str] = []

    for clause in clauses:
        kw_tokens = _extract_goal_keywords(clause)
        if not kw_tokens:
            continue
        requirements.append(
            _evaluate_clause(
                clause, kw_tokens, corpus_tokens, evidence_index, stub_tokens_map, all_matched
            )
        )

    return requirements, all_matched


def _evaluate_clause(
    clause: str,
    kw_tokens: list[str],
    corpus_tokens: set[str],
    evidence_index: dict[str, list[str]],
    stub_tokens_map: dict[str, list[str]],
    all_matched: list[str],
) -> GoalRequirementItem:
    """Score one clause's keyword hits; appends newly matched evidence to `all_matched` in place."""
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
    elif hit_count >= 1:
        req_status = "PARTIAL"
        note = f"Partial structural overlap ({hit_count}/{len(kw_tokens)} goal token(s) matched directly in AST)."
    else:
        req_status = "MISSING"
        note = "No matching AST symbols, routes, or touched behavioral slices found for this requirement."

    return GoalRequirementItem(
        requirement=clause,
        status=req_status,
        evidence=matched_ev[:5],
        notes=note,
    )


def _decide_goal_verdict(
    diff_result: ChangesetDiffResult,
    requirements: list[GoalRequirementItem],
    unwired_modules: list[str],
    newly_unmatched: list[str],
    hollow_stubs_detected: list[str],
    test_files: list[str],
) -> GoalVerdict:
    """Combine clause verdicts with wiring signals; may downgrade `requirements[0]` for hollow stubs."""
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

    return verdict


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
            # Only added lines are evidence that a goal was implemented; removed and
            # context lines describe code that is gone or was already there.
            added_text = "\n".join(
                ln[1:] for ln in md.patch_excerpt.splitlines() if ln.startswith("+")
            )
            for m in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", added_text):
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
