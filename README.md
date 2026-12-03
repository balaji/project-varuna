# Project Varuna

**Automated C4 Architecture & Modularity Discovery Engine + Deterministic Visual Changeset Review (`varuna diff` v2)** powered by **Tree-sitter ASTs** (Python, TypeScript/Node, Ruby/Rails), **Fixed Structural Containers + Network Science** (Centrality utility-sink pruning, Louvain modularity diagnostics, & zero-config statistical precedent mining), **3-Tier Boundary Discovery**, **Zero-Node High-DPI Visual Diff Rendering** (Surface/Layer DSM, Temporal Sequence Flow, C3/C4 Blast Radius), **VLM Reference-Diagram Policy Compilation**, and **Portable Agent Skills**.

## Quick Start

```bash
# Install with uv
uv sync --all-extras

# 1. Full Repository Discovery (LikeC4 / Structurizr / Markdown)
uv run varuna analyze . --output ./docs/architecture
uv run varuna inspect .

# 2. Visual Changeset Architecture Review (HEAD vs live working tree, or any git range)
uv run varuna diff . --output ./docs/architecture/diff
uv run varuna diff . main...HEAD --goal "Add Stripe webhook decoupled from domain models"

# Focus on Surface/Layer Matrix or Temporal Sequence Flow, or gate CI on deviations:
uv run varuna diff . --view matrix --fail-on deviated
uv run varuna diff . --view flow

# 3. Compile a Human Reference Architecture Diagram (.png/.jpg/.webp) into .varuna.yaml Policy
uv run varuna compile-diagram ./docs/reference-architecture.png -o .varuna.yaml

# 4. Install Portable VLM Agent Skill (`SKILL.md`) for Antigravity, Claude Code, and Codex
uv run varuna install-skill --target all --scope workspace
uv run varuna install-skill --target all --scope global
```

## Visual Changeset Architecture Diff (`varuna diff` v2)

Evaluates medium-to-high code changesets deterministically by comparing full before/after AST + NetworkX semantic graphs across fixed structural boundaries:
- **Four Zero-Node High-DPI Visual Artifacts**:
  - **`surface-layer-matrix.png/.svg`**: Executive **Ordered Layer Dependency Structure Matrix (DSM)** + **Public Surface & Side-Effect Delta Cards**, instantly highlighting upward layer inversions in crimson (`! UPWARD`), zero-precedent cross-layer edges, and modified HTTP routes, CLI commands, workers, schemas, and external side effects regardless of PR size.
  - **`temporal-sequence-flow.png/.svg`**: **Temporal Runtime Sequence & Data-Flow Diagram** tracing ordered runtime lifelines (`Actor / Trigger -> Entrypoint -> Service -> Repository / Contract -> External Boundary`) with numbered call steps, contract payload badges, and hollow-stub / violation markers.
  - **`c3-diff-map.png/.svg` & `c4-blast-radius.png/.svg`**: Layered Sugiyama & C3/C4 swimlane diagrams highlighting `+ ADDED` (emerald), `~ MODIFIED` (amber), `- REMOVED` (red dashed), `1-HOP CALLER/CALLEE` (blue), collapsed mechanical edits (`+K mechanical edit(s) hidden`), and `! CYCLE / LAYER VIOLATION` (upward crimson back-edges).
- **Fixed Structural Containers & Semantic Noise Filtering**:
  - Anchors C3 containers deterministically to directory namespaces (`comp_<namespace>`) so bad cross-domain imports never erase or merge architectural boundaries, while retaining Louvain modularity (`Q`) and cluster drift as advisory diagnostics.
  - Separates `TYPE_CHECKING` / `import type` statements from runtime edges, collapses pure formatting/comment/type-only `MECHANICAL` edits out of the blast radius, and tracks `CONTRACT_MUTATING` class/DTO field changes to taint specific downstream callers.
- **Zero-Config Statistical Precedent Mining & Fitness Gate (`PASS` | `NEW_DEVIATION` | `CRITICAL_VIOLATION`)**:
  - Audits changesets even without `.varuna.yaml` by mining baseline namespace dependency precedents (`ZERO_PRECEDENT_EDGE` layer-skipping shortcuts) and peer route guard/auth decorator conventions (`PEER_DECORATOR_OUTLIER`), alongside deterministic 0–100 alignment scoring (`ALIGNED` | `DRIFTING` | `DEVIATED`).
- **Offline Interactive HTML Explorer (`varuna-diff.html`) & PR Markdown (`varuna-diff.md`)**:
  - Pan/zoom explorer with 4-canvas switcher (**Surface / Layer Matrix**, **Temporal Sequence Flow**, **C4 Blast Radius 0/1/2-Hop**, **C3 Container Map**), **Surface & Matrix / Temporal Flow / Goal & Slices / Inspector** tabs, and Mermaid `sequenceDiagram` + DSM Markdown tables.
- **Behavioral Goal Slicing & Hollow-Stub Rejection**:
  - Resolves goals from `--goal` / `--goal-file` $\rightarrow$ `--pr` metadata $\rightarrow$ commit messages, extracts end-to-end `BehavioralEvidenceSlice` call chains and test touchpoints, and deterministically blocks hollow stubs (`pass` / `...` / `NotImplementedError`) from scoring `ACHIEVED`.

## Architecture Pipeline

1. **Multi-Language Semantic AST Extraction (`src/varuna/extractors`)**:
   - **Python**: Runtime vs. `TYPE_CHECKING` imports, class/schema field signatures, FastAPI `Depends(...)` DI edges, symbol decorators/guards, hollow-stub detection, routes, Typer/Click CLI commands, Celery workers.
   - **TypeScript / Node**: Runtime vs. `import type` statements, `@/*` alias paths, interface/class fields, `@Inject(...)` DI dependencies, Express/Fastify routes, NestJS `@Controller` / `@UseGuards` decorators, BullMQ workers.
   - **Ruby / Rails**: Explicit `require` + implicit Zeitwerk constant references (`Billing::InvoiceService`), mixins (`include Sidekiq::Worker`), ActiveRecord associations (`belongs_to`, `has_many`), and `config/routes.rb`.
2. **3-Tier Boundary Discovery (Zero OpenAPI Required)**:
   - Tier 1: AST Route, CLI, and Worker decorators/DSL.
   - Tier 2: Graph-topological root entrypoint inference (`in_degree == 0` source nodes).
   - Tier 3: Optional OpenAPI/Swagger overlay + `docker-compose.yml` / manifest scanning.
3. **Network Science & Precedent Engine (`src/varuna/graph`, `src/varuna/diff`)**:
   - **Scoped Call Disambiguation & Centrality Sink Pruning**: Eliminates generic method-name false positives and isolates cross-cutting schemas/utilities via In-Degree, Cross-Namespace Reach, PageRank, and HITS Authority scores.
   - **Fixed Structural Containers + Louvain Modularity**: Preserves immutable structural boundaries during changeset diffing while computing Newman-Girvan Modularity ($Q$) and statistical precedent violations.
4. **Architectural Views, VLM Policy Compiler & Visual Emitters (`src/varuna/diff/views.py`, `src/varuna/emitters`)**:
   - Computes **Surface / Layer Matrix** and **Temporal Sequence Flow** views, compiles human reference diagrams into `.varuna.yaml` via `varuna compile-diagram`, and emits PNG/SVG/HTML/LikeC4/Structurizr/Markdown/JSON artifacts.
