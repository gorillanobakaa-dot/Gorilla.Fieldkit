"""One shared output helper: the NEXT line stands out, in colour at a terminal, the same words in plain text (G15.34).

Colour only at a person's terminal and never with NO_COLOR; a pipe, a file or --json get the plain line, same order.
"""
from __future__ import annotations

import os
import re

NEXT = re.compile(r"^(\s*)((?i:next):)(.*)$")      # NEXT:, Next: and next: all stand out (stage 4)
HEADING = re.compile(r"^[A-Z][A-Z0-9 /'-]{2,40}:?$")
BLOCK_LIMIT = 12                 # longest run of lines without a blank line before the eye gets lost
from .ui import theme as _theme

GREEN, CYAN, RESET = _theme.sgr("success"), _theme.sgr("info"), "\x1b[0m"   # readable pairs of the one theme (G15.49)
#: the word that tells the reader what to do with a line, in every report language: painted on its own words only
ACTION = re.compile(r"^(\s*(?:\d+\.\s+|-\s+)?)(Decide|Do|De făcut|Entscheide|Zu tun|Hacer|Decidi|Fare|Fazer|Decide)(:)(?=\s)")

def heading_words(line: str, color: bool) -> str:
    """-> the heading with its words (not the indent) in the heading colour; unchanged without colour."""
    if not color or not line.strip():
        return line
    body = line.strip()
    return f"{line[:len(line) - len(line.lstrip())]}{_theme.sgr('head')}{body}{RESET}"


def color_wanted(tty: bool, env=None) -> bool:
    env = os.environ if env is None else env
    return bool(tty) and "NO_COLOR" not in env and env.get("TERM") != "dumb"


def highlight(line: str, color: bool) -> str:
    """-> the line, with `NEXT:` and its action in bold green when `color`; unchanged otherwise."""
    m = NEXT.match(line)
    if color and not m and HEADING.match(line):
        return f"{CYAN}{line}{RESET}"           # an ALL-CAPS heading line
    a = ACTION.match(line) if color and not m else None
    if a:
        return f"{a.group(1)}{_theme.sgr('press')}{a.group(2)}{a.group(3)}{RESET}{line[a.end():]}"
    if not color or not m:
        return line
    return f"{m.group(1)}{GREEN}{m.group(2)}{m.group(3)}{RESET}"


def unhighlighted_next(text: str) -> list:
    """-> NEXT lines that carry no colour code (a test of coloured output)."""
    return [x for x in text.split("\n") if NEXT.match(x) and GREEN not in x]


def long_blocks(text: str, limit: int = BLOCK_LIMIT) -> list:
    """-> (first line number, length) of each block longer than `limit` lines."""
    out, start, n = [], 0, 0
    for i, line in enumerate(text.split("\n") + [""], 1):
        if line.strip():
            start, n = (i, 1) if n == 0 else (start, n + 1)
        else:
            if n > limit:
                out.append((start, n))
            n = 0
    return out


def err(*parts, stream=None, env=None) -> None:
    """print(..., file=sys.stderr) with the NEXT line highlighted at a terminal (G15.34 stage 4: the stderr family).
    A pipe, a file or NO_COLOR get the same words, same order, plain."""
    import sys
    stream = sys.stderr if stream is None else stream
    tty = getattr(stream, "isatty", lambda: False)()
    color = color_wanted(tty, env)
    text = " ".join(str(p) for p in parts)
    stream.write("\n".join(highlight(x, color) for x in text.split("\n")) + "\n")
