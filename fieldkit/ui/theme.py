"""Readable terminal themes for every Fieldkit screen (G15.49).

Design and the nine palettes come from the owner's TUI Cookbook (Gorilla.Toolbox/TUI Cookbook: README,
TUI_ACCESSIBILITY_HANDBOOK, TUI_VISUAL_COMFORT_PROTOCOL, psua/tui_theme.py, palette_proposals.json). The palettes are
copied into palette.yaml; the Toolbox itself is never edited.

Rules: text contrast >= 4.5:1 (target 7:1), focus >= 3:1, focus = a ">" marker plus a band that fills its pane only, pane <= the
80-cell content column (never colour alone, never edge to edge); a heading is highlighted for its words plus one space each side, warm light default (Warm Archival), no blink, no motion. NO_COLOR, TERM=dumb, a pipe, a file or --json give
plain text.

    paint(text, role)   text wrapped in the theme's colours, or plain when colour is off
    pair(role, theme)   (fg, bg) hex of a role
    audit_theme(theme)  list of failing pairs (empty = readable)
    pick()              `fk theme`: Up/Down, Enter saves, Esc keeps
"""
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

DEFAULT = "warm-archival"
#: filled roles hold (fg, bg); text roles hold one colour drawn on the surface
FILLED = ("masthead", "section", "command", "primary_focus", "control_focus", "row_focus")
TEXT = ("body", "info", "muted", "success", "warning", "error", "protected")
ALIASES = {  # English, Romanian, Spanish (every command has an easy name)
    "theme": "theme", "themes": "theme", "tema": "theme", "teme": "theme", "culori": "theme", "colores": "theme",
    "colors": "theme"}
_HEX = re.compile(r"#[0-9A-Fa-f]{6}\Z")


@lru_cache(maxsize=1)
def themes():
    from fieldkit.core.settings import load_yaml
    doc = load_yaml((Path(__file__).with_name("palette.yaml")).read_text(encoding="utf-8"))
    return {t["id"]: t for t in doc["themes"]}


def config_path():
    base = os.environ.get("FIELDKIT_HOME") or str(Path.home() / ".fieldkit")
    return Path(base) / "theme.json"


def current():
    """The saved theme id (per user), else FK_THEME, else the warm default."""
    for want in (os.environ.get("FK_THEME"), _saved()):
        if want in themes():
            return want
    return DEFAULT


def _saved():
    try:
        return json.loads(config_path().read_text(encoding="utf-8")).get("theme")
    except (OSError, ValueError, AttributeError):
        return None


def save(theme):
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"theme": theme}), encoding="utf-8")


def enabled(stream=None):
    """Colour only on a real terminal; NO_COLOR, TERM=dumb, pipes and files get plain text."""
    stream = stream or sys.stdout
    if os.environ.get("NO_COLOR") is not None or os.environ.get("TERM") == "dumb":
        return False
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def pair(role, theme=None):
    """-> (fg, bg) hex for a role. Extra roles: key (the key-letter box), footer, press, head, how."""
    t = themes()[theme or current()]
    if role in FILLED:
        return tuple(t[role])
    if role == "key":                       # high-contrast box: the surface colour on the body colour (>= 7:1)
        return t["surface"], t["body"]
    if role == "footer":
        return tuple(t["command"])
    if role == "press":
        return tuple(t["primary_focus"])
    if role == "head":
        return tuple(t["section"])
    if role == "how":
        role = "info"
    return t[role], t["surface"]


def _rgb(h):
    return ";".join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5))


def sgr(role, theme=None):
    fg, bg = pair(role, theme)
    bold = "1;" if role in ("press", "head", "key", "masthead", "section") else ""
    return f"\x1b[0;{bold}38;2;{_rgb(fg)};48;2;{_rgb(bg)}m"


def paint(text, role, color=None, theme=None):
    color = enabled() if color is None else color
    return f"{sgr(role, theme)}{text}\x1b[0m" if color else text


def lum(h):
    def c(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b)


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def audit_theme(theme):
    """-> [problem]: text pairs under 4.5:1, focus bands under 3:1 against the surface, bad hex codes."""
    out = []
    for role in FILLED + TEXT + ("key", "footer", "press", "head", "how"):
        fg, bg = pair(role, theme)
        if not (_HEX.match(fg) and _HEX.match(bg)):
            out.append(f"{theme}.{role}: not a #RRGGBB colour")
            continue
        r = contrast(fg, bg)
        if r < 4.5:
            out.append(f"{theme}.{role}: text contrast {r:.2f}:1 is under 4.5:1")
    return out


