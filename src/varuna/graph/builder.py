"""NetworkX dependency graph builder and unified graph-science pipeline coordinator."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import networkx as nx

from varuna.extractors.infra_scanner import KNOWN_EXTERNAL_DEPENDENCIES
from varuna.extractors.registry import ExtractorRegistry
from varuna.graph.centrality import analyze_centrality_and_topology
from varuna.graph.clustering import discover_c3_components
from varuna.graph.drift import analyze_architecture_drift
from varuna.graph.edge_collector import EdgeCollector as _EdgeCollector
from varuna.graph.edge_collector import SymbolIndex as _SymbolIndex
from varuna.models.graph_schema import (
    C3Component,
    CodeNode,
    DependencyEdge,
    DriftIssue,
    EdgeKind,
    ExternalBoundary,
    Language,
    RouteEndpoint,
)

logger = logging.getLogger(__name__)

GENERIC_METHOD_NAMES: set[str] = {
    "get",
    "set",
    "load",
    "save",
    "run",
    "validate",
    "to_dict",
    "items",
    "values",
    "keys",
    "append",
    "update",
    "pop",
    "clear",
    "copy",
    "add",
    "remove",
    "close",
    "read",
    "write",
    "open",
    "split",
    "strip",
    "replace",
    "format",
    "model_validate",
    "model_dump",
}
SELF_RECEIVER_TOKENS: set[str] = {"self", "cls", "this", "super"}


class GraphBuilder:
    """Constructs a weighted NetworkX DiGraph from extracted repository facts and runs network science analysis."""

    def __init__(
        self,
        repo_root: Path,
        openapi_path: Path | None = None,
        include_tests: bool = False,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.openapi_path = openapi_path
        self.include_tests = include_tests
        self.registry = ExtractorRegistry(include_tests=include_tests)
        self._active_nodes_cache: dict[str, CodeNode] = {}

    def build(
        self,
    ) -> tuple[
        nx.DiGraph,
        dict[str, CodeNode],
        list[DependencyEdge],
        dict[str, ExternalBoundary],
        list[RouteEndpoint],
    ]:
        nodes, external_boundaries, unmatched_routes = self.registry.extract_all(
            repo_root=self.repo_root,
            openapi_path=self.openapi_path,
        )

        logger.info(
            "[Stage 2/5] Resolving cross-module dependency edges across %d modules...", len(nodes)
        )
        edges = self._resolve_edges(nodes, external_boundaries)

        graph = nx.DiGraph()
        for node_id, node_obj in nodes.items():
            graph.add_node(node_id, data=node_obj)

        for edge in edges:
            if edge.source == edge.target:
                continue
            if edge.source in graph and edge.target in graph:
                if graph.has_edge(edge.source, edge.target):
                    existing_w = graph[edge.source][edge.target]["weight"]
                    graph[edge.source][edge.target]["weight"] = round(
                        max(existing_w, edge.weight) + min(existing_w, edge.weight) * 0.25, 2
                    )
                    graph[edge.source][edge.target]["kinds"].add(edge.kind.value)
                    graph[edge.source][edge.target]["symbols"].update(edge.symbols)
                else:
                    graph.add_edge(
                        edge.source,
                        edge.target,
                        weight=round(edge.weight, 2),
                        kinds={edge.kind.value},
                        symbols=set(edge.symbols),
                    )

        logger.info(
            "[Stage 2/5] Built NetworkX DiGraph: %d nodes, %d directed edges (from %d raw dependency relationships).",
            graph.number_of_nodes(),
            graph.number_of_edges(),
            len(edges),
        )

        return graph, nodes, edges, external_boundaries, unmatched_routes

    def analyze_graph(
        self, resolution: float = 1.0
    ) -> tuple[
        nx.DiGraph,
        dict[str, CodeNode],
        list[DependencyEdge],
        dict[str, ExternalBoundary],
        list[RouteEndpoint],
        list[str],
        list[str],
        list[C3Component],
        float,
        float,
        list[DriftIssue],
    ]:
        """Run full NetworkX graph construction, centrality pruning, Louvain clustering, and drift analysis."""
        graph, nodes, edges, external_boundaries, unmatched_routes = self.build()
        utility_sinks, topological_entrypoints = analyze_centrality_and_topology(graph, nodes)
        components, modularity_score = discover_c3_components(
            graph=graph,
            nodes=nodes,
            external_boundaries=external_boundaries,
            utility_sinks=utility_sinks,
            resolution=resolution,
        )
        alignment_score, drift_issues = analyze_architecture_drift(graph, nodes, components)
        return (
            graph,
            nodes,
            edges,
            external_boundaries,
            unmatched_routes,
            utility_sinks,
            topological_entrypoints,
            components,
            modularity_score,
            alignment_score,
            drift_issues,
        )

    def _resolve_edges(
        self,
        nodes: dict[str, CodeNode],
        external_boundaries: dict[str, ExternalBoundary],
    ) -> list[DependencyEdge]:
        self._active_nodes_cache = nodes
        index = self._build_symbol_index(nodes)
        collector = _EdgeCollector(nodes)

        for src_id, node in nodes.items():
            imported_targets = self._resolve_import_edges(
                src_id, node, index, collector, external_boundaries
            )
            self._resolve_constant_edges(src_id, node, index, collector, imported_targets)
            self._resolve_di_edges(src_id, node, index, collector, imported_targets)
            self._resolve_inheritance_edges(src_id, node, index, collector, imported_targets)
            self._resolve_association_edges(src_id, node, index, collector)
            self._resolve_call_edges(src_id, node, index, collector, imported_targets)

        return list(collector.pair_edges.values())

    def _build_symbol_index(self, nodes: dict[str, CodeNode]) -> _SymbolIndex:
        """Index module-ID suffixes, exported symbols, name stems, and receiver aliases per node."""
        index = _SymbolIndex()
        sorted_nodes = sorted(
            nodes.items(),
            key=lambda item: 0 if item[1].relative_path.endswith("__init__.py") else 1,
        )

        for node_id, node in sorted_nodes:
            parts = node_id.split(".")
            for i in range(len(parts)):
                suffix = ".".join(parts[i:])
                index.suffix_to_id[suffix] = node_id
            index.stem_to_id[node.name.lower()] = node_id

            aliases: set[str] = {node.name, node.name.lower()}
            for cls_name in node.classes:
                aliases.add(cls_name)
                aliases.add(self._camel_to_snake_simple(cls_name))
            for sym in node.exported_symbols:
                if sym.startswith("_"):
                    continue
                index.symbol_to_ids.setdefault(sym, []).append(node_id)
                if "::" in sym:
                    short_sym = sym.split("::")[-1]
                    index.symbol_to_ids.setdefault(short_sym, []).append(node_id)
                    aliases.add(short_sym)
            index.target_receiver_aliases[node_id] = aliases
        return index

    def _resolve_import_edges(
        self,
        src_id: str,
        node: CodeNode,
        index: _SymbolIndex,
        collector: _EdgeCollector,
        external_boundaries: dict[str, ExternalBoundary],
    ) -> set[str]:
        """Add IMPORTS edges; unresolved imports are matched against known external boundaries."""
        imported_targets: set[str] = set()
        for raw_imp in node.raw_imports:
            target_id = self._resolve_import_string(src_id, node, raw_imp, index.suffix_to_id)
            if target_id:
                imported_targets.add(target_id)
                collector.add(src_id, target_id, EdgeKind.IMPORTS, raw_imp)
            else:
                self._match_external_boundary(src_id, raw_imp, external_boundaries)
        return imported_targets

    def _resolve_constant_edges(
        self,
        src_id: str,
        node: CodeNode,
        index: _SymbolIndex,
        collector: _EdgeCollector,
        imported_targets: set[str],
    ) -> None:
        for const_sym in node.referenced_constants:
            matched_targets = index.symbol_to_ids.get(const_sym, [])
            for target_id in matched_targets:
                if node.language == Language.RUBY or target_id in imported_targets:
                    imported_targets.add(target_id)
                    collector.add(src_id, target_id, EdgeKind.REFERENCES_CONSTANT, const_sym)
            if not matched_targets and node.language == Language.RUBY:
                snake_path = self._camel_to_snake_dotted(const_sym)
                if snake_path in index.suffix_to_id:
                    resolved_rb = index.suffix_to_id[snake_path]
                    imported_targets.add(resolved_rb)
                    collector.add(src_id, resolved_rb, EdgeKind.REFERENCES_CONSTANT, const_sym)

    @staticmethod
    def _resolve_di_edges(
        src_id: str,
        node: CodeNode,
        index: _SymbolIndex,
        collector: _EdgeCollector,
        imported_targets: set[str],
    ) -> None:
        """Resolve Dependency Injection targets (`Depends(Foo)` / `@Inject(Foo)`) into CALLS edges."""
        for di_sym in node.di_dependencies:
            short_di = di_sym.split(".")[-1]
            di_candidates = index.symbol_to_ids.get(short_di, [])
            matched_di = [tid for tid in di_candidates if tid in imported_targets]
            if not matched_di and len(di_candidates) == 1:
                matched_di = di_candidates
            for target_id in matched_di:
                imported_targets.add(target_id)
                collector.add(src_id, target_id, EdgeKind.CALLS, di_sym)

    @staticmethod
    def _resolve_inheritance_edges(
        src_id: str,
        node: CodeNode,
        index: _SymbolIndex,
        collector: _EdgeCollector,
        imported_targets: set[str],
    ) -> None:
        for parent_sym in node.mixins_and_parents:
            clean_parent = parent_sym.split(".")[-1].split("::")[-1]
            for target_id in index.symbol_to_ids.get(clean_parent, []):
                if node.language == Language.RUBY or target_id in imported_targets:
                    collector.add(src_id, target_id, EdgeKind.INHERITS_OR_MIXIN, parent_sym)

    @staticmethod
    def _resolve_association_edges(
        src_id: str, node: CodeNode, index: _SymbolIndex, collector: _EdgeCollector
    ) -> None:
        for assoc in node.associations:
            singular = assoc[:-1] if assoc.endswith("s") else assoc
            for candidate in (assoc.lower(), singular.lower()):
                if candidate in index.stem_to_id:
                    collector.add(src_id, index.stem_to_id[candidate], EdgeKind.ASSOCIATION, assoc)
                    break

    def _resolve_call_edges(
        self,
        src_id: str,
        node: CodeNode,
        index: _SymbolIndex,
        collector: _EdgeCollector,
        imported_targets: set[str],
    ) -> None:
        """Scoped Call Edge Disambiguation."""
        explicitly_imported_syms: set[str] = set(node.referenced_constants)
        for called in node.called_symbols:
            short_call = called.split(".")[-1]
            if not short_call or short_call.startswith("_"):
                continue
            all_sym_targets = index.symbol_to_ids.get(short_call, [])
            if not all_sym_targets:
                continue

            if node.language == Language.RUBY and called[0].isupper():
                for target_id in all_sym_targets:
                    collector.add(src_id, target_id, EdgeKind.CALLS, called)
                continue

            candidate_targets = [tid for tid in all_sym_targets if tid in imported_targets]
            if not candidate_targets:
                continue

            is_generic = short_call in GENERIC_METHOD_NAMES
            if "." in called:
                self._resolve_qualified_call(
                    src_id, called, candidate_targets, is_generic, index, collector
                )
            # Unqualified bare call `foo()`
            elif not is_generic:
                if len(candidate_targets) == 1:
                    collector.add(src_id, candidate_targets[0], EdgeKind.CALLS, called)
                else:
                    for target_id in candidate_targets:
                        if short_call in explicitly_imported_syms:
                            collector.add(src_id, target_id, EdgeKind.CALLS, called)
            elif short_call in explicitly_imported_syms and len(candidate_targets) == 1:
                collector.add(src_id, candidate_targets[0], EdgeKind.CALLS, called)

    @staticmethod
    def _resolve_qualified_call(
        src_id: str,
        called: str,
        candidate_targets: list[str],
        is_generic: bool,
        index: _SymbolIndex,
        collector: _EdgeCollector,
    ) -> None:
        """Resolve `recv.method()` by matching receiver tokens against target aliases."""
        recv_part = called.rsplit(".", 1)[0]
        recv_tokens = [
            re.sub(r"\(.*\)$", "", tok).strip() for tok in recv_part.split(".") if tok.strip()
        ]
        recv_tokens = [t for t in recv_tokens if t and t not in SELF_RECEIVER_TOKENS]

        receiver_matched = [
            tid
            for tid in candidate_targets
            if any(tok in index.target_receiver_aliases.get(tid, set()) for tok in recv_tokens)
        ]
        if receiver_matched:
            for target_id in receiver_matched:
                collector.add(src_id, target_id, EdgeKind.CALLS, called)
        elif not is_generic and len(candidate_targets) == 1:
            collector.add(src_id, candidate_targets[0], EdgeKind.CALLS, called)

    def _resolve_import_string(
        self,
        src_id: str,
        node: CodeNode,
        raw_imp: str,
        suffix_to_id: dict[str, str],
    ) -> str | None:
        cleaned = raw_imp.strip()
        if not cleaned:
            return None

        if cleaned.startswith("."):
            if node.language in (Language.TYPESCRIPT, Language.RUBY):
                src_dir = Path(node.relative_path).parent
                resolved_rel = (src_dir / cleaned).as_posix()
                norm_parts: list[str] = []
                for p in resolved_rel.split("/"):
                    if p in ("", "."):
                        continue
                    if p == "..":
                        if norm_parts:
                            norm_parts.pop()
                    else:
                        norm_parts.append(p)
                dotted = ".".join(norm_parts)
                if dotted in suffix_to_id:
                    return suffix_to_id[dotted]
            else:
                stripped = cleaned.lstrip(".")
                if stripped in suffix_to_id:
                    return suffix_to_id[stripped]

        if cleaned.startswith("@/"):
            dotted = cleaned[2:].replace("/", ".")
            if dotted in suffix_to_id:
                return suffix_to_id[dotted]

        dotted_imp = cleaned.replace("/", ".").lstrip(".")
        if dotted_imp in suffix_to_id:
            return suffix_to_id[dotted_imp]

        if "." in dotted_imp:
            parts = dotted_imp.split(".")
            parent_dotted = ".".join(parts[:-1])
            if parent_dotted in suffix_to_id:
                return suffix_to_id[parent_dotted]
            sym_tail = parts[-1]
            for nid, candidate_node in self._active_nodes_cache.items():
                if sym_tail in candidate_node.exported_symbols and nid.endswith(
                    f"{parent_dotted}.{candidate_node.name}"
                ):
                    return nid
            for nid, candidate_node in self._active_nodes_cache.items():
                if sym_tail in candidate_node.exported_symbols and f".{parts[-2]}." in f".{nid}.":
                    return nid

        return None

    def _match_external_boundary(
        self,
        src_id: str,
        raw_imp: str,
        external_boundaries: dict[str, ExternalBoundary],
    ) -> None:
        root_pkg = raw_imp.split(".")[0].split("/")[0].lower().replace("_", "-")
        if root_pkg.startswith("tree-sitter"):
            root_pkg = "tree-sitter"
        if root_pkg in KNOWN_EXTERNAL_DEPENDENCIES:
            name, kind, tech, desc = KNOWN_EXTERNAL_DEPENDENCIES[root_pkg]
            b_id = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")
            if b_id not in external_boundaries:
                external_boundaries[b_id] = ExternalBoundary(
                    id=b_id,
                    name=name,
                    kind=kind,
                    technology=tech,
                    description=desc,
                )
            if src_id not in external_boundaries[b_id].referenced_by_modules:
                external_boundaries[b_id].referenced_by_modules.append(src_id)

    @staticmethod
    def _camel_to_snake_simple(name: str) -> str:
        return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()

    @staticmethod
    def _camel_to_snake_dotted(const_str: str) -> str:
        parts = const_str.split("::")
        snake_parts = [re.sub(r"(?<!^)(?=[A-Z])", "_", p).lower() for p in parts if p]
        return ".".join(snake_parts)
