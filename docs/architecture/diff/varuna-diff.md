# Changeset Architectural Review: `project-varuna`

Generated deterministically by **Project Varuna (`varuna diff` · V2)** · Range: `a95984278d28` → `HEAD` · View: `all`

## Executive Architectural Scorecard

| Dimension | Result | Details |
| :--- | :--- | :--- |
| **Fitness Gate** | 🟢 **`PASS`** | Zero-config precedent & invariant gate |
| **Architectural Alignment** | 🟢 **`ALIGNED` (`95/100`)** | Deterministic invariant & policy scorecard |
| **Goal Achievement** | **`PARTIALLY_ACHIEVED`** | Source: `cli_flag` (0 hollow stub(s)) |
| **Modules Touched (C4)** | **68** (`+59` / `~9` / `-0`) | `+17299` / `-603` LOC · `1` mechanical edit(s) hidden |
| **Precedent Violations** | **`0`** | Statistical zero-precedent shortcuts & peer guard outliers |
| **Newman-Girvan Modularity ($Q$)** | `0.6135` (`+0.2042`) | Advisory cohesion baseline: `0.4093` |

---

## Fitness Gate, Precedent Violations & Alignment Ledger

✅ **Zero Precedent Violations** — All cross-namespace dependencies and route guards conform to baseline repository precedent.

### Deterministic Alignment Scorecard Ledger

| Severity | Rule ID | Delta | Finding & Remediation |
| :---: | :--- | :---: | :--- |
| **LOW** | `UNWIRED_NEW_MODULE` | `-5` | `src/varuna/emitters/templates/diff_explorer.js` (`src.varuna.emitters.templates.diff_explorer`) was added with `in_degree=0` and no route, CLI, or worker entrypoint. **Fix:** Wire `src.varuna.emitters.templates.diff_explorer` into its caller/orchestrator/registry, decorate its public route/command, or remove it if unused. |
| **BONUS** | `MODULARITY_IMPROVED` | `BONUS` | Newman-Girvan Modularity Q increased by `+0.2042` (`0.4093` -> `0.6135`). |

### Advisory Louvain Cohesion Smells

- CROSS_BOUNDARY_CLUSTER: Component `comp_graph` merges modules from `graph` with `src.varuna.app.analysis_pipeline`, `src.varuna.app.console_render`, `src.varuna.app.diff_artifacts`, `src.varuna.app.pipeline`, `src.varuna.enrichment.heuristic_namer`, `src.varuna.enrichment.llm_agent` due to tight coupling.

---

## Surface & Layer Dependency Matrix (DSM)

> Changeset modifies 67 substantive module(s) across 8 structural container(s) (1 mechanical edit(s) collapsed) — Fitness Gate: PASS, Verdict: ALIGNED (95/100). DSM flags 0 upward layer violation cell(s) and 10 zero-precedent coupling cell(s). DAG intact, but 0 statistical precedent violation(s) and 10 zero-precedent coupling cell(s) detected.

### Ordered Layer Dependency Matrix

