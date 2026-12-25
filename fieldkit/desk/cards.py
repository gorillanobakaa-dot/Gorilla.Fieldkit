"""Tool cards: one contract every tool meets, so an agent never has to guess.

A card says what a tool is for, what inputs it takes (typed), what it touches,
how dangerous it is, how to preview / apply / undo / verify it, how it is tested,
and where it runs. Curated cards are the entries in tools.yaml (reviewed by a
person). Draft cards are generated from a gathered script's own code - argparse
definitions, docstring, what it touches - and are marked draft until reviewed.

Card fields
    id, title, path, entry            what and how to start it
    inputs: [{name, flag, type, required, help, choices}]
    effects: [reads-files | writes-files | deletes-files | registry | services |
              processes | network | admin | hardware | power | gui-automation | git]
    safety:  read-only | reversible | irreversible | unknown
    modes:   {preview, apply, undo, verify}    command templates, {input} filled in
    tests:   [commands]
    platforms, portable, probe, draft, reviewed
    recipe                            the emerge recipe that builds a compiled program (desk/buildcheck.py)

Trust ladder (computed, never declared):
    gathered  -> a script exists in the toolbox
    carded    -> a reviewed card with known inputs and a known safety class
    tested    -> carded + declared tests that passed on the current file
    verified  -> tested + portable + safely startable + (read-only, or preview AND
                 A card only a model wrote stays gathered; verified also needs a checked real run (e2e job).
                 undo AND verify declared)
"""
import ast
import functools
import hashlib
import json
import os
import re
import time
from pathlib import Path

import yaml

from ..core import heldfile, settings
from fieldkit.core.settings import load_yaml

TEST_RESULTS = settings.state_root() / "state" / "test-results.json"
LEVELS = ("gathered", "carded", "tested", "verified")
#: the only words a card's effects may use (2026-10-19: 13 home-made words such as "starts-processes", "system" or
#: "network-on-fetch" had crept in, and "starts-processes" hid a process start from the read-only rule below). A
#: condition ("only for --fetch") goes in a comment or the notes, never in the word.
EFFECTS = ("reads-files", "writes-files", "deletes-files", "registry", "services", "processes", "network", "admin",
           "hardware", "power", "gui-automation", "git")
# harvest "touches" and AST-detected effects -> card effects that change something
CHANGING = {"writes-files", "deletes-files", "registry", "services", "processes", "power", "git", "admin"}


