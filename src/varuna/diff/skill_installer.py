"""Portable cross-agent `varuna-diff` Skill bundle & installer for Antigravity, Claude Code, and Codex."""

from __future__ import annotations

from enum import Enum
from pathlib import Path


class SkillAgentTarget(str, Enum):
    ANTIGRAVITY = "antigravity"
    CLAUDE = "claude"
    CODEX = "codex"
    ALL = "all"


class SkillInstallScope(str, Enum):
    WORKSPACE = "workspace"
    GLOBAL = "global"


SKILL_NAME = "varuna-diff"

SKILL_MD_CONTENT = """---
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
"""

OUTPUT_SCHEMA_REF_CONTENT = """# `varuna-diff.json` V2 Reference Schema

Key top-level fields produced deterministically by `varuna diff`:

- `changeset`: `base_ref`, `head_ref`, `is_working_tree`, `commits`, `pr_title`, `pr_body`, `files_changed`, `total_lines_added`, `total_lines_removed`.
- `collapsed_mechanical_modules`: module IDs whose edits are purely mechanical (comments, docstrings, formatting, or `TYPE_CHECKING` / `import type` imports) and collapsed out of the 0-hop blast radius.
- `module_diffs`: keyed by module ID, including `change_classification` (`boundary_shifting` | `contract_mutating` | `behavioral` | `mechanical` | `unchanged`), `mutated_contracts`, and `stub_functions`.
- `edge_diffs`: directed C4 edges with `semantics` (`runtime_call` | `data_contract` | `di_or_framework` | `module_import` | `type_only`), `tainted_contracts`, and violation flags.
- `component_diffs`: fixed structural C3 containers (`is_structural_container: true`, `mechanical_hidden_count`).
- `alignment`:
  - `verdict`: `"ALIGNED"` | `"DRIFTING"` | `"DEVIATED"`
  - `fitness_gate`: `"PASS"` | `"NEW_DEVIATION"` | `"CRITICAL_VIOLATION"`
  - `score`: `0.0`-`100.0` deterministic score
  - `precedent_violations`: zero-config statistical outliers (`ZERO_PRECEDENT_EDGE`, `PEER_DECORATOR_OUTLIER`, `CONTRACT_BREAK`)
  - `louvain_advisory_smells`: advisory Modularity Q / cluster cohesion diagnostics
  - `modularity_before`, `modularity_after`, `modularity_delta`
  - `folder_alignment_before`, `folder_alignment_after`, `folder_alignment_delta`
  - `new_c3_cycles`, `new_c4_cycles`
  - `ledger`: `{rule_id, severity, points_delta, title, description, source, target, remediation}`
- `goal_evaluation`:
  - `verdict`: `"ACHIEVED"` | `"PARTIALLY_ACHIEVED"` | `"NOT_ACHIEVED"` | `"NO_GOAL_SPECIFIED"`
  - `goal_source`: `"cli_flag"` | `"goal_file"` | `"pull_request"` | `"commit_messages"` | `"none"`
  - `behavioral_slices`: `{subject, module_id, call_chain, external_side_effects, mutated_contracts, reaching_test_files, is_hollow_stub}`
  - `hollow_stubs_detected`: newly added or modified stub functions (`pass` / `...` / `NotImplementedError`)
  - `unwired_modules`: newly added non-entrypoint modules with `in_degree == 0`
  - `wiring_checks`: structural completeness checks (`UNWIRED_ADDITION`, `HOLLOW_STUB`, `TEST_TOUCHPOINT`, `UNMATCHED_OPENAPI_ROUTE`)
  - `requirements`: per-clause `{requirement, status, evidence, notes}`
- `surface_matrix` (`SurfaceLayerMatrixView`):
  - `executive_summary`, `cycle_and_layer_summary`, `boundary_shifts`
  - `layer_order`: ordered topological layers from entrypoints (`0`) down to foundational sinks (`N-1`)
  - `matrix_cells`: `{row_layer, col_layer, weight_before, weight_after, weight_delta, base_precedent_edges, added_edge_count, is_upward_violation, is_zero_precedent}`
  - `surface_changes`: `{kind, status, module_id, symbol, guards_or_decorators, side_effects, notes}`
  - `hotspots`: ranked `{rank, module_id, relative_path, risk_score, transitive_dependents, pagerank, reasons, focus_symbols}`
- `temporal_flow` (`TemporalSequenceFlowView`):
  - `flow_summary`
  - `traces`: `{title, trigger_label, steps, touched_modules, terminal_boundary}` where each `FlowStep` has `{step_index, lifeline_id, lifeline_label, lifeline_role, action_label, contract_payload, side_effect, status, is_stub_or_violation}`
  - `caller_watchlist`: symbol-sliced `{caller_module, caller_path, caller_component, modified_target, coupled_symbols, advice}`
  - `remediation_playbook`: `{rule_id, severity, title, affected_elements, steps}`
- `blast_radius_0hop`, `blast_radius_1hop`, `blast_radius_2hop`: canonical module ID lists for 0-, 1-, and 2-hop neighborhoods.
"""


