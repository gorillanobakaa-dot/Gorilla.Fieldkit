"""fieldkit firefox oneshot (G9.3): the one-shot source patches of the Firefox harness as one tool.

Each one-shot script did the same job with other values: open a file of the Gorilla Firefox tree, replace a text (or a
regular expression) with another, write it back. `capture` reads the scripts without running them (ast) and writes
each one's values as data; the tool then previews, applies, undoes and verifies any of them from the data alone.
A script that does more than replace values (slices, moves blocks, loops over files, runs programs) is kept as
`op: run` and runs its own file, as before: nothing is dropped (zero-loss capture).

The values are the owner's private Firefox source, so the data lives in local/ (git-ignored), never in the repository:
local/firefox/oneshot.yaml. Paths are stored relative to `firefox.root` of fieldkit.local.json.
"""
import ast
import hashlib
import json
import re
from pathlib import Path

from ..core import settings

DATA = Path("local") / "firefox" / "oneshot.yaml"
ID_PREFIXES = ("tb-firefox-working-scripts-one-shot-patches-", "firefox-working-scripts/one-shot-patches-")


# -- capture: read a script's values without running it ---------------------------------------------------------------

class _Unsupported(Exception):
    pass


def _const(node, env):
    """A string or number the script spells out (constants, names bound to them, +, chr(N), f-strings of constants)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int)):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return tuple(_const(e, env) for e in node.elts)
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _const(node.left, env), _const(node.right, env)
        if type(a) is type(b):
            return a + b
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        a = _const(node.left, env)
        r = node.right
        vals = tuple(_const(e, env) for e in r.elts) if isinstance(r, ast.Tuple) else (_const(r, env),)
        if isinstance(a, str):
            return a % vals
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "chr"
            and len(node.args) == 1 and not node.keywords):
        return chr(_const(node.args[0], env))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and not node.keywords
            and node.func.attr in ("lstrip", "rstrip", "strip", "replace", "upper", "lower")):
        base = _const(node.func.value, env)
        if isinstance(base, str):
            return getattr(base, node.func.attr)(*[_const(a, env) for a in node.args])
    if (isinstance(node, ast.Call) and _call_name(node) in ("Path", "pathlib.Path") and len(node.args) == 1
            and not node.keywords):
        return str(_const(node.args[0], env))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        a, b = _const(node.left, env), _const(node.right, env)
        if isinstance(a, str) and isinstance(b, str):
            return a.rstrip("/\\") + "/" + b
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                out.append(str(v.value))
            elif isinstance(v, ast.FormattedValue) and v.format_spec is None and v.conversion == -1:
                out.append(str(_const(v.value, env)))
            else:
                raise _Unsupported("an f-string with formatting")
        return "".join(out)
    raise _Unsupported(f"a value that is not spelled out (line {getattr(node, 'lineno', '?')})")


def _call_name(node):
    """'io.open', 'open', 're.sub', 'Path', 'print' ... for a call node, else ''."""
    f = node.func if isinstance(node, ast.Call) else None
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        base = f.value
        if isinstance(base, ast.Name):
            return f"{base.id}.{f.attr}"
        return f".{f.attr}"
    return ""


def _read_target(node, env):
    """io.open(P, ...).read() / open(P).read() / Path(P).read_text(...) -> P, else None."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    inner = node.func.value
    if node.func.attr == "read" and isinstance(inner, ast.Call) and _call_name(inner) in ("io.open", "open"):
        mode = _const(inner.args[1], env) if len(inner.args) > 1 else "r"
        if "r" in mode or mode == "":
            return _const(inner.args[0], env)
    if node.func.attr == "read_text" and isinstance(inner, ast.Call) and _call_name(inner) in ("Path", "pathlib.Path"):
        return _const(inner.args[0], env)
    return None


