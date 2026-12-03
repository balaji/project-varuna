"""Zero-config baseline precedent mining: zero-precedent layer-skipping edges and peer route guard/decorator outliers."""

from __future__ import annotations

import logging
from collections import Counter

from varuna.diff.alignment_rules import (
    EMBEDDED_RUNTIME_BOUNDARY_IDS,
    C3EdgeLookup,
    C4EdgeLookup,
    _append_unique,
    _c3_pair_edge,
)
from varuna.diff.scoring import (
    PEER_DECORATOR_OUTLIER_CAP,
    PEER_DECORATOR_OUTLIER_POINTS,
    ZERO_PRECEDENT_EDGE_CAP,
    ZERO_PRECEDENT_EDGE_POINTS,
)
from varuna.models.diff_schema import (
    AlignmentScoreItem,
    ChangeStatus,
    EdgeDiff,
    ModuleDiff,
    PrecedentViolation,
)
from varuna.models.graph_schema import AnalysisResult, CodeNode, NodeKind, RouteEndpoint

logger = logging.getLogger(__name__)

NON_GUARD_DECORATORS: set[str] = {
    "staticmethod",
    "classmethod",
    "property",
    "dataclass",
    "dataclasses.dataclass",
    "lru_cache",
    "functools.lru_cache",
    "cache",
    "abstractmethod",
    "abc.abstractmethod",
    "overload",
    "typing.overload",
}
ADAPTER_MODULE_SUFFIXES: tuple[str, ...] = (
    "_repo",
    "_repository",
    "_dao",
    "_store",
    "_gateway",
    "_adapter",
)
# Precedent mining thresholds.
MIN_MEDIATOR_EDGES = 2  # `src_ns` must route at least this many baseline edges via the mediator
MIN_PEER_ROUTES = 2
DOMINANT_GUARD_MIN_COUNT = 2
DOMINANT_GUARD_MIN_PREVALENCE = 0.8
ENTRYPOINT_INVERSION_MEDIATOR = "entrypoint_inversion"


class _BaseTopology:
    """Directional namespace/module edge counts and adapter modules mined from `base`."""

    def __init__(self, base_result: AnalysisResult) -> None:
        self.ns_edge_counts: Counter[tuple[str, str]] = Counter()
        self.ns_to_mod_counts: Counter[tuple[str, str]] = Counter()
        self.mod_adj: dict[str, set[str]] = {}
        for be in base_result.edges:
            s_node = base_result.nodes.get(be.source)
            d_node = base_result.nodes.get(be.target)
            if not s_node or not d_node:
                continue
            self.mod_adj.setdefault(be.source, set()).add(be.target)
            self.ns_to_mod_counts[(s_node.directory_namespace, be.target)] += 1
            if s_node.directory_namespace != d_node.directory_namespace:
                self.ns_edge_counts[(s_node.directory_namespace, d_node.directory_namespace)] += 1

        self.adapter_modules: set[str] = set()
        for bid, b_ext in base_result.external_boundaries.items():
            if bid in EMBEDDED_RUNTIME_BOUNDARY_IDS:
                continue
            if b_ext.kind in (NodeKind.DATABASE, NodeKind.EXTERNAL_SYSTEM, NodeKind.QUEUE):
                self.adapter_modules.update(b_ext.referenced_by_modules)
        for mid, bn in base_result.nodes.items():
            if bn.name.lower().endswith(ADAPTER_MODULE_SUFFIXES):
                self.adapter_modules.add(mid)

        self.node_ids: set[str] = set(base_result.nodes)
        self.all_namespaces = sorted({n.directory_namespace for n in base_result.nodes.values()})