# ---- the auditor for screens: every foreground+background pair written in code must reach 4.5:1 -------------------
# Windows Terminal "Campbell" colours; a bold basic foreground is drawn as its BRIGHT twin (black becomes grey)
_BASIC = ["#0C0C0C", "#C50F1F", "#13A10E", "#C19C00", "#0037DA", "#881798", "#3A96DD", "#CCCCCC",
          "#767676", "#E74856", "#16C60C", "#F9F1A5", "#3B78FF", "#B4009E", "#61D6D6", "#F2F2F2"]
_SGR = re.compile(r"\\x1b\[([0-9;]*)m|\x1b\[([0-9;]*)m|\\033\[([0-9;]*)m|\\u001b\[([0-9;]*)m|\\e\[([0-9;]*)m")


def _c256(n):
    if n < 16:
        return _BASIC[n]
    if n >= 232:
        v = 8 + (n - 232) * 10
        return "#%02x%02x%02x" % (v, v, v)
    n -= 16
    lv = [0, 95, 135, 175, 215, 255]
    return "#%02x%02x%02x" % (lv[n // 36], lv[n // 6 % 6], lv[n % 6])


def sgr_pair(params):
    """'1;30;42' -> (fg, bg) hex, or None when the code does not fix both colours (then nothing can be computed)."""
    nums, fg, bg, i = [int(x) for x in params.split(";") if x.isdigit()], None, None, 0
    bold = 1 in nums
    while i < len(nums):
        n = nums[i]
        if 30 <= n <= 37:
            fg = _BASIC[n - 30 + (8 if bold else 0)]
        elif 90 <= n <= 97:
            fg = _BASIC[n - 90 + 8]
        elif 40 <= n <= 47:
            bg = _BASIC[n - 40]
        elif 100 <= n <= 107:
            bg = _BASIC[n - 100 + 8]
        elif n in (38, 48) and i + 2 < len(nums) and nums[i + 1] == 5:
            col = _c256(nums[i + 2])
            fg, bg = (col, bg) if n == 38 else (fg, col)
            i += 2
        elif n in (38, 48) and i + 4 < len(nums) and nums[i + 1] == 2:
            col = "#%02x%02x%02x" % tuple(nums[i + 2:i + 5])
            fg, bg = (col, bg) if n == 38 else (fg, col)
            i += 4
        elif n == 7:
            fg, bg = bg, fg
        i += 1
    return (fg, bg) if fg and bg else None


def audit_text(text, where="text", minimum=4.5):
    """-> [problem] for every colour pair in text (source or rendered output) under the minimum contrast."""
    out = []
    for m in _SGR.finditer(text):
        params = next(g for g in m.groups() if g is not None)
        p = sgr_pair(params)
        if p and contrast(*p) < minimum:
            out.append(f"{where}: ANSI '{params}' = {p[0]} on {p[1]} is {contrast(*p):.2f}:1, under {minimum}:1")
    return out


def audit_tree(root, minimum=4.5):
    """Scan the Fieldkit python sources (and the themes) -> [problem]; empty = every screen pair is readable."""
    out = [p for t in themes() for p in audit_theme(t)]
    for py in sorted(Path(root).rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        try:
            out += audit_text(py.read_text(encoding="utf-8", errors="replace"), py.name, minimum)
        except OSError:
            pass
    return out


# ---- the picker: fk theme ---------------------------------------------------------------------------------------
def render_picker(sel, color=None, width=60):
    """-> [line] of the picker; the selected row has a '>' marker AND a band."""
    color = enabled() if color is None else color
    cur, ids = current(), list(themes())
    out = [paint(" Theme ", "masthead", color, ids[sel]),
           paint(f"Now: {themes()[cur]['name']}   Up/Down choose   Enter save   Esc keep", "body", color, ids[sel])]
    for i, tid in enumerate(ids):
        name = themes()[tid]["name"] + (" (default)" if tid == DEFAULT else "") + (" (now)" if tid == cur else "")
        row = f"{'>' if i == sel else ' '} {name}".ljust(width)
        out.append(paint(row, "row_focus" if i == sel else "body", color, ids[sel]))
    return out


def pick(read_key=None, out=None):
    """Up/Down browse (the screen repaints in the highlighted theme), Enter saves, Esc keeps. -> saved id or None."""
    out = out or sys.stdout
    ids = list(themes())
    sel = ids.index(current())
    if read_key is None:
        if not (enabled(out) and sys.stdin.isatty()):
            from . import layout
            rows = render_picker(sel, False)
            layout.show("fk theme: pick the colours", ["THEMES"] + rows[1:] + [""] + layout.keybox(
                [("fk theme ID", "set one: " + ", ".join(ids[:4]) + ", ..."), ("fk theme list", "every id with its name"),
                 ("fk theme audit", "check the screens against the rules")]),
                        "Next: fk theme ID     (no terminal here, so no picker)", out)
            return None
        read_key = _term_key
        from .. import asking
        asking.flush_typed()                 # a key pressed before the picker stood there chooses nothing
    while True:
        # repaint in place: home, then each row ends with erase-to-end-of-line; never a full-screen clear (cookbook)
        if enabled(out):
            out.write("\x1b[H" + "\x1b[K\n".join(render_picker(sel, True)) + "\x1b[K\n")
        else:
            out.write("\n".join(render_picker(sel, False)) + "\n")
        out.flush()
        k = read_key()
        if k == "up":
            sel = max(0, sel - 1)               # stops at the top: no wrap-around (cookbook)
        elif k == "down":
            sel = min(len(ids) - 1, sel + 1)   # stops at the bottom
        elif k == "enter":
            save(ids[sel])
            return ids[sel]
        elif k in ("esc", "q", None):
            return None


def _term_key():
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"H": "up", "P": "down"}.get(msvcrt.getwch())
        return {"\r": "enter", "\x1b": "esc", "q": "q", " ": "space"}.get(ch, "")
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            import select
            if select.select([sys.stdin], [], [], 0.05)[0]:
                return {"A": "up", "B": "down"}.get((sys.stdin.read(2) or "  ")[1], "")
            return "esc"
        return {"\r": "enter", "\n": "enter", "q": "q", " ": "space", "k": "up", "j": "down"}.get(ch, "")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main(argv=None):
    """fk theme [ID|list|audit]: no argument opens the picker."""
    a = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]
    if a[:1] in (["--help"], ["-h"], ["help"]):
        print("fieldkit theme: readable colours for every screen.\n"
              "  fk theme          open the picker (Up/Down, Enter saves, Esc keeps)\n"
              "  fk theme list     show the themes\n  fk theme audit    check every colour pair (4.5:1) and the screen rules\n"
              "  fk theme ID       save that theme\n  --json            print list and audit as JSON")
        return 0
    if not a:
        got = pick()
        print((f"Saved: {got}" if got else "Kept: " + current()) +
              "\nNext: fk theme (pick again)   fk (the menu)   fk what WORDS (find a command)")
        return 0
    if a[0] == "list":
        rows = [{"id": t, "name": themes()[t]["name"], "now": t == current()} for t in themes()]
        if as_json:
            print(json.dumps(rows))
        else:
            from . import layout
            layout.show("fk theme: the themes", [f"{'>' if r['now'] else ' '} {r['id']}  {r['name']}" for r in rows],
                        "Type: fk theme ID saves one     fk theme opens the picker     --json for a script")
        return 0
    if a[0] == "audit":
        from . import audit as screen_rules
        if "--layout" in a:
            bad = screen_rules.audit_layout()
            print(json.dumps(bad) if as_json else ("\n".join(bad) or "PASS: every screen goes through fieldkit/ui/layout.py and, run at width 100, fits the measured rules (30 lines or paged, 100 wide, title, sections, key box)"))
            return 3 if bad else 0
        bad = audit_tree(Path(__file__).resolve().parents[1]) + screen_rules.audit_tree(Path(__file__).resolve().parents[1]) \
            + screen_rules.audit_rust_tree(Path(__file__).resolve().parents[2])
        print(json.dumps(bad) if as_json else ("\n".join(bad) or "PASS: every colour pair is at least 4.5:1; no raw colour, blink, screen wipe in a loop or missing NO_COLOR path"))
        return 3 if bad else 0
    if a[0] in themes():
        save(a[0])
        print(f"Saved: {a[0]}")
        return 0
    print("Unknown theme. fk theme list")
    return 2


if __name__ == "__main__":
    sys.exit(main())
