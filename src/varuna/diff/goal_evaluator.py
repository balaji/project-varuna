"""Deterministic priority goal discovery, behavioral evidence slicing, and hollow-stub verification."""

from __future__ import annotations

from pathlib import Path

from varuna.diff.behavioral_slices import (
    EMBEDDED_RUNTIME_BOUNDARIES,
    _extract_behavioral_slices_and_stubs,
)
from varuna.diff.goal_discovery import NOISE_COMMIT_PATTERN, discover_changeset_goal
from varuna.diff.goal_matching import (
    STOP_GOAL_WORDS,
    _decide_goal_verdict,
    _evaluate_goal_clauses,
)
from varuna.diff.wiring_checks import (
    _hollow_stub_checks,
    _test_touchpoint_checks,
    _unmatched_openapi_checks,
    _unwired_addition_checks,
)
from varuna.models.diff_schema import (
    BehavioralEvidenceSlice,
    ChangesetDiffResult,
    GoalEvaluation,
    GoalSource,
    GoalVerdict,
    WiringCheckItem,
)
from varuna.models.graph_schema import AnalysisResult

__all__ = [
    "EMBEDDED_RUNTIME_BOUNDARIES",
    "NOISE_COMMIT_PATTERN",
    "STOP_GOAL_WORDS",
    "discover_changeset_goal",
    "evaluate_goal_deterministically",
]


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

    wiring_checks, unwired_modules = _unwired_addition_checks(diff_result)

    behavioral_slices, hollow_stubs_detected, stub_tokens_map = (
        _extract_behavioral_slices_and_stubs(
            diff_result=diff_result,
            base_result=base_result,
            head_result=head_result,
        )
    )
    wiring_checks.extend(_hollow_stub_checks(hollow_stubs_detected))

    test_checks, test_files = _test_touchpoint_checks(diff_result)
    wiring_checks.extend(test_checks)

    openapi_checks, newly_unmatched = _unmatched_openapi_checks(base_result, head_result)
    wiring_checks.extend(openapi_checks)

    if goal_source == GoalSource.NONE or not goal_text:
        return _no_goal_evaluation(
            unwired_modules=unwired_modules,
            test_files=test_files,
            wiring_checks=wiring_checks,
            behavioral_slices=behavioral_slices,
            hollow_stubs_detected=hollow_stubs_detected,
        )

    requirements, all_matched = _evaluate_goal_clauses(goal_text, diff_result, stub_tokens_map)

    verdict = _decide_goal_verdict(
        diff_result=diff_result,
        requirements=requirements,
        unwired_modules=unwired_modules,
        newly_unmatched=newly_unmatched,
        hollow_stubs_detected=hollow_stubs_detected,
        test_files=test_files,
    )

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


def _no_goal_evaluation(
    unwired_modules: list[str],
    test_files: list[str],
    wiring_checks: list[WiringCheckItem],
    behavioral_slices: list[BehavioralEvidenceSlice],
    hollow_stubs_detected: list[str],
) -> GoalEvaluation:
    """Build the `NO_GOAL_SPECIFIED` evaluation carrying only structural wiring evidence."""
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
