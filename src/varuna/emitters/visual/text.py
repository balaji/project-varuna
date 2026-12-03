"""Text helpers for scene labels: truncation, badges, changeset ref labels, and module deltas."""

from __future__ import annotations

from varuna.emitters.visual.palette import BADGE_LABELS
from varuna.models.diff_schema import ChangesetMetadata, ChangeStatus, ComponentDiff, ModuleDiff


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def _badge_label(status: ChangeStatus) -> str:
    return BADGE_LABELS.get(status, status.value.upper())


def _ref_label(changeset: ChangesetMetadata) -> str:
    """Short `base -> head` label (or `base -> WORKING TREE`) shown in every scene subtitle."""
    head = "WORKING TREE" if changeset.is_working_tree else changeset.head_ref[:12]
    return f"{changeset.base_ref[:10]} -> {head}"


def _display_layer_name(raw_layer: str, comp_by_id: dict[str, ComponentDiff]) -> str:
    if raw_layer in comp_by_id:
        ns = comp_by_id[raw_layer].dominant_namespace.strip("/")
        if ns:
            parts = ns.split("/")
            return parts[-1] if len(parts[-1]) >= 2 else ns
    cleaned = raw_layer.removeprefix("comp_").strip("/")
    if "/" in cleaned:
        cleaned = cleaned.split("/")[-1]
    return cleaned or raw_layer


def _format_module_symbol_delta(md: ModuleDiff) -> str:
    parts: list[str] = []
    if md.mutated_contracts:
        parts.append(f"Contract Δ: {', '.join(md.mutated_contracts[:2])}")
    if md.stub_functions:
        parts.append(f"! Stub: {md.stub_functions[0]}")
    if md.added_routes:
        parts.append(f"+{len(md.added_routes)} route")
    if md.added_entrypoints and not md.added_routes:
        parts.append(f"+{len(md.added_entrypoints)} entry")
    if md.added_classes:
        parts.append(f"+{len(md.added_classes)} cls")
    if md.removed_classes:
        parts.append(f"-{len(md.removed_classes)} cls")
    if md.added_functions:
        parts.append(f"+{len(md.added_functions)} fn")
    if md.removed_functions:
        parts.append(f"-{len(md.removed_functions)} fn")
    if parts:
        return ", ".join(parts)
    if md.docstring:
        return md.docstring
    return f"PR={md.pagerank_after:.3f} · ns={md.directory_namespace}"
