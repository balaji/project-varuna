"""Runtime temporal sequence traces and lifeline role/action/payload helpers."""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from varuna.diff.views.constants import (
    ADAPTER_NAMESPACES,
    EMBEDDED_RUNTIME_BOUNDARIES,
    ENTRYPOINT_NAMESPACES,
    SINK_NAMESPACES,
)
from varuna.models.diff_schema import (
    ChangeClassification,
    ChangesetDiffResult,
    ChangeStatus,
    EdgeDiff,
    EdgeSemantics,
    FlowStep,
    ModuleDiff,
    TemporalFlowTrace,
)
from varuna.models.graph_schema import (
    AnalysisResult,
    CodeNode,
    EntrypointKind,
)

# Output caps (identical to the original inline literals).
MAX_TEMPORAL_TRACES = 6
MAX_DOWNSTREAM_HOPS = 3
MIN_CHAIN_LEN_AT_SINK = 3
MAX_CONTRACT_PAYLOAD_NAMES = 2

_ADAPTER_NAME_TOKENS = (
    "repo",
    "store",
    "adapter",
    "client",
    "gateway",
    "dao",
    "extractor",
    "emitter",
)

_BoundaryInfo = tuple[str, str, str, ChangeStatus]


@dataclass(frozen=True)
class _TraceContext:
    """Read-only lookups shared by every trace built for one changeset."""

    diff_result: ChangesetDiffResult
    head_result: AnalysisResult
    head_graph: nx.DiGraph
    sink_ids: set[str]
    edge_diff_by_pair: dict[tuple[str, str], list[EdgeDiff]]
    prec_violation_ns_pairs: set[tuple[str, str]]
    prec_violation_subjects: set[str]


def _compute_temporal_traces(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    head_graph: nx.DiGraph,
) -> list[TemporalFlowTrace]:
    entrypoints = _trace_entrypoints(head_result)
    ctx = _build_trace_context(diff_result, head_result, head_graph)

    traces: list[TemporalFlowTrace] = []
    seen_chains: set[tuple[str, ...]] = set()

    for target_mid in _active_trace_targets(diff_result, head_graph):
        chain = _shortest_entry_prefix(head_graph, entrypoints, target_mid)
        _extend_downstream(ctx, chain, target_mid)

        canon = tuple(chain)
        if canon in seen_chains:
            continue
        seen_chains.add(canon)

        traces.append(_build_trace(ctx, chain, target_mid))
        if len(traces) >= MAX_TEMPORAL_TRACES:
            break

    return traces


def _trace_entrypoints(head_result: AnalysisResult) -> list[str]:
    entrypoints = sorted(head_result.topological_entrypoints)
    if not entrypoints:
        entrypoints = sorted(
            mid
            for mid, n in head_result.nodes.items()
            if n.routes or n.entrypoints or n.in_degree == 0
        )
    return entrypoints


def _build_trace_context(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    head_graph: nx.DiGraph,
) -> _TraceContext:
    edge_diff_by_pair: dict[tuple[str, str], list[EdgeDiff]] = {}
    for ed in diff_result.edge_diffs:
        if ed.status != ChangeStatus.REMOVED and ed.semantics != EdgeSemantics.TYPE_ONLY:
            edge_diff_by_pair.setdefault((ed.source, ed.target), []).append(ed)

    return _TraceContext(
        diff_result=diff_result,
        head_result=head_result,
        head_graph=head_graph,
        sink_ids=set(head_result.utility_sinks),
        edge_diff_by_pair=edge_diff_by_pair,
        prec_violation_ns_pairs={
            (pv.source_namespace, pv.target_namespace)
            for pv in diff_result.alignment.precedent_violations
            if pv.outlier_kind == "ZERO_PRECEDENT_EDGE" and pv.target_namespace
        },
        prec_violation_subjects={
            pv.subject for pv in diff_result.alignment.precedent_violations if pv.subject
        },
    )