def _mine_zero_precedent_edges(
    base_result: AnalysisResult,
    module_diffs: dict[str, ModuleDiff],
    edge_diffs: list[EdgeDiff],
    c4_edge_lookup: C4EdgeLookup,
    c3_edge_lookup: C3EdgeLookup,
    seen_inversion_pairs: set[tuple[str, str]],
    precedent_violations: list[PrecedentViolation],
    ledger: list[AlignmentScoreItem],
) -> None:
    """
    Mine `base_result` directional namespace matrix and mediated service-to-adapter topology:
    flag newly added layer-skipping shortcuts (`src_ns -> dst_ns` with 0 precedent in `base`
    where `src_ns` had >=2 outbound edges to an intermediate mediator calling `dst`, or
    Sink -> Entrypoint inversions) with zero `.varuna.yaml` configuration required.
    """
    topo = _BaseTopology(base_result)
    seen_precedent_pairs: set[tuple[str, str]] = set()
    deduction_cap = 0.0

    for ed in edge_diffs:
        if ed.status != ChangeStatus.ADDED:
            continue
        src_md = module_diffs.get(ed.source)
        dst_md = module_diffs.get(ed.target)
        if not src_md or not dst_md:
            continue
        src_ns = src_md.directory_namespace
        dst_ns = dst_md.directory_namespace
        if src_ns == dst_ns:
            continue
        if (ed.source, ed.target) in seen_precedent_pairs:
            continue

        mediating_ns, mediating_mod, mediator_count = _find_mediator(
            topo, ed, src_md, src_ns, dst_ns, seen_inversion_pairs
        )
        if not mediating_ns and not mediating_mod:
            continue

        seen_precedent_pairs.add((ed.source, ed.target))
        desc, remed = _describe_zero_precedent(
            ed, src_ns, dst_ns, mediating_ns, mediating_mod, mediator_count
        )
        precedent_violations.append(
            PrecedentViolation(
                outlier_kind="ZERO_PRECEDENT_EDGE",
                source_namespace=src_ns,
                target_namespace=dst_ns,
                subject=f"{ed.source} -> {ed.target}",
                base_precedent_count=0,
                peer_total=mediator_count,
                description=desc,
                remediation=remed,
            )
        )
        _flag_zero_precedent_edges(ed, src_md, dst_md, c4_edge_lookup, c3_edge_lookup)

        if (ed.source, ed.target) not in seen_inversion_pairs and (
            deduction_cap > ZERO_PRECEDENT_EDGE_CAP
        ):
            pts = ZERO_PRECEDENT_EDGE_POINTS
            deduction_cap += pts
            ledger.append(
                AlignmentScoreItem(
                    rule_id="ZERO_PRECEDENT_EDGE",
                    severity="HIGH",
                    points_delta=pts,
                    title=f"Zero-Precedent Architectural Shortcut (`{src_ns}` -> `{dst_ns}`)",
                    description=desc,
                    source=ed.source,
                    target=ed.target,
                    remediation=remed,
                )
            )


def _find_mediator(
    topo: _BaseTopology,
    ed: EdgeDiff,
    src_md: ModuleDiff,
    src_ns: str,
    dst_ns: str,
    seen_inversion_pairs: set[tuple[str, str]],
) -> tuple[str, str, int]:
    """Return `(mediating_ns, mediating_mod, mediator_count)`; both mediators empty if none."""
    mediating_ns = ""
    mediator_count = 0
    # Case A: Zero-precedent cross-namespace shortcut bypassing an intermediate namespace `mid_ns`
    if topo.ns_edge_counts.get((src_ns, dst_ns), 0) == 0:
        for cand_mid_ns in topo.all_namespaces:
            if cand_mid_ns in (src_ns, dst_ns):
                continue
            c_src_mid = topo.ns_edge_counts.get((src_ns, cand_mid_ns), 0)
            c_mid_dst = topo.ns_edge_counts.get((cand_mid_ns, dst_ns), 0)
            if c_src_mid >= MIN_MEDIATOR_EDGES and c_mid_dst >= 1:
                mediating_ns = cand_mid_ns
                mediator_count = c_src_mid
                break

        # Also flag Sink -> Entrypoint zero-precedent upward shortcuts
        if not mediating_ns and (ed.source, ed.target) in seen_inversion_pairs:
            mediating_ns = ENTRYPOINT_INVERSION_MEDIATOR
            mediator_count = max(1, src_md.in_degree_before)

    # Case B: Cross-namespace shortcut directly into an existing repository/gateway adapter
    # when `src_ns` had 0 baseline edges to `ed.target` and >=2 baseline edges to a service calling `ed.target`
    mediating_mod = ""
    if (
        not mediating_ns
        and ed.target in topo.node_ids
        and ed.target in topo.adapter_modules
        and topo.ns_to_mod_counts.get((src_ns, ed.target), 0) == 0
    ):
        for cand_mod, callees in sorted(topo.mod_adj.items()):
            if cand_mod in (ed.source, ed.target):
                continue
            if ed.target in callees:
                c_src_mod = topo.ns_to_mod_counts.get((src_ns, cand_mod), 0)
                if c_src_mod >= MIN_MEDIATOR_EDGES:
                    mediating_mod = cand_mod
                    mediator_count = c_src_mod
                    break
    return mediating_ns, mediating_mod, mediator_count


