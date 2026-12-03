"""V2 Markdown Changeset Report (`varuna-diff.md`) emitter."""

from __future__ import annotations

from pathlib import Path

from varuna.emitters.diff_text_utils import _md_cell, _mermaid_esc, _safe_id
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    ChangeStatus,
    FitnessGateStatus,
    MatrixCell,
    TemporalFlowTrace,
    ViewLens,
)


def emit_markdown_diff_report(
    diff_result: ChangesetDiffResult,
    output_path: Path,
    view: ViewLens = ViewLens.ALL,
) -> Path:
    """Write PR-ready V2 Markdown architecture diff report (`varuna-diff.md`) with DSM & Mermaid sequence diagrams."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        generate_markdown_diff_report_string(diff_result, view=view),
        encoding="utf-8",
    )
    return output_path


def generate_markdown_diff_report_string(
    diff_result: ChangesetDiffResult,
    view: ViewLens = ViewLens.ALL,
) -> str:
    """Generate PR-ready V2 Markdown architectural diff report filtered by `view`."""
    lines = _md_scorecard_section(diff_result, view)
    lines.extend(_md_fitness_and_ledger_section(diff_result))

    # View Section A: Surface & Layer Dependency Matrix
    if view in (ViewLens.ALL, ViewLens.SURFACE_MATRIX):
        lines.extend(_md_surface_matrix_section(diff_result))

    # View Section B: Temporal Sequence Flow + Mermaid sequenceDiagram + Watchlist + Playbook
    if view in (ViewLens.ALL, ViewLens.TEMPORAL_FLOW):
        lines.extend(_md_temporal_flow_section(diff_result))

    # Goal Evaluation & Behavioral Evidence Slices
    lines.extend(_md_goal_section(diff_result))

    lines.append("")
    return "\n".join(lines)


def _md_scorecard_section(diff_result: ChangesetDiffResult, view: ViewLens) -> list[str]:
    """Title, range line and the Executive Architectural Scorecard table."""
    al = diff_result.alignment
    ge = diff_result.goal_evaluation
    cs = diff_result.changeset

    verdict_icon = (
        "🟢" if al.verdict.value == "ALIGNED" else "🟡" if al.verdict.value == "DRIFTING" else "🔴"
    )
    gate_icon = (
        "🟢"
        if al.fitness_gate == FitnessGateStatus.PASS
        else "🟡"
        if al.fitness_gate == FitnessGateStatus.NEW_DEVIATION
        else "🔴"
    )
    ref_display = (
        f"`{cs.base_ref[:12]}` → `{'WORKING_TREE' if cs.is_working_tree else cs.head_ref[:12]}`"
    )

    added_m = sum(1 for m in diff_result.module_diffs.values() if m.status == ChangeStatus.ADDED)
    mod_m = sum(1 for m in diff_result.module_diffs.values() if m.status == ChangeStatus.MODIFIED)
    rem_m = sum(1 for m in diff_result.module_diffs.values() if m.status == ChangeStatus.REMOVED)
    mech_cnt = len(diff_result.collapsed_mechanical_modules)

    return [
        f"# Changeset Architectural Review: `{diff_result.project_name}`",
        "",
        f"Generated deterministically by **Project Varuna (`varuna diff` · V2)** · Range: {ref_display} · View: `{view.value}`",
        "",
        "## Executive Architectural Scorecard",
        "",
        "| Dimension | Result | Details |",
        "| :--- | :--- | :--- |",
        f"| **Fitness Gate** | {gate_icon} **`{al.fitness_gate.value}`** | Zero-config precedent & invariant gate |",
        f"| **Architectural Alignment** | {verdict_icon} **`{al.verdict.value}` (`{al.score:.0f}/100`)** | Deterministic invariant & policy scorecard |",
        f"| **Goal Achievement** | **`{ge.verdict.value}`** | Source: `{ge.goal_source.value}` ({len(ge.hollow_stubs_detected)} hollow stub(s)) |",
        f"| **Modules Touched (C4)** | **{len(diff_result.changed_module_ids)}** (`+{added_m}` / `~{mod_m}` / `-{rem_m}`) | `+{cs.total_lines_added}` / `-{cs.total_lines_removed}` LOC · `{mech_cnt}` mechanical edit(s) hidden |",
        f"| **Precedent Violations** | **`{len(al.precedent_violations)}`** | Statistical zero-precedent shortcuts & peer guard outliers |",
        f"| **Newman-Girvan Modularity ($Q$)** | `{al.modularity_after:.4f}` (`{al.modularity_delta:+.4f}`) | Advisory cohesion baseline: `{al.modularity_before:.4f}` |",
        "",
        "---",
        "",
        "## Fitness Gate, Precedent Violations & Alignment Ledger",
        "",
    ]


def _md_fitness_and_ledger_section(diff_result: ChangesetDiffResult) -> list[str]:
    """Precedent outliers, alignment ledger and advisory Louvain smells."""
    al = diff_result.alignment
    lines: list[str] = []

    if al.precedent_violations:
        lines.extend(
            [
                "### Zero-Config Statistical Precedent Outliers",
                "",
                "| Outlier Kind | Namespace / Subject | Baseline Precedent | Description & Remediation |",
                "| :--- | :--- | :---: | :--- |",
            ]
        )
        for pv in al.precedent_violations:
            ns_span = (
                f"`{pv.source_namespace} -> {pv.target_namespace}`"
                if pv.target_namespace
                else f"`{pv.source_namespace}`"
            )
            subj = f" ({_md_cell(pv.subject)})" if pv.subject else ""
            prec_ratio = (
                f"`{pv.base_precedent_count}/{pv.peer_total}`"
                if pv.peer_total > 0
                else f"`{pv.base_precedent_count}`"
            )
            rem = f" **Fix:** {pv.remediation}" if pv.remediation else ""
            lines.append(
                f"| **`{pv.outlier_kind}`** | {ns_span}{subj} | {prec_ratio} | {_md_cell(pv.description + rem)} |"
            )
        lines.append("")
    else:
        lines.extend(
            [
                "✅ **Zero Precedent Violations** — All cross-namespace dependencies and route guards conform to baseline repository precedent.",
                "",
            ]
        )

    if al.ledger:
        lines.extend(
            [
                "### Deterministic Alignment Scorecard Ledger",
                "",
                "| Severity | Rule ID | Delta | Finding & Remediation |",
                "| :---: | :--- | :---: | :--- |",
            ]
        )
        for item in al.ledger:
            pts = f"`{item.points_delta:+.0f}`" if item.points_delta < 0 else "`BONUS`"
            rem = f" **Fix:** {item.remediation}" if item.remediation else ""
            lines.append(
                f"| **{item.severity}** | `{item.rule_id}` | {pts} | {_md_cell(item.description + rem)} |"
            )
    else:
        lines.append(
            "✅ **100/100 Aligned** — Zero new cycles, layer inversions, boundary leaks, or policy violations."
        )

    if al.louvain_advisory_smells:
        lines.extend(["", "### Advisory Louvain Cohesion Smells", ""])
        for smell in al.louvain_advisory_smells[:6]:
            lines.append(f"- {smell}")
    return lines


def _md_surface_matrix_section(diff_result: ChangesetDiffResult) -> list[str]:
    """DSM table, public surface deltas, ranked hotspots and boundary shifts."""
    sm = diff_result.surface_matrix
    lines = [
        "",
        "---",
        "",
        "## Surface & Layer Dependency Matrix (DSM)",
        "",
    ]
    if sm.executive_summary or sm.cycle_and_layer_summary:
        lines.append(f"> {sm.executive_summary} {sm.cycle_and_layer_summary}".strip())
        lines.append("")

    lines.extend(_render_markdown_dsm_table(diff_result))
    lines.append("")

    lines.extend(["### Public Surface, Contract & Side-Effect Deltas", ""])
    if sm.surface_changes:
        lines.extend(
            [
                "| Kind | Status | Symbol | Module | Guards / Decorators | Side Effects / Notes |",
                "| :--- | :---: | :--- | :--- | :--- | :--- |",
            ]
        )
        for sc in sm.surface_changes:
            guards_txt = ", ".join(f"`{g}`" for g in sc.guards_or_decorators) or "—"
            fx_parts = list(sc.side_effects)
            if sc.notes:
                fx_parts.append(sc.notes)
            fx_txt = _md_cell("; ".join(fx_parts)) if fx_parts else "—"
            lines.append(
                f"| `{sc.kind}` | `{sc.status.value.upper()}` | `{_md_cell(sc.symbol)}` | `{_md_cell(sc.module_id)}` | {guards_txt} | {fx_txt} |"
            )
    else:
        lines.append(
            "_No public HTTP routes, CLI commands, exported contract schemas, or external boundaries changed._"
        )

    if sm.hotspots:
        lines.extend(
            [
                "",
                "### Ranked Review Risk Hotspots",
                "",
                "| Rank | Module | Status | Risk | Blast Radius & Architectural Signals |",
                "| :---: | :--- | :---: | :---: | :--- |",
            ]
        )
        for hs in sm.hotspots:
            lines.append(
                f"| **#{hs.rank}** | `{_md_cell(hs.relative_path)}` | `{hs.status.value.upper()}` | **{hs.risk_score:.0f}/100** | {_md_cell('; '.join(hs.reasons))} |"
            )

    if sm.boundary_shifts:
        lines.append("\n### Container & External Boundary Shifts")
        for b_sh in sm.boundary_shifts:
            lines.append(f"- {b_sh}")
    return lines


def _md_temporal_flow_section(diff_result: ChangesetDiffResult) -> list[str]:
    """Flow summary, Mermaid sequence diagram, caller watchlist and remediation playbook."""
    tf = diff_result.temporal_flow
    lines = [
        "",
        "---",
        "",
        "## Temporal Runtime Sequence & Data-Flow",
        "",
    ]
    if tf.flow_summary:
        lines.extend([tf.flow_summary, ""])

    lines.extend(_render_mermaid_sequence_diagram(tf.traces))

    if tf.caller_watchlist:
        lines.extend(["", "### Upstream Caller Watchlist", ""])
        for cw in tf.caller_watchlist:
            sym_tag = (
                f" *(coupled: `{', '.join(cw.coupled_symbols)}`)*" if cw.coupled_symbols else ""
            )
            lines.append(f"- **`{cw.caller_path}`**{sym_tag}: {cw.advice}")

    if tf.remediation_playbook:
        lines.extend(["", "### Actionable Remediation Playbook", ""])
        for rem in tf.remediation_playbook:
            lines.append(f"- **`{rem.rule_id}` ({rem.severity}) — {rem.title}**")
            for st in rem.steps:
                lines.append(f"  1. {st}")
    return lines


def _md_goal_section(diff_result: ChangesetDiffResult) -> list[str]:
    """Goal verdict, behavioral slices, requirements, wiring checks and VLM observations."""
    ge = diff_result.goal_evaluation
    lines = ["", "---", "", "## Goal Achievement & Behavioral Evidence Slices", ""]
    lines.append(f"- **Verdict:** `{ge.verdict.value}` ({ge.summary})")
    if ge.hollow_stubs_detected:
        stubs_inline = ", ".join(f"`{s}`" for s in ge.hollow_stubs_detected)
        lines.append(
            f"- **⚠️ Hollow Stubs Detected (Caps Goal Verdict at `PARTIALLY_ACHIEVED`):** {stubs_inline}"
        )

    lines.extend(_md_behavioral_slices(diff_result))

    if ge.requirements:
        lines.extend(
            [
                "",
                "### Requirement Traceability Checklist",
                "",
                "| Status | Requirement | AST / Behavioral Evidence |",
                "| :---: | :--- | :--- |",
            ]
        )
        for r in ge.requirements:
            ev = _md_cell(", ".join(f"`{e}`" for e in r.evidence)) or "—"
            note_sfx = f" *({_md_cell(r.notes)})*" if r.notes else ""
            lines.append(f"| **{r.status}** | {_md_cell(r.requirement)}{note_sfx} | {ev} |")

    if ge.wiring_checks:
        lines.append("")
        for wc in ge.wiring_checks:
            lines.append(f"- **[{wc.status}] `{wc.kind}`**: {wc.detail}")

    if ge.visual_observations:
        lines.extend(["", "### VLM Architectural Observations", ""])
        for obs in ge.visual_observations:
            lines.append(f"- {obs}")
    return lines


def _md_behavioral_slices(diff_result: ChangesetDiffResult) -> list[str]:
    ge = diff_result.goal_evaluation
    if not ge.behavioral_slices:
        return []
    lines = [
        "",
        "### Behavioral Evidence Slices",
        "",
        "| Subject | Module | Call Chain | Mutated Contracts | Side Effects | Reaching Tests | Status |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :---: |",
    ]
    for sl in ge.behavioral_slices:
        chain_txt = " -> ".join(sl.call_chain[:4]) if sl.call_chain else "—"
        contracts_txt = ", ".join(sl.mutated_contracts) if sl.mutated_contracts else "—"
        fx_txt = ", ".join(sl.external_side_effects) if sl.external_side_effects else "—"
        tests_txt = ", ".join(sl.reaching_test_files) if sl.reaching_test_files else "—"
        st_flag = "🔴 `HOLLOW_STUB`" if sl.is_hollow_stub else "🟢 `IMPLEMENTED`"
        lines.append(
            f"| `{_md_cell(sl.subject)}` | `{sl.module_id}` | `{_md_cell(chain_txt)}` | `{_md_cell(contracts_txt)}` | `{_md_cell(fx_txt)}` | `{_md_cell(tests_txt)}` | {st_flag} |"
        )
    return lines


def _render_markdown_dsm_table(diff_result: ChangesetDiffResult) -> list[str]:
    sm = diff_result.surface_matrix
    layers = list(sm.layer_order)
    if not layers and diff_result.component_diffs:
        layers = [c.dominant_namespace or c.id for c in diff_result.component_diffs]
    if not layers:
        return ["_No architectural layers discovered._"]

    cell_map: dict[tuple[str, str], MatrixCell] = {
        (mc.row_layer, mc.col_layer): mc for mc in sm.matrix_cells
    }
    col_codes = [f"L{i + 1}" for i in range(len(layers))]
    header_row = (
        "| Source \\ Target | "
        + " | ".join(f"**{code}** (`{lyr}`)" for code, lyr in zip(col_codes, layers, strict=True))
        + " |"
    )
    align_row = "| :--- | " + " | ".join(":---:" for _ in layers) + " |"

    out = ["### Ordered Layer Dependency Matrix", "", header_row, align_row]
    for r_idx, r_lyr in enumerate(layers):
        row_cells: list[str] = []
        for c_idx, c_lyr in enumerate(layers):
            if r_idx == c_idx:
                row_cells.append("`LAYER`")
                continue
            mc = cell_map.get((r_lyr, c_lyr))
            if mc is None or (mc.weight_after <= 0 and mc.weight_before <= 0):
                row_cells.append("·" if r_idx < c_idx else "—")
            elif mc.is_upward_violation or (r_idx > c_idx and mc.weight_after > 0):
                row_cells.append(f"🔴 **`! UPWARD` ({mc.weight_after:.1f})**")
            elif mc.is_zero_precedent and mc.weight_after > 0:
                row_cells.append(f"🟡 **`0-PREC` (+{mc.weight_after:.1f})**")
            elif mc.weight_delta > 0 or mc.added_edge_count > 0:
                row_cells.append(f"🟢 **`+{mc.weight_delta:.1f}` ({mc.weight_after:.1f})**")
            elif mc.weight_after == 0 and mc.weight_before > 0:
                row_cells.append(f"`-{mc.weight_before:.1f} DEL`")
            else:
                row_cells.append(f"`{mc.weight_after:.1f}`")
        out.append(f"| **{col_codes[r_idx]} `{r_lyr}`** | " + " | ".join(row_cells) + " |")
    return out


def _render_mermaid_sequence_diagram(traces: list[TemporalFlowTrace]) -> list[str]:
    out = [
        "### Runtime Sequence Diagram (Mermaid)",
        "",
        "```mermaid",
        "sequenceDiagram",
    ]
    if not traces:
        out.extend(
            [
                '    participant Actor as "Actor / Trigger"',
                '    participant System as "Application"',
                "    Note over Actor,System: Zero modified runtime execution traces in changeset",
                "```",
            ]
        )
        return out

    # Collect ordered participants across top 3 traces
    participants: list[tuple[str, str]] = [("P_Actor", "Actor / Trigger")]
    seen_ids: set[str] = {"P_Actor"}

    top_traces = traces[:3]
    for tr in top_traces:
        for st in tr.steps:
            if st.lifeline_role.strip().lower() == "actor":
                continue
            pid = "P_" + (_safe_id(st.lifeline_id or st.lifeline_label) or "step")
            if pid not in seen_ids:
                seen_ids.add(pid)
                lbl = f"{st.lifeline_role.title()}: {st.lifeline_label}"
                participants.append((pid, _mermaid_esc(lbl)))

    if len(participants) == 1:
        participants.append(("P_Entry", "Entrypoint"))

    for pid, p_label in participants:
        out.append(f'    participant {pid} as "{p_label}"')

    for t_idx, tr in enumerate(top_traces, start=1):
        first_pid = participants[0][0]
        last_pid = participants[-1][0]
        out.append(
            f"    Note over {first_pid},{last_pid}: Trace #{t_idx} - {_mermaid_esc(tr.title)}"
        )
        prev_pid = "P_Actor"
        if not tr.steps:
            out.append(
                f"    P_Actor->>{participants[1][0]}: {_mermaid_esc(tr.trigger_label or 'invoke()')}"
            )
            continue
        for st in tr.steps:
            if st.lifeline_role.strip().lower() == "actor":
                prev_pid = "P_Actor"
                continue
            curr_pid = "P_" + (_safe_id(st.lifeline_id or st.lifeline_label) or "step")
            msg_bits = [f"{st.step_index}. {st.action_label}"]
            if st.contract_payload:
                msg_bits.append(f"[{st.contract_payload}]")
            if st.side_effect:
                msg_bits.append(f"(FX: {st.side_effect})")
            if st.is_stub_or_violation:
                msg_bits.append("! STUB/VIOLATION")
            arrow_op = "--x" if st.is_stub_or_violation else "->>"
            out.append(f"    {prev_pid}{arrow_op}{curr_pid}: {_mermaid_esc(' '.join(msg_bits))}")
            prev_pid = curr_pid

    out.append("```")
    return out
