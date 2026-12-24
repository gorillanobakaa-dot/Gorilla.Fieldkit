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
_ASK_NAMES = {"isatty", "enabled", "color", "colour", "no_color"}     # in the code; a comment asks nothing
_ASK_WORDS = {"NO_COLOR", "TERM"}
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


def asks(tree):
    """True when the code looks whether colour is wanted, or takes the answer as an argument."""
    for n in ast.walk(tree):
        name = getattr(n, "attr", None) or getattr(n, "id", None) or getattr(n, "arg", None)
        if name in _ASK_NAMES or (isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in _ASK_WORDS):
            return True
    return False


def _unparsed(where, why):
    return [f"{where}:{why.lineno or 1}: not-checked the file does not parse"]


def audit_source(text, where="source", is_theme=False):
    """-> [finding] for one python source text."""
    try:
        tree = ast.parse(text)
    except SyntaxError as why:
        return _unparsed(where, why)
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
    if colour and not asks(tree):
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
        except OSError as why:
            out.append(f"{py.relative_to(root).as_posix()}:1: not-checked {type(why).__name__}")
            continue
        out += audit_source(text, py.relative_to(root).as_posix(), is_theme=rel.endswith(_THEME))
    return out


_RUST_SGR = re.compile(r"\\(?:x1b|x1B|u\{0*1[bB]\})\[([0-9;]*)m")


def audit_rust_source(text, where="source"):
    """-> [finding] for one Rust source: no hand-written colour and no blink outside its tests. The Rust tools print
    plain text or JSON; the Fieldkit screen in front of them paints it through the theme."""
    code, out = text.split("#[cfg(test)]", 1)[0], []
    for n, line in enumerate(code.splitlines(), 1):
        for c in _RUST_SGR.findall(line.split("//", 1)[0]):
            if blinks(c):
                out.append(f"{where}:{n}: blink ANSI '{c}' (blink is never allowed)")
            if c not in _RESET:
                out.append(f"{where}:{n}: raw-sgr ANSI '{c}' written by hand; print plain text, the fk screen colours it")
    return out


def audit_rust_tree(root):
    """-> [finding] for every Rust source under root/rust (target/ is build output)."""
    out, base = [], Path(root) / "rust"
    for rs in sorted(base.rglob("*.rs")) if base.is_dir() else []:
        if "target" not in rs.relative_to(base).parts:
            out += audit_rust_source(rs.read_text(encoding="utf-8", errors="replace"), rs.relative_to(root).as_posix())
    return out


# ---- `fk theme audit --layout`: which screens a person sees still print plain text (G15.49) -------------------------
#: every screen a person sees, as the argv after `python -m fieldkit.aliases` (fk). Each must reach layout.show.
SCREENS = (("fk",), ("fk", "help"), ("fk", "man", "inbox"), ("fk", "find", "inbox"), ("fk", "what", "inbox"),
           ("fk", "theme"), ("fk", "theme", "list"), ("fieldkit", "models", "menu"), ("fk", "inbox"),
           ("fk", "review", "--list"), ("fk", "master"), ("fk", "relapse"))

def _argv(screen):
    import sys
    mod = "fieldkit.aliases" if screen[0] == "fk" else "fieldkit.cli"
    return [sys.executable, "-m", mod, *screen[1:]]

PAGE_LINES, MAX_W, LONG_LIST = 30, 100, 12     # cookbook handbook / comfort protocol; the list limit is Zero's brief (not in them)
_HEADING = re.compile(r"^(?!NEXT:)[A-Z][A-Z0-9 ,'/()&.+-]{2,}(:.*)?$")
_KEYLINE = ("Next:", "Type:", "Keys:", "Press")
#: screens that are long by nature (a manual page, a full inbox): they are paged, so only the other rules apply
PAGED = {("fk", "man", "inbox"), ("fk", "inbox"), ("fieldkit", "models", "menu")}

def measure(text, name="screen", paged=False):
    """-> [finding]: what a person SEES in `text` (NO_COLOR, width 100, one page 30 lines) breaks. Rules, each with a mutation:
      too-long      the screen is over 30 lines and is not paged: a wall, group it
      wide-line     a line over 100 characters: wrap it with a hanging indent
      no-title      no title line (then a blank line) at the top
      no-sections   more than 12 lines of body with no capital-letter heading: a long list must be grouped
      no-gap        a heading with no blank line before it
      no-keybox     no last line saying what to type next (Next:/Type:), after a rule line"""
    lines = text.replace("\r\n", "\n").rstrip("\n").split("\n")      # a Windows pipe ends each line with CR LF
    out = []
    if len(lines) > PAGE_LINES and not paged:
        out.append(f"{name}: too-long: {len(lines)} lines on the first screen (limit {PAGE_LINES}): group or page it")
    wide = [n for n, ln in enumerate(lines, 1) if len(ln) > MAX_W]
    if wide:
        out.append(f"{name}: wide-line: {len(wide)} lines over {MAX_W} characters (first: line {wide[0]}): wrap with a hanging indent")
    if not lines or not lines[0].strip() or (len(lines) > 1 and lines[1].strip()):
        out.append(f"{name}: no-title: the screen must start with a title line, then a blank line")
    heads = [n for n, ln in enumerate(lines) if n and _HEADING.match(ln.strip()) and not ln.startswith(" ")]
    if sum(1 for ln in lines if ln.strip()) - 2 > LONG_LIST and not heads:
        out.append(f"{name}: no-sections: a list over {LONG_LIST} items with no headed sections")
    if any(lines[n - 1].strip() for n in heads):
        out.append(f"{name}: no-gap: a heading has no blank line before it")
    rules = [n for n, ln in enumerate(lines) if len(ln) >= 20 and set(ln.strip()) <= {"-", "="}]
    key = lines[rules[-1] + 1:] if rules else []
    if not key or not key[0].startswith(_KEYLINE) or any(not ln.strip() for ln in key):
        out.append(f"{name}: no-keybox: the screen must end with a rule line, then what to type next (Next: ...), nothing after")
    return out

def audit_layout(screens=SCREENS, runner=None):
    """-> [finding] for each screen that does not go through fieldkit/ui/layout.py (layout.show records its title in the
    file FK_LAYOUT_PROBE names) or whose RUN text breaks a rule of measure(): the audit reads what a person sees.
    `runner(argv, env)` is for the test and may return the screen text."""
    import os
    import tempfile
    from fieldkit import proc as fkproc
    out = []
    for screen in screens:
        name = " ".join(screen)
        with tempfile.TemporaryDirectory() as d:
            probe = os.path.join(d, "probe.txt")
            env = dict(os.environ, FK_LAYOUT_PROBE=probe, FK_LAYOUT_FORCE="1", NO_COLOR="1", PYTHONIOENCODING="utf-8",
                       FIELDKIT_BUDGET="off", COLUMNS=str(MAX_W), LINES=str(PAGE_LINES))
            if runner:
                text = runner(screen, env)
            else:
                r = fkproc.run(_argv(screen), env=env, stdin=-3, capture_output=True, timeout=120)
                text = (r.stdout or b"").decode("utf-8", "replace") if isinstance(r.stdout, bytes) else (r.stdout or "")
            if not os.path.exists(probe):
                out.append(f"plain screen: {name} does not go through fieldkit/ui/layout.py (use layout.show)")
            if isinstance(text, str):
                out += measure(text, name, paged=tuple(screen) in PAGED)
    return out
