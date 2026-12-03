# `varuna-diff.json` V2 Reference Schema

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
