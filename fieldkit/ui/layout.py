"""One shared screen layout for every Fieldkit text screen (G15.50, owner 2026-12-18, TUI Cookbook).

Three stable regions: TOP (context and filter), MIDDLE (the work: one-row selectors), BOTTOM (status, 4-6 actions).
Colour comes only from fieldkit/ui/theme.py roles; focus is a `>` marker plus a band that fills its pane only (pane <= the 80-cell content column, never the terminal); a heading is highlighted for its words only, marks are `[x]`,
nothing blinks or moves. Pure functions: they return lines, never read a key, so a pipe, a job or CI gets the same
text a person sees (one core, two entry points). Every key has a CLI verb in KEYS (`verb`), and --json carries it."""
import re
import textwrap

from . import theme

MIN_W, MIN_H = 40, 8
COL_W = 80             # the content column: highlight only the words; a focus band fills its pane, pane <= COL_W
#: key, label, the CLI verb an agent runs instead (no terminal needed)
KEYS = (("Enter", "open", "fk review --show REF [--json]"),
        ("Space", "mark", "(screen only; name refs in one answer: fk review, then '1,3 a')"),
        ("A", "approve marked", "owner at a terminal only: fk review (an AI never records it)"),
        ("N", "mark none", "(screen only)"),
        ("U", "undo last", "fk undo last"),
        ("?", "all keys", "fk review --keys"),
        ("Q", "leave", "(nothing to run)"))
FOOTER = (0, 1, 2, 4, 5)       # the 5 actions shown on the bottom line; ? shows the rest

def _w(key, **blanks):
    """One sentence of the screen in the chosen language (layout_words.yaml, G17.50); English in a pipe or a job."""
    from pathlib import Path
    from fieldkit.core import uilang
    return uilang.say(Path(__file__).with_name("layout_words.yaml"), key, **blanks)


_LABELS = {"open": "open", "mark": "mark", "approve marked": "approve", "mark none": "none", "undo last": "undo",
           "all keys": "allkeys", "leave": "leave"}


def _label(english):
    return _w(_LABELS[english]) if english in _LABELS else english


def _paint(text, role, color):
    return theme.paint(text, role, color) if color else text

def band(text, width, role="row_focus", color=False):
    """A focus band for a list row: padded to its pane (at most COL_W cells), never to the screen edge."""
    width = min(width, COL_W)
    return _paint(text[:width].ljust(width), role, color)

def selector(text, focused=False, marked=False, width=80, color=False):
    """One row: `> [x] text`. The marker and mark carry meaning without colour."""
    row = f"{'>' if focused else ' '} {'[x]' if marked else '[ ]'} {text}"
    return band(row, width, "row_focus", color) if focused else _paint(row[:width], "body", color)

def top(title, filters, width=80, color=False):
    f = (_w("filter") + ", ".join(f"{k}={v}" for k, v in filters.items() if v)) if any(filters.values()) else _w("filter_none")
    return [_paint(title[:width], "masthead", color), _paint(f[:width], "muted", color)]

def bottom(status, width=80, color=False, keys=KEYS):
    shown = " | ".join(f"{keys[i][0]} {_label(keys[i][1])}" for i in FOOTER)
    return [_paint(status[:width], "info", color), _paint(shown[:width], "command", color)]

def keymap():
    """The `?` page: every key and the CLI verb that does the same without a terminal."""
    return [_w("keys")] + [f"  {k:<6} {_label(label):<16} {verb}" for k, label, verb in KEYS]

def state_page(kind, next_action):
    """The empty, loading, error and too-small screens always say what to do next."""
    head = _w("small", w=MIN_W, h=MIN_H) if kind == "small" else _w(kind)
    return [head, _w("next") + next_action]

def fits(width, height):
    return width >= MIN_W and height >= MIN_H

def screen(title, filters, rows, status, width=80, height=24, color=False, focus=0, marked=()):
    """Top + middle (selectors) + bottom; the middle is cut to what fits and says how to see the rest."""
    if not fits(width, height):
        return state_page("small", "make the window larger, or use fk review --list --json")
    if not rows:
        return top(title, filters, width, color) + state_page("empty", "nothing to do; fk review --list shows it again") \
            + bottom(status, width, color)
    room = max(1, height - 4)
    body = [selector(r, i == focus, i in marked, width, color) for i, r in enumerate(rows[:room])]
    if len(rows) > room:
        body.append(_paint(f"... {len(rows) - room} more: fk review --project NAME or --kind JOB", "muted", color))
    return top(title, filters, width, color) + body + bottom(status, width, color)

# ---- read-only text screens: fk --help, fk man, fk what, the menus (G15.49 stage 2) ---------------------------------
def on_screen(stream=None):
    """True for a person at a real terminal (colour or not). A pipe, a file, a job or CI is False and gets the plain
    body only, so a script and an agent read the same words a person sees, without the frame."""
    import os
    import sys
    stream = stream or sys.stdout
    if os.environ.get("FK_LAYOUT_FORCE"):            # `fk theme audit --layout` measures the framed screen off a terminal
        return True
    if os.environ.get("TERM") == "dumb":
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False

