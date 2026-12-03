# Architecture & Modularity Report: `project-varuna`

Generated automatically by **Project Varuna** (AST + Centrality Pruning + Louvain Community Detection).

## 1. Executive Summary

| Metric | Value |
| :--- | :--- |
| **Languages Detected** | Python |
| **Source Modules Analyzed (C4)** | 30 (10,134 LOC) |
| **Internal Dependency Edges** | 210 |
| **Discovered C3 Components (Louvain)** | 7 |
| **Cross-Cutting Utility Sinks Pruned** | 2 |
| **Topological / AST Entrypoints** | 1 |
| **Newman-Girvan Modularity ($Q$)** | `0.6271` |
| **Folder-to-Cluster Alignment** | `100.0%` |

---

## 2. C3 Component Architecture (Mermaid Preview)

```mermaid
flowchart TD
    Actor["Developer / Consumer"]
    comp_cli["CLI & Orchestration Entrypoint<br/>(Python · Typer / CLI · 1 modules)"]
    comp_emitters["LikeC4 & Report Emitters<br/>(Python · 8 modules)"]
    comp_extractors["AST & Spec Extractors<br/>(Python · 7 modules)"]
    comp_diff["Changeset Diff & Alignment Engine<br/>(Python · 6 modules)"]
    comp_graph["Network Science & Graph Engine<br/>(Python · 4 modules)"]
    comp_enrichment["Semantic Enrichment & Naming<br/>(Python · 2 modules)"]
    comp_models["Core Graph Schema & Models<br/>(Python · Shared Schema / Sink · 2 modules)"]
    ext_external_http_llm_apis[("External HTTP / LLM APIs<br/>(HTTPS / REST)")]
    ext_tree_sitter_ast_runtime[("Tree-sitter AST Runtime<br/>(Native C / Tree-sitter)")]
    ext_networkx_graph_runtime[("NetworkX Graph Runtime<br/>(NetworkX / SciPy)")]
    Actor --> comp_cli
    comp_cli -->|"17.7"| comp_diff
    comp_cli -->|"30.9"| comp_emitters
    comp_cli -->|"7.2"| comp_enrichment
    comp_cli -->|"4.6"| comp_graph
    comp_cli -->|"8.3"| comp_models
    comp_emitters -->|"23.5"| comp_models
    comp_emitters -.-> ext_networkx_graph_runtime
    comp_extractors -->|"46.2"| comp_models
    comp_extractors -.-> ext_tree_sitter_ast_runtime
    comp_diff -->|"1.4"| comp_extractors
    comp_diff -->|"4.6"| comp_graph
    comp_diff -->|"85.7"| comp_models
    comp_diff -.-> ext_networkx_graph_runtime
    comp_graph -->|"6.0"| comp_extractors
    comp_graph -->|"24.4"| comp_models
    comp_graph -.-> ext_networkx_graph_runtime
    comp_enrichment -->|"11.7"| comp_models
    comp_enrichment -.-> ext_external_http_llm_apis
```

---

## 3. Discovered C3 Components (Louvain Communities)

| Component ID | Name | Technology | Modules | Cohesion | Dominant Folder | Description |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `comp_cli` | **CLI & Orchestration Entrypoint** | Python · Typer / CLI | 1 (`cli`) | `0%` | `cli` | Typer + Rich CLI and pipeline orchestrator for Project Varuna. |
| `comp_emitters` | **LikeC4 & Report Emitters** | Python | 8 (`emitters`, `diff_html_emitter`, `diff_report_emitter`, `diff_visual_emitter`, `likec4_emitter`, `report_emitter`, `structurizr_emitter`, `visual_layout`) | `100%` | `emitters` | LikeC4 DSL, Structurizr DSL, visual SVG/PNG/HTML diff, and Markdown report emitters (8 modules). |
| `comp_extractors` | **AST & Spec Extractors** | Python | 7 (`base`, `infra_scanner`, `openapi_parser`, `python_extractor`, `registry`, `ruby_extractor`, `ts_extractor`) | `100%` | `extractors` | Base Tree-sitter AST extractor interface and path normalization helpers (7 modules). |
| `comp_diff` | **Changeset Diff & Alignment Engine** | Python | 6 (`alignment`, `engine`, `git_loader`, `goal_evaluator`, `personas`, `skill_installer`) | `50%` | `diff` | Deterministic 0-100 architectural alignment engine and optional `.varuna.yaml` policy evaluator (6 modules). |
| `comp_graph` | **Network Science & Graph Engine** | Python | 4 (`builder`, `centrality`, `clustering`, `drift`) | `60%` | `graph` | NetworkX dependency graph builder and unified graph-science pipeline coordinator (4 modules). |
| `comp_enrichment` | **Semantic Enrichment & Naming** | Python | 2 (`heuristic_namer`, `llm_agent`) | `100%` | `enrichment` | Deterministic TF-IDF, docstring, and symbol-based C3 component namer (zero-API-key default) (2 modules). |
| `comp_models` | **Core Graph Schema & Models** | Python · Shared Schema / Sink | 2 (`diff_schema`, `graph_schema`) | `100%` | `models` | Cross-cutting foundational models/utilities (ChangeStatus, AlignmentVerdict, GoalVerdict, GoalSource) referenced across 2 module(s). |

---

## 4. Centrality & Cross-Cutting Utility Sinks

Modules with high cross-namespace fan-in and zero/minimal internal outbound coupling are isolated before Louvain clustering so they don't collapse independent domains into a single hairball:

| Module | Path | In-Degree | Out-Degree | PageRank | Authority | Classification Reason |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `src.varuna.models.diff_schema` | `src/varuna/models/diff_schema.py` | 10 | 1 | `0.0333` | `0.0000` | Cross-cutting sink imported by 10 modules across 5 namespaces (out_degree=1, PageRank=0.033) |
| `src.varuna.models.graph_schema` | `src/varuna/models/graph_schema.py` | 22 | 0 | `0.0333` | `0.0000` | Cross-cutting sink imported by 22 modules across 7 namespaces (out_degree=0, PageRank=0.033) |

---

## 5. Entrypoint Discovery (3-Tier Boundary Detection)

| Module | Entrypoint Kind | Name | Detail |
| :--- | :--- | :--- | :--- |
| `src.varuna.cli` | `cli_command` | `cli:analyze` | CLI command handler `analyze_command` |
| `src.varuna.cli` | `cli_command` | `cli:inspect` | CLI command handler `inspect_command` |
| `src.varuna.cli` | `cli_command` | `cli:diff` | CLI command handler `diff_command` |
| `src.varuna.cli` | `cli_command` | `cli:install-skill` | CLI command handler `install_skill_command` |
| `src.varuna.cli` | `cli_command` | `python -m src.varuna.cli` | Main module execution block |
| `src.varuna.cli` | `topological_source` | `root:cli` | Topological source node (in_degree=0, out_degree=18) |

---

## 6. Architecture Drift & Modularity Diagnostics

✅ **Zero Architecture Drift Detected** — Physical folder namespaces align cleanly with Louvain behavioral communities.