def _active_trace_targets(diff_result: ChangesetDiffResult, head_graph: nx.DiGraph) -> list[str]:
    mechanical_set = set(diff_result.collapsed_mechanical_modules)
    active_targets = [
        mid
        for mid in diff_result.changed_module_ids
        if diff_result.module_diffs[mid].status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
        and diff_result.module_diffs[mid].change_classification != ChangeClassification.MECHANICAL
        and mid not in mechanical_set
        and mid in head_graph
    ]

    # Prioritize entrypoints, contract-mutating, and boundary-shifting modules first
    active_targets.sort(
        key=lambda mid: (
            0
            if diff_result.module_diffs[mid].is_entrypoint_after
            else 1
            if diff_result.module_diffs[mid].change_classification
            in (ChangeClassification.BOUNDARY_SHIFTING, ChangeClassification.CONTRACT_MUTATING)
            else 2,
            mid,
        )
    )
    return active_targets


def _shortest_entry_prefix(
    head_graph: nx.DiGraph, entrypoints: list[str], target_mid: str
) -> list[str]:
    best_prefix: list[str] | None = None
    for ep_id in entrypoints:
        if ep_id not in head_graph:
            continue
        if ep_id == target_mid:
            best_prefix = [ep_id]
            break
        if nx.has_path(head_graph, ep_id, target_mid):
            path = list(nx.shortest_path(head_graph, ep_id, target_mid))
            if best_prefix is None or len(path) < len(best_prefix):
                best_prefix = path

    if best_prefix is None:
        best_prefix = [target_mid]
    return list(best_prefix)


def _extend_downstream(ctx: _TraceContext, chain: list[str], target_mid: str) -> None:
    """Greedily extend `chain` in place past `target_mid` toward changed/external/sink modules."""
    visited = set(chain)
    curr = target_mid

    for _ in range(MAX_DOWNSTREAM_HOPS):
        succs = [s for s in sorted(ctx.head_graph.successors(curr)) if s not in visited]
        if not succs:
            break
        succs.sort(
            key=lambda s: (
                0
                if ctx.diff_result.module_diffs.get(
                    s, ModuleDiff(id=s, name=s, relative_path=s)
                ).status
                in (ChangeStatus.ADDED, ChangeStatus.MODIFIED)
                else 1
                if _has_non_embedded_external_boundary(ctx.head_result, s)
                else 2
                if s in ctx.sink_ids
                else 3,
                s,
            )
        )
        nxt = succs[0]
        chain.append(nxt)
        visited.add(nxt)
        curr = nxt
        if curr in ctx.sink_ids and len(chain) >= MIN_CHAIN_LEN_AT_SINK:
            break


def _build_trace(ctx: _TraceContext, chain: list[str], target_mid: str) -> TemporalFlowTrace:
    first_node = ctx.head_result.nodes.get(chain[0])
    actor_label, trigger_label = _actor_and_trigger_for_node(first_node, chain[0])

    steps: list[FlowStep] = [
        FlowStep(
            step_index=1,
            lifeline_id="actor",
            lifeline_label=actor_label,
            lifeline_role="actor",
            action_label=trigger_label,
            status=ChangeStatus.UNCHANGED,
            is_stub_or_violation=False,
        )
    ]

    touched_in_trace: list[str] = []
    last_contract = ""
    ext_boundary_info: _BoundaryInfo | None = None

    for idx, mod_id in enumerate(chain):
        step, contract_payload, ext_match = _chain_step(
            ctx, chain, idx, trigger_label, step_index=len(steps) + 1
        )
        if contract_payload:
            last_contract = contract_payload
        if ext_match is not None:
            ext_boundary_info = ext_match
        md = ctx.diff_result.module_diffs.get(mod_id)
        if md and md.status in (ChangeStatus.ADDED, ChangeStatus.MODIFIED):
            touched_in_trace.append(mod_id)
        steps.append(step)

    terminal_boundary = _append_terminal_step(ctx, chain, steps, ext_boundary_info, last_contract)

    target_name = ctx.diff_result.module_diffs[target_mid].name
    return TemporalFlowTrace(
        title=f"Sequence through `{target_name}`",
        trigger_label=trigger_label,
        steps=steps,
        touched_modules=touched_in_trace,
        terminal_boundary=terminal_boundary,
    )


