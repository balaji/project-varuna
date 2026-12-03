"""Self-contained offline interactive HTML Changeset Architecture Explorer (`varuna-diff.html`)."""

from __future__ import annotations

import html
import json
from pathlib import Path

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

    al = diff_result.alignment
    ge = diff_result.goal_evaluation
    cs = diff_result.changeset
    v_fg, v_bg = VERDICT_COLORS[al.verdict]
    fg_fg, fg_bg = FITNESS_GATE_COLORS[al.fitness_gate]
    g_fg, g_bg = _goal_colors(ge.verdict)

    if default_view == ViewLens.TEMPORAL_FLOW:
        initial_diagram = "flow"
        initial_tab = "flow"
    else:
        initial_diagram = "matrix"
        initial_tab = "matrix"

    inspector_data = {
        "modules": {
            mid: md.model_dump(mode="json") for mid, md in diff_result.module_diffs.items()
        },
        "components": {cd.id: cd.model_dump(mode="json") for cd in diff_result.component_diffs},
        "boundaries": {
            bid: bd.model_dump(mode="json") for bid, bd in diff_result.boundary_diffs.items()
        },
    }
    safe_json = json.dumps(inspector_data).replace("</", "<\\/")

    ref_str = f"{cs.base_ref[:12]} → {'WORKING TREE' if cs.is_working_tree else cs.head_ref[:12]}"
    mech_cnt = len(diff_result.collapsed_mechanical_modules)
    matrix_panel_html = _render_matrix_panel_html(diff_result)
    flow_panel_html = _render_flow_panel_html(diff_result)
    goal_panel_html = _render_goal_panel_html(diff_result)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Varuna Architectural Diff Explorer — {_esc(diff_result.project_name)}</title>
