"""Deterministic structural wiring checks: unwired additions, hollow stubs, test touchpoints, and OpenAPI gaps."""

from __future__ import annotations

from varuna.models.diff_schema import ChangesetDiffResult, ChangeStatus, WiringCheckItem
from varuna.models.graph_schema import AnalysisResult


def _is_test_path(rel_posix: str) -> bool:
    parts = [p.lower() for p in rel_posix.split("/")]
    fname = parts[-1]
    return (
        any(p in ("tests", "test", "spec", "specs", "__tests__") for p in parts[:-1])
        or fname.startswith("test_")
        or fname.endswith(("_test.py", ".spec.ts", ".test.ts", "_spec.rb"))
    )


def _unwired_addition_checks(
    diff_result: ChangesetDiffResult,
) -> tuple[list[WiringCheckItem], list[str]]:
    """Flag newly added modules with no inbound callers or entrypoints; return (checks, unwired ids)."""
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

    return wiring_checks, unwired_modules


def _hollow_stub_checks(hollow_stubs_detected: list[str]) -> list[WiringCheckItem]:
    return [
        WiringCheckItem(
            kind="HOLLOW_STUB",
            status="WARN",
            subject=stub_ref,
            detail=f"Hollow stub implementation detected in `{stub_ref}` (`pass` / `...` / `NotImplementedError`).",
        )
        for stub_ref in hollow_stubs_detected
    ]


def _test_touchpoint_checks(
    diff_result: ChangesetDiffResult,
) -> tuple[list[WiringCheckItem], list[str]]:
    """Report whether test/spec files were touched; return (checks, touched test file paths)."""
    test_files = [
        f.path
        for f in diff_result.changeset.files_changed
        if _is_test_path(f.path) and f.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
    ]
    wiring_checks: list[WiringCheckItem] = []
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
    return wiring_checks, test_files


def _unmatched_openapi_checks(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
) -> tuple[list[WiringCheckItem], list[str]]:
    """Flag OpenAPI routes newly lacking an AST handler; return (checks, newly unmatched routes)."""
    base_unmatched = {f"{r.method} {r.path}" for r in base_result.unmatched_openapi_routes}
    head_unmatched = {f"{r.method} {r.path}" for r in head_result.unmatched_openapi_routes}
    newly_unmatched = sorted(head_unmatched - base_unmatched)
    wiring_checks = [
        WiringCheckItem(
            kind="UNMATCHED_OPENAPI_ROUTE",
            status="WARN",
            subject=route_sig,
            detail=f"OpenAPI route `{route_sig}` has no matching AST handler implementation.",
        )
        for route_sig in newly_unmatched
    ]
    return wiring_checks, newly_unmatched
