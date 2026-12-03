# Architecture & Modularity Report: `project-varuna`

Generated automatically by **Project Varuna** (AST + Centrality Pruning + Louvain Community Detection).

## 1. Executive Summary

| Metric | Value |
| :--- | :--- |
| **Languages Detected** | Python, Typescript |
| **Source Modules Analyzed (C4)** | 78 (18,481 LOC) |
| **Internal Dependency Edges** | 475 |
| **Discovered C3 Components (Louvain)** | 6 |
| **Cross-Cutting Utility Sinks Pruned** | 2 |
| **Topological / AST Entrypoints** | 1 |
| **Newman-Girvan Modularity ($Q$)** | `0.6135` |
| **Folder-to-Cluster Alignment** | `92.3%` |

---

## 2. C3 Component Architecture (Mermaid Preview)

```mermaid
flowchart TD
    Actor["Developer / Consumer"]
    comp_cli["CLI & Orchestration Entrypoint<br/>(Python · Typer / CLI · 1 modules)"]
    comp_diff["Changeset Diff & Alignment Engine<br/>(Python · 28 modules)"]
    comp_emitters["LikeC4 & Report Emitters<br/>(Python · Typescript · 28 modules)"]
    comp_graph["Graph (Print, Resolve)<br/>(Python · 11 modules)"]
    comp_extractors["AST & Spec Extractors<br/>(Python · 8 modules)"]
    comp_models["Core Graph Schema & Models<br/>(Python · Shared Schema / Sink · 2 modules)"]
    ext_external_http_llm_apis[("External HTTP / LLM APIs<br/>(HTTPS / REST)")]
    ext_tree_sitter_ast_runtime[("Tree-sitter AST Runtime<br/>(Native C / Tree-sitter)")]
    ext_networkx_graph_runtime[("NetworkX Graph Runtime<br/>(NetworkX / SciPy)")]
    Actor --> comp_cli
    comp_cli -->|"7.0"| comp_diff
    comp_cli -->|"13.1"| comp_emitters
    comp_cli -->|"14.3"| comp_graph
    comp_cli -->|"3.9"| comp_models
    comp_diff -->|"1.4"| comp_extractors
    comp_diff -->|"4.6"| comp_graph
    comp_diff -->|"229.5"| comp_models
    comp_diff -.-> ext_networkx_graph_runtime
    comp_emitters -->|"83.7"| comp_models
    comp_emitters -.-> ext_networkx_graph_runtime
    comp_graph -->|"10.7"| comp_diff
    comp_graph -->|"11.6"| comp_emitters
    comp_graph -->|"6.0"| comp_extractors
    comp_graph -->|"58.9"| comp_models
    comp_graph -.-> ext_external_http_llm_apis
    comp_graph -.-> ext_networkx_graph_runtime
    comp_extractors -->|"43.9"| comp_models
    comp_extractors -.-> ext_tree_sitter_ast_runtime
```

---

## 3. Discovered C3 Components (Louvain Communities)

