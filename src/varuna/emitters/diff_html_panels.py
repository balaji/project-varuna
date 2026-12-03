"""Side-panel HTML fragments (Surface/Matrix, Temporal Flow, Goal) for the interactive diff explorer."""

from __future__ import annotations

import html
import json

from varuna.models.diff_schema import ChangesetDiffResult


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _js_arg(text: str) -> str:
    """Encode a value as a JS string literal safe inside a double-quoted HTML attribute.

    html.escape alone is not enough: the browser decodes entities such as &#x27;
    back to quotes before the inline handler runs.
    """
    return html.escape(json.dumps(text), quote=True)


# ---------------------------------------------------------------------------
# Surface & Matrix panel
# ---------------------------------------------------------------------------


def _render_matrix_panel_html(diff_result: ChangesetDiffResult) -> str:
    parts = _matrix_summary_card(diff_result)
    parts.extend(_matrix_precedent_violations(diff_result))
    parts.extend(_matrix_surface_changes(diff_result))
    parts.extend(_matrix_hotspots(diff_result))
    parts.extend(_matrix_ledger(diff_result))
    parts.extend(_matrix_boundary_shifts(diff_result))
    return "\n".join(parts)


def _matrix_summary_card(diff_result: ChangesetDiffResult) -> list[str]:
    sm = diff_result.surface_matrix
    al = diff_result.alignment
    mech_mods = diff_result.collapsed_mechanical_modules

    parts = [
        '<div class="card">',
        f'  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">'
        f"    <h3 style='margin:0;'>Surface &amp; Layer Matrix Summary</h3>"
        f'    <span class="badge-sm sev-{_esc(al.fitness_gate.value)}">Gate: {_esc(al.fitness_gate.value)}</span>'
        f"  </div>",
        f"  <p style='margin:0 0 6px;'>{_esc(sm.executive_summary)}</p>",
        f"  <p style='margin:0;color:#475569;font-size:12px;'>{_esc(sm.cycle_and_layer_summary)}</p>",
    ]
    if mech_mods:
        mech_preview = ", ".join(f"<code>{_esc(m)}</code>" for m in mech_mods[:6])
        if len(mech_mods) > 6:
            mech_preview += f" +{len(mech_mods) - 6} more"
        parts.append(
            f"  <div style='margin-top:8px;font-size:11.5px;color:#475569;'>"
            f"    <span class='badge-sm sev-LOW'>+{len(mech_mods)} Mechanical Hidden</span> {mech_preview}"
            f"  </div>"
        )
    parts.append("</div>")
    return parts


def _matrix_precedent_violations(diff_result: ChangesetDiffResult) -> list[str]:
    al = diff_result.alignment
    parts = [
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Zero-Config Statistical Precedent Violations</h3>"
    ]
    if al.precedent_violations:
        for pv in al.precedent_violations:
            ns_lbl = (
                f"{pv.source_namespace} → {pv.target_namespace}"
                if pv.target_namespace
                else pv.source_namespace
            )
            rem_line = (
                f"<div style='font-size:11.5px;color:#0f172a;margin-top:4px;'><strong>Fix:</strong> {_esc(pv.remediation)}</div>"
                if pv.remediation
                else ""
            )
            parts.append(
                f'<div class="card">'
                f'  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">'
                f"    <strong><code>{_esc(ns_lbl)}</code></strong>"
                f'    <span class="badge-sm sev-MEDIUM">{_esc(pv.outlier_kind)}</span>'
                f"  </div>"
                f'  <div style="font-size:12px;color:#334155;">{_esc(pv.description)}</div>'
                f"  {rem_line}"
                f"</div>"
            )
    else:
        parts.append(
            '<div class="card"><span class="badge-sm sev-PASS">ZERO OUTLIERS</span> All cross-namespace edges and route guards match baseline precedent.</div>'
        )
    return parts


