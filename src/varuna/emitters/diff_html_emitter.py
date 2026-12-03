"""Self-contained offline interactive HTML Changeset Architecture Explorer (`varuna-diff.html`)."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from pathlib import Path

from varuna.emitters.diff_html_panels import (
    _esc,
    _render_flow_panel_html,
    _render_goal_panel_html,
    _render_matrix_panel_html,
)
from varuna.emitters.diff_html_panels import _js_arg as _js_arg
from varuna.emitters.diff_visual_emitter import (
    render_scene_svg,
    render_surface_matrix_svg,
    render_temporal_flow_svg,
)
from varuna.emitters.visual_layout import (
    FITNESS_GATE_COLORS,
    VERDICT_COLORS,
    build_c3_diff_scene,
    build_c4_blast_radius_scene,
)
from varuna.models.diff_schema import (
    ChangesetDiffResult,
    GoalVerdict,
    ViewLens,
)


def emit_interactive_diff_html(
    diff_result: ChangesetDiffResult,
    output_path: Path,
    default_view: ViewLens = ViewLens.ALL,
) -> Path:
    """Render and write self-contained interactive V2 `varuna-diff.html`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    content = generate_interactive_diff_html(diff_result, default_view=default_view)
    output_path.write_text(content, encoding="utf-8")
    return output_path


def generate_interactive_diff_html(
    diff_result: ChangesetDiffResult,
    default_view: ViewLens = ViewLens.ALL,
) -> str:
    """Generate standalone HTML explorer with V2 DSM, Sequence Flow, C4 Blast Radius, and C3 Container views."""
    templates_html = _render_svg_templates_html(diff_result)

    if default_view == ViewLens.TEMPORAL_FLOW:
        initial_diagram = "flow"
        initial_tab = "flow"
    else:
        initial_diagram = "matrix"
        initial_tab = "matrix"

    return "".join(
        [
            _render_head_html(diff_result),
            _render_header_html(diff_result),
            _render_workspace_html(diff_result, initial_diagram, initial_tab),
            templates_html,
            _render_script_html(diff_result, initial_diagram),
            "</body>\n</html>\n",
        ]
    )


@cache
def _load_static_asset(name: str) -> str:
    """Read a static CSS/JS asset shipped as package data under `varuna/emitters/templates/`."""
    return (files("varuna.emitters") / "templates" / name).read_text(encoding="utf-8")


def _render_svg_templates_html(diff_result: ChangesetDiffResult) -> str:
    svg_matrix = render_surface_matrix_svg(diff_result, interactive_attrs=True)
    svg_flow = render_temporal_flow_svg(diff_result, interactive_attrs=True)
    svg_c3 = render_scene_svg(build_c3_diff_scene(diff_result), interactive_attrs=True)
    svg_c4_h0 = render_scene_svg(
        build_c4_blast_radius_scene(diff_result, hop_level=0), interactive_attrs=True
    )
    svg_c4_h1 = render_scene_svg(
        build_c4_blast_radius_scene(diff_result, hop_level=1), interactive_attrs=True
    )
    svg_c4_h2 = render_scene_svg(
        build_c4_blast_radius_scene(diff_result, hop_level=2), interactive_attrs=True
    )
    return f"""<template id="tpl-matrix">{svg_matrix}</template>
<template id="tpl-flow">{svg_flow}</template>
<template id="tpl-c3">{svg_c3}</template>
<template id="tpl-c4-0">{svg_c4_h0}</template>
<template id="tpl-c4-1">{svg_c4_h1}</template>
<template id="tpl-c4-2">{svg_c4_h2}</template>

"""


def _render_head_html(diff_result: ChangesetDiffResult) -> str:
    css = _load_static_asset("diff_explorer.css")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Varuna Architectural Diff Explorer — {_esc(diff_result.project_name)}</title>
<style>
{css}</style>
</head>
<body>
"""


def _render_header_html(diff_result: ChangesetDiffResult) -> str:
    al = diff_result.alignment
    ge = diff_result.goal_evaluation
    cs = diff_result.changeset
    v_fg, v_bg = VERDICT_COLORS[al.verdict]
    fg_fg, fg_bg = FITNESS_GATE_COLORS[al.fitness_gate]
    g_fg, g_bg = _goal_colors(ge.verdict)
    ref_str = f"{cs.base_ref[:12]} → {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    mech_cnt = len(diff_result.collapsed_mechanical_modules)

    return f"""<header>
  <div class="brand">
    <h1>Project Varuna — Changeset Architecture Explorer: {_esc(diff_result.project_name)}</h1>
    <p>Changeset <strong>{_esc(ref_str)}</strong> · {len(diff_result.changed_module_ids)} touched module(s) (+{cs.total_lines_added}/-{cs.total_lines_removed} LOC)</p>
  </div>
  <div class="kpis">
    <span class="pill" style="background:{fg_bg};color:{fg_fg};border-color:{fg_fg};">
      Fitness Gate: {al.fitness_gate.value}
    </span>
    <span class="pill" style="background:{v_bg};color:{v_fg};border-color:{v_fg};">
      Alignment: {al.verdict.value} ({al.score:.0f}/100)
    </span>
    <span class="pill" style="background:{g_bg};color:{g_fg};border-color:{g_fg};">
      Goal: {ge.verdict.value}
    </span>
    <span class="kpi-chip" title="Formatting, comment, docstring, or type-only edits collapsed out of blast radius">
      Mechanical Hidden: <strong>{mech_cnt}</strong>
    </span>
    <span class="kpi-chip">Modularity Q: <strong>{al.modularity_after:.3f}</strong> ({al.modularity_delta:+.3f})</span>
  </div>