def _describe_zero_precedent(
    ed: EdgeDiff,
    src_ns: str,
    dst_ns: str,
    mediating_ns: str,
    mediating_mod: str,
    mediator_count: int,
) -> tuple[str, str]:
    if mediating_ns == ENTRYPOINT_INVERSION_MEDIATOR:
        desc = (
            f"Zero-precedent upward dependency `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
            f"0 baseline `{src_ns} -> {dst_ns}` edges existed."
        )
        remed = f"Remove upward dependency from `{ed.source}` into `{ed.target}`."
    elif mediating_ns:
        desc = (
            f"Zero-precedent layer-skipping shortcut `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
            f"0 baseline `{src_ns} -> {dst_ns}` edges existed, whereas `{src_ns}` routed {mediator_count} "
            f"baseline dependency edge(s) through `{mediating_ns}`."
        )
        remed = f"Route `{ed.source}` through `{mediating_ns}` rather than coupling `{src_ns}` directly to `{dst_ns}`."
    else:
        desc = (
            f"Zero-precedent adapter shortcut `{ed.source}` (`{src_ns}`) -> `{ed.target}` (`{dst_ns}`): "
            f"`{src_ns}` had 0 baseline edges to `{ed.target}` and previously routed {mediator_count} "
            f"edge(s) via mediator `{mediating_mod}`."
        )
        remed = f"Call `{mediating_mod}` from `{ed.source}` instead of bypassing the service layer to `{ed.target}`."
    return desc, remed


def _flag_zero_precedent_edges(
    ed: EdgeDiff,
    src_md: ModuleDiff,
    dst_md: ModuleDiff,
    c4_edge_lookup: C4EdgeLookup,
    c3_edge_lookup: C3EdgeLookup,
) -> None:
    for sibling_ed in c4_edge_lookup.get((ed.source, ed.target), []):
        sibling_ed.is_cross_boundary_drift = True
        sibling_ed.is_layer_inversion = True
        _append_unique(sibling_ed.violation_reasons, "Zero-precedent shortcut")

    comp_edge = _c3_pair_edge(src_md, dst_md, c3_edge_lookup)
    if comp_edge is not None:
        comp_edge.is_layer_inversion = True
        _append_unique(comp_edge.violation_reasons, "Zero-precedent shortcut")


RouteRef = tuple[CodeNode, RouteEndpoint]


def _mine_peer_route_decorator_outliers(
    base_result: AnalysisResult,
    head_result: AnalysisResult,
    precedent_violations: list[PrecedentViolation],
    ledger: list[AlignmentScoreItem],
) -> None:
    """
    Mine baseline route guard/DI conventions per namespace: if >=2 existing routes in `base`
    share a guard decorator or `Depends(...)` symbol (>=80% prevalence in that namespace) and
    a newly added route in `head` omits it, record `PEER_DECORATOR_OUTLIER`.
    """
    base_routes_by_ns = _routes_by_namespace(base_result)
    all_base_routes: list[RouteRef] = [
        (bn, br) for bn in base_result.nodes.values() for br in bn.routes
    ]
    head_routes_by_ns = _routes_by_namespace(head_result)

    deduction_cap = 0.0
    for ns, h_routes in sorted(head_routes_by_ns.items()):
        peer_pool = base_routes_by_ns.get(ns, [])
        if len(peer_pool) < MIN_PEER_ROUTES and len(all_base_routes) >= MIN_PEER_ROUTES:
            peer_pool = all_base_routes
        peer_total = len(peer_pool)
        if peer_total < MIN_PEER_ROUTES:
            continue

        dominant_guards = _dominant_guards(peer_pool)
        if not dominant_guards:
            continue

        base_keys_in_ns = {(br.method, br.path) for _, br in base_routes_by_ns.get(ns, [])}
        for hn, hr in h_routes:
            if (hr.method, hr.path) in base_keys_in_ns:
                continue
            hr_guards = _extract_route_guards(hn, hr)
            for guard_name, cnt in dominant_guards:
                if guard_name not in hr_guards:
                    violation, item = _missing_guard_findings(
                        ns, hn, hr, guard_name, cnt, peer_total
                    )
                    precedent_violations.append(violation)
                    if deduction_cap > PEER_DECORATOR_OUTLIER_CAP:
                        deduction_cap += item.points_delta
                        ledger.append(item)