def _matrix_surface_changes(diff_result: ChangesetDiffResult) -> list[str]:
    sm = diff_result.surface_matrix
    parts = [
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Public Surface, Contract &amp; Side-Effect Deltas</h3>"
    ]
    if sm.surface_changes:
        for item in sm.surface_changes:
            sev = (
                "MET"
                if item.status.value == "added"
                else "MISSING"
                if item.status.value == "removed"
                else "CONTRACT"
                if "CONTRACT" in item.kind.upper()
                else "MEDIUM"
            )
            guards = (
                f"<div><strong>Guards:</strong> {_esc(', '.join(item.guards_or_decorators))}</div>"
                if item.guards_or_decorators
                else ""
            )
            fxs = (
                f"<div><strong>Side Effects:</strong> {_esc(', '.join(item.side_effects))}</div>"
                if item.side_effects
                else ""
            )
            notes = f"<div>{_esc(item.notes)}</div>" if item.notes else ""
            parts.append(
                f'<div class="hotspot-row" onclick="inspectEntity(\'module\', {_js_arg(item.module_id)})">'
                f'  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">'
                f"    <strong><code>{_esc(item.symbol)}</code></strong>"
                f'    <span class="badge-sm sev-{sev}">{_esc(item.kind)} · {_esc(item.status.value.upper())}</span>'
                f"  </div>"
                f'  <div style="font-size:11.5px;color:#475569;margin-top:4px;">Module: <code>{_esc(item.module_id)}</code>{guards}{fxs}{notes}</div>'
                f"</div>"
            )
    else:
        parts.append(
            "<p style='color:#64748b;'>No public routes, CLI commands, exported contract schemas, or external side effects changed.</p>"
        )
    return parts


def _matrix_hotspots(diff_result: ChangesetDiffResult) -> list[str]:
    sm = diff_result.surface_matrix
    parts = [
        "<h3 style='font-size:14px;margin:16px 0 8px;'>Ranked Review Risk Hotspots (Click to Inspect)</h3>"
    ]
    if sm.hotspots:
        for hs in sm.hotspots:
            reasons_html = " · ".join(_esc(r) for r in hs.reasons[:3])
            parts.append(
                f'<div class="hotspot-row" onclick="inspectEntity(\'module\', {_js_arg(hs.module_id)})">'
                f'  <div style="display:flex;justify-content:space-between;align-items:center;">'
                f"    <strong>#{hs.rank} <code>{_esc(hs.relative_path)}</code></strong>"
                f'    <span class="badge-sm sev-{"HIGH" if hs.risk_score >= 60 else "MEDIUM" if hs.risk_score >= 35 else "LOW"}">Risk {hs.risk_score:.0f}/100</span>'
                f"  </div>"
                f'  <div style="font-size:12px;color:#475569;margin-top:4px;">{reasons_html}</div>'
                f"</div>"
            )
    else:
        parts.append("<p style='color:#64748b;'>Zero substantive source modules to rank.</p>")
    return parts


def _matrix_ledger(diff_result: ChangesetDiffResult) -> list[str]:
    al = diff_result.alignment
    parts = ["<h3 style='font-size:14px;margin:16px 0 8px;'>Deterministic Alignment Ledger</h3>"]
    if al.ledger:
        for item in al.ledger:
            pts_str = f"{item.points_delta:+.0f} pts" if item.points_delta < 0 else "BONUS"
            parts.append(
                f'<div class="card">'
                f'  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">'
                f"    <strong>{_esc(item.title)}</strong>"
                f'    <span class="badge-sm sev-{_esc(item.severity)}">{_esc(item.severity)} · {pts_str}</span>'
                f"  </div>"
                f'  <div style="font-size:12px;color:#334155;">{_esc(item.description)}</div>'
                f"</div>"
            )
    else:
        parts.append(
            '<div class="card"><span class="badge-sm sev-PASS">100/100 CLEAN</span> Zero architectural alignment deductions.</div>'
        )
    return parts


def _matrix_boundary_shifts(diff_result: ChangesetDiffResult) -> list[str]:
    sm = diff_result.surface_matrix
    parts: list[str] = []
    if sm.boundary_shifts:
        parts.append(
            "<h3 style='font-size:14px;margin:16px 0 8px;'>Container &amp; External Boundary Shifts</h3><ul>"
        )
        for sh in sm.boundary_shifts:
            parts.append(f"<li>{_esc(sh)}</li>")
        parts.append("</ul>")
    return parts


# ---------------------------------------------------------------------------
# Temporal Flow panel
# ---------------------------------------------------------------------------


def _render_flow_panel_html(diff_result: ChangesetDiffResult) -> str:
    tf = diff_result.temporal_flow
    parts = [
        '<div class="card">',
        "  <h3>Runtime Sequence &amp; Data-Flow Summary</h3>",
        f"  <p style='margin:0;'>{_esc(tf.flow_summary)}</p>",
        "</div>",
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Ordered Runtime Execution Traces</h3>",
    ]
    parts.extend(_flow_traces(diff_result))
    parts.extend(_flow_caller_watchlist(diff_result))
    parts.extend(_flow_remediation_playbook(diff_result))
    return "\n".join(parts)