| Source \ Target | **L1** (`varuna`) | **L2** (`app`) | **L3** (`diff`) | **L4** (`emitters`) | **L5** (`graph`) | **L6** (`extractors`) | **L7** (`enrichment`) | **L8** (`models`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **L1 `varuna`** | `LAYER` | 🟡 **`0-PREC` (+10.8)** | 🟡 **`0-PREC` (+7.0)** | 🟢 **`+10.2` (13.1)** | `-4.6 DEL` | · | `3.6` | 🟢 **`+0.3` (3.9)** |
| **L2 `app`** | — | `LAYER` | 🟡 **`0-PREC` (+10.7)** | 🟡 **`0-PREC` (+11.6)** | 🟡 **`0-PREC` (+4.6)** | · | 🟡 **`0-PREC` (+9.5)** | 🟡 **`0-PREC` (+17.6)** |
| **L3 `diff`** | — | — | `LAYER` | · | 🟡 **`0-PREC` (+4.6)** | 🟡 **`0-PREC` (+1.4)** | · | 🟡 **`0-PREC` (+229.5)** |
| **L4 `emitters`** | — | — | — | `LAYER` | · | · | · | 🟢 **`+73.6` (83.7)** |
| **L5 `graph`** | — | — | — | — | `LAYER` | `6.0` | · | 🟢 **`+4.4` (28.8)** |
| **L6 `extractors`** | — | — | — | — | — | `LAYER` | · | 🟢 **`+-2.3` (43.9)** |
| **L7 `enrichment`** | — | — | — | — | — | — | `LAYER` | 🟢 **`+6.2` (12.5)** |
| **L8 `models`** | — | — | — | — | — | — | — | `LAYER` |

### Public Surface, Contract & Side-Effect Deltas

| Kind | Status | Symbol | Module | Guards / Decorators | Side Effects / Notes |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `CLI_COMMAND` | `ADDED` | `cli:compile-diagram` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `compile_diagram_command` |
| `CLI_COMMAND` | `ADDED` | `cli:diff` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `diff_command` |
| `CLI_COMMAND` | `ADDED` | `cli:install-skill` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `install_skill_command` |
| `CONTRACT_SCHEMA` | `ADDED` | `compile_diagram_to_policy` | `src.varuna.enrichment.llm_agent` | — | External HTTP / LLM APIs (HTTPS / REST); 3 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `enrich_diff_with_vlm` | `src.varuna.enrichment.llm_agent` | — | External HTTP / LLM APIs (HTTPS / REST); 3 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `add_http_route` | `src.varuna.extractors.base` | — | 8 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `append_unique` | `src.varuna.extractors.base` | — | 8 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `in_type_checking` | `src.varuna.extractors.python_extractor` | — | — |
| `CONTRACT_SCHEMA` | `REMOVED` | `add_edge` | `src.varuna.graph.builder` | — | — |
| `CONTRACT_SCHEMA` | `MODIFIED` | `CodeNode` | `src.varuna.models.graph_schema` | — | +fields: class_fields: dict[str, list[str]], di_dependencies: list[str], stub_symbols: list[str]; 51 caller edge(s) tainted |

### Ranked Review Risk Hotspots

| Rank | Module | Status | Risk | Blast Radius & Architectural Signals |
| :---: | :--- | :---: | :---: | :--- |
| **#1** | `src/varuna/emitters/visual/graph_layout.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 14 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#2** | `src/varuna/emitters/visual/layout_c3.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 11 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#3** | `src/varuna/emitters/visual/layout_c4.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 11 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#4** | `src/varuna/emitters/visual/layout_matrix.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 11 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#5** | `src/varuna/emitters/visual/layout_matrix_cards.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 12 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#6** | `src/varuna/emitters/visual/layout_sequence.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 11 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#7** | `src/varuna/emitters/visual/scene.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 17 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#8** | `src/varuna/models/diff_schema.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 50 transitive dependent module(s) in blast radius; Cross-cutting foundational schema/utility sink |

### Container & External Boundary Shifts
- New container dependency `app -> diff` (weight `10.7`)
- New container dependency `app -> emitters` (weight `11.6`)
- New container dependency `app -> enrichment` (weight `9.5`)
- New container dependency `app -> graph` (weight `4.6`)
- New container dependency `app -> models` (weight `17.6`)
- New container dependency `diff -> extractors` (weight `1.4`)
- New container dependency `diff -> graph` (weight `4.6`)
- New container dependency `diff -> models` (weight `229.5`)
- Coupling shift `emitters -> models`: `10.2` -> `83.7` (`+73.6`)
- Coupling shift `enrichment -> models`: `6.2` -> `12.5` (`+6.2`)

---

## Temporal Runtime Sequence & Data-Flow

Traced 6 runtime execution path(s) through `varuna, app, diff, emitters` (+59 added, ~8 behavioral/contract-modified, -0 removed modules; 10 upstream caller(s) on watchlist, 65 contract-tainted edge(s)).

### Runtime Sequence Diagram (Mermaid)

```mermaid
sequenceDiagram
    participant P_Actor as "Actor / Trigger"
    participant P_src_varuna_cli as "Entrypoint - cli (varuna)"
    participant P_src_varuna_app_console_render as "Service - console_render (app)"
    participant P_src_varuna_models_diff_schema as "Contract - diff_schema (models)"
    participant P_src_varuna_app_pipeline as "Service - pipeline (app)"
    participant P_src_varuna_app_analysis_pipeline as "Service - analysis_pipeline (app)"
    participant P_src_varuna_app_diff_artifacts as "Service - diff_artifacts (app)"
    participant P_src_varuna_emitters_diff_html_emitter as "Repository - diff_html_emitter (emitters)"
    participant P_src_varuna_emitters_diff_html_panels as "Service - diff_html_panels (emitters)"
    Note over P_Actor,P_src_varuna_emitters_diff_html_panels: Trace #1 - Sequence through `cli`
    P_Actor->>P_src_varuna_cli: 2. compile_diagram_command()
    P_src_varuna_cli->>P_src_varuna_app_console_render: 3. print_compiled_policy()
    P_src_varuna_app_console_render->>P_src_varuna_models_diff_schema: 4. breaches() [AlignmentVerdict, ChangesetDiffResult]
    Note over P_Actor,P_src_varuna_emitters_diff_html_panels: Trace #2 - Sequence through `analysis_pipeline`
    P_Actor->>P_src_varuna_cli: 2. compile_diagram_command()
    P_src_varuna_cli->>P_src_varuna_app_pipeline: 3. run_diff()
    P_src_varuna_app_pipeline->>P_src_varuna_app_analysis_pipeline: 4. run_analysis()
    P_src_varuna_app_analysis_pipeline->>P_src_varuna_app_console_render: 5. configure_logging()
    P_src_varuna_app_console_render->>P_src_varuna_models_diff_schema: 6. breaches() [AlignmentVerdict, ChangesetDiffResult]
    Note over P_Actor,P_src_varuna_emitters_diff_html_panels: Trace #3 - Sequence through `diff_artifacts`
    P_Actor->>P_src_varuna_cli: 2. compile_diagram_command()
    P_src_varuna_cli->>P_src_varuna_app_pipeline: 3. run_diff()
    P_src_varuna_app_pipeline->>P_src_varuna_app_diff_artifacts: 4. emit_diff_artifacts()
    P_src_varuna_app_diff_artifacts->>P_src_varuna_emitters_diff_html_emitter: 5. emit_interactive_diff_html()
    P_src_varuna_emitters_diff_html_emitter->>P_src_varuna_emitters_diff_html_panels: 6. _esc()
    P_src_varuna_emitters_diff_html_panels->>P_src_varuna_models_diff_schema: 7. breaches() [ChangesetDiffResult]
```

### Upstream Caller Watchlist

- **`src/varuna/app/diff_artifacts.py`** *(coupled: `enrich_diff_with_vlm`)*: CONTRACT TAINT: `src/varuna/app/diff_artifacts.py` consumes mutated contract `enrich_diff_with_vlm` from `llm_agent`; verify field and signature compatibility.
- **`src/varuna/cli.py`** *(coupled: `compile_diagram_to_policy, enrich_components_with_llm`)*: CONTRACT TAINT: `src/varuna/cli.py` consumes mutated contract `compile_diagram_to_policy` from `llm_agent`; verify field and signature compatibility.
- **`src/varuna/diff/behavioral_slices.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/behavioral_slices.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/engine.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.C3Component`)*: CONTRACT TAINT: `src/varuna/diff/engine.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/module_delta.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/module_delta.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/precedent.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/precedent.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/snapshot.py`** *(coupled: `CodeNode, AnalysisResult, C3Component`)*: CONTRACT TAINT: `src/varuna/diff/snapshot.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/views/surface.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/views/surface.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/views/temporal.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/views/temporal.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/enrichment/heuristic_namer.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.C3Component, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/enrichment/heuristic_namer.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.

### Actionable Remediation Playbook

- **`UNWIRED_NEW_MODULE` (LOW) — Newly Added Module Is Unwired (Zero Inbound Edges)**
  1. Import and invoke `src.varuna.emitters.templates.diff_explorer` from its owning orchestrator, service, or CLI command.
  1. Or attach the missing HTTP route / CLI / background worker decorator if it is a public entrypoint.

---

## Goal Achievement & Behavioral Evidence Slices

- **Verdict:** `PARTIALLY_ACHIEVED` (Goal resolved from `cli_flag` -> Verdict: **PARTIALLY_ACHIEVED** (1/1 requirement clause(s) verified, 1 unwired addition(s)).)

### Behavioral Evidence Slices

| Subject | Module | Call Chain | Mutated Contracts | Side Effects | Reaching Tests | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `src/varuna/app/analysis_pipeline.py [run_analysis]` | `src.varuna.app.analysis_pipeline` | `src.varuna.app.console_render -> src.varuna.enrichment.llm_agent -> src.varuna.graph.builder -> src.varuna.models.graph_schema` | `—` | `External HTTP / LLM APIs (HTTPS / REST)` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/app/console_render.py [_print_alignment_ledger, _print_analysis_artifacts]` | `src.varuna.app.console_render` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/app/diff_artifacts.py [_emit_document_artifacts, _emit_visual_artifacts]` | `src.varuna.app.diff_artifacts` | `src.varuna.emitters.diff_html_emitter -> src.varuna.emitters.diff_report_emitter -> src.varuna.emitters.diff_visual_emitter -> src.varuna.emitters.visual_layout` | `enrich_diff_with_vlm` | `External HTTP / LLM APIs (HTTPS / REST)` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/app/pipeline.py [run_diff]` | `src.varuna.app.pipeline` | `src.varuna.app.analysis_pipeline -> src.varuna.app.console_render -> src.varuna.app.diff_artifacts -> src.varuna.diff.engine` | `—` | `—` | `tests/test_diff_pipeline.py, tests/test_pipeline.py` | 🟢 `IMPLEMENTED` |
| `cli:compile-diagram (src/varuna/cli.py)` | `src.varuna.cli` | `src.varuna.app.console_render -> src.varuna.app.pipeline -> src.varuna.diff.git_loader -> src.varuna.diff.skill_installer` | `compile_diagram_to_policy` | `External HTTP / LLM APIs (HTTPS / REST)` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/alignment.py [evaluate_architectural_alignment]` | `src.varuna.diff.alignment` | `src.varuna.diff.alignment_rules -> src.varuna.diff.policy -> src.varuna.diff.precedent -> src.varuna.diff.scoring` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/alignment_rules.py [_append_unique, _c3_pair_edge]` | `src.varuna.diff.alignment_rules` | `src.varuna.diff.cycles -> src.varuna.diff.scoring -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/behavioral_slices.py [_detect_new_stubs, _downstream_call_chain]` | `src.varuna.diff.behavioral_slices` | `src.varuna.diff.goal_matching -> src.varuna.diff.wiring_checks -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/blast_radius.py [_collapse_mechanical_modules, _compute_blast_radius_sets]` | `src.varuna.diff.blast_radius` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/component_delta.py [_anchor_c3_components, _compute_component_diffs]` | `src.varuna.diff.component_delta` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/cycles.py [_graph, canonicalize_cycle]` | `src.varuna.diff.cycles` | `—` | `—` | `—` | `tests/test_diff_units.py, tests/test_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/diff_parse.py [_header_path, _status_from_code]` | `src.varuna.diff.diff_parse` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/edge_delta.py [_compute_boundary_diffs, _compute_component_edge_diffs]` | `src.varuna.diff.edge_delta` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/engine.py [_analyze_base_and_head_snapshots, _assemble_diff_result]` | `src.varuna.diff.engine` | `src.varuna.diff.alignment -> src.varuna.diff.blast_radius -> src.varuna.diff.component_delta -> src.varuna.diff.edge_delta` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/git_loader.py [_apply_pr_metadata, _collect_commits]` | `src.varuna.diff.git_loader` | `src.varuna.diff.diff_parse -> src.varuna.diff.refs -> src.varuna.extractors.registry -> src.varuna.models.diff_schema` | `—` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/goal_discovery.py [_meaningful_commit_messages, discover_changeset_goal]` | `src.varuna.diff.goal_discovery` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/goal_evaluator.py [_no_goal_evaluation, evaluate_goal_deterministically]` | `src.varuna.diff.goal_evaluator` | `src.varuna.diff.behavioral_slices -> src.varuna.diff.goal_discovery -> src.varuna.diff.goal_matching -> src.varuna.diff.wiring_checks` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/goal_matching.py [_build_changed_ast_index, _decide_goal_verdict]` | `src.varuna.diff.goal_matching` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/module_delta.py [_build_module_diff, _caller_referenced_tokens]` | `src.varuna.diff.module_delta` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/policy.py [_check_allowed_external_callers, _check_forbidden_dependency]` | `src.varuna.diff.policy` | `src.varuna.diff.alignment_rules -> src.varuna.diff.scoring -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/precedent.py [__init__, _describe_zero_precedent]` | `src.varuna.diff.precedent` | `src.varuna.diff.alignment_rules -> src.varuna.diff.scoring -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/refs.py [parse_ref_endpoints, RefEndpoints]` | `src.varuna.diff.refs` | `—` | `—` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/scoring.py [compute_fitness_gate, compute_score]` | `src.varuna.diff.scoring` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/skill_installer.py [install_varuna_skill, resolve_skill_target_dirs]` | `src.varuna.diff.skill_installer` | `—` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/snapshot.py [_build_namespace_component, _build_structural_c3_components]` | `src.varuna.diff.snapshot` | `src.varuna.graph.builder -> src.varuna.models.graph_schema -> src.varuna.extractors.infra_scanner -> src.varuna.extractors.registry` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/__init__.py [build_surface_layer_matrix_view, build_temporal_sequence_flow_view]` | `src.varuna.diff.views` | `src.varuna.diff.views.constants -> src.varuna.diff.views.hotspots -> src.varuna.diff.views.layering -> src.varuna.diff.views.remediation` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/constants.py` | `src.varuna.diff.views.constants` | `—` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/hotspots.py [_build_cycle_and_layer_summary, _compute_boundary_shifts]` | `src.varuna.diff.views.hotspots` | `src.varuna.diff.views.constants -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/layering.py [_assign_component_layers, _assign_module_layers]` | `src.varuna.diff.views.layering` | `src.varuna.diff.views.constants -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/remediation.py [_build_remediation_playbook, _compute_caller_watchlist]` | `src.varuna.diff.views.remediation` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/surface.py [_boundary_surface_items, _compute_surface_changes]` | `src.varuna.diff.views.surface` | `src.varuna.diff.views.constants -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views/temporal.py [_active_trace_targets, _actor_and_trigger_for_node]` | `src.varuna.diff.views.temporal` | `src.varuna.diff.views.constants -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/wiring_checks.py [_hollow_stub_checks, _is_test_path]` | `src.varuna.diff.wiring_checks` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/__init__.py` | `src.varuna.emitters` | `src.varuna.emitters.diff_html_emitter -> src.varuna.emitters.diff_report_emitter -> src.varuna.emitters.diff_visual_emitter -> src.varuna.emitters.likec4_emitter` | `—` | `—` | `tests/test_diff_pipeline.py, tests/test_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_html_emitter.py [_goal_colors, _load_static_asset]` | `src.varuna.emitters.diff_html_emitter` | `src.varuna.emitters.diff_html_panels -> src.varuna.emitters.diff_visual_emitter -> src.varuna.emitters.visual_layout -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_html_panels.py [_esc, _flow_caller_watchlist]` | `src.varuna.emitters.diff_html_panels` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_likec4_emitter.py [_component_lines, _module_lines]` | `src.varuna.emitters.diff_likec4_emitter` | `src.varuna.emitters.diff_text_utils -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_markdown_emitter.py [_md_behavioral_slices, _md_fitness_and_ledger_section]` | `src.varuna.emitters.diff_markdown_emitter` | `src.varuna.emitters.diff_text_utils -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_png_elements.py [_draw_centered_text, _pil_draw_arrowhead]` | `src.varuna.emitters.diff_png_elements` | `src.varuna.emitters.render_common -> src.varuna.emitters.render_fonts -> src.varuna.emitters.visual_layout -> src.varuna.emitters.visual.graph_layout` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_png_render.py [_new_canvas, _pil_draw_edge]` | `src.varuna.emitters.diff_png_render` | `src.varuna.emitters.diff_png_elements -> src.varuna.emitters.render_common -> src.varuna.emitters.render_fonts -> src.varuna.emitters.visual_layout` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_report_emitter.py` | `src.varuna.emitters.diff_report_emitter` | `src.varuna.emitters.diff_likec4_emitter -> src.varuna.emitters.diff_markdown_emitter -> src.varuna.emitters.diff_text_utils -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_svg_elements.py [_svg_call_label_pill, _svg_call_sub_pills]` | `src.varuna.emitters.diff_svg_elements` | `src.varuna.emitters.render_common -> src.varuna.emitters.visual_layout -> src.varuna.emitters.visual.graph_layout -> src.varuna.emitters.visual.layout_c3` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_svg_render.py [_c3c4_legend_advance, _flow_legend_advance]` | `src.varuna.emitters.diff_svg_render` | `src.varuna.emitters.diff_svg_elements -> src.varuna.emitters.render_common -> src.varuna.emitters.visual_layout -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_text_utils.py [_c4_esc, _md_cell]` | `src.varuna.emitters.diff_text_utils` | `—` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_visual_emitter.py [emit_scene_svg_and_png, render_surface_matrix_svg_and_png]` | `src.varuna.emitters.diff_visual_emitter` | `src.varuna.emitters.diff_png_render -> src.varuna.emitters.diff_svg_render -> src.varuna.emitters.visual_layout -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/render_common.py [_cubic_midpoint, _esc]` | `src.varuna.emitters.render_common` | `—` | `—` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/render_fonts.py [_load_font]` | `src.varuna.emitters.render_fonts` | `—` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/templates/diff_explorer.js [applyTransform, bindNodeClicks]` | `src.varuna.emitters.templates.diff_explorer` | `—` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/graph_layout.py [_assign_topological_layers, _barycenter_sweep]` | `src.varuna.emitters.visual.graph_layout` | `src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/layout_c3.py [_active_boundaries, _actor_node]` | `src.varuna.emitters.visual.layout_c3` | `src.varuna.emitters.visual.graph_layout -> src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene -> src.varuna.emitters.visual.text` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/layout_c4.py [_c4_edges, _c4_pair_groups]` | `src.varuna.emitters.visual.layout_c4` | `src.varuna.emitters.visual.graph_layout -> src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene -> src.varuna.emitters.visual.text` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/layout_matrix.py [_build_dsm_cells, _build_dsm_headers]` | `src.varuna.emitters.visual.layout_matrix` | `src.varuna.emitters.visual.graph_layout -> src.varuna.emitters.visual.layout_matrix_cards -> src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/layout_matrix_cards.py [_append_surface_cards, _build_right_pane]` | `src.varuna.emitters.visual.layout_matrix_cards` | `src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene -> src.varuna.emitters.visual.text -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/layout_sequence.py [_build_lifeline_columns, _build_transitions]` | `src.varuna.emitters.visual.layout_sequence` | `src.varuna.emitters.visual.palette -> src.varuna.emitters.visual.scene -> src.varuna.emitters.visual.text -> src.varuna.models.diff_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/palette.py [_swimlane_colors, DsmCellStyle]` | `src.varuna.emitters.visual.palette` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/scene.py [CanvasEdge, CanvasNode]` | `src.varuna.emitters.visual.scene` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual/text.py [_badge_label, _display_layer_name]` | `src.varuna.emitters.visual.text` | `src.varuna.emitters.visual.palette -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py, tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual_layout.py` | `src.varuna.emitters.visual_layout` | `src.varuna.emitters.visual.graph_layout -> src.varuna.emitters.visual.layout_c3 -> src.varuna.emitters.visual.layout_c4 -> src.varuna.emitters.visual.layout_matrix` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/enrichment/llm_agent.py [_apply_vlm_enrichment, _dispatch_json_llm]` | `src.varuna.enrichment.llm_agent` | `src.varuna.enrichment.heuristic_namer -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `compile_diagram_to_policy, enrich_diff_with_vlm, CodeNode` | `External HTTP / LLM APIs (HTTPS / REST)` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/base.py [add_http_route, append_unique]` | `src.varuna.extractors.base` | `src.varuna.models.graph_schema` | `add_http_route, append_unique, CodeNode` | `—` | `tests/test_diff_pipeline.py, tests/test_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/python_extractor.py [_extract_class_fields, _extract_first_di_arg]` | `src.varuna.extractors.python_extractor` | `src.varuna.extractors.base -> src.varuna.extractors.stubs -> src.varuna.models.graph_schema` | `in_type_checking, add_http_route, append_unique, CodeNode` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/stubs.py [enclosing_class_is_interface, is_hollow_stub_python_function]` | `src.varuna.extractors.stubs` | `src.varuna.extractors.base -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/ts_extractor.py [_apply_method_decorator, _extract_class_fields]` | `src.varuna.extractors.ts_extractor` | `src.varuna.extractors.base -> src.varuna.extractors.stubs -> src.varuna.models.graph_schema` | `add_http_route, append_unique, CodeNode` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/graph/builder.py [_build_symbol_index, _camel_to_snake_simple]` | `src.varuna.graph.builder` | `src.varuna.extractors.infra_scanner -> src.varuna.extractors.registry -> src.varuna.graph.centrality -> src.varuna.graph.clustering` | `add_edge, CodeNode` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/graph/edge_collector.py [__init__, add]` | `src.varuna.graph.edge_collector` | `src.varuna.models.graph_schema` | `CodeNode` | `—` | `tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/models/diff_schema.py [breaches, AlignmentReport]` | `src.varuna.models.diff_schema` | `src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py, tests/test_diff_units.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/models/graph_schema.py [CodeNode]` | `src.varuna.models.graph_schema` | `—` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |

### Requirement Traceability Checklist

| Status | Requirement | AST / Behavioral Evidence |
| :---: | :--- | :--- |
| **MET** | Upgrade Varuna diff to v2 with fixed boundaries, precedent mining, Surface Layer Matrix, and Temporal Sequence Flow *(Matched 9/10 domain token(s) in behavioral slices and AST symbols.)* | `diff:analysis_pipeline`, `diff:console_render`, `fn:_print_diff_artifacts (console_render)`, `fn:_print_diff_header (console_render)`, `diff:engine` |

- **[WARN] `UNWIRED_ADDITION`**: `src/varuna/emitters/templates/diff_explorer.js` has 0 inbound callers and no route/CLI/worker entrypoint.
- **[PASS] `TEST_TOUCHPOINT`**: 3 test/spec file(s) added or updated alongside source changes.
