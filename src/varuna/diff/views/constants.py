"""Shared namespace vocabularies and boundary exclusions for the architectural views."""

from __future__ import annotations

EMBEDDED_RUNTIME_BOUNDARIES: set[str] = {
    "tree_sitter_ast_runtime",
    "networkx_graph_runtime",
}

ENTRYPOINT_NAMESPACES: set[str] = {
    "cli",
    "api",
    "routes",
    "controllers",
    "handlers",
    "views",
    "web",
    "cmd",
    "workers",
    "jobs",
    "entrypoints",
}
SERVICE_NAMESPACES: set[str] = {
    "services",
    "service",
    "domain",
    "usecases",
    "workflows",
    "orchestration",
    "diff",
    "emitters",
    "application",
}
ADAPTER_NAMESPACES: set[str] = {
    "repositories",
    "repository",
    "repos",
    "repo",
    "adapters",
    "adapter",
    "clients",
    "gateways",
    "dao",
    "store",
    "db",
    "graph",
    "enrichment",
    "extractors",
    "infra",
}
SINK_NAMESPACES: set[str] = {
    "models",
    "model",
    "schemas",
    "schema",
    "contracts",
    "types",
    "dto",
    "entities",
    "common",
    "shared",
    "utils",
    "config",
    "core",
}
