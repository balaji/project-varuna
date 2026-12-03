"""Layout for the V2 Temporal Runtime Sequence & Data-Flow scene (up to three trace panels)."""

from __future__ import annotations

from varuna.emitters.visual.palette import (
    LIFELINE_ROLES,
    SEQUENCE_DEFAULT_COLORS,
    SEQUENCE_ORIGIN_COLORS,
    SEQUENCE_STATUS_COLORS,
    SEQUENCE_VIOLATION_COLORS,
)
from varuna.emitters.visual.scene import (
    HEADER_HEIGHT,
    LifelineColumnBox,
    SequenceActivationBox,
    SequenceCallArrow,
    TemporalFlowScene,
    TracePanelLayout,
)
from varuna.emitters.visual.text import _ref_label, _truncate
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    ChangeStatus,
    FlowStep,
    TemporalFlowTrace,
    TemporalSequenceFlowView,
)

# --- Canvas ---
CANVAS_W = 1180.0
MARGIN_X = 28.0
PANELS_TOP_GAP = 24.0
MAX_TRACES = 3
PANEL_GAP = 24.0
FOOTER_H = 34.0
FOOTER_MAX_CHARS = 148
CANVAS_MIN_H = 520.0
CANVAS_BOTTOM_PAD = 18.0

# --- Empty-state placeholder panel ---
EMPTY_PANEL_H = 264.0
EMPTY_STEM_BOTTOM_PAD = 22.0
EMPTY_PANEL_GAP = 22.0

# --- Trace panel rows ---
ROW_STRIDE = 64.0
HEADER_BAND_H = 40.0
HEADER_BAND_GAP = 12.0
LIFELINE_HDR_H = 46.0
FIRST_CALL_OFFSET = 44.0
BOTTOM_PAD = 34.0
STEM_BOTTOM_PAD = 18.0

# --- Activation bars & call arrows ---
ORIGIN_BAR_HALF_W = 6.0
ORIGIN_BAR_HALF_H = 14.0
ACTIVATION_HALF_W = 7.0
ACTIVATION_HALF_H = 18.0
SELF_CALL_SPAN = 180.0
LABEL_SPAN_PAD = 26.0
LABEL_CHAR_PX = 6.6
LABEL_MIN_CHARS = 22

# --- Lifeline headers ---
LIFELINE_HDR_W = 192.0
LIFELINE_HDR_TOP = 52.0
LIFELINE_SIDE_PAD = 24.0

# Lifeline column indices (see `LIFELINE_ROLES`).
ACTOR_COL = 0
ENTRYPOINT_COL = 1
SERVICE_COL = 2
REPOSITORY_COL = 3
BOUNDARY_COL = 4


def build_temporal_flow_scene(diff_result: ChangesetDiffResult) -> TemporalFlowScene:
    """Build deterministic V2 Temporal Runtime Sequence & Data-Flow Diagram (up to top 3 traces)."""
    al = diff_result.alignment
    tf = diff_result.temporal_flow

    panel_w = CANVAS_W - MARGIN_X * 2
    curr_y = HEADER_HEIGHT + PANELS_TOP_GAP
    trace_panels, curr_y = _layout_trace_panels(tf.traces[:MAX_TRACES], panel_w, curr_y)

    footer_banner = ""
    footer_y = curr_y
    extra_parts = _footer_parts(tf)
    if extra_parts:
        footer_banner = _truncate("  |  ".join(extra_parts), FOOTER_MAX_CHARS)
        curr_y += FOOTER_H

    canvas_h = max(CANVAS_MIN_H, curr_y + CANVAS_BOTTOM_PAD)
    banner = (
        f"Fitness Gate: {al.fitness_gate.value}  |  Traces: {len(tf.traces)}  |  "
        f"Caller Watchlist: {len(tf.caller_watchlist)}  |  "
        f"Hollow Stubs: {len(diff_result.goal_evaluation.hollow_stubs_detected)}"
    )

    return TemporalFlowScene(
        scene_id="temporal_sequence_flow",
        title=f"Temporal Runtime Sequence & Data-Flow — {diff_result.project_name}",
        subtitle=(
            f"Changeset: {_ref_label(diff_result.changeset)} · "
            "Ordered Runtime Call Chains, Contracts & Side Effects"
        ),
        verdict=al.verdict,
        score=al.score,
        fitness_gate=al.fitness_gate,
        metrics_banner=banner,
        width=CANVAS_W,
        height=canvas_h,
        trace_panels=trace_panels,
        footer_banner=footer_banner,
        footer_y=footer_y,
    )