def _chain_step(
    ctx: _TraceContext,
    chain: list[str],
    idx: int,
    trigger_label: str,
    step_index: int,
) -> tuple[FlowStep, str, _BoundaryInfo | None]:
    """Build the FlowStep for `chain[idx]`; also return its contract payload and boundary match."""
    mod_id = chain[idx]
    md = ctx.diff_result.module_diffs.get(mod_id)
    node = ctx.head_result.nodes.get(mod_id)
    role = _infer_lifeline_role(node, md, is_first=(idx == 0), head_result=ctx.head_result)
    short_name = md.name if md else mod_id.split(".")[-1]
    ns = md.directory_namespace if md else ""
    lifeline_label = f"{short_name} ({ns})" if ns and ns != "root" else short_name

    prev_id = chain[idx - 1] if idx > 0 else ""
    pair_edges = ctx.edge_diff_by_pair.get((prev_id, mod_id), []) if prev_id else []

    action_label = _step_action_label(
        node, md, pair_edges, is_first=(idx == 0), trigger=trigger_label
    )
    contract_payload = _step_contract_payload(node, md, pair_edges)

    ext_match = _primary_external_boundary(ctx.diff_result, ctx.head_result, mod_id)
    side_effect_str = ext_match[1] if ext_match else ""

    edge_violation = any(
        ed.is_cycle_edge
        or ed.is_layer_inversion
        or ed.is_policy_violation
        or ed.is_cross_boundary_drift
        for ed in pair_edges
    )
    prev_md = ctx.diff_result.module_diffs.get(prev_id) if prev_id else None
    prec_violation = bool(
        (
            prev_md
            and md
            and (prev_md.directory_namespace, md.directory_namespace) in ctx.prec_violation_ns_pairs
        )
        or mod_id in ctx.prec_violation_subjects
        or trigger_label in ctx.prec_violation_subjects
    )
    has_stub = bool(
        md
        and md.stub_functions
        and (
            md.status == ChangeStatus.ADDED
            or any(sf in action_label for sf in md.stub_functions)
            or set(md.added_functions) & set(md.stub_functions)
        )
    )

    step = FlowStep(
        step_index=step_index,
        lifeline_id=mod_id,
        lifeline_label=lifeline_label,
        lifeline_role=role,
        action_label=action_label,
        contract_payload=contract_payload,
        side_effect=side_effect_str,
        status=md.status if md else ChangeStatus.UNCHANGED,
        is_stub_or_violation=bool(edge_violation or prec_violation or has_stub),
    )
    return step, contract_payload, ext_match


def _append_terminal_step(
    ctx: _TraceContext,
    chain: list[str],
    steps: list[FlowStep],
    ext_boundary_info: _BoundaryInfo | None,
    last_contract: str,
) -> str:
    """Append the external-boundary lifeline (if any) to `steps`; return the terminal label."""
    terminal_boundary = ""
    if ext_boundary_info is not None:
        b_id, b_name, b_tech, b_status = ext_boundary_info
        terminal_boundary = b_name
        steps.append(
            FlowStep(
                step_index=len(steps) + 1,
                lifeline_id=b_id,
                lifeline_label=b_name,
                lifeline_role="external",
                action_label=f"{b_tech or 'External I/O'}",
                contract_payload=last_contract,
                side_effect=f"{b_name} ({b_tech})" if b_tech else b_name,
                status=b_status,
                is_stub_or_violation=False,
            )
        )
    else:
        last_node = ctx.head_result.nodes.get(chain[-1])
        if last_node and last_node.is_utility_sink:
            terminal_boundary = f"Contract Sink ({last_node.name})"
    return terminal_boundary


def _has_non_embedded_external_boundary(result: AnalysisResult, mod_id: str) -> bool:
    for bid, b in result.external_boundaries.items():
        if bid not in EMBEDDED_RUNTIME_BOUNDARIES and mod_id in b.referenced_by_modules:
            return True
    return False


def _primary_external_boundary(
    diff_result: ChangesetDiffResult,
    head_result: AnalysisResult,
    mod_id: str,
) -> _BoundaryInfo | None:
    for bid, b in sorted(head_result.external_boundaries.items()):
        if bid in EMBEDDED_RUNTIME_BOUNDARIES:
            continue
        if mod_id in b.referenced_by_modules:
            b_diff = diff_result.boundary_diffs.get(bid)
            st = b_diff.status if b_diff else ChangeStatus.UNCHANGED
            return bid, b.name, b.technology, st
    return None


