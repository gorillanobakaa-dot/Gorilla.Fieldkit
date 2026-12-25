# Version: 1.0.0 · updated 26-12-22
"""fk space: the text screen of gorilla-size (G17.37): biggest folders and files, find by name, space by type,
empty leftovers, and recycle with the exact list shown and a yes asked first. Every choice is a plain command
(`fk space biggest|files|find NAME|types|empty|recycle`), so a pipe, a job or a model gets the same words.
No network, no model; reads with the size program, acts only through `fieldkit size recycle` (verified, undoable)."""
from fieldkit import asking
import json
from fieldkit import proc as fkproc
import sys
from pathlib import Path


from fieldkit.core import uilang
from fieldkit.ui import layout, theme
from fieldkit.core.settings import load_yaml

WORDS = Path(__file__).with_name("size_screen_words.yaml")
YES = {"y", "yes", "s", "si", "sì", "sim", "d", "da"}
MENU = (("biggest", "biggest_folders"), ("files", "biggest_files"), ("find", "find_name"),
        ("types", "by_type"), ("empty", "leftovers"), ("recycle", "recycle"))


def words(lang=None):
    table = load_yaml(WORDS.read_text(encoding="utf-8"))
    return {**table["en"], **table.get(lang or uilang.pick(), {})}


def _size(args):
    return fkproc.run([sys.executable, "-m", "fieldkit", "size", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


class SizeError(Exception):
    """The size program refused or failed: its own words and exit code are shown, never hidden."""
    def __init__(self, result):
        self.code = result.returncode or 1
        self.text = (result.stderr or result.stdout or "").strip()
        try:                                        # the size program's --json error carries its plain sentence
            self.text = json.loads(result.stdout)["error"]
        except (ValueError, KeyError, TypeError):
            pass


def _fail(e):
    print(e.text, file=sys.stderr)
    return e.code


def _biggest_files(root, n=15):
    """-> [(bytes, path)] the biggest files under root, biggest first."""
    r = _size(["find", "--json", "--type", "f", "--sort", "size", "-n", str(n), root])
    if r.returncode != 0:
        raise SizeError(r)
    try:
        found = json.loads(r.stdout)["roots"][0]["found"]
    except (ValueError, KeyError, IndexError):
        return []
    return [(f["bytes"], f["path"]) for f in found]


def _human(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def run_plain(verb, args, w, root="."):
    """One choice as a plain command. -> exit code."""
    if verb == "biggest":
        cmd = [root]
    elif verb == "files":
        try:
            rows = _biggest_files(root)
        except SizeError as e:
            return _fail(e)
        print("\n".join(f"{_human(b):>10}  {p}" for b, p in rows) or w["nothing"])
        return 0
    elif verb == "find":
        cmd = ["find", "--name", f"*{args[0]}*", "-i", "-n", "30", root] if args else None
        if cmd is None:
            print(w["hint_plain"])
            return 2
    elif verb == "types":
        cmd = ["types", root]
    elif verb == "empty":
        cmd = ["empty", root]
    elif verb == "recycle":
        try:
            rows = _biggest_files(root)
        except SizeError as e:
            return _fail(e)
        print(w["biggest_files"] + ":")
        print("\n".join(f"{_human(b):>10}  {p}" for b, p in rows) or w["nothing"])
        print("fk size recycle PATH ...")
        return 0
    else:
        print(w["hint_plain"])
        return 2
    r = _size(cmd)
    if r.returncode != 0:
        return _fail(SizeError(r))
    print((r.stdout or "").rstrip() or w["nothing"])
    return 0


def _paint(text, role, color):
    return theme.paint(text, role, color) if color else text


def _draw(title, rows, hint, focus, marks, color):
    out = [_paint(title, "masthead", color), ""]
    for i, text in enumerate(rows):
        box = "" if marks is None else ("[x] " if i in marks else "[ ] ")
        line = f"{'>' if i == focus else ' '} {box}{text}"
        out.append(layout.band(line, 80, "row_focus", color) if i == focus else _paint(line[:80], "body", color))
    out += ["", _paint(hint, "command", color)]
    sys.stdout.write("\x1b[H" + "".join(l + "\x1b[K\n" for l in out) + "\x1b[J" if color else "\n".join(out) + "\n")
    sys.stdout.flush()


def choose(title, rows, hint, multi=False, read_key=None, color=None):
    """Arrow keys move (they stop at the ends), Space marks, Enter accepts, Esc or Q leaves. -> index, set of marks, or None."""
    read_key = read_key or theme._term_key
    color = theme.enabled() if color is None else color
    focus, marks = 0, set()
    while True:
        _draw(title, rows, hint, focus, marks if multi else None, color)
        k = read_key()
        if k == "up":
            focus = max(0, focus - 1)
        elif k == "down":
            focus = min(len(rows) - 1, focus + 1)
        elif k == "space" and multi:
            marks ^= {focus}
        elif k == "enter":
            return marks if multi else focus
        elif k in ("esc", "q", None):
            return None


def _wait(w, read=asking.read):
    try:
        read(w["press"])
    except (EOFError, KeyboardInterrupt):
        pass


def recycle_screen(root, w, read=asking.read, read_key=None):
    try:
        rows = _biggest_files(root)
    except SizeError as e:
        return _fail(e)
    if not rows:
        print(w["nothing"])
        return 0
    marks = choose(w["recycle"], [f"{_human(b):>10}  {p}" for b, p in rows], w["hint_list"], True, read_key)
    if not marks:
        print(w["none_marked"])
        return 0
    paths = [rows[i][1] for i in sorted(marks)]
    try:
        sure = asking.yes(w["sure"], [w["will_send"], *["  " + p for p in paths]], words=YES, ask=read)
    except KeyboardInterrupt:
        sure = False
    if not sure:
        print(w["not_sent"])
        return 0
    r = _size(["recycle", *paths])
    print((r.stdout or "").rstrip())
    if r.returncode != 0:
        print((r.stderr or "").rstrip(), file=sys.stderr)
        print(w["failed"], file=sys.stderr)
        return r.returncode
    print(w["sent"])
    return 0


def interactive(root, w, read_key=None):
    while True:
        pick = choose(w["title"] + "\n" + w["pick"], [w[k] for _, k in MENU], w["hint_menu"], False, read_key)
        if pick is None:
            return 0
        verb = MENU[pick][0]
        if verb == "recycle":
            recycle_screen(root, w, read_key=read_key)
        elif verb == "find":
            try:
                part = asking.read(w["ask_name"]).strip()
            except (EOFError, KeyboardInterrupt):
                part = ""
            if part:
                run_plain("find", [part], w, root)
        else:
            run_plain(verb, [], w, root)
        _wait(w)


def main(argv):
    """fk space [biggest|files|find NAME|types|empty|recycle] [--path DIR]. No word: the screen at a terminal."""
    w = words()
    args = list(argv)
    if "-h" in args or "--help" in args:
        print(main.__doc__)
        print("\n".join(f"fk space {v:<9} {w[k]}" for v, k in MENU))
        return 0
    root = "."
    if "--path" in args:
        i = args.index("--path")
        root = args[i + 1] if i + 1 < len(args) else "."
        del args[i:i + 2]
    if args and args[0] != "screen":
        return run_plain(args[0], args[1:], w, root)
    if theme.enabled() and sys.stdin.isatty():
        return interactive(root, w)
    layout.show(w["title"], [w[k] for _, k in MENU] + ["", *layout.keybox(
        [("fk space " + v, w[k]) for v, k in MENU])], w["hint_plain"])
    return 0
