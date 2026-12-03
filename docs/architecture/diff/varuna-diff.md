# Changeset Architectural Review: `project-varuna`

Generated deterministically by **Project Varuna (`varuna diff` · V2)** · Range: `HEAD` → `WORKING_TREE` · View: `all`

## Executive Architectural Scorecard

| Dimension | Result | Details |
| :--- | :--- | :--- |
| **Fitness Gate** | 🟢 **`PASS`** | Zero-config precedent & invariant gate |
| **Architectural Alignment** | 🟢 **`ALIGNED` (`100/100`)** | Deterministic invariant & policy scorecard |
| **Goal Achievement** | **`ACHIEVED`** | Source: `cli_flag` (0 hollow stub(s)) |
| **Modules Touched (C4)** | **19** (`+11` / `~8` / `-0`) | `+13342` / `-159` LOC · `1` mechanical edit(s) hidden |
| **Precedent Violations** | **`0`** | Statistical zero-precedent shortcuts & peer guard outliers |
| **Newman-Girvan Modularity ($Q$)** | `0.6100` (`+0.2007`) | Advisory cohesion baseline: `0.4093` |

---

## Fitness Gate, Precedent Violations & Alignment Ledger

✅ **Zero Precedent Violations** — All cross-namespace dependencies and route guards conform to baseline repository precedent.

### Deterministic Alignment Scorecard Ledger

| Severity | Rule ID | Delta | Finding & Remediation |
| :---: | :--- | :---: | :--- |
| **BONUS** | `MODULARITY_IMPROVED` | `BONUS` | Newman-Girvan Modularity Q increased by `+0.2007` (`0.4093` -> `0.6100`). |

---

## Surface & Layer Dependency Matrix (DSM)

> Changeset modifies 18 substantive module(s) across 7 structural container(s) (1 mechanical edit(s) collapsed) — Fitness Gate: PASS, Verdict: ALIGNED (100/100). DSM flags 0 upward layer violation cell(s) and 4 zero-precedent coupling cell(s). DAG intact, but 0 statistical precedent violation(s) and 4 zero-precedent coupling cell(s) detected.

### Ordered Layer Dependency Matrix