def _actor_and_trigger_for_node(node: CodeNode | None, mod_id: str) -> tuple[str, str]:
    if node is None:
        return "Caller", mod_id.split(".")[-1]
    if node.routes:
        r = node.routes[0]
        return "HTTP Client", f"{r.method} {r.path}"
    for ep in node.entrypoints:
        if ep.kind == EntrypointKind.CLI_COMMAND:
            return "CLI Invoker", f"CLI {ep.name}"
        if ep.kind == EntrypointKind.BACKGROUND_WORKER:
            return "Worker Scheduler", f"Job {ep.name}"
    if node.entrypoints:
        return "System Trigger", node.entrypoints[0].name
    if node.functions:
        return "Upstream Caller", f"{node.functions[0]}()"
    return "Upstream Caller", node.name


def _infer_lifeline_role(
    node: CodeNode | None,
    md: ModuleDiff | None,
    is_first: bool,
    head_result: AnalysisResult,
) -> str:
    ns = (md.directory_namespace if md else node.directory_namespace if node else "").lower()
    name = (md.name if md else node.name if node else "").lower()
    mod_id = md.id if md else node.id if node else ""

    if is_first and (
        (node and (node.routes or node.entrypoints or node.is_topological_entrypoint))
        or ns in ENTRYPOINT_NAMESPACES
    ):
        return "entrypoint"
    if (
        (node and node.is_utility_sink)
        or ns in SINK_NAMESPACES
        or "schema" in name
        or "model" in name
    ):
        return "contract"
    if (
        ns in ADAPTER_NAMESPACES
        or any(tok in name for tok in _ADAPTER_NAME_TOKENS)
        or (mod_id and _has_non_embedded_external_boundary(head_result, mod_id))
    ):
        return "repository"
    if is_first:
        return "entrypoint"
    return "service"


def _step_action_label(
    node: CodeNode | None,
    md: ModuleDiff | None,
    pair_edges: list[EdgeDiff],
    is_first: bool,
    trigger: str,
) -> str:
    if is_first:
        if node and node.routes and node.routes[0].handler_symbol:
            return f"{trigger} -> {node.routes[0].handler_symbol}()"
        if md and md.added_functions:
            return f"{md.added_functions[0]}()"
        if node and node.functions:
            return f"{node.functions[0]}()"
        return trigger

    call_syms: list[str] = []
    other_syms: list[str] = []
    for ed in pair_edges:
        for sym in ed.symbols:
            short = sym.split(".")[-1]
            if ed.semantics in (EdgeSemantics.RUNTIME_CALL, EdgeSemantics.DI_OR_FRAMEWORK):
                if short not in call_syms:
                    call_syms.append(short)
            elif short not in other_syms:
                other_syms.append(short)

    if call_syms:
        fn = call_syms[0]
        return fn if fn.endswith(")") else f"{fn}()"
    if md and md.added_functions:
        return f"{md.added_functions[0]}()"
    if other_syms:
        return f"use {other_syms[0]}"
    return f"call {md.name if md else 'module'}"


def _step_contract_payload(
    node: CodeNode | None,
    md: ModuleDiff | None,
    pair_edges: list[EdgeDiff],
) -> str:
    for ed in pair_edges:
        if ed.tainted_contracts:
            return ", ".join(ed.tainted_contracts[:MAX_CONTRACT_PAYLOAD_NAMES])
    if md and md.mutated_contracts:
        return ", ".join(md.mutated_contracts[:MAX_CONTRACT_PAYLOAD_NAMES])
    for ed in pair_edges:
        pascal = [
            s.split(".")[-1]
            for s in ed.symbols
            if s.split(".")[-1][:1].isupper() and not s.split(".")[-1].isupper()
        ]
        if pascal:
            return ", ".join(pascal[:MAX_CONTRACT_PAYLOAD_NAMES])
    if node and node.classes:
        return node.classes[0]
    return ""
