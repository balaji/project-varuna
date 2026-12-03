# Design Specification: Deterministic Visual Changeset Architecture Review (`varuna diff` v2 + Portable VLM Skill)

## 1. Overview & Motivation

Medium-to-high changesets (10–80+ files spanning multiple subsystems) are notoriously difficult to evaluate purely from line-by-line unified diffs:
- **Macro Boundary & Coupling Triage** requires spotting architectural regressions immediately—new circular dependencies, upward layer inversions, zero-precedent layer-skipping shortcuts, missing route auth guards, utility-sink contamination, or contract-mutating DTO changes buried across dozens of files.
- **Runtime Execution & Impact Tracing** requires seeing how modified entrypoints, orchestration services, data contracts, and external boundaries interact in temporal order, which specific callers are tainted by contract mutations, and how to remediate drift before merging.
- **Pure-LLM PR Reviewers** suffer from non-determinism, hallucinated coupling, vulnerability to hollow `pass` / `NotImplementedError` stubs, and inability to render deterministic topology.

**`varuna diff` v2** solves this by combining **100% deterministic semantic AST + NetworkX graph deltas over fixed structural containers** with **zero-config statistical precedent mining**, **Surface / Layer Dependency Structure Matrix (DSM)** and **Temporal Sequence Flow** views, **zero-Node/zero-Docker high-DPI SVG/PNG visual rendering**, an **interactive HTML explorer**, **VLM reference-diagram compilation (`varuna compile-diagram`)**, and a **portable Agent Skill (`SKILL.md`)** compatible with Antigravity, Claude Code, and Codex.

---

## 2. End-to-End Pipeline Architecture

```text
[Changeset Input: Working Tree | base..head | base...head | --commit | --pr]
                                    │
          ┌─────────────────────────┴─────────────────────────┐
          ▼                                                   ▼
[Base Snapshot Extractor]                           [Head Snapshot / Worktree]
(Fast git archive / ls-tree                         (Live disk + untracked files
 into ephemeral Tree-sitter dir)                     or target git commit snapshot)
          │                                                   │
          ▼                                                   ▼
[Semantic AST & Graph Analysis: Base]               [Semantic AST & Graph Analysis: Head]
(Runtime vs Type Imports, DI, Class Fields,         (Runtime vs Type Imports, DI, Class Fields,
 Decorators, Stubs, Scoped Calls, Centrality)        Decorators, Stubs, Scoped Calls, Centrality)
          │                                                   │
          └─────────────────────────┬─────────────────────────┘
                                    ▼
       [Fixed Structural Containers, Noise Filtering & Contract Tainting]
       • Immutable `comp_<namespace>` containers (never erased by bad imports)
       • Mechanical vs Behavioral vs Contract-Mutating vs Boundary-Shifting
       • Collapse `MECHANICAL` edits; taint callers of mutated `class_fields`
                                    │
          ┌─────────────────────────┼─────────────────────────┐
          ▼                         ▼                         ▼
[Alignment & Precedent Gate] [Architectural Views]     [Behavioral Goal Slicing]
• 0–100 Score & Fitness Gate • Surface / Layer Matrix  • --goal / --pr / git log
• Zero-Config Precedent &      (Ordered DSM + Surface    • BehavioralEvidenceSlice
  Peer Guard Outlier Mining     Deltas + Risk Hotspots)  • Hollow-Stub Rejection
• Cycles, Inversions, Policy • Temporal Sequence Flow    • Reaching Test Verification
  (`.varuna.yaml` or VLM)      (Lifelines + Watchlist)
          │                         │                         │
          └─────────────────────────┼─────────────────────────┘
                                    ▼
                   [Visual & Structured Output Emitters]
   ├── surface-layer-matrix.svg/.png (Ordered Layer DSM + Surface & Side-Effect Cards)
   ├── temporal-sequence-flow.svg/.png(Runtime Sequence Lifelines + Contract Payloads)
   ├── c3-diff-map.svg / .png        (High-DPI layered C3 container map)
   ├── c4-blast-radius.svg / .png    (1-Hop C4 swimlane diff + hidden mechanical count)
   ├── varuna-diff.html              (Offline 4-canvas explorer + view tabs + drawer)
   ├── architecture-diff.c4          (Annotated LikeC4 diff views)
   ├── varuna-diff.md                (PR-ready Markdown + DSM table + Mermaid sequenceDiagram)
   └── varuna-diff.json              (Full deterministic machine-readable v2 schema)
```