</header>

"""


def _render_workspace_html(
    diff_result: ChangesetDiffResult, initial_diagram: str, initial_tab: str
) -> str:
    matrix_panel_html = _render_matrix_panel_html(diff_result)
    flow_panel_html = _render_flow_panel_html(diff_result)
    goal_panel_html = _render_goal_panel_html(diff_result)

    return f"""<div class="workspace">
  <div class="canvas-col">
    <div class="toolbar">
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <div class="btn-group" id="viewSwitcher">
          <button class="ctrl {"active" if initial_diagram == "matrix" else ""}" data-mode="matrix" onclick="switchDiagram('matrix')">Surface / Layer Matrix</button>
          <button class="ctrl {"active" if initial_diagram == "flow" else ""}" data-mode="flow" onclick="switchDiagram('flow')">Temporal Sequence Flow</button>
          <button class="ctrl" data-mode="c4" onclick="switchDiagram('c4')">C4 Blast Radius (0/1/2-Hop)</button>
          <button class="ctrl" data-mode="c3" onclick="switchDiagram('c3')">C3 Container Map</button>
        </div>
        <div class="btn-group" id="hopSwitcher" style="display:none;">
          <button class="ctrl" onclick="setHop(0)">0-Hop</button>
          <button class="ctrl active" onclick="setHop(1)">1-Hop</button>
          <button class="ctrl" onclick="setHop(2)">2-Hop</button>
        </div>
      </div>
      <div class="btn-group">
        <button class="ctrl" onclick="zoomBy(0.85)">&minus;</button>
        <button class="ctrl" onclick="resetZoom()">Fit</button>
        <button class="ctrl" onclick="zoomBy(1.18)">+</button>
      </div>
    </div>
    <div class="viewport" id="viewport">
      <div id="svgStage"></div>
    </div>
  </div>

  <div class="side-col">
    <div class="tabs">
      <button class="tab-btn {"active" if initial_tab == "matrix" else ""}" data-tab="matrix" onclick="openTab('matrix')">Surface &amp; Matrix</button>
      <button class="tab-btn {"active" if initial_tab == "flow" else ""}" data-tab="flow" onclick="openTab('flow')">Temporal Flow</button>
      <button class="tab-btn" data-tab="goal" onclick="openTab('goal')">Goal &amp; Slices</button>
      <button class="tab-btn" data-tab="inspector" onclick="openTab('inspector')">Inspector</button>
    </div>
    <div class="tab-body">
      <div class="tab-pane {"active" if initial_tab == "matrix" else ""}" id="pane-matrix">{matrix_panel_html}</div>
      <div class="tab-pane {"active" if initial_tab == "flow" else ""}" id="pane-flow">{flow_panel_html}</div>
      <div class="tab-pane" id="pane-goal">{goal_panel_html}</div>
      <div class="tab-pane" id="pane-inspector">
        <div id="inspectorContent" class="card">
          <h3>Interactive Element Inspector</h3>
          <p style="color:#475569;margin:0;">Click any DSM layer/surface card, sequence step, C3 structural container, C4 module card, or review hotspot to inspect AST symbol deltas, mutated contracts, hollow stubs, and git diff excerpts.</p>
        </div>
      </div>
    </div>
  </div>
</div>

"""


def _render_script_html(diff_result: ChangesetDiffResult, initial_diagram: str) -> str:
    inspector_data = {
        "modules": {
            mid: md.model_dump(mode="json") for mid, md in diff_result.module_diffs.items()
        },
        "components": {cd.id: cd.model_dump(mode="json") for cd in diff_result.component_diffs},
        "boundaries": {
            bid: bd.model_dump(mode="json") for bid, bd in diff_result.boundary_diffs.items()
        },
    }
    safe_json = json.dumps(inspector_data).replace("<", "\u003c")
    js = _load_static_asset("diff_explorer.js")
    return f"""<script>
const DIFF_DATA = {safe_json};
let currentMode = '{initial_diagram}';
{js}</script>
"""


def _goal_colors(verdict: GoalVerdict) -> tuple[str, str]:
    if verdict == GoalVerdict.ACHIEVED:
        return ("#059669", "#ECFDF5")
    if verdict == GoalVerdict.PARTIALLY_ACHIEVED:
        return ("#D97706", "#FFFBEB")
    if verdict == GoalVerdict.NOT_ACHIEVED:
        return ("#DC2626", "#FEF2F2")
    return ("#475569", "#F1F5F9")
