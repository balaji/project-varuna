"""Identifier and escaping helpers shared by the LikeC4 and Markdown diff emitters."""

from __future__ import annotations

import re


def _safe_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower()
    if cleaned and cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned


def _c4_esc(text: str) -> str:
    return text.replace("'", "\\'").replace("\n", " ").strip()


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _mermaid_esc(text: str) -> str:
    return text.replace('"', "'").replace(";", ",").replace(":", " -").replace("\n", " ").strip()