---

## 3. Core V2 Subsystems

### 3.1 Semantic AST Extraction & Scoped Call Disambiguation (`src/varuna/extractors/`, `src/varuna/graph/builder.py`)
- **Type-Only Import Separation**: Python `if TYPE_CHECKING:` blocks and TypeScript `import type` statements are recorded in `CodeNode.type_only_imports` rather than `raw_imports`, preventing type annotations from creating false runtime coupling or cycles.
- **Framework DI & Decorator Extraction**: Captures FastAPI `Depends(Target)` and TypeScript/NestJS `@Inject(Target)` into `CodeNode.di_dependencies` (resolved as runtime call edges) and per-symbol decorators into `CodeNode.symbol_decorators` for peer route guard auditing.
- **Contract Field & Hollow-Stub Extraction**: Extracts class/interface field signatures (`CodeNode.class_fields`) to detect breaking schema/DTO mutations deterministically, and identifies hollow stub functions (`CodeNode.stub_symbols` containing only `pass`, `...`, docstrings, or `raise NotImplementedError`).
- **Scoped Call Disambiguation**: Suppresses phantom `CALLS` edges on generic method names (`get`, `load`, `save`, `run`, `validate`, `to_dict`, etc.) unless qualified by an imported receiver alias or uniquely exported.

### 3.2 Fixed Structural Containers, Mechanical Filtering & Contract Tainting (`src/varuna/diff/engine.py`)
- **Immutable Structural C3 Containers (`comp_<namespace>`)**: Diff containers are anchored deterministically to `CodeNode.directory_namespace` so introducing an illegal cross-domain import never causes Louvain clustering to merge or delete containers. Louvain modularity ($Q$) and drift smells remain recorded in `alignment.louvain_advisory_smells`.
- **4-Tier Change Classification (`ChangeClassification`)**:
  - `MECHANICAL`: File changed in Git (comments, docstrings, formatting, or `type_only_imports`), with zero runtime import, symbol, route, or contract field changes. Automatically collapsed out of `blast_radius_0hop`/`1hop` into `collapsed_mechanical_modules` and `ComponentDiff.mechanical_hidden_count`.
  - `CONTRACT_MUTATING`: Exported `class_fields` mutated or public symbols/routes added/removed on a module with `in_degree > 0`. Populates `ModuleDiff.mutated_contracts` and marks incoming `EdgeDiff`s with `EdgeSemantics.DATA_CONTRACT` and `tainted_contracts`.
  - `BOUNDARY_SHIFTING`: Module added/removed, new cross-container runtime dependency, or new route/entrypoint/external boundary.
  - `BEHAVIORAL`: Internal implementation or intra-boundary call updates.

### 3.3 Deterministic Alignment Scorer, Zero-Config Precedent Mining & Fitness Gate (`src/varuna/diff/alignment.py`)
Computes a **100% deterministic 0–100 score** and `FitnessGateStatus` (`PASS` | `NEW_DEVIATION` | `CRITICAL_VIOLATION`):
- **Zero-Config Statistical Precedent Mining (`PrecedentViolation`)**:
  - `ZERO_PRECEDENT_EDGE`: Detects newly added cross-namespace edges `src_ns -> dst_ns` with `0` baseline precedent when `src_ns` normally routes through an intermediate namespace `mid_ns` ($\ge 2$ baseline edges `src_ns -> mid_ns -> dst_ns`), catching layer-skipping shortcuts (e.g., `api -> repo` bypassing `service`) without requiring `.varuna.yaml`.
  - `PEER_DECORATOR_OUTLIER`: Detects newly added HTTP routes that omit a guard/auth decorator or DI dependency present on $\ge 80\%$ of peer routes ($\ge 2$ peers) in the same namespace.
