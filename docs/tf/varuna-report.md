# Architecture & Modularity Report: `TrainFree`

Generated automatically by **Project Varuna** (AST + Centrality Pruning + Louvain Community Detection).

## 1. Executive Summary

| Metric | Value |
| :--- | :--- |
| **Languages Detected** | Python |
| **Source Modules Analyzed (C4)** | 3 (675 LOC) |
| **Internal Dependency Edges** | 6 |
| **Discovered C3 Components (Louvain)** | 1 |
| **Cross-Cutting Utility Sinks Pruned** | 0 |
| **Topological / AST Entrypoints** | 2 |
| **Newman-Girvan Modularity ($Q$)** | `0.0000` |
| **Folder-to-Cluster Alignment** | `100.0%` |

---

## 2. C3 Component Architecture (Mermaid Preview)

```mermaid
flowchart TD
    Actor["Developer / Consumer"]
    comp_scripts["Scripts (Configure, Args)<br/>(Python · Typer / CLI · 3 modules)"]
    Actor --> comp_scripts
```

---

## 3. Discovered C3 Components (Louvain Communities)

| Component ID | Name | Technology | Modules | Cohesion | Dominant Folder | Description |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| `comp_scripts` | **Scripts (Configure, Args)** | Python · Typer / CLI | 3 (`run-android`, `run-ios`, `run_common`) | `100%` | `scripts` | Shared helpers for run-android.py and run-ios.py (3 modules). |

---

## 4. Centrality & Cross-Cutting Utility Sinks

Modules with high cross-namespace fan-in and zero/minimal internal outbound coupling are isolated before Louvain clustering so they don't collapse independent domains into a single hairball:

_No cross-cutting utility sinks detected._

---

## 5. Entrypoint Discovery (3-Tier Boundary Detection)

| Module | Entrypoint Kind | Name | Detail |
| :--- | :--- | :--- | :--- |
| `scripts.run-android` | `cli_command` | `python -m scripts.run-android` | Main module execution block |
| `scripts.run-android` | `topological_source` | `root:run-android` | Topological source node (in_degree=0, out_degree=1) |
| `scripts.run-ios` | `cli_command` | `python -m scripts.run-ios` | Main module execution block |
| `scripts.run-ios` | `topological_source` | `root:run-ios` | Topological source node (in_degree=0, out_degree=1) |

---

## 6. Architecture Drift & Modularity Diagnostics

✅ **Zero Architecture Drift Detected** — Physical folder namespaces align cleanly with Louvain behavioral communities.