def _flow_traces(diff_result: ChangesetDiffResult) -> list[str]:
    tf = diff_result.temporal_flow
    parts: list[str] = []
    if tf.traces:
        for tr in tf.traces:
            step_lines: list[str] = []
            for st in tr.steps:
                extras: list[str] = []
                if st.contract_payload:
                    extras.append(f"contract={st.contract_payload}")
                if st.side_effect:
                    extras.append(f"fx={st.side_effect}")
                if st.is_stub_or_violation:
                    extras.append("! STUB/VIOLATION")
                ext_str = f" ({', '.join(extras)})" if extras else ""
                step_lines.append(
                    f"{st.step_index}. [{st.lifeline_role}] {st.lifeline_label}: {st.action_label}{ext_str}"
                )
            chain_block = "\n".join(step_lines)
            parts.append(
                f'<div class="card">'
                f'  <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">'
                f"    <strong>{_esc(tr.title)}</strong>"
                f'    <span class="badge-sm sev-LOW">Trigger: {_esc(tr.trigger_label)}</span>'
                f"  </div>"
                f'  <pre class="trace-chain">{_esc(chain_block)}</pre>'
                f"</div>"
            )
    else:
        parts.append(
            "<p style='color:#64748b;'>No modified runtime execution paths in this changeset.</p>"
        )
    return parts


def _flow_caller_watchlist(diff_result: ChangesetDiffResult) -> list[str]:
    tf = diff_result.temporal_flow
    parts = [
        "<h3 style='font-size:14px;margin:16px 0 8px;'>Symbol-Sliced Upstream Caller Watchlist</h3>"
    ]
    if tf.caller_watchlist:
        for cw in tf.caller_watchlist:
            syms = (
                f"<div style='margin-top:3px;font-size:11.5px;color:#6b21a8;'>Coupled symbols: <code>{_esc(', '.join(cw.coupled_symbols))}</code></div>"
                if cw.coupled_symbols
                else ""
            )
            parts.append(
                f'<div class="card">'
                f"  <strong><code>{_esc(cw.caller_path)}</code></strong>"
                f"  {syms}"
                f'  <div style="font-size:12px;color:#334155;margin-top:4px;">{_esc(cw.advice)}</div>'
                f"</div>"
            )
    else:
        parts.append(
            "<p style='color:#64748b;'>No untouched upstream callers tainted by contract or symbol changes.</p>"
        )
    return parts


def _flow_remediation_playbook(diff_result: ChangesetDiffResult) -> list[str]:
    tf = diff_result.temporal_flow
    parts: list[str] = []
    if tf.remediation_playbook:
        parts.append(
            "<h3 style='font-size:14px;margin:16px 0 8px;'>Actionable Remediation Playbook</h3>"
        )
        for rem in tf.remediation_playbook:
            steps_li = "".join(f"<li>{_esc(s)}</li>" for s in rem.steps)
            parts.append(
                f'<div class="card">'
                f'  <span class="badge-sm sev-{_esc(rem.severity)}">{_esc(rem.rule_id)}</span> '
                f"  <strong>{_esc(rem.title)}</strong>"
                f'  <ol style="margin:6px 0 0;padding-left:18px;font-size:12px;">{steps_li}</ol>'
                f"</div>"
            )
    return parts


# ---------------------------------------------------------------------------
# Goal & Slices panel
# ---------------------------------------------------------------------------


def _render_goal_panel_html(diff_result: ChangesetDiffResult) -> str:
    parts = _goal_summary_card(diff_result)
    parts.extend(_goal_behavioral_slices(diff_result))
    parts.extend(_goal_requirements(diff_result))
    parts.extend(_goal_wiring_and_observations(diff_result))
    return "\n".join(parts)


def _goal_summary_card(diff_result: ChangesetDiffResult) -> list[str]:
    ge = diff_result.goal_evaluation
    parts = [
        '<div class="card">',
        f"  <h3>Goal Evaluation: {_esc(ge.verdict.value)}</h3>",
        f"  <p style='margin:0 0 6px;font-size:12px;color:#475569;'>Source: <code>{_esc(ge.goal_source.value)}</code> · LLM/VLM Enriched: <code>{ge.evaluated_by_llm}</code></p>",
        f"  <p style='margin:0;'>{_esc(ge.summary)}</p>",
    ]
    if ge.goal_text:
        parts.append(
            f"  <pre class='patch' style='margin-top:8px;white-space:pre-wrap;'>{_esc(ge.goal_text)}</pre>"
        )
    if ge.hollow_stubs_detected:
        stubs_str = ", ".join(f"<code>{_esc(s)}</code>" for s in ge.hollow_stubs_detected)
        parts.append(
            f"  <div style='margin-top:8px;padding:8px 10px;background:#fef2f2;border:1px solid #fca5a5;border-radius:6px;color:#dc2626;font-size:12px;'>"
            f"    <strong>! Hollow Stubs Detected (Blocks ACHIEVED):</strong> {stubs_str}"
            f"  </div>"
        )
    parts.append("</div>")
    return parts