- **Explicit Policy Rules & Reference-Diagram Compilation (`varuna compile-diagram`)**:
  - Evaluates `.varuna.yaml` `layers`, `forbid_dependencies`, and `allowed_external_callers`.
  - `varuna compile-diagram <diagram.png> -o .varuna.yaml` uses multimodal VLM extraction (`compile_diagram_to_policy`) to compile human whiteboard/architecture PNGs into deterministic `.varuna.yaml` policy files.

### 3.4 Architectural Views (`src/varuna/diff/views.py`, `--view all|matrix|flow`)
- **Surface / Layer Matrix View (`SurfaceLayerMatrixView`, `--view matrix`)**:
  - Infers topological `layer_order` from entrypoints down to foundational sinks and builds `MatrixCell` deltas where lower-triangle cells (`row_idx > col_idx`) expose upward layer violations (`is_upward_violation=True`) and `weight_before == 0` cells highlight zero-precedent coupling (`is_zero_precedent=True`).
  - Enumerates `SurfaceDiffItem` public surface changes (routes, CLI commands, workers, mutated contract schemas, external side effects) and ranks non-mechanical `ReviewHotspot`s.
- **Temporal Sequence Flow View (`TemporalSequenceFlowView`, `--view flow`)**:
  - Traces ordered runtime `TemporalFlowTrace`s (`Actor / Trigger -> Entrypoint -> Service -> Repository / Contract -> External Boundary`) carrying `contract_payload`, `side_effect`, and `is_stub_or_violation` flags.
  - Builds symbol-sliced `caller_watchlist` (prioritizing callers tainted by `tainted_contracts`) and step-by-step `remediation_playbook` entries for alignment and precedent violations.

### 3.5 Behavioral Goal Verification & Hollow-Stub Rejection (`src/varuna/diff/goal_evaluator.py`)
- Resolves goals via `--goal` / `--goal-file` $\rightarrow$ `--pr` metadata $\rightarrow$ commit messages $\rightarrow$ `NO_GOAL_SPECIFIED`.
- Constructs `BehavioralEvidenceSlice` records capturing downstream call chains, external side effects, mutated contracts, and reaching test files.
- **Hollow-Stub Gate**: Any newly added function containing only `pass`, `...`, a docstring, or `raise NotImplementedError` is flagged in `hollow_stubs_detected`, marks matching goal clauses `PARTIAL`, and caps deterministic `GoalVerdict` at `PARTIALLY_ACHIEVED` (never `ACHIEVED`).

### 3.6 Dedicated Visual Renderers, Interactive HTML & Markdown Emitters (`src/varuna/emitters/`)
- **`surface-layer-matrix.{svg,png}`**: Executive two-pane DSM grid + Public Surface & Fitness Gate cards rendered at 2x Retina DPI via pure Python + Pillow.
- **`temporal-sequence-flow.{svg,png}`**: Stacked runtime sequence diagrams with lifeline headers, dashed stems, numbered call arrows, contract pills, and crimson `! STUB` / `! VIOLATION` badges.
- **`c3-diff-map.{svg,png}` & `c4-blast-radius.{svg,png}`**: Sugiyama layered container and 1-hop module swimlane maps with `+K mechanical edit(s) hidden` and `CONTRACT_MUTATING` indicators.
- **`varuna-diff.html` & `varuna-diff.md`**: Offline 4-canvas HTML explorer (`default_view=view`) and PR Markdown report containing DSM tables, Surface Deltas, and Mermaid `sequenceDiagram` blocks.

### 3.7 Portable Cross-Agent Skill (`skills/varuna-diff/SKILL.md` & `varuna install-skill`)
- Installed via `varuna install-skill` for **Antigravity**, **Claude Code**, and **Codex** across workspace or global scopes.
- Guides VLM-capable coding agents to run `varuna diff`, inspect `surface-layer-matrix.png` and `temporal-sequence-flow.png` alongside `varuna-diff.json`, preserve deterministic `FitnessGateStatus` and `AlignmentVerdict` scores verbatim, audit `precedent_violations` and `hollow_stubs_detected`, and optionally compile user reference architecture diagrams via `varuna compile-diagram`.