def _write_target(node, env):
    """io.open(P, 'w', ...).write(V) / Path(P).write_text(V) -> (P, V name), else None."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or len(node.args) != 1:
        return None
    inner = node.func.value
    arg = node.args[0]
    if not isinstance(arg, ast.Name):
        return None
    if node.func.attr == "write" and isinstance(inner, ast.Call) and _call_name(inner) in ("io.open", "open"):
        if len(inner.args) > 1 and "w" in str(_const(inner.args[1], env)):
            return _const(inner.args[0], env), arg.id
    if node.func.attr == "write_text" and isinstance(inner, ast.Call) and _call_name(inner) in ("Path", "pathlib.Path"):
        return _const(inner.args[0], env), arg.id
    return None


def _kw(node, name, env, default=0):
    for k in node.keywords:
        if k.arg == name:
            return _const(k.value, env)
    return default


class _Capture:
    def __init__(self):
        self.env, self.files, self.edits, self.written, self.marks = {}, {}, [], set(), []
        self.pos = {}                                           # name -> (anchor text, after the anchor?)

    def block(self, body):
        for st in body:
            self.stmt(st)

    def stmt(self, st):
        if isinstance(st, (ast.Import, ast.ImportFrom, ast.Assert, ast.Pass)):
            return
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
            return                                              # a docstring
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
            name = _call_name(st.value)
            if name in ("print", "sys.stdout.write"):
                return
            w = _write_target(st.value, self.env)
            if w and w[1] in self.files:
                if w[0] != self.files[w[1]]:
                    raise _Unsupported("writes a file other than the one it read")
                self.written.add(w[1])
                return
            raise _Unsupported(f"calls {name or 'something'} (line {st.lineno})")
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            return self.assign(st.targets[0].id, st.value, st.lineno)
        if isinstance(st, ast.If):
            return self.if_(st)
        if isinstance(st, ast.For) and not st.orelse:
            seq = _const(st.iter, self.env)
            if isinstance(seq, tuple):
                for item in seq:
                    self.bind(st.target, item)
                    self.block(st.body)
                return
        raise _Unsupported(f"{type(st).__name__.lower()} at line {st.lineno}")

    def bind(self, target, value):
        if isinstance(target, ast.Name):
            self.env[target.id] = value
        elif isinstance(target, ast.Tuple) and isinstance(value, tuple) and len(value) == len(target.elts):
            for t, v in zip(target.elts, value):
                self.bind(t, v)
        else:
            raise _Unsupported("a loop it cannot unroll")

    def if_(self, st):
        t = st.test
        only_print = all(isinstance(s, ast.Expr) and _call_name(s.value) in ("print", "sys.exit") for s in st.orelse)
        if (isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], (ast.In, ast.NotIn))
                and isinstance(t.comparators[0], ast.Name) and t.comparators[0].id in self.files):
            body_stops = all(isinstance(s, (ast.Expr, ast.Raise)) and
                             (isinstance(s, ast.Raise) or _call_name(s.value) in ("print", "sys.exit"))
                             for s in st.body)
            mark = _const(t.left, self.env)
            if isinstance(t.ops[0], ast.In) and body_stops and not st.orelse:
                self.marks.append(mark)                         # `if MARK in s: stop` - already patched
                return
            if isinstance(t.ops[0], ast.In) and only_print:
                return self.block(st.body)
            if isinstance(t.ops[0], ast.NotIn) and body_stops:
                return self.block(st.orelse)                    # `if X not in s: stop` is an assert
            if isinstance(t.ops[0], ast.NotIn) and only_print:
                self.marks.append(mark)                         # `if MARK not in s: patch` - patched once
                return self.block(st.body)
        raise _Unsupported(f"a condition at line {st.lineno}")

    def assign(self, name, value, line):
        path = _read_target(value, self.env)
        if path is not None:
            self.files[name] = str(path)
            return
        if isinstance(value, ast.Call):
            fn = value.func
            if (isinstance(fn, ast.Attribute) and fn.attr == "replace" and isinstance(fn.value, ast.Name)
                    and fn.value.id in self.files and fn.value.id == name):
                old, new = _const(value.args[0], self.env), _const(value.args[1], self.env)
                count = _const(value.args[2], self.env) if len(value.args) > 2 else 0
                self.edits.append({"op": "replace", "file": self.files[name], "old": old, "new": new, "count": count})
                return
            if (_call_name(value) == "re.sub" and len(value.args) >= 3 and isinstance(value.args[2], ast.Name)
                    and value.args[2].id == name and name in self.files):
                pat, repl = _const(value.args[0], self.env), _const(value.args[1], self.env)
                count = _const(value.args[3], self.env) if len(value.args) > 3 else _kw(value, "count", self.env)
                flags = _kw(value, "flags", self.env, 0)
                self.edits.append({"op": "regex", "file": self.files[name], "pattern": pat, "repl": repl,
                                   "count": count, "flags": flags})
                return
        at = self._index(value)
        if at is not None:
            self.pos[name] = at
            return
        if name in self.files:
            span = self._span(name, value)
            if span is not None:
                self.edits.append(dict(span, op="span", file=self.files[name]))
                return
            raise _Unsupported(f"changes the text another way at line {line}")
        self.env[name] = _const(value, self.env)


def _index_call(node, files):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("index", "find")
            and isinstance(node.func.value, ast.Name) and node.func.value.id in files and len(node.args) == 1):
        return node.args[0]
    return None


def _cap_index(self, node):
    """s.index(A) -> (A, False); s.index(A) + len(A) -> (A, True); else None."""
    arg = _index_call(node, self.files)
    if arg is not None:
        return (_const(arg, self.env), False)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        arg = _index_call(node.left, self.files)
        r = node.right
        if (arg is not None and isinstance(r, ast.Call) and _call_name(r) == "len" and len(r.args) == 1):
            a = _const(arg, self.env)
            if _const(r.args[0], self.env) == a:
                return (a, True)
    return None


def _cap_span(self, name, node):
    """s[:i] + NEW + s[j:]  ->  {start, start_after, end, end_after, new}; s[:i] + NEW + s[i:] inserts."""
    parts = []

    def flat(n):
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            flat(n.left)
            flat(n.right)
        else:
            parts.append(n)
    flat(node)
    if len(parts) < 3:
        return None
    head, tail, mid = parts[0], parts[-1], parts[1:-1]

    def cut(n, lower):
        if not (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == name
                and isinstance(n.slice, ast.Slice) and n.slice.step is None):
            return None
        bound = n.slice.upper if lower else n.slice.lower
        other = n.slice.lower if lower else n.slice.upper
        if other is not None or not isinstance(bound, ast.Name) or bound.id not in self.pos:
            return None
        return self.pos[bound.id]
    a, b = cut(head, True), cut(tail, False)
    if a is None or b is None:
        return None
    new = "".join(str(_const(m, self.env)) for m in mid)
    return {"start": a[0], "start_after": a[1], "end": b[0], "end_after": b[1], "new": new}


_Capture._index = _cap_index
_Capture._span = _cap_span


def extract(source):
    """A script's source -> {"edits": [...], "why": ""} when it only replaces values, else {"edits": None, "why": W}."""
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return {"edits": None, "why": f"does not parse: {e.msg}"}
    cap = _Capture()
    try:
        cap.block(tree.body)
    except (_Unsupported, IndexError, TypeError, ValueError) as e:
        return {"edits": None, "why": str(e) or type(e).__name__}
    if not cap.edits:
        return {"edits": None, "why": "changes no text by replacing values"}
    if set(cap.files) - cap.written:
        return {"edits": None, "why": "reads a file it never writes back"}
    return {"edits": cap.edits, "why": "", "marks": cap.marks}


