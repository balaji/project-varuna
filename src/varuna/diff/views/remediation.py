"""Upstream caller watchlist and deterministic remediation playbook."""

from __future__ import annotations

from varuna.models.diff_schema import (
    CallerWatchItem,
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    EdgeDiff,
    EdgeSemantics,
    ModuleDiff,
    RemediationStep,
)

# Output caps (identical to the original inline literals).
MAX_WATCHLIST_ITEMS = 10
MAX_WATCH_COUPLED_SYMBOLS = 4
MAX_ADVICE_SYMBOLS = 3


def _compute_caller_watchlist(diff_result: ChangesetDiffResult) -> list[CallerWatchItem]:
    scored_items: list[tuple[int, str, str, CallerWatchItem]] = []
    seen: set[tuple[str, str]] = set()

    for ed in diff_result.edge_diffs:
        if ed.status == ChangeStatus.REMOVED or ed.semantics == EdgeSemantics.TYPE_ONLY:
            continue
        caller_md = diff_result.module_diffs.get(ed.source)
        target_md = diff_result.module_diffs.get(ed.target)
        if not caller_md or not target_md:
            continue
        if target_md.change_classification == ChangeClassification.MECHANICAL:
            continue

        is_untouched_caller = caller_md.status in (
            ChangeStatus.BLAST_CALLER,
            ChangeStatus.UNCHANGED,
        )
        has_taint = bool(ed.tainted_contracts)
        is_target_changed = target_md.status in (ChangeStatus.MODIFIED, ChangeStatus.REMOVED)

        if not (
            (is_untouched_caller and is_target_changed)
            or (has_taint and caller_md.status != ChangeStatus.REMOVED)
        ):
            continue

        pair = (ed.source, ed.target)
        if pair in seen:
            continue
        seen.add(pair)

        coupled = list(ed.tainted_contracts) + [
            s for s in ed.symbols if s not in ed.tainted_contracts
        ]
        syms = coupled[:MAX_WATCH_COUPLED_SYMBOLS]
        priority, advice = _watch_priority_and_advice(ed, caller_md, target_md, syms)

        scored_items.append(
            (
                priority,
                caller_md.relative_path,
                target_md.relative_path,
                CallerWatchItem(
                    caller_module=ed.source,
                    caller_path=caller_md.relative_path,
                    caller_component=caller_md.component_after or caller_md.component_before or "",
                    modified_target=ed.target,
                    coupled_symbols=syms,
                    advice=advice,
                ),
            )
        )

    scored_items.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in scored_items[:MAX_WATCHLIST_ITEMS]]


def _watch_priority_and_advice(
    ed: EdgeDiff,
    caller_md: ModuleDiff,
    target_md: ModuleDiff,
    syms: list[str],
) -> tuple[int, str]:
    if ed.tainted_contracts:
        contracts_str = ", ".join(ed.tainted_contracts[:MAX_ADVICE_SYMBOLS])
        return 0, (
            f"CONTRACT TAINT: `{caller_md.relative_path}` consumes mutated contract "
            f"`{contracts_str}` from `{target_md.name}`; verify field and signature compatibility."
        )
    if target_md.status == ChangeStatus.REMOVED:
        return 1, (
            f"URGENT: `{caller_md.relative_path}` still references removed module "
            f"`{target_md.relative_path}`."
        )
    if target_md.removed_functions or target_md.removed_classes:
        removed_list = ", ".join(
            (target_md.removed_classes + target_md.removed_functions)[:MAX_ADVICE_SYMBOLS]
        )
        return 2, (
            f"Verify `{caller_md.name}` is not broken by removed symbols "
            f"({removed_list}) in `{target_md.name}`."
        )
    sym_hint = f" (`{', '.join(syms)}`)" if syms else ""
    return 3, (
        f"Caller `{caller_md.name}` depends on modified `{target_md.name}`{sym_hint}; "
        "verify runtime behavioral compatibility."
    )


