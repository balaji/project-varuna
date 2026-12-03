"""Detect dependency cycles a changeset introduces, in polynomial time and deterministically.

A head edge (u, v) closes a *new* cycle when u and v share a non-trivial strongly connected
component in the head graph but were not mutually reachable in the base graph. For each such
edge we report one witness cycle: the edge plus the shortest path v -> u. This never enumerates
all simple cycles (exponential on large SCCs) and never caps the base side, so a cycle that
already existed can't be misreported as new just because the base had many cycles.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import networkx as nx


def canonicalize_cycle(cyc: list[str]) -> tuple[str, ...]:
    """Rotate a cycle so it starts at its smallest node, giving one key per cycle."""
    if not cyc:
        return ()
    min_idx = min(range(len(cyc)), key=lambda i: cyc[i])
    return tuple(cyc[min_idx:] + cyc[:min_idx])


def _graph(edges: Iterable[tuple[str, str]]) -> nx.DiGraph:
    g = nx.DiGraph()
    # Sorted insertion makes BFS tie-breaking, and so the witness paths, reproducible.
    g.add_edges_from(sorted({(u, v) for u, v in edges if u != v}))
    return g


def nontrivial_scc_pairs(edges: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    """All ordered pairs (u, v), u != v, that lie in the same strongly connected component."""
    pairs: set[tuple[str, str]] = set()
    for scc in nx.strongly_connected_components(_graph(edges)):
        if len(scc) >= 2:
            pairs.update((u, v) for u in scc for v in scc if u != v)
    return pairs


def find_new_cycles(
    head_edges: Iterable[tuple[str, str]],
    base_scc_pairs: set[tuple[str, str]],
    *,
    max_cycles: int,
    head_to_base_id: Mapping[str, str] | None = None,
) -> list[list[str]]:
    """Return up to `max_cycles` canonical witness cycles that the head adds over the base.

    `head_to_base_id` maps head node ids to base ids before comparing against
    `base_scc_pairs` (components can be renumbered between snapshots).
    """
    id_map = head_to_base_id or {}
    g = _graph(head_edges)
    scc_of: dict[str, int] = {}
    for idx, scc in enumerate(nx.strongly_connected_components(g)):
        if len(scc) >= 2:
            for node in scc:
                scc_of[node] = idx

    found: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    for u, v in sorted(g.edges()):
        if len(found) >= max_cycles:
            break
        if u not in scc_of or scc_of[u] != scc_of.get(v):
            continue
        if (id_map.get(u, u), id_map.get(v, v)) in base_scc_pairs:
            continue
        back_path = nx.shortest_path(g, v, u)  # [v, ..., u]
        canon = canonicalize_cycle([u, *back_path[:-1]])
        if canon not in seen:
            seen.add(canon)
            found.append(list(canon))
    return found
