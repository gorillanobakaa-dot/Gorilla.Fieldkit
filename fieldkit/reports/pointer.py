"""A long report is a file, not a wall of chat (plan G14.63, idea I-65, owner 2026-12-11 15:20).

On Windows the terminal shows no paragraph spacing, so a long report is unreadable there. The rule: a report longer than
SHORT_LINES lines lives in a .md file; chat carries three lines, the absolute path and the one command that opens it.
`fieldkit sitrep open FILE` prints exactly that. No model needed: the same text for a person and a small model.
"""
import os
import sys

SHORT_LINES = 6        # a report this short or shorter may stay in chat
SUMMARY_LINES = 3


def open_command(path, platform=None):
    """The one command that opens the file in the system's plain text viewer."""
    platform = platform or sys.platform
    if platform.startswith("win"):
        return f'notepad "{path}"'
    if platform == "darwin":
        return f'open -t "{path}"'
    return f'xdg-open "{path}"'


def _body(text):
    return [ln.strip() for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith(("---", "```", "|--", "| --"))]


def pointer(path, text, platform=None):
    """-> {"long": bool, "lines": [3 summary lines, path, command]}; a short report is `long: False` with its own lines."""
    full = os.path.abspath(path)
    body = _body(text)
    lines = [ln.lstrip("#").strip() for ln in body]
    if len(text.splitlines()) <= SHORT_LINES:
        return {"long": False, "path": full, "lines": lines}
    return {"long": True, "path": full, "command": open_command(full, platform),
            "lines": lines[:SUMMARY_LINES] + [f"Full report ({len(text.splitlines())} lines): {full}",
                                              f"Open it: {open_command(full, platform)}"]}
