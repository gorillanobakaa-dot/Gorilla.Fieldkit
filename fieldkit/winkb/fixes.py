"""Fix recipes: preview, apply, undo and verify one documented Windows setting. Standard library plus the recipe file.

The state of an op before apply is written to a backup file first; undo puts exactly that back (a value that was not
there is removed again). A second apply keeps the first backup, so undo always reaches the original state.
A change that does not verify is rolled back at once. Reading and writing go through a backend, so the engine is
tested on every system; the real one is Windows only.
"""
import ctypes
import json
import os
import re
import sys
from pathlib import Path


from .. import proc
from ..core import heldfile
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
HIVES = ("HKLM", "HKCU")
TYPES = {"dword": int, "string": str}
STARTS = ("auto", "delayed-auto", "demand", "disabled")


def load():
    return load_yaml((HERE / "fixes.yaml").read_text(encoding="utf-8"))["fixes"]


def check(fixes):
    """The schema. -> a list of problems (empty = fine)."""
    bad, seen = [], set()
    for f in fixes:
        fid = f.get("id") or "?"
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", fid) or fid in seen:
            bad.append(f"{fid}: id must be unique, lower case, words joined by '-'")
        seen.add(fid)
        extra = set(f) - {"id", "title", "words", "article", "note", "ops"}
        if extra:
            bad.append(f"{fid}: unknown fields {sorted(extra)}")
        if not f.get("title") or not f.get("words") or not f.get("ops"):
            bad.append(f"{fid}: title, words and ops are required")
        if not str(f.get("article", "")).startswith("https://learn.microsoft.com/"):
            bad.append(f"{fid}: article must be a learn.microsoft.com address")
        for op in f.get("ops") or []:
            kind, spec = next(iter(op.items())) if isinstance(op, dict) and len(op) == 1 else (None, None)
            if kind == "registry":
                if set(spec) != {"key", "name", "type", "value"}:
                    bad.append(f"{fid}: a registry op has key, name, type, value")
                elif spec["key"].split("\\")[0] not in HIVES or "\\" not in spec["key"]:
                    bad.append(f"{fid}: key must start with HKLM\\ or HKCU\\")
                elif spec["type"] not in TYPES or type(spec["value"]) is not TYPES[spec["type"]]:
                    bad.append(f"{fid}: value does not match type {spec.get('type')!r}")
            elif kind == "service":
                if set(spec) != {"name", "start"} or spec.get("start") not in STARTS:
                    bad.append(f"{fid}: a service op has name and start ({', '.join(STARTS)})")
                elif not re.fullmatch(r"[\w.\-$]+", spec["name"]):
                    bad.append(f"{fid}: not a service name: {spec['name']!r}")
            else:
                bad.append(f"{fid}: an op is exactly one of registry or service")
    return bad


def needs_admin(fix):
    return any("service" in op or op["registry"]["key"].startswith("HKLM\\") for op in fix["ops"])


def label(op):
    if "service" in op:
        return f"service {op['service']['name']}: start type"
    r = op["registry"]
    return f"{r['key']}  {r['name']}"


def wanted(op):
    if "service" in op:
        return {"start": op["service"]["start"]}
    return {"type": op["registry"]["type"], "value": op["registry"]["value"]}


def search(text, fixes=None, limit=3):
    """The recipes that answer these words: a whole phrase of `words` in the query, or every query word in the recipe."""
    q = " ".join(text.lower().split())
    qw = set(re.findall(r"\w+", q))
    scored = []
    for f in load() if fixes is None else fixes:
        phrases = [w.lower() for w in f["words"]]
        hay = set(re.findall(r"\w+", " ".join([f["id"], f["title"], *phrases]).lower()))
        score = sum(2 for p in phrases if re.search(rf"\b{re.escape(p)}\b", q)) + (1 if qw and qw <= hay else 0)
        if score:
            scored.append((-score, f["id"], f))
    return [f for _, _, f in sorted(scored)[:limit]]


class Windows:
    """The real registry and services. A state is None (the value is absent) or {type, value} / {start}."""

    def _open(self, key, write=False):
        import winreg
        hive, _, sub = key.partition("\\")
        root = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[hive]
        if write:
            return winreg.CreateKeyEx(root, sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY)
        return winreg.OpenKey(root, sub, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_WOW64_64KEY)

    def _value(self, key, name):
        import winreg
        try:
            with self._open(key) as k:
                value, kind = winreg.QueryValueEx(k, name)
        except FileNotFoundError:
            return None
        names = {winreg.REG_DWORD: "dword", winreg.REG_SZ: "string"}
        if kind not in names:
            raise RuntimeError(f"{key} {name} holds registry type {kind}, which a recipe cannot restore: left alone")
        return {"type": names[kind], "value": value}

    def read(self, op):
        if "registry" in op:
            return self._value(op["registry"]["key"], op["registry"]["name"])
        key = "HKLM\\SYSTEM\\CurrentControlSet\\Services\\" + op["service"]["name"]
        start = self._value(key, "Start")
        if start is None:
            return None
        names = {2: "auto", 3: "demand", 4: "disabled"}
        if start["value"] not in names:
            raise RuntimeError(f"{op['service']['name']} is a boot or system driver: left alone")
        delayed = self._value(key, "DelayedAutostart")
        return {"start": "delayed-auto" if start["value"] == 2 and delayed and delayed["value"] else names[start["value"]]}

    def write(self, op, state):
        if sys.platform != "win32":
            raise RuntimeError("not-this-platform: Windows settings can only be written on Windows")
        if "service" in op:
            if state is None:
                raise RuntimeError(f"there is no service {op['service']['name']} on this computer")
            r = proc.run(["sc.exe", "config", op["service"]["name"], "start=", state["start"]],
                         capture_output=True, text=True, timeout=60)
            if r.returncode:
                raise RuntimeError(f"sc config {op['service']['name']}: {(r.stdout or r.stderr).strip()[:200]}")
            return
        import winreg
        r = op["registry"]
        with self._open(r["key"], write=True) as k:
            if state is None:
                try:
                    winreg.DeleteValue(k, r["name"])
                except FileNotFoundError:
                    pass
                return
            kind = {"dword": winreg.REG_DWORD, "string": winreg.REG_SZ}[state["type"]]
            winreg.SetValueEx(k, r["name"], 0, kind, state["value"])

    def is_admin(self):
        return bool(ctypes.windll.shell32.IsUserAnAdmin())


