"""Annotated LikeC4 Diff DSL (`architecture-diff.c4`) and V2 Markdown Changeset Report (`varuna-diff.md`) emitters.

Compatibility facade: the implementations live in `diff_likec4_emitter` and `diff_markdown_emitter`.
"""

from __future__ import annotations

from varuna.emitters.diff_likec4_emitter import (
    emit_likec4_diff_dsl,
    generate_likec4_diff_string,
)
from varuna.emitters.diff_markdown_emitter import (
    _render_markdown_dsm_table,
    _render_mermaid_sequence_diagram,
    emit_markdown_diff_report,
    generate_markdown_diff_report_string,
)
from varuna.emitters.diff_text_utils import _c4_esc, _md_cell, _mermaid_esc, _safe_id

__all__ = [
    "_c4_esc",
    "_md_cell",
    "_mermaid_esc",
    "_render_markdown_dsm_table",
    "_render_mermaid_sequence_diagram",
    "_safe_id",
    "emit_likec4_diff_dsl",
    "emit_markdown_diff_report",
    "generate_likec4_diff_string",
    "generate_markdown_diff_report_string",
]