# -- inputs from argparse, read without running -----------------------------------
def _const(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return None


def argparse_inputs(path):
    """Every add_argument(...) in a Python file -> input specs. Nothing is executed."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, SyntaxError):
        return []
    out = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "add_argument"):
            continue
        flags = [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if not flags:
            continue
        kw = {k.arg: k.value for k in n.keywords if k.arg}
        positional = not flags[0].startswith("-")
        name = (_const(kw["dest"]) if "dest" in kw else None) or flags[-1].lstrip("-").replace("-", "_")
        action = _const(kw.get("action")) if "action" in kw else None
        nargs = _const(kw.get("nargs")) if "nargs" in kw else None
        many = nargs in ("*", "+") or (isinstance(nargs, int) and nargs > 1)
        typ = "flag" if action in ("store_true", "store_false") else \
            ("list" if many else (getattr(kw.get("type"), "id", None) or "str"))
        spec = {"name": name, "flag": None if positional else flags[0], "type": typ,
                "required": positional and nargs not in ("?", "*") or bool(_const(kw.get("required"))),
                "help": (_const(kw.get("help")) or "")[:160]}
        if "choices" in kw and isinstance(_const(kw["choices"]), (list, tuple)):
            spec["choices"] = list(_const(kw["choices"]))
        out.append(spec)
    return out


def _effects(touches):
    eff = set(touches or [])
    return sorted(eff)


# -- what a Python script writes, deletes or starts, read from its syntax tree -----------
_WRITE_CALLS = {"shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.copymode",
                "shutil.copystat", "shutil.move", "shutil.make_archive", "shutil.unpack_archive",
                "os.rename", "os.renames", "os.replace", "os.makedirs", "os.mkdir", "os.symlink", "os.link",
                "os.chmod", "os.truncate", "os.open", "os.utime", "json.dump", "pickle.dump", "marshal.dump",
                "yaml.dump", "yaml.safe_dump", "tomli_w.dump", "plistlib.dump", "csv.writer", "csv.DictWriter",
                "tempfile.mkstemp", "tempfile.mkdtemp", "urllib.request.urlretrieve"}
_DELETE_CALLS = {"shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", "os.removedirs"}
_PROCESS_CALLS = {"os.system", "os.popen", "os.startfile", "os.kill", "os.killpg",
                  "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell"}
_PROCESS_PREFIXES = ("subprocess.", "os.exec", "os.spawn", "os.posix_spawn", "multiprocessing.")
# method names that write whatever object they are called on (Path, workbook, figure, data frame...)
_WRITE_METHODS = {"write_text", "write_bytes", "touch", "mkdir", "symlink_to", "hardlink_to", "chmod",
                  "save", "savefig", "to_csv", "to_excel", "to_json", "to_parquet", "to_pickle", "rename", "extractall"}
_DELETE_METHODS = {"unlink", "rmdir", "rmtree"}
_OPEN_CALLS = {"open": 1, "io.open": 1, "codecs.open": 1, "gzip.open": 1, "bz2.open": 1, "lzma.open": 1,
               "tarfile.open": 1, "zipfile.ZipFile": 1}       # name -> index of the mode argument


def _aliases(tree):
    """Local name -> dotted origin, from imports: `import shutil as sh`, `from os import remove`."""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[(a.asname or a.name).split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            for a in n.names:
                out[a.asname or a.name] = f"{n.module}.{a.name}"
    return out


def _qualified(func, aliases):
    parts = []
    node = func
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    head = aliases.get(node.id, node.id)
    return ".".join([head] + parts[::-1])


def _mode_writes(call, index):
    """True when an open-like call's mode (positional `index` or mode=) can write. Unknown mode -> True."""
    mode = next((k.value for k in call.keywords if k.arg == "mode"), None)
    if mode is None and len(call.args) > index:
        mode = call.args[index]
    if mode is None:
        return False                                  # default mode is read
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return any(c in mode.value for c in "wax+")
    return True


def code_effects(path):
    """-> set of effects a Python file can have (writes-files, deletes-files, processes), from its syntax
    tree; nothing is executed. None when the file cannot be parsed (then nothing can be assumed)."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    aliases = _aliases(tree)
    eff = set()
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        name = _qualified(n.func, aliases) or ""
        method = n.func.attr if isinstance(n.func, ast.Attribute) else None
        if name in _OPEN_CALLS:
            if _mode_writes(n, _OPEN_CALLS[name]):
                eff.add("writes-files")
        elif method == "open" and _mode_writes(n, 0):          # Path(...).open("w")
            eff.add("writes-files")
        if name in _WRITE_CALLS:
            eff.add("writes-files")
        if name in _DELETE_CALLS:
            eff.add("deletes-files")
        if name in _PROCESS_CALLS or name.startswith(_PROCESS_PREFIXES):
            eff.add("processes")
        if method in _WRITE_METHODS and name not in _OPEN_CALLS:
            eff.add("writes-files")
        if method in _DELETE_METHODS:
            eff.add("deletes-files")
    return eff


def guess_safety(effects, probe):
    """Inferred, never trusted as reviewed: no changing effect seen -> read-only (draft)."""
    if set(effects) & CHANGING:
        return "irreversible" if set(effects) & {"deletes-files", "registry", "services", "power", "admin"} else "unknown"
    return "read-only" if probe in ("safe", "no-cli") else "unknown"


# -- cards -----------------------------------------------------------------------------
def draft_card(entry):
    """A harvest index entry (see fieldkit.harvest) -> draft card."""
    path = entry["path"] if "path" in entry else entry["id"]
    inputs = argparse_inputs(path) if str(path).endswith(".py") else \
        [{"name": o, "flag": f"-{o}", "type": "str", "required": False, "help": ""} for o in entry.get("options", [])]
    effects = set(_effects(entry.get("touches")))
    safety = None
    if str(path).endswith(".py"):
        found = code_effects(path)
        if found is None:
            safety = "unknown"                         # unreadable code: never guess read-only
        else:
            effects |= found
    effects = sorted(effects)
    safety = safety or guess_safety(effects, entry.get("probe"))
    return {"id": entry["id"], "title": entry.get("title") or "", "path": str(path),
            "entry": _entry_for(path, entry.get("language")), "inputs": inputs, "effects": effects,
            "safety": safety, "safety_basis": "inferred from code",
            "modes": {}, "tests": [], "platforms": entry.get("platforms") or [],
            "portable": entry.get("portable", True), "probe": entry.get("probe"), "draft": True, "reviewed": False}


def _entry_for(path, language):
    p = str(path)
    if language == "python" or p.endswith(".py"):
        return ["python", p]
    if language == "powershell" or p.endswith(".ps1"):
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", p]
    if language == "shell" or p.endswith(".sh"):
        return ["bash", p]
    if p.endswith((".cmd", ".bat")):
        return ["cmd", "/c", p]
    if p.endswith((".js", ".mjs")):
        return ["node", p]
    return None


_DOMAINS = None


def domains() -> dict:
    """fieldkit/desk/domains.yaml: the harness of each tool by the job it does (owner, 2026-12-09)."""
    global _DOMAINS
    if _DOMAINS is None:
        _DOMAINS = (load_yaml(Path(__file__).with_name("domains.yaml").read_text(encoding="utf-8")) or {})["domains"]
    return _DOMAINS


def domain(tool: dict) -> str:
    """The first domain whose rule matches: a prefix of the id, the card's harness (the domain's own name, or a code
    harness its rule lists), or a folder in the path; else "other". A card's `harness` is written from this
    (`python -m fieldkit.desk.harnesses --write`, G9.2), and since the rules run in order a written harness gives the
    same answer again."""
    return _domain(tool.get("domain"), str(tool.get("id", "")), tool.get("harness") or "", str(tool.get("path") or ""))


@functools.lru_cache(maxsize=None)
def _domain(named, tid, harness, path):
    """domain(), once per distinct card in this process: every command loads the cards, so the rules run once each."""
    if named in domains():                        # a card that names its harness (a found program, G9.10)
        return named
    tid, path = tid.lower(), path.replace("\\", "/")
    for name, rule in domains().items():
        if (any(tid.startswith(p) for p in rule.get("ids") or []) or harness == name
                or harness in (rule.get("harness") or [])
                or any(part in path for part in rule.get("paths") or [])):
            return name
    return "other"


def curated_card(tool):
    """A tools.yaml entry -> card. Fields it lacks are filled from the code, marked as such."""
    card = {"id": tool["id"], "title": tool.get("title", ""), "path": tool.get("path"), "entry": tool.get("entry"),
            "inputs": tool.get("inputs"), "effects": tool.get("effects"), "safety": tool.get("safety"),
            "modes": tool.get("modes") or {}, "tests": [tool["test"]] if tool.get("test") else (tool.get("tests") or []),
            "platforms": tool.get("platforms") or [], "repo": tool.get("repo"), "retired": tool.get("retired", False),
            "scope": tool.get("scope") or [], "recipe": tool.get("recipe"), "draft": False, "reviewed": True,
            # what the answer carries: "own" (the owner's own files and Fieldkit's verdicts) or "third-party"
            # (text someone else wrote: a downloaded document, study materials, a web page). Unset = third-party.
            "output": tool.get("output") or "third-party",
            # exit codes that are answers, not failures: {2: question, 3: findings}
            "exits": {int(k): v for k, v in (tool.get("exits") or {}).items()},
            "answer_lines": int(tool.get("answer_lines") or 15),
            # how long a run takes (P59): quick, slow or heavy. A heavy tool is offered to a model only when the words
            # ask for that job; a simple read question gets the built-in ls, view and find.
            "cost": tool.get("cost") or "quick",
            # one sentence put FIRST in the answer, filled from the tool's own "key: value" lines (2026-10-19: Gemma
            # read past "profile: balanced" on line 3 and said the tool needs a choice). None: no headline.
            "headline": tool.get("headline"),
            "domain": domain(tool)}
    if card["safety"] is None:                        # tools.yaml "changes" is the reviewed judgement
        card["safety"] = "read-only" if tool.get("changes") is False else "unknown"
    p = card["path"]
    if card["inputs"] is None and p and str(p).endswith(".py") and Path(p).is_file():
        card["inputs"] = argparse_inputs(p)
        card["inputs_basis"] = "read from argparse"
    if p and Path(p).is_file():
        from ..harvest import index_file
        e = index_file(Path(p), Path(p).parent)
        if card["effects"] is None:
            card["effects"] = _effects(e["touches"])
        card["portable"], card["probe"] = e["portable"], e.get("probe")
    if (card.get("entry") or [])[1:3] == ["-m", "fieldkit"]:
        card["probe"] = "safe"                        # started through fieldkit's own argparse CLI
    return card


# -- trust --------------------------------------------------------------------------------
def file_sha(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def test_results():
    try:
        return json.loads(TEST_RESULTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record_test(card_id, path, ok):
    res = test_results()
    res[card_id] = {"ok": ok, "sha256": file_sha(path) if path else None}
    TEST_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    TEST_RESULTS.write_text(json.dumps(res, indent=1), encoding="utf-8")


def trust(card, results=None):
    """-> (level, [reasons it is not higher]). Computed from facts, never declared."""
    results = test_results() if results is None else results
    why = []
    if card.get("draft") or not card.get("reviewed"):
        why.append("card is a draft: a person has not reviewed its inputs and safety")
    if str(card.get("reviewed_by") or "").startswith("model"):
        why.append("only a model wrote this card: a person or a second model has not read it")
    if card.get("inputs") is None:
        why.append("inputs unknown")
    if card.get("safety") in (None, "unknown"):
        why.append("safety class unknown")
    if not card.get("entry"):
        why.append("no way to start it (no entry)")
    if why:
        return "gathered", why
    r = results.get(card["id"])
    smoke = bool(r) and r.get("kind") == "smoke"      # G9.4 (fieldkit/desk/smoke.py): proves less than a declared test
    if not card.get("tests") and not smoke:
        return "carded", ["no test declared"]
    if not r or not r.get("ok"):
        return "carded", ["tests not passed yet" if not r else "smoke check failed" if smoke else "tests failed"]
    if r.get("sha256") and card.get("path") and file_sha(card["path"]) != r["sha256"]:
        return "carded", ["file changed since its tests passed"]
    blockers = []
    if card.get("portable") is False:
        blockers.append("hard-coded home path")
    if card.get("probe") in ("runs-on-load", "library"):
        blockers.append(f"not safely startable ({card['probe']})")
    if card.get("safety") != "read-only":
        modes = card.get("modes", {})
        # undo is either a command on the card, or the agent's own backup of every file in `scope`
        has = {"preview": bool(modes.get("preview")), "verify": bool(modes.get("verify")),
               "undo": bool(modes.get("undo")) or (bool(card.get("scope")) and card.get("safety") == "reversible")}
        missing = [m for m in ("preview", "undo", "verify") if not has[m]]
        if missing:
            blockers.append("changes things but has no " + "/".join(missing))
    if smoke:
        blockers.append("only smoke-checked")
    if not smoke and not card.get("e2e") and r.get("kind") != "run":     # smoke already says it proves less
        blockers.append("no real run checked (the card names no e2e job)")
    return ("tested", blockers) if blockers else ("verified", [])


CACHE = settings.state_root() / "state" / "cards-cache.json"
SAVE_EVERY_S = 5            # a build under way is saved this often: a killed one loses at most this much and one card


def _signature():
    """Changes whenever tools.yaml, a curated tool file, or any gathered source changes."""
    from . import registry
    from .. import gather
    parts = [str(registry.REGISTRY.stat().st_mtime_ns)]
    if registry.LOCAL_REGISTRY.is_file():
        parts.append(f"local:{registry.LOCAL_REGISTRY.stat().st_mtime_ns}")
    # the code that builds cards: a change to how cards are read must rebuild them
    here = Path(__file__).resolve().parent
    for f in (here / "cards.py", here / "discover.py", here / "registry.py", here.parent / "harvest" / "index.py",
              here / "domains.yaml", here.parent / "core" / "privacy.py"):
        parts.append(f"{f.name}:{f.stat().st_mtime_ns}")
    if gather.TOOLBOX.is_dir():
        parts += [f"{p.parent.name}:{p.stat().st_mtime_ns}" for p in sorted(gather.TOOLBOX.glob("*/PROVENANCE.json"))]
    for t in registry.load():
        p = t.get("path")
        if p and Path(p).is_file():
            parts.append(f"{t['id']}:{Path(p).stat().st_mtime_ns}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def all_cards(use_cache=True):
    """Curated cards (tools.yaml) + draft cards for every gathered script not already curated.
    Cached on disk; rebuilt when tools.yaml, a curated tool or a gathered source changes."""
    sig = _signature() if use_cache else None
    known = {}
    if use_cache:
        done, known = _cached(sig)
        if done is not None:
            return done
    built, saved = [], time.monotonic()

    def keep(card):
        nonlocal saved
        built.append(card)
        if use_cache and time.monotonic() - saved >= SAVE_EVERY_S:
            _save_partial(sig, built, known)
            saved = time.monotonic()
    try:
        cards = _build_cards(keep, known)
    except BaseException:                                          # the waiter gave up (G19.154): keep what is built
        if use_cache and built:
            _save_partial(sig, built, known)
        raise
    if use_cache:
        _save(sig, cards)
    return cards


def _cached(sig):
    """-> (the whole cache or None, the cards of a build cut short by id)."""
    try:
        cached = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, {}
    if cached.get("signature") != sig:
        return None, {}
    if not cached.get("partial"):
        return cached["cards"], {}
    return None, {c["id"]: c for c in cached["cards"]}


def _save(sig, cards, partial=False):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_name(f"{CACHE.name}.{os.getpid()}.tmp")       # a stop during the write leaves the old cache whole
    tmp.write_text(json.dumps({"signature": sig, "cards": cards, "partial": partial}), encoding="utf-8")
    heldfile.replace_quiet(tmp, CACHE)


def _save_partial(sig, built, known):
    """The cards built so far, and those of an earlier cut-short build not reached yet. A disk that refuses it never
    stops the build."""
    have = {c["id"] for c in built}
    try:
        _save(sig, built + [c for i, c in known.items() if i not in have], partial=True)
    except OSError:
        pass


def one_card(card_id):
    """The card with this id. A curated one is built alone; the full build (every gathered script) runs only when the
    id is not curated, and its result is cached either way (G19.154)."""
    from . import registry
    for t in registry.load():
        if t["id"] == card_id:
            return curated_card(t)
    return next((c for c in all_cards() if c["id"] == card_id), None)


def runnable(rel: str) -> bool:
    """A file a person can start: not a C header, and of a Rust program only main.rs and src/bin/*.rs (the other files
    are its parts, counted 21 times over before)."""
    parts = rel.replace("\\", "/").split("/")
    if parts[-1].endswith((".h", ".hpp")):
        return False
    if parts[-1].endswith(".rs"):
        return parts[-1] == "main.rs" or parts[-2:-1] == ["bin"]
    return True


def _build_cards(keep=None, known=None):
    """Every card. `keep(card)` is called as each one is finished; `known`: finished cards by id, not built again."""
    from . import registry
    keep = keep or (lambda card: None)
    known = known or {}
    curated = []
    for t in registry.load():
        card = known.get(t["id"])
        if not card or card.get("draft"):
            card = curated_card(t)
        curated.append(card)
        keep(card)
    # A card names its file as ${FIELDKIT}/...: expanded, or every adopted script is counted twice (card and draft).
    have = {str(Path(settings.expand(c["path"], strict=False)).resolve()) for c in curated if c.get("path")}
    # A card whose path is a folder is a project (a kernel, a Rust program): the sources in it that cannot be started
    # alone (driver .c files, main.rs) are reached through that card, not counted as tools of their own (owner,
    # 2026-12-09: "where functions are similar, merge them together").
    projects = [Path(p) for p in have if Path(p).is_dir()]
    return curated + _drafts(have, projects, keep, known)


def _draft(path, root, known):
    """The draft card of one gathered script: the finished one when there is one, None for a test."""
    from .. import harvest
    if known and known.get("draft"):
        return known
    e = harvest.index_file(path, root)
    return None if e["is_test"] else draft_card(dict(e, path=str(path)))


def _drafts(have, projects, keep, known):
    from .. import gather, harvest
    drafts = []
    if not gather.TOOLBOX.is_dir():
        return drafts
    for path in harvest.files(gather.TOOLBOX):                     # read one by one: a stop keeps the ones before it
        rel = path.relative_to(gather.TOOLBOX).as_posix()
        if not runnable(rel) or str(path.resolve()) in have:
            continue
        card = _draft(path, gather.TOOLBOX, known.get(rel))
        if card is None or (not card.get("entry") and any(path.resolve().is_relative_to(p) for p in projects)):
            continue
        drafts.append(card)
        keep(card)
    return drafts


def _slug(rel: str) -> str:
    stem = rel.replace("\\", "/").rsplit(".", 1)[0]
    return "tb-" + re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")


def adopt(folder: str = "", write: bool = False, today: str = "") -> dict:
    """Card the gathered toolbox scripts that have none (owner, 2026-12-09: every command gets a card). A model writes
    each card from the script's own code into local/tools.yaml, never the public list: its id, title, how to start it,
    its inputs and what it changes. An unknown safety is written as irreversible (fail closed). Every card says
    `reviewed_by: model`, so a person can find and read them; the catalogue a model may start from stays public tools
    only. folder: only the scripts under this toolbox folder. write: append them; otherwise only count."""
    import datetime

    from .. import gather
    from . import registry
    today = today or datetime.date.today().isoformat()
    taken = {t["id"]: str(t.get("path") or "") for t in registry.load()}
    cards, skipped = [], {}
    for c in _build_cards():
        if not c.get("draft") or not c["id"].replace("\\", "/").startswith(folder.strip("/") + "/" if folder else ""):
            continue
        if not c.get("entry"):
            skipped.setdefault("no way to start it (not a script a person runs)", []).append(c["id"])
            continue
        rel = c["id"].replace("\\", "/")
        tid = _slug(rel)
        path = "${FIELDKIT}/" + Path(gather.TOOLBOX).name + "/" + rel
        mine = {path, settings.expand(path, strict=False)}
        if tid in taken and taken[tid] not in mine:   # pfind.py beside pfind.cmd: same name, the file kind tells them apart
            tid = f"{tid}-{rel.rsplit('.', 1)[-1].lower()}"
        if tid in taken:
            skipped.setdefault("already carded under that id", []).append(c["id"])
            continue
        taken[tid] = path
        entry = [path if str(word) == c["path"] else word for word in c["entry"]]
        unknown = c.get("safety") in (None, "unknown")
        suffix = rel.rsplit(".", 1)[-1].lower()
        system = {"ps1": "windows", "psm1": "windows", "cmd": "windows", "bat": "windows", "sh": "linux"}.get(suffix)
        # its harness is the job it does (G9.2), from domains.yaml, never the "toolbox" it was gathered into
        card = {"id": tid, "title": c.get("title") or f"{rel.rsplit('/', 1)[-1]} (toolbox script)",
                "harness": domain({"id": tid, "path": path}),
                "entry": entry, "path": path, "inputs": c.get("inputs") or [], "effects": c.get("effects") or [],
                "safety": "irreversible" if unknown else c["safety"],
                "safety_basis": ("it changes things and the code does not show they can be undone: treated as irreversible" if unknown
                                 else "inferred from the code"),
                "reviewed_by": f"model, from the code, {today}; a person has not read it"}
        if system:
            card["platforms"], card["platforms_why"] = [system], f"a {suffix} script runs on {system} only"
        cards.append(card)
    if write and cards:
        text = yaml.safe_dump(cards, allow_unicode=True, sort_keys=False, width=120)
        with open(registry.LOCAL_REGISTRY, "a", encoding="utf-8", newline="\n") as out:
            out.write(f"# Carded by `fieldkit cards adopt` on {today}: written by a model from each script's code.\n")
            out.write(text)
    return {"ok": True, "adopted": len(cards), "written": bool(write and cards),
            "skipped": {why: len(ids) for why, ids in skipped.items()}, "cards": cards}


CATALOGUE_LEVELS = ("carded", "tested", "verified")


def harness_lines(tools: list) -> list:
    """One line per harness for the model (G9.11): its id, what it is for and how many catalogue tools it holds. Counted
    from the same tools the catalogue lists, so the list and the tools can never disagree."""
    count: dict = {}
    for t in tools:
        count[t["harness"]] = count.get(t["harness"], 0) + 1
    return [{"id": name, "title": (domains().get(name) or {}).get("title", name), "tools": n}
            for name, n in sorted(count.items())]


COSTS = ("quick", "slow", "heavy")


def cost_of(card):
    """The card's cost class; an unknown word is an error, never a silent quick."""
    cost = card.get("cost") or "quick"
    if cost not in COSTS:
        raise ValueError(f"{card['id']}: cost {cost!r} is not one of {', '.join(COSTS)}")
    return cost


def catalogue(cards=None, results=None, public_only=True):
    """The tool catalogue Gorilla OpenCode embeds: every non-retired card at carded level or better, with what a model
    needs to pick one (id, title, trust, safety, inputs). Drafts and gathered scripts are left out: a model is never
    pointed at a tool nobody reviewed. Schema 3 adds one line per command.
    Stamped with the Fieldkit commit it came from, so it is never a typed fact."""
    import subprocess
    from fieldkit import proc as fkproc
    cards = cards if cards is not None else all_cards()
    results = results if results is not None else test_results()
    public = None
    if public_only:
        from . import registry
        public = {t["id"] for t in settings.read_file(registry.REGISTRY)["tools"]}
    tools = []
    for c in cards:
        if c.get("retired") or (public is not None and c["id"] not in public):
            continue
        level, _ = trust(c, results)
        if level not in CATALOGUE_LEVELS:
            continue
        tools.append({"id": c["id"], "title": c.get("title", ""), "harness": domain(c), "trust": level, "safety": c.get("safety"),
                      "online": "network" in (c.get("effects") or []), "cost": cost_of(c),
                      "inputs": [{"name": i["name"], "required": bool(i.get("required"))} for i in c.get("inputs") or []]})
    tools.sort(key=lambda t: t["id"])
    try:
        commit = fkproc.run(["git", "-C", str(settings.ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, timeout=20).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        commit = "unknown"
    # Recipes too (2026-10-19): published ones only, title and problem, so the in-process matcher can name them; the
    # steps stay behind describe. Schema 2 adds this list; a reader of schema 1 ignores it.
    from . import recipes as recipemod
    recipes = sorted(({"id": r["id"], "title": r.get("title", ""), "problem": r.get("problem", ""),
                       "tags": list(r.get("tags") or []), "platforms": list(r.get("platforms") or [])}
                      for r in recipemod.load(public_only=public_only)), key=lambda r: r["id"])
    # Every command, from the same list the "no command without a card" gate counts (plan G3.10). Public cards only.
    from . import command_cards
    shown = [c for c in cards if public is None or c["id"] in public]
    commands = [{"command": r["command"], "title": r["title"]} for r in command_cards.catalogue(shown)[0]]
    return {"schema": 3, "fieldkit_commit": commit, "harnesses": harness_lines(tools), "tools": tools, "recipes": recipes,
            "commands": commands}