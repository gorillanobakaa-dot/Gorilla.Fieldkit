"""`fk theme audit` screen rules (G15.49 stage 2), ported from the TUI Cookbook's audit_tui_compliance.py.

Checks every Fieldkit python source for what makes a screen hard on the eyes or on the person, by reading the
syntax tree (no screen is run). Findings are `file:line: RULE text`; none = pass. Rules, each with a mutation test:

  raw-sgr    a colour code written by hand; colours come only from fieldkit/ui/theme.py roles
  blink      SGR 5 or 6 (blink): never, it can trigger seizures and wrecks focus
  clear-loop a full-screen wipe (2J, 3J, ESC c, home+J, cls, clear) inside a loop: the screen flashes on every key
  no-color   a file that writes colour but never asks theme.enabled(), NO_COLOR, TERM or isatty

Standard library only: the same on Windows and Linux (VISION test 6)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ESC = "\x1b"
_SGR = re.compile(ESC + r"\[([0-9;]*)m")
_WIPE = re.compile(ESC + r"(?:\[[23]J|c|\[H" + ESC + r"\[J|\[H" + ESC + r"\[2J)")
_ASKS = re.compile(r"NO_COLOR|isatty|enabled\(|TERM|\bcolor\b|\bcolour\b")
_THEME = ("ui/theme.py",)                      # the one file that may write colour codes
_RESET = {"", "0", "22", "39", "49"}           # a reset is not a colour choice


def _params(code):
    return [int(x) for x in code.split(";") if x.isdigit()]


def blinks(code):
    """True when the SGR params switch blink on (5 or 6), not counting 38;5;N / 48;5;N colour selectors."""
    nums, i = _params(code), 0
    while i < len(nums):
        if nums[i] in (38, 48):
            i += 3 if i + 1 < len(nums) and nums[i + 1] == 5 else 5
            continue
        if nums[i] in (5, 6):
            return True
        i += 1
    return False


def _strings(node):
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n


def audit_source(text, where="source", is_theme=False):
    """-> [finding] for one python source text."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    out, colour = [], False
    consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
              and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}
    for s in _strings(tree):
        for m in _SGR.finditer(s.value):
            code = m.group(1)
            if blinks(code):
                out.append(f"{where}:{s.lineno}: blink ANSI '{code}' (blink is never allowed)")
            if code not in _RESET:
                colour = True
                if not is_theme:
                    out.append(f"{where}:{s.lineno}: raw-sgr ANSI '{code}' written by hand; use a fieldkit/ui/theme.py role")
    for loop in (n for n in ast.walk(tree) if isinstance(n, (ast.For, ast.While))):
        for n in ast.walk(loop):
            hit = None
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and _WIPE.search(n.value):
                hit = n.value
            elif isinstance(n, ast.Name) and _WIPE.search(consts.get(n.id, "")):
                hit = n.id
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "system" and n.args \
                    and isinstance(n.args[0], ast.Constant) and str(n.args[0].value).strip() in ("cls", "clear"):
                hit = "os.system(cls/clear)"
            if hit is not None:
                out.append(f"{where}:{n.lineno}: clear-loop full-screen wipe inside a loop; repaint in place (home + erase-to-end-of-line)")
    if colour and not _ASKS.search(text):
        out.append(f"{where}:1: no-color writes colour but never checks NO_COLOR, TERM, isatty or theme.enabled()")
    return sorted(set(out))


def audit_tree(root):
    """-> [finding] for every Fieldkit python source under root (fieldkit/ui/audit.py itself is skipped: it names the codes)."""
    root = Path(root)
    out = []
    for py in sorted(root.rglob("*.py")):
        rel = py.as_posix()
        if "__pycache__" in py.parts or rel.endswith("ui/audit.py"):
            continue
        try:
            text = py.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        out += audit_source(text, py.relative_to(root).as_posix(), is_theme=rel.endswith(_THEME))
    return out


# ---- `fk theme audit --layout`: which screens a person sees still print plain text (G15.49) -------------------------
#: every screen a person sees, as the argv after `python -m fieldkit.aliases` (fk). Each must reach layout.show.
SCREENS = (("fk",), ("fk", "help"), ("fk", "man", "inbox"), ("fk", "find", "inbox"), ("fk", "what", "inbox"),
           ("fk", "theme"), ("fk", "theme", "list"), ("fieldkit", "models", "menu"), ("fk", "inbox"),
           ("fk", "review", "--list"), ("fk", "master"))

def _argv(screen):
    import sys
    mod = "fieldkit.aliases" if screen[0] == "fk" else "fieldkit.cli"
    return [sys.executable, "-m", mod, *screen[1:]]

def audit_layout(screens=SCREENS, runner=None):
    """-> [finding] for each screen that printed without going through fieldkit/ui/layout.py (layout.show records its
    title in the file FK_LAYOUT_PROBE names; no record = a plain wall of text). `runner(argv, env)` is for the test."""
    import os
    import tempfile
    from fieldkit import proc as fkproc
    out = []
    for screen in screens:
        with tempfile.TemporaryDirectory() as d:
            probe = os.path.join(d, "probe.txt")
            env = dict(os.environ, FK_LAYOUT_PROBE=probe, NO_COLOR="1", PYTHONIOENCODING="utf-8")
            if runner:
                runner(screen, env)
            else:
                fkproc.run(_argv(screen), env=env, stdin=-3, capture_output=True, timeout=120)
            if not os.path.exists(probe):
                out.append(f"plain screen: {' '.join(screen)} does not go through fieldkit/ui/layout.py (use layout.show)")
    return out