| Source \ Target | **L1** (`varuna`) | **L2** (`diff`) | **L3** (`emitters`) | **L4** (`graph`) | **L5** (`extractors`) | **L6** (`enrichment`) | **L7** (`models`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **L1 `varuna`** | `LAYER` | 🟡 **`0-PREC` (+17.7)** | 🟢 **`+30.6` (33.5)** | `4.6` | · | 🟢 **`+4.8` (8.4)** | 🟢 **`+5.5` (9.1)** |
| **L2 `diff`** | — | `LAYER` | · | 🟡 **`0-PREC` (+4.6)** | 🟡 **`0-PREC` (+1.4)** | · | 🟡 **`0-PREC` (+112.8)** |
| **L3 `emitters`** | — | — | `LAYER` | · | · | · | 🟢 **`+25.3` (35.5)** |
| **L4 `graph`** | — | — | — | `LAYER` | `6.0` | · | `24.4` |
| **L5 `extractors`** | — | — | — | — | `LAYER` | · | 🟢 **`+2.1` (48.3)** |
| **L6 `enrichment`** | — | — | — | — | — | `LAYER` | 🟢 **`+6.2` (12.5)** |
| **L7 `models`** | — | — | — | — | — | — | `LAYER` |

### Public Surface, Contract & Side-Effect Deltas

| Kind | Status | Symbol | Module | Guards / Decorators | Side Effects / Notes |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `CLI_COMMAND` | `ADDED` | `cli:compile-diagram` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `compile_diagram_command` |
| `CLI_COMMAND` | `ADDED` | `cli:diff` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `diff_command` |
| `CLI_COMMAND` | `ADDED` | `cli:install-skill` | `src.varuna.cli` | — | External HTTP / LLM APIs (HTTPS / REST); CLI command handler `install_skill_command` |
| `CONTRACT_SCHEMA` | `ADDED` | `compile_diagram_to_policy` | `src.varuna.enrichment.llm_agent` | — | External HTTP / LLM APIs (HTTPS / REST); 3 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `enrich_diff_with_vlm` | `src.varuna.enrichment.llm_agent` | — | External HTTP / LLM APIs (HTTPS / REST); 3 caller edge(s) tainted |
| `CONTRACT_SCHEMA` | `ADDED` | `in_type_checking` | `src.varuna.extractors.python_extractor` | — | — |
| `CONTRACT_SCHEMA` | `MODIFIED` | `CodeNode` | `src.varuna.models.graph_schema` | — | +fields: class_fields: dict[str, list[str]], di_dependencies: list[str], stub_symbols: list[str]; 41 caller edge(s) tainted |

### Ranked Review Risk Hotspots

| Rank | Module | Status | Risk | Blast Radius & Architectural Signals |
| :---: | :--- | :---: | :---: | :--- |
| **#1** | `src/varuna/models/diff_schema.py` | `ADDED` | **80/100** | Shifts container boundary or public surface; 12 transitive dependent module(s) in blast radius; Cross-cutting foundational schema/utility sink |
| **#2** | `src/varuna/models/graph_schema.py` | `MODIFIED` | **72/100** | Contract-mutating change (CodeNode); 28 transitive dependent module(s) in blast radius; Cross-cutting foundational schema/utility sink |
| **#3** | `src/varuna/extractors/python_extractor.py` | `MODIFIED` | **72/100** | Contract-mutating change (in_type_checking); 5 transitive dependent module(s) in blast radius; High graph PageRank (0.053) |
| **#4** | `src/varuna/cli.py` | `MODIFIED` | **70/100** | Shifts container boundary or public surface; High graph PageRank (0.053); Adds cross-container coupling to comp_diff, comp_emitters; Modifies HTTP routes or CLI/worker entrypoints |
| **#5** | `src/varuna/emitters/visual_layout.py` | `ADDED` | **68/100** | Shifts container boundary or public surface; 4 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#6** | `src/varuna/enrichment/llm_agent.py` | `MODIFIED` | **64/100** | Shifts container boundary or public surface; 1 transitive dependent module(s) in blast radius; High graph PageRank (0.053); Adds cross-container coupling to comp_models |
| **#7** | `src/varuna/emitters/diff_visual_emitter.py` | `ADDED` | **64/100** | Shifts container boundary or public surface; 3 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |
| **#8** | `src/varuna/diff/alignment.py` | `ADDED` | **59/100** | Shifts container boundary or public surface; 2 transitive dependent module(s) in blast radius; Adds cross-container coupling to comp_models |

### Container & External Boundary Shifts
- New container dependency `diff -> extractors` (weight `1.4`)
- New container dependency `diff -> graph` (weight `4.6`)
- New container dependency `diff -> models` (weight `112.8`)
- Coupling shift `emitters -> models`: `10.2` -> `35.5` (`+25.3`)
- Coupling shift `enrichment -> models`: `6.2` -> `12.5` (`+6.2`)
- New container dependency `varuna -> diff` (weight `17.7`)
- Coupling shift `varuna -> emitters`: `2.9` -> `33.5` (`+30.6`)
- Coupling shift `varuna -> enrichment`: `3.6` -> `8.4` (`+4.8`)
- Coupling shift `varuna -> models`: `3.6` -> `9.1` (`+5.5`)

---

## Temporal Runtime Sequence & Data-Flow

Traced 6 runtime execution path(s) through `varuna, diff, emitters, enrichment` (+11 added, ~7 behavioral/contract-modified, -0 removed modules; 10 upstream caller(s) on watchlist, 44 contract-tainted edge(s)).

### Runtime Sequence Diagram (Mermaid)

```mermaid
sequenceDiagram
    participant P_Actor as "Actor / Trigger"
    participant P_src_varuna_cli as "Entrypoint - cli (varuna)"
    participant P_src_varuna_diff_engine as "Service - engine (diff)"
    participant P_src_varuna_diff_alignment as "Service - alignment (diff)"
    participant P_src_varuna_models_diff_schema as "Contract - diff_schema (models)"
    participant P_src_varuna_diff_git_loader as "Service - git_loader (diff)"
    participant P_src_varuna_diff_goal_evaluator as "Service - goal_evaluator (diff)"
    Note over P_Actor,P_src_varuna_diff_goal_evaluator: Trace #1 - Sequence through `cli`
    P_Actor->>P_src_varuna_cli: 2. _print_diff_console_summary()
    P_src_varuna_cli->>P_src_varuna_diff_engine: 3. compute_changeset_diff()
    P_src_varuna_diff_engine->>P_src_varuna_diff_alignment: 4. evaluate_architectural_alignment()
    P_src_varuna_diff_alignment->>P_src_varuna_models_diff_schema: 5. AlignmentReport() [AlignmentReport, AlignmentScoreItem]
    Note over P_Actor,P_src_varuna_diff_goal_evaluator: Trace #2 - Sequence through `git_loader`
    P_Actor->>P_src_varuna_cli: 2. _print_diff_console_summary()
    P_src_varuna_cli->>P_src_varuna_diff_git_loader: 3. _collect_commits() [GitDiffError]
    P_src_varuna_diff_git_loader->>P_src_varuna_models_diff_schema: 4. ChangesetMetadata() [ChangesetMetadata, CommitRecord]
    Note over P_Actor,P_src_varuna_diff_goal_evaluator: Trace #3 - Sequence through `goal_evaluator`
    P_Actor->>P_src_varuna_cli: 2. _print_diff_console_summary()
    P_src_varuna_cli->>P_src_varuna_diff_goal_evaluator: 3. evaluate_goal_deterministically()
    P_src_varuna_diff_goal_evaluator->>P_src_varuna_models_diff_schema: 4. BehavioralEvidenceSlice() [BehavioralEvidenceSlice, GoalEvaluation]
```

### Upstream Caller Watchlist

- **`src/varuna/cli.py`** *(coupled: `compile_diagram_to_policy, enrich_diff_with_vlm, enrich_components_with_llm`)*: CONTRACT TAINT: `src/varuna/cli.py` consumes mutated contract `compile_diagram_to_policy, enrich_diff_with_vlm` from `llm_agent`; verify field and signature compatibility.
- **`src/varuna/diff/alignment.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/alignment.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/engine.py`** *(coupled: `CodeNode, AnalysisResult, C3Component`)*: CONTRACT TAINT: `src/varuna/diff/engine.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/goal_evaluator.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/goal_evaluator.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/diff/views.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.AnalysisResult, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/diff/views.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/enrichment/heuristic_namer.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.C3Component, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/enrichment/heuristic_namer.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/enrichment/llm_agent.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.C3Component, varuna.models.graph_schema.CodeNode`)*: CONTRACT TAINT: `src/varuna/enrichment/llm_agent.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/extractors/base.py`** *(coupled: `CodeNode, varuna.models.graph_schema, varuna.models.graph_schema.CodeNode, varuna.models.graph_schema.Language`)*: CONTRACT TAINT: `src/varuna/extractors/base.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/extractors/openapi_parser.py`** *(coupled: `CodeNode, RouteEndpoint`)*: CONTRACT TAINT: `src/varuna/extractors/openapi_parser.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.
- **`src/varuna/extractors/python_extractor.py`** *(coupled: `CodeNode, EntrypointInfo, RouteEndpoint`)*: CONTRACT TAINT: `src/varuna/extractors/python_extractor.py` consumes mutated contract `CodeNode` from `graph_schema`; verify field and signature compatibility.

---

## Goal Achievement & Behavioral Evidence Slices

- **Verdict:** `ACHIEVED` (Goal resolved from `cli_flag` -> Verdict: **ACHIEVED** (1/1 requirement clause(s) verified, 0 unwired addition(s)).)

### Behavioral Evidence Slices

| Subject | Module | Call Chain | Mutated Contracts | Side Effects | Reaching Tests | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `cli:compile-diagram (src/varuna/cli.py)` | `src.varuna.cli` | `src.varuna.diff.engine -> src.varuna.diff.git_loader -> src.varuna.diff.goal_evaluator -> src.varuna.diff.skill_installer` | `compile_diagram_to_policy, enrich_diff_with_vlm` | `External HTTP / LLM APIs (HTTPS / REST)` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/alignment.py [_append_unique, _canonicalize_cycle]` | `src.varuna.diff.alignment` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/engine.py [_anchor_c3_components, _build_structural_c3_components]` | `src.varuna.diff.engine` | `src.varuna.diff.alignment -> src.varuna.diff.git_loader -> src.varuna.graph.builder -> src.varuna.models.diff_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/git_loader.py [_collect_commits, _collect_file_diffs]` | `src.varuna.diff.git_loader` | `src.varuna.extractors.registry -> src.varuna.models.diff_schema -> src.varuna.extractors.base -> src.varuna.extractors.infra_scanner` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/goal_evaluator.py [_build_changed_ast_index, _extract_behavioral_slices_and_stubs]` | `src.varuna.diff.goal_evaluator` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/skill_installer.py [install_varuna_skill, resolve_skill_target_dirs]` | `src.varuna.diff.skill_installer` | `—` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/diff/views.py [_actor_and_trigger_for_node, _build_cycle_and_layer_summary]` | `src.varuna.diff.views` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/__init__.py` | `src.varuna.emitters` | `src.varuna.emitters.diff_html_emitter -> src.varuna.emitters.diff_report_emitter -> src.varuna.emitters.diff_visual_emitter -> src.varuna.emitters.likec4_emitter` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_html_emitter.py [_esc, _goal_colors]` | `src.varuna.emitters.diff_html_emitter` | `src.varuna.emitters.diff_visual_emitter -> src.varuna.emitters.visual_layout -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_report_emitter.py [_c4_esc, _md_cell]` | `src.varuna.emitters.diff_report_emitter` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/diff_visual_emitter.py [_cubic_midpoint, _draw_centered_text]` | `src.varuna.emitters.diff_visual_emitter` | `src.varuna.emitters.visual_layout -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/emitters/visual_layout.py [_assign_topological_layers, _badge_label]` | `src.varuna.emitters.visual_layout` | `src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/enrichment/llm_agent.py [_apply_vlm_enrichment, _dispatch_json_llm]` | `src.varuna.enrichment.llm_agent` | `src.varuna.enrichment.heuristic_namer -> src.varuna.models.diff_schema -> src.varuna.models.graph_schema` | `compile_diagram_to_policy, enrich_diff_with_vlm, CodeNode` | `External HTTP / LLM APIs (HTTPS / REST)` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/python_extractor.py [_append_unique, _extract_class_fields]` | `src.varuna.extractors.python_extractor` | `src.varuna.extractors.base -> src.varuna.models.graph_schema` | `in_type_checking, CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/extractors/ts_extractor.py [_append_unique, _extract_class_fields]` | `src.varuna.extractors.ts_extractor` | `src.varuna.extractors.base -> src.varuna.models.graph_schema` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |
| `src/varuna/graph/builder.py [_camel_to_snake_simple]` | `src.varuna.graph.builder` | `src.varuna.extractors.infra_scanner -> src.varuna.extractors.registry -> src.varuna.graph.centrality -> src.varuna.graph.clustering` | `CodeNode` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/models/diff_schema.py [AlignmentReport, AlignmentScoreItem]` | `src.varuna.models.diff_schema` | `src.varuna.models.graph_schema` | `—` | `—` | `tests/test_diff_pipeline.py` | 🟢 `IMPLEMENTED` |
| `src/varuna/models/graph_schema.py [CodeNode]` | `src.varuna.models.graph_schema` | `—` | `CodeNode` | `—` | `—` | 🟢 `IMPLEMENTED` |

### Requirement Traceability Checklist

| Status | Requirement | AST / Behavioral Evidence |
| :---: | :--- | :--- |
| **MET** | Upgrade Varuna diff to v2 with fixed boundaries, precedent mining, Surface Layer Matrix, and Temporal Sequence Flow *(Matched 9/10 domain token(s) in behavioral slices and AST symbols.)* | `namespace:varuna`, `diff:cli`, `fn:_print_diff_console_summary (cli)`, `fn:diff_command (cli)`, `diff:engine` |

- **[PASS] `WIRING_COMPLETE`**: All newly added source modules are wired into the dependency graph or expose public entrypoints.
- **[PASS] `TEST_TOUCHPOINT`**: 1 test/spec file(s) added or updated alongside source changes.