def _routes_by_namespace(result: AnalysisResult) -> dict[str, list[RouteRef]]:
    routes_by_ns: dict[str, list[RouteRef]] = {}
    for node in result.nodes.values():
        for route in node.routes:
            routes_by_ns.setdefault(node.directory_namespace, []).append((node, route))
    return routes_by_ns


def _dominant_guards(peer_pool: list[RouteRef]) -> list[tuple[str, int]]:
    peer_total = len(peer_pool)
    guard_counts: Counter[str] = Counter()
    for bn, br in peer_pool:
        for g in _extract_route_guards(bn, br):
            guard_counts[g] += 1
    return sorted(
        (g, cnt)
        for g, cnt in guard_counts.items()
        if cnt >= DOMINANT_GUARD_MIN_COUNT
        and (cnt / float(peer_total)) >= DOMINANT_GUARD_MIN_PREVALENCE
    )


def _missing_guard_findings(
    ns: str,
    hn: CodeNode,
    hr: RouteEndpoint,
    guard_name: str,
    cnt: int,
    peer_total: int,
) -> tuple[PrecedentViolation, AlignmentScoreItem]:
    """Build the `PEER_DECORATOR_OUTLIER` precedent violation and its (capped) ledger item."""
    subj = f"{hr.method} {hr.path}"
    desc = (
        f"New route `{subj}` (`{hn.id}`) omits guard/dependency `{guard_name}`, "
        f"which is enforced on {cnt}/{peer_total} ({cnt / peer_total:.0%}) baseline peer routes."
    )
    remed = (
        f"Apply `{guard_name}` to handler `{hr.handler_symbol or hn.name}` "
        f"on `{subj}`, or explicitly isolate unauthenticated public routes."
    )
    violation = PrecedentViolation(
        outlier_kind="PEER_DECORATOR_OUTLIER",
        source_namespace=ns,
        target_namespace="",
        subject=subj,
        base_precedent_count=cnt,
        peer_total=peer_total,
        description=desc,
        remediation=remed,
    )
    item = AlignmentScoreItem(
        rule_id="PEER_DECORATOR_OUTLIER",
        severity="HIGH",
        points_delta=PEER_DECORATOR_OUTLIER_POINTS,
        title=f"Missing Peer Route Guard (`{guard_name}` on `{subj}`)",
        description=desc,
        source=hn.id,
        target=subj,
        remediation=remed,
    )
    return violation, item


def _extract_route_guards(node: CodeNode, route: RouteEndpoint) -> set[str]:
    guards: set[str] = set()
    raw_decs = node.symbol_decorators.get(route.handler_symbol, [])
    for d in raw_decs:
        if d in NON_GUARD_DECORATORS:
            continue
        # Normalize `Depends(foo)` -> `foo` so `@require_auth` and `Depends(require_auth)` match cleanly
        if d.startswith("Depends(") and d.endswith(")"):
            guards.add(d[8:-1].strip())
        else:
            guards.add(d)

    # Single-route modules with module/controller-level DI guards
    if len(node.routes) == 1:
        for di_sym in node.di_dependencies:
            guards.add(di_sym)
    return guards