def _layout_trace_panels(
    traces: list[TemporalFlowTrace], panel_w: float, curr_y: float
) -> tuple[list[TracePanelLayout], float]:
    """Stack one panel per trace (or the empty-state panel); return panels and the next free y."""
    if not traces:
        return [_empty_trace_panel(panel_w, curr_y)], curr_y + (EMPTY_PANEL_H + EMPTY_PANEL_GAP)

    trace_panels: list[TracePanelLayout] = []
    for t_idx, trace in enumerate(traces, start=1):
        panel = _layout_single_trace_panel(
            trace=trace,
            trace_idx=t_idx,
            panel_x=MARGIN_X,
            panel_y=curr_y,
            panel_w=panel_w,
        )
        trace_panels.append(panel)
        curr_y += panel.height + PANEL_GAP
    return trace_panels, curr_y


def _empty_trace_panel(panel_w: float, curr_y: float) -> TracePanelLayout:
    """Clean empty-state sequence diagram panel with all 5 canonical lifelines."""
    lifelines = _build_lifeline_columns(
        panel_x=MARGIN_X,
        panel_y=curr_y,
        panel_w=panel_w,
        stem_bottom_y=curr_y + EMPTY_PANEL_H - EMPTY_STEM_BOTTOM_PAD,
        col_instances={},
    )
    return TracePanelLayout(
        trace_idx=1,
        title="Runtime Execution Sequence — Baseline Unchanged",
        trigger_badge="0 Modified Traces",
        x=MARGIN_X,
        y=curr_y,
        width=panel_w,
        height=EMPTY_PANEL_H,
        lifelines=lifelines,
        is_empty_placeholder=True,
        empty_title="Zero Modified Runtime Execution Traces in Changeset",
        empty_subtitle="No entrypoint-to-sink call chains or data contracts were altered relative to baseline.",
    )


def _footer_parts(tf: TemporalSequenceFlowView) -> list[str]:
    extra_parts: list[str] = []
    if len(tf.traces) > MAX_TRACES:
        extra_parts.append(f"+{len(tf.traces) - MAX_TRACES} additional trace(s) in HTML/Markdown")
    if tf.caller_watchlist:
        extra_parts.append(f"Upstream Caller Watchlist: {len(tf.caller_watchlist)} caller(s)")
    if tf.remediation_playbook:
        extra_parts.append(f"Remediation Steps: {len(tf.remediation_playbook)}")
    if tf.flow_summary:
        extra_parts.append(tf.flow_summary)
    return extra_parts


def _layout_single_trace_panel(
    trace: TemporalFlowTrace,
    trace_idx: int,
    panel_x: float,
    panel_y: float,
    panel_w: float,
) -> TracePanelLayout:
    steps = list(trace.steps)
    col_instances = _collect_lifeline_instances(trace, steps)
    transitions = _build_transitions(trace, steps)

    panel_h = (
        HEADER_BAND_H
        + HEADER_BAND_GAP
        + LIFELINE_HDR_H
        + FIRST_CALL_OFFSET
        + max(1, len(transitions)) * ROW_STRIDE
        + BOTTOM_PAD
    )
    lifelines = _build_lifeline_columns(
        panel_x=panel_x,
        panel_y=panel_y,
        panel_w=panel_w,
        stem_bottom_y=panel_y + panel_h - STEM_BOTTOM_PAD,
        col_instances=col_instances,
    )
    col_cx = {ll.col_idx: ll.center_x for ll in lifelines}

    # Initial actor origin bar at first row
    first_row_y = panel_y + HEADER_BAND_H + HEADER_BAND_GAP + LIFELINE_HDR_H + FIRST_CALL_OFFSET
    origin_fill, origin_stroke = SEQUENCE_ORIGIN_COLORS
    activations: list[SequenceActivationBox] = [
        SequenceActivationBox(
            x=col_cx[ACTOR_COL] - ORIGIN_BAR_HALF_W,
            y=first_row_y - ORIGIN_BAR_HALF_H,
            width=ORIGIN_BAR_HALF_W * 2,
            height=ORIGIN_BAR_HALF_H * 2,
            fill=origin_fill,
            stroke=origin_stroke,
        )
    ]
    calls: list[SequenceCallArrow] = []

    for call_idx, (src_col, dst_col, step) in enumerate(transitions, start=1):
        activation, call = _layout_call(
            call_idx=call_idx,
            step=step,
            sx=col_cx[src_col],
            dx=col_cx[dst_col],
            cy=first_row_y + (call_idx - 1) * ROW_STRIDE,
            is_self=src_col == dst_col,
            is_upward_call=dst_col < src_col,
            dst_instance_count=len(col_instances.get(dst_col, [])),
        )
        activations.append(activation)
        calls.append(call)

    return TracePanelLayout(
        trace_idx=trace_idx,
        title=_truncate(f"Trace #{trace_idx}: {trace.title}", 74),
        trigger_badge=_truncate(f"Trigger: {trace.trigger_label or 'Entrypoint'}", 36),
        x=panel_x,
        y=panel_y,
        width=panel_w,
        height=panel_h,
        lifelines=lifelines,
        activations=activations,
        calls=calls,
    )