def show_state(state):
    if state is None:
        return "not set"
    return state["start"] if "start" in state else repr(state["value"])


def preview(fix, backend=None):
    """-> lines. Changes nothing. Without a backend (not Windows) only the target values are shown."""
    out = []
    for op in fix["ops"]:
        target = show_state(wanted(op))
        if backend is None:
            out.append(f"  {label(op)}: would be {target}")
            continue
        now = backend.read(op)
        out.append(f"  {label(op)}: {show_state(now)} -> {target}" + ("  (already so)" if now == wanted(op) else ""))
    return out


def verify(fix, backend):
    """-> the ops that are not as the recipe says."""
    return [f"{label(op)} is {show_state(backend.read(op))}, not {show_state(wanted(op))}"
            for op in fix["ops"] if backend.read(op) != wanted(op)]


def backup_path(fix, folder):
    return Path(folder) / f"{fix['id']}.json"


def _restore(ops, states, backend):
    for op, state in reversed(list(zip(ops, states))):
        if backend.read(op) != state:
            backend.write(op, state)


def apply(fix, backend, folder):
    """-> (exit code, text)."""
    if needs_admin(fix) and not backend.is_admin():
        return 3, f"REFUSED: {fix['id']} needs administrator rights; nothing was changed.\nNEXT: run the same command elevated."
    before = [backend.read(op) for op in fix["ops"]]
    for op, state in zip(fix["ops"], before):
        if "service" in op and state is None:
            return 3, f"there is no service {op['service']['name']} here; nothing was changed."
    if before == [wanted(op) for op in fix["ops"]]:
        return 0, f"{fix['id']} is already in place; nothing was changed."
    path = backup_path(fix, folder)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps({"id": fix["id"], "ops": fix["ops"], "before": before}, indent=2), encoding="utf-8")
        heldfile.replace_quiet(tmp, path)
    try:
        for op in fix["ops"]:
            backend.write(op, wanted(op))
        wrong = verify(fix, backend)
        if wrong:
            raise RuntimeError("; ".join(wrong))
    except (OSError, RuntimeError) as e:
        _restore(fix["ops"], before, backend)
        return 1, f"FAILED: {e}. The earlier values were put back."
    return 0, f"applied and verified: {fix['id']} (earlier values saved in {path})\nNEXT: fieldkit win-kb fix undo {fix['id']} puts them back."


def undo(fix, backend, folder):
    path = backup_path(fix, folder)
    if not path.exists():
        return 3, f"no backup of {fix['id']} on this computer: this tool did not apply it, so there is nothing to undo."
    saved = json.loads(path.read_text(encoding="utf-8"))
    if needs_admin(saved) and not backend.is_admin():
        return 3, f"REFUSED: undoing {fix['id']} needs administrator rights; nothing was changed.\nNEXT: run the same command elevated."
    _restore(saved["ops"], saved["before"], backend)
    left = [label(op) for op, state in zip(saved["ops"], saved["before"]) if backend.read(op) != state]
    if left:
        return 1, f"FAILED: not restored: {', '.join(left)}. The backup stays in {path}."
    os.replace(path, path.with_suffix(".undone.json"))
    return 0, f"undone and verified: {fix['id']} is as it was before."


def platform_backend():
    return Windows() if sys.platform == "win32" else None


def run(action, fix_id, folder, backend=None):
    """The `win-kb fix` command. -> (exit code, text)."""
    fixes = load()
    problems = check(fixes)
    if problems:
        return 1, "fixes.yaml is broken: " + "; ".join(problems)
    if action == "list":
        return 0, "\n".join(f"{f['id']:22} {f['title']}{'  [admin]' if needs_admin(f) else ''}" for f in fixes) + \
            "\nNEXT: fieldkit win-kb fix preview ID"
    fix = next((f for f in fixes if f["id"] == fix_id), None)
    if fix is None:
        return 2, f"no fix {fix_id!r}.\nNEXT: fieldkit win-kb fix list"
    backend = backend or platform_backend()
    if action == "preview":
        head = f"{fix['id']}: {fix['title']}\n  article: {fix['article']}\n  note: {fix.get('note', '-')}"
        tail = f"\nNEXT: fieldkit win-kb fix apply {fix['id']}" if backend else "\nnot-this-platform: apply is Windows only."
        return 0, "\n".join([head, *preview(fix, backend)]) + tail
    if backend is None:
        return 3, f"not-this-platform: `win-kb fix {action}` changes or reads Windows settings; this is {sys.platform}."
    if action == "verify":
        wrong = verify(fix, backend)
        return (3, "NOT in place: " + "; ".join(wrong)) if wrong else (0, f"in place: {fix['id']}")
    return (apply if action == "apply" else undo)(fix, backend, folder)