def _goal_behavioral_slices(diff_result: ChangesetDiffResult) -> list[str]:
    ge = diff_result.goal_evaluation
    parts = ["<h3 style='font-size:14px;margin:14px 0 8px;'>Behavioral Goal Evidence Slices</h3>"]
    if ge.behavioral_slices:
        for sl in ge.behavioral_slices:
            stub_badge = (
                '<span class="badge-sm sev-CRITICAL">! HOLLOW STUB</span>'
                if sl.is_hollow_stub
                else '<span class="badge-sm sev-PASS">IMPLEMENTED</span>'
            )
            chain = " → ".join(sl.call_chain) if sl.call_chain else "—"
            contracts = ", ".join(sl.mutated_contracts) if sl.mutated_contracts else "—"
            fxs = ", ".join(sl.external_side_effects) if sl.external_side_effects else "—"
            tests = ", ".join(sl.reaching_test_files) if sl.reaching_test_files else "None detected"
            parts.append(
                f'<div class="hotspot-row" onclick="inspectEntity(\'module\', {_js_arg(sl.module_id)})">'
                f'  <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">'
                f"    <strong><code>{_esc(sl.subject)}</code></strong>"
                f"    {stub_badge}"
                f"  </div>"
                f'  <div style="font-size:11.5px;color:#475569;margin-top:4px;">'
                f"    <div><strong>Call Chain:</strong> <code>{_esc(chain)}</code></div>"
                f"    <div><strong>Contracts:</strong> <code>{_esc(contracts)}</code> · <strong>Side Effects:</strong> <code>{_esc(fxs)}</code></div>"
                f"    <div><strong>Reaching Tests:</strong> <code>{_esc(tests)}</code></div>"
                f"  </div>"
                f"</div>"
            )
    else:
        parts.append(
            "<p style='color:#64748b;'>No behavioral slices extracted for this changeset.</p>"
        )
    return parts


def _goal_requirements(diff_result: ChangesetDiffResult) -> list[str]:
    ge = diff_result.goal_evaluation
    parts: list[str] = []
    if ge.requirements:
        parts.append(
            "<h3 style='font-size:14px;margin:14px 0 8px;'>Requirement Traceability Checklist</h3>"
        )
        for req in ge.requirements:
            ev_str = ", ".join(f"<code>{_esc(e)}</code>" for e in req.evidence) or "—"
            parts.append(
                f'<div class="card">'
                f'  <div style="display:flex;justify-content:space-between;gap:8px;">'
                f"    <strong>{_esc(req.requirement)}</strong>"
                f'    <span class="badge-sm sev-{_esc(req.status)}">{_esc(req.status)}</span>'
                f"  </div>"
                f'  <div style="font-size:12px;color:#475569;margin-top:4px;">Evidence: {ev_str}</div>'
                f'  <div style="font-size:11.5px;color:#64748b;margin-top:2px;">{_esc(req.notes)}</div>'
                f"</div>"
            )
    return parts


def _goal_wiring_and_observations(diff_result: ChangesetDiffResult) -> list[str]:
    ge = diff_result.goal_evaluation
    parts: list[str] = []
    if ge.wiring_checks:
        parts.append(
            "<h3 style='font-size:14px;margin:14px 0 8px;'>Deterministic Structural Wiring Checks</h3>"
        )
        for wc in ge.wiring_checks:
            parts.append(
                f'<div class="card">'
                f'  <span class="badge-sm sev-{_esc(wc.status)}">{_esc(wc.status)}</span> '
                f"  <strong>{_esc(wc.kind)}</strong>: {_esc(wc.detail)}"
                f"</div>"
            )

    if ge.visual_observations:
        parts.append(
            "<h3 style='font-size:14px;margin:14px 0 8px;'>VLM Architectural Observations</h3><ul>"
        )
        for obs in ge.visual_observations:
            parts.append(f"<li>{_esc(obs)}</li>")
        parts.append("</ul>")
    return parts
