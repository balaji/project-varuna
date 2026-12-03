let currentHop = 1;
let scale = 1.0, panX = 0, panY = 0, dragging = false, startX = 0, startY = 0;

const stage = document.getElementById('svgStage');
const viewport = document.getElementById('viewport');

function renderActiveScene() {
  let tplId = 'tpl-matrix';
  if (currentMode === 'flow') tplId = 'tpl-flow';
  else if (currentMode === 'c3') tplId = 'tpl-c3';
  else if (currentMode === 'c4') tplId = `tpl-c4-${currentHop}`;
  const tpl = document.getElementById(tplId);
  stage.innerHTML = tpl ? tpl.innerHTML : '';
  document.getElementById('hopSwitcher').style.display = currentMode === 'c4' ? 'inline-flex' : 'none';
  bindNodeClicks();
  fitToViewport();
}

function switchDiagram(mode) {
  currentMode = mode;
  document.querySelectorAll('#viewSwitcher .ctrl').forEach(b => {
    b.classList.toggle('active', b.dataset.mode === mode);
  });
  renderActiveScene();
}

function setHop(hop) {
  currentHop = hop;
  const btns = document.querySelectorAll('#hopSwitcher .ctrl');
  btns.forEach((b, idx) => b.classList.toggle('active', idx === hop));
  renderActiveScene();
}

function applyTransform() {
  stage.style.transform = `translate(${panX}px, ${panY}px) scale(${scale})`;
}

function fitToViewport() {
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
}

function zoomBy(factor) {
  scale = Math.max(0.25, Math.min(2.6, scale * factor));
  applyTransform();
}

function resetZoom() { fitToViewport(); }

viewport.addEventListener('mousedown', e => {
  if (e.target.closest('.v-node')) return;
  dragging = true; startX = e.clientX - panX; startY = e.clientY - panY;
});
window.addEventListener('mousemove', e => {
  if (!dragging) return;
  panX = e.clientX - startX; panY = e.clientY - startY; applyTransform();
});
window.addEventListener('mouseup', () => dragging = false);
viewport.addEventListener('wheel', e => {
  e.preventDefault();
  zoomBy(e.deltaY < 0 ? 1.1 : 0.9);
}, { passive: false });

function openTab(name) {
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.toggle('active', p.id === `pane-${name}`));
}

function bindNodeClicks() {
  stage.querySelectorAll('.v-node').forEach(el => {
    el.addEventListener('click', e => {
      e.stopPropagation();
      inspectEntity(el.dataset.entityKind, el.dataset.entityId);
    });
  });
}

function escHtml(s) {
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

function inspectEntity(kind, id) {
  const box = document.getElementById('inspectorContent');
  if (kind === 'module' && DIFF_DATA.modules[id]) {
    const m = DIFF_DATA.modules[id];
    const syms = [
      ...(m.mutated_contracts || []).map(x => `<span class="badge-sm sev-CONTRACT">Δ contract ${escHtml(x)}</span>`),
      ...(m.stub_functions || []).map(x => `<span class="badge-sm sev-CRITICAL">! stub ${escHtml(x)}</span>`),
      ...m.added_classes.map(x => `<span class="badge-sm sev-MET">+class ${escHtml(x)}</span>`),
      ...m.removed_classes.map(x => `<span class="badge-sm sev-MISSING">-class ${escHtml(x)}</span>`),
      ...m.added_functions.map(x => `<span class="badge-sm sev-MET">+fn ${escHtml(x)}</span>`),
      ...m.removed_functions.map(x => `<span class="badge-sm sev-MISSING">-fn ${escHtml(x)}</span>`),
      ...m.added_routes.map(x => `<span class="badge-sm sev-MET">+route ${escHtml(x)}</span>`),
    ].join(' ') || '<span style="color:#64748b;">No public symbol signature additions/removals</span>';
    const patchBlock = m.patch_excerpt ? `<h4>Git Diff Excerpt</h4><pre class="patch">${escHtml(m.patch_excerpt)}</pre>` : '';
    box.innerHTML = `
      <h3>Module: <code>${escHtml(m.relative_path)}</code></h3>
      <p><strong>Status:</strong> ${escHtml(m.status.toUpperCase())} · <strong>Classification:</strong> <code>${escHtml(m.change_classification)}</code> · <strong>Container:</strong> <code>${escHtml(m.component_after || m.component_before || '—')}</code></p>
      <p><strong>LOC:</strong> ${m.loc_before} → ${m.loc_after} (+${m.lines_added} / -${m.lines_removed}) · <strong>In/Out Degree:</strong> ${m.in_degree_after} / ${m.out_degree_after} · <strong>PageRank:</strong> ${m.pagerank_after}</p>
      <h4>Contract, Stub &amp; Symbol Deltas</h4>
      <div style="display:flex;gap:5px;flex-wrap:wrap;">${syms}</div>
      ${patchBlock}
    `;
    openTab('inspector');
  } else if (kind === 'component' && DIFF_DATA.components[id]) {
    const c = DIFF_DATA.components[id];
    box.innerHTML = `
      <h3>Structural Container: ${escHtml(c.name)} (<code>${escHtml(c.id)}</code>)</h3>
      <p><strong>Status:</strong> ${escHtml(c.status.toUpperCase())} · <strong>Tech:</strong> ${escHtml(c.technology)} · <strong>Mechanical Hidden:</strong> ${c.mechanical_hidden_count || 0}</p>
      <p>${escHtml(c.description)}</p>
      <p><strong>Cohesion:</strong> ${Math.round(c.cohesion_before*100)}% → ${Math.round(c.cohesion_after*100)}% · <strong>Modules:</strong> ${c.modules_after.length}</p>
      <p><strong>Added:</strong> ${escHtml(c.added_modules.join(', ') || 'None')}<br/>
         <strong>Modified:</strong> ${escHtml(c.modified_modules.join(', ') || 'None')}<br/>
         <strong>Removed:</strong> ${escHtml(c.removed_modules.join(', ') || 'None')}</p>
    `;
    openTab('inspector');
  }
}

window.addEventListener('resize', fitToViewport);
renderActiveScene();