def width_of(stream=None, default=80):
    import shutil
    return max(MIN_W, shutil.get_terminal_size((default, 24)).columns)

MAX_W = 100          # no line is longer (cookbook handbook: wrap with a hanging indent)
HEADING = re.compile(r"^[A-Z][A-Z0-9 ,'/()&.:+-]{2,}$")      # a section heading is a line of capitals

def wrap_line(line, width=MAX_W, hang=4):
    """-> the lines of one long line: cut at a space, the rest indented `hang` more than the first (a hanging indent)."""
    if len(line) <= width:
        return [line]
    lead = len(line) - len(line.lstrip())
    return textwrap.wrap(line, width, subsequent_indent=" " * (lead + hang), break_long_words=True,
                         replace_whitespace=False) or [line]

def wrap_body(body, width=MAX_W):
    out = []
    for line in body:
        out += wrap_line(line.rstrip(), width)
    return out

def for_screen(lines, stream=None):
    """-> LINES for the reader they go to: a person's terminal gets long lines broken at a space, a pipe gets them as they are."""
    lines = list(lines)
    return wrap_body(lines, min(MAX_W, width_of() - 1)) if on_screen(stream) else lines

def say(lines, stream=None):
    """Print LINES for the reader they go to; a letter the terminal cannot show becomes a question mark, never a crash."""
    import sys
    stream = stream or sys.stdout
    enc = getattr(stream, "encoding", None) or "utf-8"
    for line in for_screen(lines, stream):
        print(line.encode(enc, "replace").decode(enc), file=stream)

def cut(text, width):
    """-> TEXT in at most WIDTH characters, cut between two words, with a mark where words are missing."""
    text = " ".join(str(text).split())
    if len(text) <= width:
        return text
    return (text[:width].rsplit(" ", 1)[0] if " " in text[:width] else text[:width - 1]).rstrip(" ,;:")[:width - 1] + "\u2026"

def keybox(rows):
    """The key box: what to type next, as `command  meaning` pairs. -> lines (a heading, then one row each)."""
    w = max((len(c) for c, _ in rows), default=0)
    return ["WHAT TO TYPE NEXT"] + [f"  {c:<{w}}  {m}" for c, m in rows]

def section(title, lines):
    """A headed section, a blank line before it. -> lines."""
    return ["", title.upper(), *lines]

def frame(title, body, hint, stream=None, width=None):
    """Wrap a text screen in the three regions: TOP (what this is), MIDDLE (the body, unchanged), BOTTOM (one key line).
    -> lines. Off a terminal this is the body alone. `hint` is the one footer line: the next thing to press or type."""
    if not on_screen(stream):
        return list(body)
    width = width or width_of(stream)
    color = theme.enabled(stream)
    width = min(width, MAX_W)
    return [_paint(f" {title[:width - 2]} " if color else title[:width], "masthead", color), "", *wrap_body(body, width),
            "", _paint("-" * width, "muted", color), *[_paint(h, "command", color) for h in wrap_line(hint, width, 6)]]

def menu_rows(options, focus=0, width=80, color=False):
    """A numbered menu as selector rows: `> 1. text` for the focus (marker plus band), the rest plain."""
    return [band(f"> {i}. {t}", width, "row_focus", color) if i - 1 == focus else _paint(f"  {i}. {t}"[:width], "body", color)
            for i, t in enumerate(options, 1)]

def mark(title):
    """Say "this screen is on the shared layout": `fk theme audit --layout` reads it from the file FK_LAYOUT_PROBE names."""
    import os
    probe = os.environ.get("FK_LAYOUT_PROBE")
    if probe:
        with open(probe, "a", encoding="utf-8") as f:
            f.write(title + "\n")

def capture(title, hint, fn, *args, **kw):
    """Run a function that prints a plain screen and show its text on the layout instead; -> its return value.
    Used where the text is already right and only the frame (title, key line, colours) is missing."""
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*args, **kw)
    show(title, buf.getvalue().rstrip("\n").split("\n"), hint)
    return rc

def show(title, body, hint, stream=None):
    """Print a framed text screen; -> None. The one call every read-only screen uses."""
    import os
    import sys
    mark(title)
    echo = os.environ.pop("FK_ECHO", "")             # "NAME = what it does (full command: ...)": the line fk shows before it runs
    if echo:
        body = [echo, ""] + list(body)
    lines = frame(title, body, hint, stream)
    if stream is None:
        from fieldkit import pager
        pager.expect(lines)            # a long screen says "page 3 of 41", not only "next page"
    print("\n".join(lines), file=stream or sys.stdout)