def _collect_lifeline_instances(
    trace: TemporalFlowTrace, steps: list[FlowStep]
) -> dict[int, list[str]]:
    """Distinct lifeline instance labels per column, seeded with trigger and terminal boundary."""
    col_instances: dict[int, list[str]] = {}
    for st in steps:
        c_idx = _role_to_lifeline_col(st.lifeline_role)
        lbl = st.lifeline_label.strip()
        if lbl and lbl not in col_instances.get(c_idx, []):
            col_instances.setdefault(c_idx, []).append(lbl)
    if trace.trigger_label and ACTOR_COL not in col_instances:
        col_instances[ACTOR_COL] = [trace.trigger_label]
    if trace.terminal_boundary and BOUNDARY_COL not in col_instances:
        col_instances[BOUNDARY_COL] = [trace.terminal_boundary]
    return col_instances


def _build_transitions(
    trace: TemporalFlowTrace, steps: list[FlowStep]
) -> list[tuple[int, int, FlowStep]]:
    """Build (source column, target column, step) call transitions from the step list."""
    if not steps:
        dummy = FlowStep(
            step_index=1,
            lifeline_id="entrypoint",
            lifeline_label=trace.trigger_label or "Handler",
            lifeline_role="entrypoint",
            action_label=trace.trigger_label or "invoke()",
            status=ChangeStatus.MODIFIED,
        )
        return [(ACTOR_COL, ENTRYPOINT_COL, dummy)]

    transitions: list[tuple[int, int, FlowStep]] = []
    first_col = _role_to_lifeline_col(steps[0].lifeline_role)
    if first_col == ACTOR_COL and len(steps) == 1:
        transitions.append((ACTOR_COL, ENTRYPOINT_COL, steps[0]))
    elif first_col != ACTOR_COL:
        transitions.append((ACTOR_COL, first_col, steps[0]))
    for idx in range(1, len(steps)):
        prev_col = _role_to_lifeline_col(steps[idx - 1].lifeline_role)
        curr_col = _role_to_lifeline_col(steps[idx].lifeline_role)
        transitions.append((prev_col, curr_col, steps[idx]))
    return transitions