def card_id(scripts_root, path):
    """The toolbox card id of a one-shot script (tb-firefox-working-scripts-one-shot-patches-<date>-<name>)."""
    rel = Path(path).relative_to(scripts_root).with_suffix("")
    slug = re.sub(r"[^a-z0-9]+", "-", rel.as_posix().lower()).strip("-")
    return "tb-firefox-working-scripts-" + slug


def relative(path, root):
    """An absolute path the script spelled out, relative to firefox.root when it lies inside it."""
    p = str(path).replace("\\", "/")
    r = str(root or "").replace("\\", "/").rstrip("/")
    if r and p.lower().startswith(r.lower() + "/"):
        return p[len(r) + 1:]
    m = re.search(r"/Gorilla\.firefox/(.+)$", p, re.I)
    return m.group(1) if m else p


def capture(scripts_root, root=None):
    """Every one-shot script under `scripts_root` -> the data file's content (ids -> op, edits or file)."""
    scripts_root = Path(scripts_root)
    root = root if root is not None else firefox_root()
    ids = {}
    for f in sorted(scripts_root.rglob("one-shot-patches-*/*.py")):
        src = f.read_text(encoding="utf-8", errors="replace")
        got = extract(src)
        entry = {"file": f.relative_to(scripts_root).as_posix(),
                 "sha256": hashlib.sha256(src.encode("utf-8", "replace")).hexdigest()}
        if got["edits"] is None:
            entry.update(op="run", why=got["why"])
        else:
            edits = [dict(e, file=relative(e["file"], root)) for e in got["edits"]]
            entry.update(op="edit", edits=edits)
            if got.get("marks"):
                entry["marks"] = list(got["marks"])
        ids[card_id(scripts_root, f)] = entry
    return {"source": "firefox-working-scripts one-shot patches (captured by fieldkit firefox oneshot capture)",
            "ids": ids}


