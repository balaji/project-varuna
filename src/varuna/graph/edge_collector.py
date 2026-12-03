"""Small data holders used by `GraphBuilder` while resolving dependency edges."""

from __future__ import annotations

from dataclasses import dataclass, field

from varuna.models.graph_schema import EDGE_BASE_WEIGHTS, CodeNode, DependencyEdge, EdgeKind

# Each repeat of the same (source, target, kind) edge adds this fraction of the base weight.
REPEAT_EDGE_WEIGHT_FACTOR = 0.35


@dataclass
class SymbolIndex:
    """Lookup tables used to resolve raw import/symbol strings to module node IDs."""

    suffix_to_id: dict[str, str] = field(default_factory=dict)
    symbol_to_ids: dict[str, list[str]] = field(default_factory=dict)
    stem_to_id: dict[str, str] = field(default_factory=dict)
    target_receiver_aliases: dict[str, set[str]] = field(default_factory=dict)


class EdgeCollector:
    """Accumulates (source, target, kind) dependency edges, reinforcing weight on repeats."""

    def __init__(self, nodes: dict[str, CodeNode]) -> None:
        self.nodes = nodes
        self.pair_edges: dict[tuple[str, str, EdgeKind], DependencyEdge] = {}

    def add(self, src: str, dst: str, kind: EdgeKind, sym: str = "") -> None:
        nodes = self.nodes
        pair_edges = self.pair_edges
        if not dst or src == dst or dst not in nodes:
            return
        if nodes[dst].relative_path.endswith("__init__.py") and src.startswith(dst + "."):
            return
        key = (src, dst, kind)
        base_w = EDGE_BASE_WEIGHTS[kind]
        if key not in pair_edges:
            pair_edges[key] = DependencyEdge(
                source=src,
                target=dst,
                kind=kind,
                weight=base_w,
                symbols=[sym] if sym else [],
            )
        else:
            pair_edges[key].weight += base_w * REPEAT_EDGE_WEIGHT_FACTOR
            if sym and sym not in pair_edges[key].symbols:
                pair_edges[key].symbols.append(sym)