def _layout_call(
    call_idx: int,
    step: FlowStep,
    sx: float,
    dx: float,
    cy: float,
    is_self: bool,
    is_upward_call: bool,
    dst_instance_count: int,
) -> tuple[SequenceActivationBox, SequenceCallArrow]:
    """Target activation bar and labelled call arrow for one transition row."""
    is_viol = step.is_stub_or_violation or is_upward_call
    if is_viol:
        act_fill, act_stroke, arr_col = SEQUENCE_VIOLATION_COLORS
    else:
        act_fill, act_stroke, arr_col = SEQUENCE_STATUS_COLORS.get(
            step.status, SEQUENCE_DEFAULT_COLORS
        )

    activation = SequenceActivationBox(
        x=dx - ACTIVATION_HALF_W,
        y=cy - ACTIVATION_HALF_H,
        width=ACTIVATION_HALF_W * 2,
        height=ACTIVATION_HALF_H * 2,
        fill=act_fill,
        stroke=act_stroke,
        is_violation=is_viol,
    )

    # Build concise action label bounded to horizontal span
    span_px = abs(dx - sx) if not is_self else SELF_CALL_SPAN
    max_lbl_chars = max(LABEL_MIN_CHARS, int((span_px - LABEL_SPAN_PAD) / LABEL_CHAR_PX))
    target_hint = ""
    if step.lifeline_label and dst_instance_count > 1:
        target_hint = f" [{step.lifeline_label}]"
    raw_lbl = f"{call_idx}. {step.action_label}{target_hint}"

    from_edge_x = sx + ACTIVATION_HALF_W if dx >= sx else sx - ACTIVATION_HALF_W
    to_edge_x = dx - ACTIVATION_HALF_W if dx > sx else dx + ACTIVATION_HALF_W

    call = SequenceCallArrow(
        step_num=call_idx,
        from_x=from_edge_x,
        to_x=to_edge_x,
        y=cy,
        is_self_call=is_self,
        label=_truncate(raw_lbl, max_lbl_chars),
        color=arr_col,
        dashed=(step.status == ChangeStatus.REMOVED),
        is_violation=is_viol,
        contract_pill=_truncate(f"Contract: {step.contract_payload}", 28)
        if step.contract_payload
        else "",
        side_effect_pill=_truncate(f"FX: {step.side_effect}", 26) if step.side_effect else "",
        violation_pill=_violation_pill(step, is_upward_call),
        entity_id=step.lifeline_id,
    )
    return activation, call


def _violation_pill(step: FlowStep, is_upward_call: bool) -> str:
    if step.is_stub_or_violation:
        return (
            "! STUB"
            if "stub" in step.action_label.lower() or "stub" in step.side_effect.lower()
            else "! STUB / VIOLATION"
        )
    if is_upward_call:
        return "! VIOLATION"
    return ""


def _build_lifeline_columns(
    panel_x: float,
    panel_y: float,
    panel_w: float,
    stem_bottom_y: float,
    col_instances: dict[int, list[str]],
) -> list[LifelineColumnBox]:
    n_cols = len(LIFELINE_ROLES)
    hdr_w = LIFELINE_HDR_W
    hdr_h = LIFELINE_HDR_H
    hdr_y = panel_y + LIFELINE_HDR_TOP
    usable_w = panel_w - LIFELINE_SIDE_PAD * 2
    step_x = (usable_w - hdr_w) / float(max(1, n_cols - 1))

    cols: list[LifelineColumnBox] = []
    for idx, (role_title, fill_c, stroke_c) in enumerate(LIFELINE_ROLES):
        hx = panel_x + LIFELINE_SIDE_PAD + idx * step_x
        cx = hx + hdr_w / 2.0
        inst_list = col_instances.get(idx, [])
        if inst_list:
            inst_sub = ", ".join(inst_list[:2])
            if len(inst_list) > 2:
                inst_sub += f" +{len(inst_list) - 2}"
        else:
            inst_sub = "—"
        cols.append(
            LifelineColumnBox(
                col_idx=idx,
                role_title=role_title,
                instance_subtitle=_truncate(inst_sub, 25),
                center_x=cx,
                header_x=hx,
                header_y=hdr_y,
                header_w=hdr_w,
                header_h=hdr_h,
                stem_top_y=hdr_y + hdr_h,
                stem_bottom_y=stem_bottom_y,
                fill=fill_c,
                stroke=stroke_c,
            )
        )
    return cols


def _role_to_lifeline_col(role: str) -> int:
    r = role.strip().lower()
    if any(k in r for k in ("actor", "trigger", "client", "consumer", "user")):
        return ACTOR_COL
    if any(k in r for k in ("entry", "route", "cli", "controller", "handler", "endpoint", "api")):
        return ENTRYPOINT_COL
    if any(k in r for k in ("repo", "adapter", "contract", "model", "schema", "sink", "dto")):
        return REPOSITORY_COL
    if any(k in r for k in ("ext", "bound", "db", "database", "store", "queue", "http")):
        return BOUNDARY_COL
    return SERVICE_COL