# -- the data and the four operations ---------------------------------------------------------------------------------

def firefox_root():
    return (settings.local_settings().get("firefox") or {}).get("root") or ""


def data_path():
    return settings.state_root() / DATA


def load(path=None):
    """The captured data; with no data file yet, captured now (in memory) from the scripts when they are here."""
    p = Path(path) if path else data_path()
    if p.is_file():
        return settings.read_file(p) or {"ids": {}}
    if not path and scripts_root().is_dir():
        return capture(scripts_root())
    return {"ids": {}}


def overlay(cards):
    """An old one-shot card (private, on the computer that has the scripts) starts the tool instead of its script.
    Its id, title and path stay; one that only replaces values also previews, undoes and verifies."""
    data = None
    out = []
    for card in cards:
        cid = str(card.get("id", ""))
        if cid.startswith(ID_PREFIXES[0]):
            data = load() if data is None else data
            start = ["python", "-m", "fieldkit", "firefox", "oneshot", cid]
            card = dict(card, entry=start)
            if ((data.get("ids") or {}).get(cid) or {}).get("op") == "edit":
                card["modes"] = {m: start + [f"--{m}"] for m in ("preview", "undo", "verify")}
        out.append(card)
    return out


def resolve(ident, data):
    """An old card id (either form) or its short name -> (card id, entry)."""
    ids = data.get("ids") or {}
    if ident in ids:
        return ident, ids[ident]
    for pre in ID_PREFIXES:
        if ident.startswith(pre):
            key = "tb-firefox-working-scripts-one-shot-patches-" + ident[len(pre):].replace("/", "-").replace(
                "_", "-").removesuffix(".py")
            if key in ids:
                return key, ids[key]
    hits = [k for k in ids if k.endswith("-" + ident.replace("_", "-"))]
    return (hits[0], ids[hits[0]]) if len(hits) == 1 else (None, None)


def _flags(e):
    return int(e.get("flags") or 0)


def state(edit, text):
    """pending (the old text is there), applied (the new text is there, the old one is not), or missing."""
    if edit["op"] == "replace":
        has_old, has_new = edit["old"] in text, bool(edit["new"]) and edit["new"] in text
        if edit["old"] and edit["old"] in edit["new"] and not has_new:
            # an insertion next to an anchor: a later insertion at the same anchor may sit between the two
            added = edit["new"].replace(edit["old"], "", 1).strip()
            has_new = bool(added) and added in text
        if has_old and not (has_new and edit["old"] in edit["new"]):
            return "pending"
        return "applied" if has_new or (not edit["new"] and not has_old) else "missing"
    if edit["op"] == "span":
        if edit["new"] and edit["new"] in text:
            return "applied"
        return "pending" if _span_at(edit, text) else "missing"
    rx = re.compile(edit["pattern"], _flags(edit))
    if not rx.search(text):
        return "missing"
    after = rx.sub(edit["repl"], text, count=edit.get("count") or 0)
    return "applied" if after == text else "pending"


