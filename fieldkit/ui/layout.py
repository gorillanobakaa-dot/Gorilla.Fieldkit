"""One shared screen layout for every Fieldkit text screen (G15.50, owner 2026-12-18, TUI Cookbook).

Three stable regions: TOP (context and filter), MIDDLE (the work: one-row selectors), BOTTOM (status, 4-6 actions).
Colour comes only from fieldkit/ui/theme.py roles; focus is a `>` marker plus a full-width band, marks are `[x]`,
nothing blinks or moves. Pure functions: they return lines, never read a key, so a pipe, a job or CI gets the same
text a person sees (one core, two entry points). Every key has a CLI verb in KEYS (`verb`), and --json carries it."""
from . import theme

MIN_W, MIN_H = 40, 8
#: key, label, the CLI verb an agent runs instead (no terminal needed)
KEYS = (("Enter", "open", "fk review --show REF [--json]"),
        ("Space", "mark", "(screen only; name refs in one answer: fk review, then '1,3 a')"),
        ("A", "approve marked", "owner at a terminal only: fk review (an AI never records it)"),
        ("N", "mark none", "(screen only)"),
        ("U", "undo last", "fk undo last"),
        ("?", "all keys", "fk review --keys"),
        ("Q", "leave", "(nothing to run)"))
FOOTER = (0, 1, 2, 4, 5)       # the 5 actions shown on the bottom line; ? shows the rest

def _paint(text, role, color):
    return theme.paint(text, role, color) if color else text

def band(text, width, role="row_focus", color=False):
    """A full-width focus band: padded to the screen width so the colour covers the whole row."""
    return _paint(text[:width].ljust(width), role, color)

def selector(text, focused=False, marked=False, width=80, color=False):
    """One row: `> [x] text`. The marker and mark carry meaning without colour."""
    row = f"{'>' if focused else ' '} {'[x]' if marked else '[ ]'} {text}"
    return band(row, width, "row_focus", color) if focused else _paint(row[:width], "body", color)

def top(title, filters, width=80, color=False):
    f = ("Filter: " + ", ".join(f"{k}={v}" for k, v in filters.items() if v)) if any(filters.values()) else "Filter: none"
    return [_paint(title[:width], "masthead", color), _paint(f[:width], "muted", color)]

def bottom(status, width=80, color=False, keys=KEYS):
    shown = " | ".join(f"{keys[i][0]} {keys[i][1]}" for i in FOOTER)
    return [_paint(status[:width], "info", color), _paint(shown[:width], "command", color)]

def keymap():
    """The `?` page: every key and the CLI verb that does the same without a terminal."""
    return ["KEYS (each one also has a command, so a script or an agent needs no terminal)"] + [
        f"  {k:<6} {label:<16} {verb}" for k, label, verb in KEYS]

def state_page(kind, next_action):
    """The empty, loading, error and too-small screens always say what to do next."""
    head = {"empty": "Nothing here.", "loading": "Reading the lists, one moment.",
            "error": "Something went wrong.", "small": f"The window is too small (need {MIN_W}x{MIN_H})."}[kind]
    return [head, f"Next: {next_action}"]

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