<style>
  :root {{
    --bg: #0f172a;
    --panel: #ffffff;
    --surface: #f8fafc;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #475569;
    --accent: #2563eb;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: 'Segoe UI', Inter, -apple-system, BlinkMacSystemFont, sans-serif;
    background: #f1f5f9;
    color: var(--text);
    display: flex;
    flex-direction: column;
    height: 100vh;
    overflow: hidden;
  }}
  header {{
    background: #0f172a;
    color: #f8fafc;
    padding: 12px 22px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    border-bottom: 1px solid #1e293b;
    flex-shrink: 0;
  }}
  .brand h1 {{ margin: 0; font-size: 18px; font-weight: 700; letter-spacing: -0.01em; }}
  .brand p {{ margin: 3px 0 0; font-size: 12.5px; color: #94a3b8; }}
  .kpis {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
  .pill {{
    padding: 6px 11px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 700;
    border: 1.5px solid transparent;
  }}
  .kpi-chip {{
    background: #1e293b;
    color: #e2e8f0;
    padding: 6px 10px;
    border-radius: 8px;
    font-size: 12px;
  }}
  .workspace {{
    display: grid;
    grid-template-columns: minmax(55%, 1fr) 485px;
    flex: 1;
    min-height: 0;
  }}
  .canvas-col {{
    display: flex;
    flex-direction: column;
    min-width: 0;
    border-right: 1px solid var(--border);
    background: #e2e8f0;
  }}
  .toolbar {{
    background: #ffffff;
    padding: 9px 14px;
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }}
  .btn-group {{ display: inline-flex; gap: 4px; background: #f1f5f9; padding: 3px; border-radius: 8px; flex-wrap: wrap; }}
  button.ctrl {{
    border: none;
    background: transparent;
    padding: 6px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    color: #334155;
    cursor: pointer;
  }}
  button.ctrl.active {{ background: #0f172a; color: #ffffff; }}
  button.ctrl:hover:not(.active) {{ background: #e2e8f0; }}
  .viewport {{
    flex: 1;
    overflow: hidden;
    position: relative;
    cursor: grab;
    background: radial-gradient(#cbd5e1 1px, transparent 1px) 0 0 / 20px 20px #f8fafc;
  }}
  .viewport:active {{ cursor: grabbing; }}
  #svgStage {{
    transform-origin: 0 0;
    display: inline-block;
    padding: 18px;
  }}
  .v-node:hover rect:first-child {{ stroke-width: 3.2px !important; }}
  .side-col {{
    background: #ffffff;
    display: flex;
    flex-direction: column;
    min-height: 0;
  }}
  .tabs {{
    display: flex;
    border-bottom: 1px solid var(--border);
    background: #f8fafc;
    flex-shrink: 0;
  }}
  .tab-btn {{
    flex: 1;
    padding: 11px 6px;
    border: none;
    background: transparent;
    font-size: 12px;
    font-weight: 700;
    color: #475569;
    cursor: pointer;
    border-bottom: 2.5px solid transparent;
  }}
  .tab-btn.active {{ color: #0f172a; border-bottom-color: #2563eb; background: #ffffff; }}
  .tab-body {{
    flex: 1;
    overflow-y: auto;
    padding: 16px 18px;
    font-size: 13px;
    line-height: 1.5;
  }}
  .tab-pane {{ display: none; }}
  .tab-pane.active {{ display: block; }}
  .card {{
    background: #f8fafc;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    margin-bottom: 12px;
  }}
  .card h3 {{ margin: 0 0 6px; font-size: 13.5px; color: #0f172a; }}
  .badge-sm {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 5px;
    font-size: 10.5px;
    font-weight: 700;
  }}
  .sev-CRITICAL, .sev-HIGH, .sev-CRITICAL_VIOLATION {{ background: #fef2f2; color: #dc2626; border: 1px solid #fca5a5; }}
  .sev-MEDIUM, .sev-NEW_DEVIATION {{ background: #fffbeb; color: #d97706; border: 1px solid #fcd34d; }}
  .sev-LOW {{ background: #eff6ff; color: #2563eb; border: 1px solid #93c5fd; }}
  .sev-BONUS, .sev-MET, .sev-PASS {{ background: #ecfdf5; color: #059669; border: 1px solid #6ee7b7; }}
  .sev-PARTIAL, .sev-WARN {{ background: #fffbeb; color: #d97706; border: 1px solid #fcd34d; }}
  .sev-MISSING {{ background: #fef2f2; color: #dc2626; border: 1px solid #fca5a5; }}
  .sev-CONTRACT {{ background: #fdf4ff; color: #a21caf; border: 1px solid #e879f9; }}
  .hotspot-row {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 8px;
    cursor: pointer;
    transition: border-color 0.15s;
  }}
  .hotspot-row:hover {{ border-color: #2563eb; background: #f8fafc; }}
  .trace-chain {{
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    font-size: 11.5px;
    background: #0f172a;
    color: #e2e8f0;
    padding: 9px 11px;
    border-radius: 7px;
    overflow-x: auto;
    margin-top: 6px;
  }}
  pre.patch {{
    background: #0f172a;
    color: #e2e8f0;
    padding: 10px;
    border-radius: 8px;
    font-size: 11px;
    overflow-x: auto;
    max-height: 260px;
  }}
  code {{
    background: #e2e8f0;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 11.5px;
  }}
</style>
</head>
<body>
<header>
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

<div class="workspace">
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

<template id="tpl-matrix">{svg_matrix}</template>
<template id="tpl-flow">{svg_flow}</template>
<template id="tpl-c3">{svg_c3}</template>
<template id="tpl-c4-0">{svg_c4_h0}</template>
<template id="tpl-c4-1">{svg_c4_h1}</template>
<template id="tpl-c4-2">{svg_c4_h2}</template>

<script>
const DIFF_DATA = {safe_json};
let currentMode = '{initial_diagram}';
let currentHop = 1;
let scale = 1.0, panX = 0, panY = 0, dragging = false, startX = 0, startY = 0;

const stage = document.getElementById('svgStage');
const viewport = document.getElementById('viewport');

function renderActiveScene() {{
  let tplId = 'tpl-matrix';
  if (currentMode === 'flow') tplId = 'tpl-flow';
  else if (currentMode === 'c3') tplId = 'tpl-c3';
  else if (currentMode === 'c4') tplId = `tpl-c4-${{currentHop}}`;
  const tpl = document.getElementById(tplId);
  stage.innerHTML = tpl ? tpl.innerHTML : '';
  document.getElementById('hopSwitcher').style.display = currentMode === 'c4' ? 'inline-flex' : 'none';
  bindNodeClicks();
  fitToViewport();
}}

function switchDiagram(mode) {{
  currentMode = mode;
  document.querySelectorAll('#viewSwitcher .ctrl').forEach(b => {{
    b.classList.toggle('active', b.dataset.mode === mode);
  }});
  renderActiveScene();
}}

function setHop(hop) {{
  currentHop = hop;
  const btns = document.querySelectorAll('#hopSwitcher .ctrl');
  btns.forEach((b, idx) => b.classList.toggle('active', idx === hop));
  renderActiveScene();
}}

function applyTransform() {{
  stage.style.transform = `translate(${{panX}}px, ${{panY}}px) scale(${{scale}})`;
}}

function fitToViewport() {{
  const svg = stage.querySelector('svg');
  if (!svg) return;
  const vw = viewport.clientWidth - 36;
  const vh = viewport.clientHeight - 36;
  const sw = parseFloat(svg.getAttribute('width') || 1140);
  const sh = parseFloat(svg.getAttribute('height') || 700);
  scale = Math.min(1.0, vw / sw, vh / sh);
  panX = Math.max(8, (vw - sw * scale) / 2);
  panY = 8;
  applyTransform();
}}

function zoomBy(factor) {{
  scale = Math.max(0.25, Math.min(2.6, scale * factor));
  applyTransform();
}}

function resetZoom() {{ fitToViewport(); }}

viewport.addEventListener('mousedown', e => {{
  if (e.target.closest('.v-node')) return;
  dragging = true; startX = e.clientX - panX; startY = e.clientY - panY;
}});
window.addEventListener('mousemove', e => {{
  if (!dragging) return;
  panX = e.clientX - startX; panY = e.clientY - startY; applyTransform();
}});
window.addEventListener('mouseup', () => dragging = false);
viewport.addEventListener('wheel', e => {{
  e.preventDefault();
  zoomBy(e.deltaY < 0 ? 1.1 : 0.9);
}}, {{ passive: false }});

function openTab(name) {{
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.toggle('active', p.id === `pane-${{name}}`));
}}

function bindNodeClicks() {{
  stage.querySelectorAll('.v-node').forEach(el => {{
    el.addEventListener('click', e => {{
      e.stopPropagation();
      inspectEntity(el.dataset.entityKind, el.dataset.entityId);
    }});
  }});
}}

function escHtml(s) {{
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}}

function inspectEntity(kind, id) {{
  const box = document.getElementById('inspectorContent');
  if (kind === 'module' && DIFF_DATA.modules[id]) {{
    const m = DIFF_DATA.modules[id];
    const syms = [
      ...(m.mutated_contracts || []).map(x => `<span class="badge-sm sev-CONTRACT">Δ contract ${{escHtml(x)}}</span>`),
      ...(m.stub_functions || []).map(x => `<span class="badge-sm sev-CRITICAL">! stub ${{escHtml(x)}}</span>`),
      ...m.added_classes.map(x => `<span class="badge-sm sev-MET">+class ${{escHtml(x)}}</span>`),
      ...m.removed_classes.map(x => `<span class="badge-sm sev-MISSING">-class ${{escHtml(x)}}</span>`),
      ...m.added_functions.map(x => `<span class="badge-sm sev-MET">+fn ${{escHtml(x)}}</span>`),
      ...m.removed_functions.map(x => `<span class="badge-sm sev-MISSING">-fn ${{escHtml(x)}}</span>`),
      ...m.added_routes.map(x => `<span class="badge-sm sev-MET">+route ${{escHtml(x)}}</span>`),
    ].join(' ') || '<span style="color:#64748b;">No public symbol signature additions/removals</span>';
    const patchBlock = m.patch_excerpt ? `<h4>Git Diff Excerpt</h4><pre class="patch">${{escHtml(m.patch_excerpt)}}</pre>` : '';
    box.innerHTML = `
      <h3>Module: <code>${{escHtml(m.relative_path)}}</code></h3>
      <p><strong>Status:</strong> ${{escHtml(m.status.toUpperCase())}} · <strong>Classification:</strong> <code>${{escHtml(m.change_classification)}}</code> · <strong>Container:</strong> <code>${{escHtml(m.component_after || m.component_before || '—')}}</code></p>
      <p><strong>LOC:</strong> ${{m.loc_before}} → ${{m.loc_after}} (+${{m.lines_added}} / -${{m.lines_removed}}) · <strong>In/Out Degree:</strong> ${{m.in_degree_after}} / ${{m.out_degree_after}} · <strong>PageRank:</strong> ${{m.pagerank_after}}</p>
      <h4>Contract, Stub &amp; Symbol Deltas</h4>
      <div style="display:flex;gap:5px;flex-wrap:wrap;">${{syms}}</div>
      ${{patchBlock}}
    `;
    openTab('inspector');
  }} else if (kind === 'component' && DIFF_DATA.components[id]) {{
    const c = DIFF_DATA.components[id];
    box.innerHTML = `
      <h3>Structural Container: ${{escHtml(c.name)}} (<code>${{escHtml(c.id)}}</code>)</h3>
      <p><strong>Status:</strong> ${{escHtml(c.status.toUpperCase())}} · <strong>Tech:</strong> ${{escHtml(c.technology)}} · <strong>Mechanical Hidden:</strong> ${{c.mechanical_hidden_count || 0}}</p>
      <p>${{escHtml(c.description)}}</p>
      <p><strong>Cohesion:</strong> ${{Math.round(c.cohesion_before*100)}}% → ${{Math.round(c.cohesion_after*100)}}% · <strong>Modules:</strong> ${{c.modules_after.length}}</p>
      <p><strong>Added:</strong> ${{escHtml(c.added_modules.join(', ') || 'None')}}<br/>
         <strong>Modified:</strong> ${{escHtml(c.modified_modules.join(', ') || 'None')}}<br/>
         <strong>Removed:</strong> ${{escHtml(c.removed_modules.join(', ') || 'None')}}</p>
    `;
    openTab('inspector');
  }}
}}

window.addEventListener('resize', fitToViewport);
renderActiveScene();
</script>
</body>
</html>
"""


def _render_matrix_panel_html(diff_result: ChangesetDiffResult) -> str:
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

    parts.append(
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Zero-Config Statistical Precedent Violations</h3>"
    )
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

    parts.append(
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Public Surface, Contract &amp; Side-Effect Deltas</h3>"
    )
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
                f"<div class=\"hotspot-row\" onclick=\"inspectEntity('module', '{_esc(item.module_id)}')\">"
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

    parts.append(
        "<h3 style='font-size:14px;margin:16px 0 8px;'>Ranked Review Risk Hotspots (Click to Inspect)</h3>"
    )
    if sm.hotspots:
        for hs in sm.hotspots:
            reasons_html = " · ".join(_esc(r) for r in hs.reasons[:3])
            parts.append(
                f"<div class=\"hotspot-row\" onclick=\"inspectEntity('module', '{_esc(hs.module_id)}')\">"
                f'  <div style="display:flex;justify-content:space-between;align-items:center;">'
                f"    <strong>#{hs.rank} <code>{_esc(hs.relative_path)}</code></strong>"
                f'    <span class="badge-sm sev-{"HIGH" if hs.risk_score >= 60 else "MEDIUM" if hs.risk_score >= 35 else "LOW"}">Risk {hs.risk_score:.0f}/100</span>'
                f"  </div>"
                f'  <div style="font-size:12px;color:#475569;margin-top:4px;">{reasons_html}</div>'
                f"</div>"
            )
    else:
        parts.append("<p style='color:#64748b;'>Zero substantive source modules to rank.</p>")

    parts.append(
        "<h3 style='font-size:14px;margin:16px 0 8px;'>Deterministic Alignment Ledger</h3>"
    )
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

    if sm.boundary_shifts:
        parts.append(
            "<h3 style='font-size:14px;margin:16px 0 8px;'>Container &amp; External Boundary Shifts</h3><ul>"
        )
        for sh in sm.boundary_shifts:
            parts.append(f"<li>{_esc(sh)}</li>")
        parts.append("</ul>")

    return "\n".join(parts)


def _render_flow_panel_html(diff_result: ChangesetDiffResult) -> str:
    tf = diff_result.temporal_flow
    parts = [
        '<div class="card">',
        "  <h3>Runtime Sequence &amp; Data-Flow Summary</h3>",
        f"  <p style='margin:0;'>{_esc(tf.flow_summary)}</p>",
        "</div>",
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Ordered Runtime Execution Traces</h3>",
    ]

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

    parts.append(
        "<h3 style='font-size:14px;margin:16px 0 8px;'>Symbol-Sliced Upstream Caller Watchlist</h3>"
    )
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

    return "\n".join(parts)


def _render_goal_panel_html(diff_result: ChangesetDiffResult) -> str:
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

    parts.append(
        "<h3 style='font-size:14px;margin:14px 0 8px;'>Behavioral Goal Evidence Slices</h3>"
    )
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
                f"<div class=\"hotspot-row\" onclick=\"inspectEntity('module', '{_esc(sl.module_id)}')\">"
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

    return "\n".join(parts)


def _goal_colors(verdict: GoalVerdict) -> tuple[str, str]:
    if verdict == GoalVerdict.ACHIEVED:
        return ("#059669", "#ECFDF5")
    if verdict == GoalVerdict.PARTIALLY_ACHIEVED:
        return ("#D97706", "#FFFBEB")
    if verdict == GoalVerdict.NOT_ACHIEVED:
        return ("#DC2626", "#FEF2F2")
    return ("#475569", "#F1F5F9")


def _esc(text: str) -> str:
    return html.escape(text, quote=True)