def resolve_skill_target_dirs(
    target: SkillAgentTarget,
    scope: SkillInstallScope,
    workspace_root: Path,
    home_dir: Path | None = None,
) -> list[Path]:
    """Resolve deduplicated target skill directories for Antigravity, Claude Code, and Codex."""
    user_home = (home_dir or Path.home()).resolve()
    ws_root = workspace_root.resolve()

    targets = (
        [SkillAgentTarget.ANTIGRAVITY, SkillAgentTarget.CLAUDE, SkillAgentTarget.CODEX]
        if target == SkillAgentTarget.ALL
        else [target]
    )

    dirs: list[Path] = []
    for t in targets:
        if scope == SkillInstallScope.WORKSPACE:
            if t in (SkillAgentTarget.ANTIGRAVITY, SkillAgentTarget.CODEX):
                candidate = ws_root / ".agents" / "skills" / SKILL_NAME
            else:
                candidate = ws_root / ".claude" / "skills" / SKILL_NAME
        else:
            if t == SkillAgentTarget.ANTIGRAVITY:
                candidate = user_home / ".gemini" / "config" / "skills" / SKILL_NAME
            elif t == SkillAgentTarget.CLAUDE:
                candidate = user_home / ".claude" / "skills" / SKILL_NAME
            else:
                candidate = user_home / ".codex" / "skills" / SKILL_NAME

        if candidate not in dirs:
            dirs.append(candidate)

    return dirs


def install_varuna_skill(
    target: SkillAgentTarget = SkillAgentTarget.ALL,
    scope: SkillInstallScope = SkillInstallScope.WORKSPACE,
    workspace_root: Path = Path("."),
    dest_override: Path | None = None,
    home_dir: Path | None = None,
) -> list[Path]:
    """Write `SKILL.md` and `references/output-schema.md` into each resolved skill folder."""
    if dest_override is not None:
        skill_dirs = [dest_override.resolve() / SKILL_NAME]
    else:
        skill_dirs = resolve_skill_target_dirs(
            target=target,
            scope=scope,
            workspace_root=workspace_root,
            home_dir=home_dir,
        )

    written_skill_files: list[Path] = []
    for s_dir in skill_dirs:
        ref_dir = s_dir / "references"
        ref_dir.mkdir(parents=True, exist_ok=True)
        skill_md = s_dir / "SKILL.md"
        ref_md = ref_dir / "output-schema.md"
        skill_md.write_text(SKILL_MD_CONTENT, encoding="utf-8")
        ref_md.write_text(OUTPUT_SCHEMA_REF_CONTENT, encoding="utf-8")
        written_skill_files.append(skill_md)

    return written_skill_files
