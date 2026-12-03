---
name: varuna-diff
description: >-
  Deterministically analyze and visually understand medium-to-high code changesets
  architecturally using Project Varuna (`varuna diff`). Use when asked to review a PR,
  branch, commit range, or uncommitted working-tree changeset, visualize architectural
  blast radius, audit Surface/Layer Matrix dependencies and Temporal Sequence Flows,
  rate architectural alignment vs. precedent drift, or verify behavioral goal completion.
---

# Varuna Visual Changeset Architecture Review (`varuna-diff`)

Use `varuna diff` to anchor architectural changeset reviews in **100% deterministic AST semantics, fixed structural containers, baseline statistical precedent mining, and high-DPI architectural views** before synthesizing review feedback.

## Workflow

1. **Run Deterministic Changeset Analysis**
   Execute `varuna diff` from the target repository root (omit `--llm` when you have native file/image reading tools so zero external API keys are required):
   ```bash
   # Uncommitted working tree vs HEAD (or vs base branch):
   varuna diff . -o ./docs/architecture/diff
   varuna diff . --base main -o ./docs/architecture/diff

   # Focus on a specific architectural view (`all`, `matrix`, or `flow`):
   varuna diff . --view matrix -o ./docs/architecture/diff
   varuna diff . --view flow -o ./docs/architecture/diff

   # Explicit branch/commit range, PR metadata, or stated goal:
   varuna diff . main...HEAD --goal "<user or PR goal>" -o ./docs/architecture/diff
   varuna diff . --pr <number> -o ./docs/architecture/diff
   ```

   If the team has a human-authored target architecture diagram (`.png`, `.jpg`, `.webp`) and wants to enforce it deterministically as `.varuna.yaml` policy rules:
   ```bash
   varuna compile-diagram ./docs/reference-architecture.png -o .varuna.yaml
   ```

2. **Visually Inspect the Rendered Architecture Views**
   Use your multimodal image/file reader (`read_file` / View) on the deterministic PNG diagrams:
   - `./docs/architecture/diff/surface-layer-matrix.png` — **Surface & Layer Dependency Structure Matrix (DSM)**: ordered top-to-bottom layers on rows/columns (valid downward coupling in the upper triangle, zero-precedent shortcuts highlighted in amber, upward layer inversions/cycles in bright crimson in the lower triangle) paired with Public Surface & Side-Effect Delta Cards.
   - `./docs/architecture/diff/temporal-sequence-flow.png` — **Temporal Runtime Sequence & Data-Flow Diagram**: numbered runtime call chains across `Actor / Trigger -> Entrypoint -> Service -> Repository / Contract -> External Boundary` lifelines with mutated contract payloads and `! STUB` / `! VIOLATION` markers.
   - `./docs/architecture/diff/c3-diff-map.png` — **Fixed Structural C3 Container Impact Map**: stable directory-namespace containers (`comp_<namespace>`) that never vanish or merge under cross-domain coupling.
   - `./docs/architecture/diff/c4-blast-radius.png` — **Scoped 1-Hop C4 Blast-Radius Swimlanes**: behavioral, contract-mutating, and boundary-shifting modules plus tainted callers, collapsing formatting/comment/type-only edits into `+K mechanical edit(s) hidden`.

3. **Read the Deterministic Structured Diff**
   Inspect `./docs/architecture/diff/varuna-diff.json` (schema summarized in [output-schema.md](./references/output-schema.md)) or `./docs/architecture/diff/varuna-diff.md`.

4. **Strict Determinism & Grounding Rules**
   - **Never alter `alignment.verdict` (`ALIGNED` | `DRIFTING` | `DEVIATED`), `alignment.fitness_gate` (`PASS` | `NEW_DEVIATION` | `CRITICAL_VIOLATION`), or `alignment.score` (`0-100`)**: Report Varuna's deterministic verdict, fitness gate, precedent violations (`ZERO_PRECEDENT_EDGE`, `PEER_DECORATOR_OUTLIER`, `CONTRACT_BREAK`), and `alignment.ledger` deductions verbatim.
   - **Behavioral Goal Slicing & Hollow-Stub Rejection**:
     - Verify each goal requirement (`MET` | `PARTIAL` | `MISSING`) using `goal_evaluation.behavioral_slices` (`call_chain`, `external_side_effects`, `mutated_contracts`, `reaching_test_files`).
     - Flag any `goal_evaluation.hollow_stubs_detected` (`pass`, `...`, `raise NotImplementedError`): hollow stubs are capped at `PARTIALLY_ACHIEVED` and must never be reported as complete.
     - If `goal_evaluation.verdict == "NO_GOAL_SPECIFIED"`, report structural `wiring_checks` and `behavioral_slices` without guessing intent.

5. **Synthesize Actionable Architectural Review**
   - **Macro Triage (`surface_matrix`)**: Lead with `alignment.fitness_gate`, `alignment.precedent_violations`, `surface_matrix.surface_changes` (routes, CLI commands, workers, mutated contracts, external side effects, missing auth/guard decorators), lower-triangle DSM upward violations, and ranked `surface_matrix.hotspots`.
   - **Runtime Walkthrough & Remediation (`temporal_flow`)**: Walk through `temporal_flow.traces` step by step, highlight contract-tainted callers in `temporal_flow.caller_watchlist`, and provide concrete fix steps from `temporal_flow.remediation_playbook`.
   - Always link `./docs/architecture/diff/varuna-diff.html`, `surface-layer-matrix.png`, `temporal-sequence-flow.png`, `c3-diff-map.png`, `c4-blast-radius.png`, and `varuna-diff.md`.