| Component ID | Name | Technology | Modules | Cohesion | Dominant Folder | Description |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `comp_cli` | **CLI & Orchestration Entrypoint** | Python · Typer / CLI | 1 (`cli`) | `0%` | `cli` | Typer + Rich CLI entrypoint for Project Varuna. |
| `comp_diff` | **Changeset Diff & Alignment Engine** | Python | 28 (`alignment`, `alignment_rules`, `behavioral_slices`, `blast_radius`, `component_delta`, `cycles`, `diff_parse`, `edge_delta`, `engine`, `git_loader`, `goal_discovery`, `goal_evaluator`, `goal_matching`, `module_delta`, `policy`, `precedent`, `refs`, `scoring`, `skill_installer`, `snapshot`, `views`, `constants`, `hotspots`, `layering`, `remediation`, `surface`, `temporal`, `wiring_checks`) | `95%` | `diff` | Deterministic 0-100 architectural alignment engine, baseline precedent mining, and optional `.varuna.yaml` policy evaluator (28 modules). |
| `comp_emitters` | **LikeC4 & Report Emitters** | Python · Typescript | 28 (`emitters`, `diff_html_emitter`, `diff_html_panels`, `diff_likec4_emitter`, `diff_markdown_emitter`, `diff_png_elements`, `diff_png_render`, `diff_report_emitter`, `diff_svg_elements`, `diff_svg_render`, `diff_text_utils`, `diff_visual_emitter`, `likec4_emitter`, `render_common`, `render_fonts`, `report_emitter`, `structurizr_emitter`, `diff_explorer`, `graph_layout`, `layout_c3`, `layout_c4`, `layout_matrix`, `layout_matrix_cards`, `layout_sequence`, `palette`, `scene`, `text`, `visual_layout`) | `100%` | `emitters` | LikeC4 DSL, Structurizr DSL, V2 visual SVG/PNG/HTML diff, and Markdown report emitters (28 modules). |
| `comp_graph` | **Graph (Print, Resolve)** | Python | 11 (`analysis_pipeline`, `console_render`, `diff_artifacts`, `pipeline`, `heuristic_namer`, `llm_agent`, `builder`, `centrality`, `clustering`, `drift`, `edge_collector`) | `59%` | `graph` | Repository analysis pipeline for Project Varuna (graph build, clustering, enrichment) (11 modules). |
| `comp_extractors` | **AST & Spec Extractors** | Python | 8 (`base`, `infra_scanner`, `openapi_parser`, `python_extractor`, `registry`, `ruby_extractor`, `stubs`, `ts_extractor`) | `100%` | `extractors` | Base Tree-sitter AST extractor interface and path normalization helpers (8 modules). |
| `comp_models` | **Core Graph Schema & Models** | Python · Shared Schema / Sink | 2 (`diff_schema`, `graph_schema`) | `100%` | `models` | Cross-cutting foundational models/utilities (ChangeStatus, ChangeClassification, EdgeSemantics, AlignmentVerdict) referenced across 2 module(s). |

---

## 4. Centrality & Cross-Cutting Utility Sinks

Modules with high cross-namespace fan-in and zero/minimal internal outbound coupling are isolated before Louvain clustering so they don't collapse independent domains into a single hairball:

| Module | Path | In-Degree | Out-Degree | PageRank | Authority | Classification Reason |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `src.varuna.models.diff_schema` | `src/varuna/models/diff_schema.py` | 44 | 1 | `0.0128` | `0.0000` | Cross-cutting sink imported by 44 modules across 6 namespaces (out_degree=1, PageRank=0.013) |
| `src.varuna.models.graph_schema` | `src/varuna/models/graph_schema.py` | 35 | 0 | `0.0128` | `0.0000` | Cross-cutting sink imported by 35 modules across 7 namespaces (out_degree=0, PageRank=0.013) |

---

## 5. Entrypoint Discovery (3-Tier Boundary Detection)

| Module | Entrypoint Kind | Name | Detail |
| :--- | :--- | :--- | :--- |
| `src.varuna.cli` | `cli_command` | `cli:analyze` | CLI command handler `analyze_command` |
| `src.varuna.cli` | `cli_command` | `cli:inspect` | CLI command handler `inspect_command` |
| `src.varuna.cli` | `cli_command` | `cli:diff` | CLI command handler `diff_command` |
| `src.varuna.cli` | `cli_command` | `cli:compile-diagram` | CLI command handler `compile_diagram_command` |
| `src.varuna.cli` | `cli_command` | `cli:install-skill` | CLI command handler `install_skill_command` |
| `src.varuna.cli` | `cli_command` | `python -m src.varuna.cli` | Main module execution block |
| `src.varuna.cli` | `topological_source` | `root:cli` | Topological source node (in_degree=0, out_degree=10) |

---

## 6. Architecture Drift & Modularity Diagnostics

| Severity | Issue Kind | Description |
| :---: | :--- | :--- |
| **MEDIUM** | `CROSS_BOUNDARY_CLUSTER` | Component `comp_graph` merges modules from `graph` with `src.varuna.app.analysis_pipeline`, `src.varuna.app.console_render`, `src.varuna.app.diff_artifacts`, `src.varuna.app.pipeline`, `src.varuna.enrichment.heuristic_namer`, `src.varuna.enrichment.llm_agent` due to tight coupling. |
