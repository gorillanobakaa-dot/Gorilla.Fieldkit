"""Semantic colors and per-profile theme preferences for the terminal UI."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from fieldkit.core import heldfile

DEFAULT_THEME = "psua-amber"

# The default remains usable in a copied installation that lacks the catalog.
_AMBER = {
    "id": DEFAULT_THEME, "name": "PSUA Amber", "surface": "#0F1117", "body": "#E8EDF5",
    "masthead": ("#F8FAFC", "#123157"), "section": ("#FFFFFF", "#1D6FD1"),
    "command": ("#F8FAFC", "#183451"), "primary_focus": ("#111827", "#F59E0B"),
    "control_focus": ("#0F172A", "#38BDF8"), "row_focus": ("#000000", "#FFAFD7"),
    "info": "#93C5FD", "muted": "#A7B3C5", "success": "#86EFAC", "warning": "#FCD34D",
    "error": "#FCA5A5", "protected": "#E9D5FF", "divider": "#7288A2",
}
_FILLED = {"masthead", "section", "command", "primary_focus", "control_focus", "row_focus"}
_BOLD = _FILLED - {"row_focus"} | {"body_bold"}
_HEX = re.compile(r"#[0-9A-Fa-f]{6}\Z")


def _load_catalog() -> dict:
    from fieldkit.ui.theme import themes  # the colours live once, in fieldkit/ui/palette.yaml
    rows = list(themes().values())
    result = {DEFAULT_THEME: _AMBER}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("name"), str):
            continue
        if not all(isinstance(row.get(role), list) and len(row[role]) == 2 for role in _FILLED):
            continue
        text_roles = _AMBER.keys() - _FILLED - {"id", "name"}
        colors = [row.get(role) for role in text_roles]
        colors.extend(color for role in _FILLED for color in row[role])
        if all(isinstance(color, str) and _HEX.fullmatch(color) for color in colors):
            result[row["id"]] = row
    return result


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
