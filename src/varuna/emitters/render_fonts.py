"""Cached Pillow font loading for the deterministic diff visual renderers."""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import TypeAlias

from PIL import ImageFont

logger = logging.getLogger(__name__)

FontT: TypeAlias = ImageFont.ImageFont | ImageFont.FreeTypeFont

_BOLD_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
_REGULAR_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


@functools.lru_cache(maxsize=64)
def _load_font(size: int, bold: bool = False) -> FontT:
    """Load the first available system TrueType font, falling back to Pillow's default font."""
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError as exc:
                logger.debug("Could not load font %s: %s", path, exc)
                continue
    return ImageFont.load_default(size=size)