def _span_at(edit, text):
    """(begin, end) of the text a span edit replaces, or None when an anchor is not there."""
    i = text.find(edit["start"])
    if i < 0:
        return None
    i += len(edit["start"]) if edit.get("start_after") else 0
    j = text.find(edit["end"], i)
    if j < 0:
        return None
    return i, j + (len(edit["end"]) if edit.get("end_after") else 0)


def change(edit, text):
    if edit["op"] == "span":
        i, j = _span_at(edit, text)
        return text[:i] + edit["new"] + text[j:]
    if edit["op"] == "replace":
        return text.replace(edit["old"], edit["new"], edit.get("count") or -1)
    return re.compile(edit["pattern"], _flags(edit)).sub(edit["repl"], text, count=edit.get("count") or 0)


def unchange(edit, text):
    """The reverse of a replace edit; a regex edit has no exact reverse (undo uses the journal)."""
    if edit["op"] == "replace" and edit["new"]:
        return text.replace(edit["new"], edit["old"], edit.get("count") or -1)
    return None


def _read(p):
    with open(p, encoding="utf-8", newline="") as f:
        return f.read()


def _write(p, text):
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def journal_path(cid):
    return settings.state_root() / "state" / "firefox-oneshot" / f"{cid}.json"


def run(cid, entry, mode, root):
    """preview | apply | undo | verify one entry -> (exit code, report dict)."""
    rows, files = [], {}
    for e in entry["edits"]:
        p = Path(root) / e["file"]
        if p not in files:
            files[p] = _read(p) if p.is_file() else None
        text = files[p]
        rows.append({"file": e["file"], "op": e["op"], "state": "no-file" if text is None else state(e, text)})
    report = {"id": cid, "mode": mode, "edits": rows}
    if mode in ("preview", "verify"):
        if mode == "verify":
            return (0 if all(r["state"] == "applied" for r in rows) else 3), report
        return 0, report
    if any(r["state"] in ("no-file", "missing") for r in rows):
        report["refused"] = "a file or a text the edit needs is not there; nothing changed"
        return 3, report
    jp = journal_path(cid)
    if mode == "apply":
        before = {str(p): t for p, t in files.items()}
        new = dict(files)
        for e in entry["edits"]:
            p = Path(root) / e["file"]
            if state(e, new[p]) == "pending":
                new[p] = change(e, new[p])
        changed = [p for p in new if new[p] != files[p]]
        if changed:
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(json.dumps({"before": before}, ensure_ascii=False), encoding="utf-8")
            for p in changed:
                _write(p, new[p])
        report["changed"] = [str(p) for p in changed]
        return 0, report
    # undo: the journal of the last apply when there is one, else the exact reverse of each replace
    if jp.is_file():
        before = json.loads(jp.read_text(encoding="utf-8"))["before"]
        for p, t in before.items():
            _write(p, t)
        jp.unlink()
        report["restored"] = sorted(before)
        return 0, report
    new = dict(files)
    for e in reversed(entry["edits"]):
        p = Path(root) / e["file"]
        back = unchange(e, new[p])
        if back is None:
            report["refused"] = "a regular-expression edit has no exact reverse and there is no journal"
            return 3, report
        new[p] = back
    changed = [p for p in new if new[p] != files[p]]
    for p in changed:
        _write(p, new[p])
    report["restored"] = [str(p) for p in changed]
    return 0, report


# -- the command ------------------------------------------------------------------------------------------------------

def _script_argv(entry, scripts_root):
    import sys
    return [sys.executable, str(Path(scripts_root) / entry["file"])]


def scripts_root():
    """toolbox/firefox-working-scripts of the main checkout (git-ignored, on the computer that has the scripts)."""
    return settings.state_root() / "toolbox" / "firefox-working-scripts"


