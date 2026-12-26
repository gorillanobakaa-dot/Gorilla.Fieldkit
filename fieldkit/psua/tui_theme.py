"""Semantic colors and per-profile theme preferences for the terminal UI."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from fieldkit.core import heldfile

DEFAULT_THEME = "psua-amber"  # the colours live once, in fieldkit/ui/palette.yaml

_FILLED = {"masthead", "section", "command", "primary_focus", "control_focus", "row_focus"}
_BOLD = _FILLED - {"row_focus"} | {"body_bold"}
_TEXT_ROLES = ("surface", "body", "info", "muted", "success", "warning", "error", "protected", "divider")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}\Z")


def _valid_theme(row: dict) -> bool:
    """A theme has a pair of colours for each filled role and a #RRGGBB for each text role."""
    if not all(isinstance(row.get(role), list) and len(row[role]) == 2 for role in _FILLED):
        return False
    colors = [row.get(role) for role in _TEXT_ROLES]
    colors.extend(color for role in _FILLED for color in row[role])
    return all(isinstance(color, str) and _HEX.fullmatch(color) for color in colors)


def _load_catalog() -> dict:
    from fieldkit.ui.theme import themes
    return {row["id"]: row for row in themes().values() if _valid_theme(row)}


THEMES = _load_catalog()


def _rgb(hex_color: str) -> str:
    return ";".join(str(int(hex_color[start:start + 2], 16)) for start in (1, 3, 5))


@lru_cache(maxsize=128)
def style(role: str, theme: str = DEFAULT_THEME) -> str:
    palette = THEMES[theme]
    if role in _FILLED:
        fg, bg = palette[role]
    elif role in ("footer", "footer_success"):
        fg = palette["body"] if role == "footer" else palette["success"]
        bg = palette["masthead"][1]
    else:
        fg, bg = palette["body" if role == "body_bold" else role], palette["surface"]
    # SGR 0 resets the background to the host's color. Always set both inks
    # after that reset, including for text-only roles in a matte theme.
    weight = "0;1" if role in _BOLD else "0"
    return f"{weight};38;2;{_rgb(fg)};48;2;{_rgb(bg)}"


def load_theme(path: Path) -> str:
    try:
        selection = json.loads(path.read_text(encoding="utf-8")).get("theme")
    except (AttributeError, OSError, ValueError):
        return DEFAULT_THEME
    return selection if isinstance(selection, str) and selection in THEMES else DEFAULT_THEME


def save_theme(path: Path, selection: str) -> None:
    if selection not in THEMES:
        raise ValueError(f"Unknown theme: {selection}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"theme": selection}, stream)
            stream.write("\n")
        heldfile.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