def _build_remediation_playbook(diff_result: ChangesetDiffResult) -> list[RemediationStep]:
    playbook: list[RemediationStep] = []
    seen_keys: set[tuple[str, str]] = set()

    for item in diff_result.alignment.ledger:
        if item.points_delta >= 0:
            continue
        affected = [x for x in (item.source, item.target) if x]
        key = (item.rule_id, ",".join(affected))
        if key in seen_keys:
            continue
        seen_keys.add(key)

        playbook.append(
            RemediationStep(
                rule_id=item.rule_id,
                severity=item.severity,
                title=item.title,
                affected_elements=affected,
                steps=_ledger_remediation_steps(
                    item.rule_id, item.source, item.target, item.remediation
                ),
            )
        )

    for pv in diff_result.alignment.precedent_violations:
        affected = [x for x in (pv.source_namespace, pv.target_namespace, pv.subject) if x]
        dedup_key = (pv.outlier_kind, ",".join(affected[:2]))
        if any(
            p.rule_id == pv.outlier_kind and set(affected[:2]).issubset(set(p.affected_elements))
            for p in playbook
        ):
            continue
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        sev, title, steps = _precedent_remediation(
            pv.outlier_kind,
            pv.source_namespace,
            pv.target_namespace,
            pv.subject,
            pv.remediation,
            pv.description,
        )
        playbook.append(
            RemediationStep(
                rule_id=pv.outlier_kind,
                severity=sev,
                title=title,
                affected_elements=affected,
                steps=steps,
            )
        )

    return playbook


def _ledger_remediation_steps(
    rule_id: str, source: str, target: str, remediation: str
) -> list[str]:
    if rule_id in ("NEW_C3_CYCLE", "NEW_C4_CYCLE"):
        return [
            f"Inspect the newly added import/call between `{source}` and `{target}`.",
            "Extract shared contracts, DTOs, or constants into a foundational leaf module (e.g., `models`).",
            "Re-run `varuna diff .` to confirm the back-edge disappears and the dependency graph returns to a DAG.",
        ]
    if rule_id in (
        "SINK_CONTAMINATION",
        "UPWARD_LAYER_INVERSION",
        "POLICY_LAYER_VIOLATION",
    ):
        return [
            f"Remove the upward dependency from `{source}` to `{target}`.",
            remediation
            or "Pass required behavior downward via parameters, protocols, or dependency injection.",
            "Re-run `varuna diff .` to verify lower-triangle DSM violations clear.",
        ]
    if rule_id == "UNWIRED_NEW_MODULE":
        return [
            f"Import and invoke `{source}` from its owning orchestrator, service, or CLI command.",
            "Or attach the missing HTTP route / CLI / background worker decorator if it is a public entrypoint.",
        ]
    return [
        remediation
        or "Refactor cross-boundary coupling so calls route through the owning layer interface.",
        "Re-run `varuna diff .` to verify alignment score and fitness gate recovery.",
    ]


def _precedent_remediation(
    outlier_kind: str,
    source_namespace: str,
    target_namespace: str,
    subject: str,
    remediation: str,
    description: str,
) -> tuple[str, str, list[str]]:
    """Return `(severity, title, steps)` for one statistical precedent violation."""
    if outlier_kind == "ZERO_PRECEDENT_EDGE":
        title = f"Zero-Precedent Layer Shortcut (`{source_namespace} -> {target_namespace}`)"
        return (
            "HIGH",
            title,
            [
                remediation
                or f"Route `{source_namespace}` calls through the established intermediate service layer instead of calling `{target_namespace}` directly.",
                "Re-run `varuna diff .` to confirm the zero-precedent DSM cell is eliminated.",
            ],
        )
    if outlier_kind == "PEER_DECORATOR_OUTLIER":
        return (
            "HIGH",
            f"Missing Peer Guard/Decorator on `{subject or source_namespace}`",
            [
                remediation
                or f"Attach the standard guard/authentication decorator used by peer handlers in `{source_namespace}`.",
                "Verify route security/middleware parity with peer endpoints and re-run `varuna diff .`.",
            ],
        )
    return (
        "MEDIUM",
        f"Statistical Precedent Outlier ({outlier_kind})",
        [
            remediation or description,
            "Re-run `varuna diff .` to confirm fitness gate passes.",
        ],
    )