def main(argv=None, prog="fieldkit firefox oneshot"):
    import argparse
    import subprocess
    import sys
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("what", help="list, show ID, capture [DIR], or an old card id / script name")
    ap.add_argument("id", nargs="?", help="show: the id; capture: the scripts folder")
    g = ap.add_mutually_exclusive_group()
    for m in ("preview", "apply", "undo", "verify"):
        g.add_argument(f"--{m}", action="store_true")
    ap.add_argument("--data", help="the data file (default local/firefox/oneshot.yaml of the main checkout)")
    ap.add_argument("--root", help="the Gorilla Firefox tree (default firefox.root of fieldkit.local.json)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    out = lambda d: print(json.dumps(d, indent=1, ensure_ascii=False, default=str))  # noqa: E731
    root = a.root or firefox_root()

    if a.what == "capture":
        src = Path(a.id) if a.id else scripts_root()
        if not src.is_dir():
            print(f"no scripts folder at {src}\nNEXT: {prog} capture DIR")
            return 1
        data = capture(src, root)
        dest = Path(a.data) if a.data else data_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        import yaml
        dest.write_text("# fieldkit firefox oneshot data (G9.3): private values, never published.\n"
                        + yaml.safe_dump(data, sort_keys=True, allow_unicode=True, width=120), encoding="utf-8")
        n = data["ids"]
        edit = sum(1 for e in n.values() if e["op"] == "edit")
        if a.json:
            out({"data": str(dest), "ids": len(n), "edit": edit, "run": len(n) - edit})
        else:
            print(f"captured {len(n)} one-shot script(s): {edit} as data, {len(n) - edit} run as they are -> {dest}")
            print(f"NEXT: {prog} list")
        return 0

    data = load(a.data)
    ids = data.get("ids") or {}
    if a.what == "list":
        rows = [{"id": k, "op": v["op"], "file": v["file"], "edits": len(v.get("edits") or []),
                 "why": v.get("why", "")} for k, v in sorted(ids.items())]
        if a.json:
            out(rows)
        else:
            for r in rows:
                print(f"  {r['op']:4} {r['id']}" + (f"  ({r['edits']} edit(s))" if r["op"] == "edit"
                                                     else f"  ({r['why']})"))
            print(f"{len(rows)} id(s)\nNEXT: " + (f"{prog} ID --verify" if rows else f"{prog} capture"))
        return 0
    if a.what == "show":
        cid, entry = resolve(a.id or "", data)
        if not entry:
            print(f"unknown id: {a.id}\nNEXT: {prog} list")
            return 2
        out(dict(entry, id=cid))
        return 0

    cid, entry = resolve(a.what, data)
    if not entry:
        print(f"unknown id: {a.what}" + ("" if ids else " (no data yet)") + f"\nNEXT: {prog} "
              + ("list" if ids else "capture"))
        return 2
    mode = next((m for m in ("preview", "apply", "undo", "verify") if getattr(a, m)), None)
    if entry["op"] == "run":
        if mode in ("preview", "undo", "verify"):
            print(f"{cid} runs its own script ({entry.get('why')}); it has no {mode} of its own\n"
                  f"NEXT: read {entry['file']} before running {prog} {cid}")
            return 3
        return subprocess.call(_script_argv(entry, scripts_root()))
    if not root or not Path(root).is_dir():
        print(f"no Gorilla Firefox tree (firefox.root in fieldkit.local.json, or --root)\nNEXT: {prog} {cid} --root DIR")
        return 1
    rc, rep = run(cid, entry, mode or "preview", root)
    if a.json:
        out(rep)
    else:
        for r in rep["edits"]:
            print(f"  {r['state']:8} {r['op']:7} {r['file']}")
        for k in ("refused", "changed", "restored"):
            if rep.get(k):
                print(f"  {k}: {rep[k]}")
        nxt = {"preview": "--apply", "apply": "--verify", "undo": "--verify", "verify": "--preview"}[rep["mode"]]
        print(f"{cid}: {rep['mode']} -> exit {rc}\nNEXT: {prog} {cid} {nxt}")
    return rc
