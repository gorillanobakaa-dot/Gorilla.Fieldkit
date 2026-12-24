"""`fieldkit integration new FILE` (`fk integrate new`): one filled template writes every piece a new command needs.

    fk integrate new --template            print the blank template (fieldkit/integration/new_command.yaml)
    fk integrate new FILE [--repo .]       check the filled template, write the pieces, then run the integration check

Written from the template: the tool card (cost class, effects, platforms, undo mode), fieldkit/desk/rationale/<id>.yaml,
the undo mark, the find sentences (English + Romanian), the optional CI signature; then `integration fix` writes the
skill line and the help entry, and the command tree and short names are generated again. A missing field is refused
with one plain line and NOTHING is written. Every piece the check still finds missing is printed after.
Nothing is guessed and nothing existing is overwritten: a command that already has a card is refused."""
import json
import re
import shlex
from pathlib import Path

import yaml

from . import core, fix

TEMPLATE = Path(__file__).with_name("new_command.yaml")
CARDS, MARKS, PLAIN = fix.CARDS, "fieldkit/desk/undo_marks.yaml", "fieldkit/desk/find_plain.txt"
RATIONALE_DIR = "fieldkit/desk/rationale"
SIGNATURES = "fieldkit/build/signatures/ci-gates.yaml"
RATIONALE_FIELDS = ("problem", "without_it", "analogy", "it_term", "protects_against", "how_it_works", "limits")
EFFECTS = ("reads-files", "writes-files", "deletes-files", "registry", "services", "processes", "network", "admin",
           "hardware", "power", "gui-automation", "git")
CHANGING = {"writes-files", "deletes-files", "registry", "services", "processes", "power", "git", "admin"}
COSTS = ("quick", "slow", "heavy")
UNDO_KEYS = {"cannot": "cannot_undo", "nothing": "nothing_to_undo", "new_only": "writes_new_only"}


def blank():
    return TEMPLATE.read_text(encoding="utf-8")


def _s(v):
    return " ".join(str(v or "").split())


def _words(v):
    return len(_s(v).split())


def problems(tpl, root):
    """-> plain lines saying what the template lacks; an empty list means it can be written."""
    out = []
    if not isinstance(tpl, dict):
        return ["the template is not a YAML mapping: start from `fk integrate new --template`"]
    cmd = _s(tpl.get("command"))
    if not re.fullmatch(r"[a-z][a-z0-9-]*", cmd):
        out.append("command: one lowercase word (letters, digits, dashes), the word typed after `fieldkit`")
    elif cmd in core.load_cards(core.Repo(root), CARDS):
        out.append(f"command: a card named {cmd!r} already exists; this tool never overwrites one")
    if _words(tpl.get("title")) < 4:
        out.append("title: one plain line of at least 4 words saying what it does")
    mod = _s(tpl.get("module"))
    if not mod or not (Path(root) / mod).is_file():
        out.append(f"module: the file that runs it must exist in the repository (got {mod!r})")
    test = _s(tpl.get("test"))
    if not test.startswith("tests/") or not (Path(root) / test).is_file():
        out.append(f"test: the test file must exist under tests/ (got {test!r})")
    effects = tpl.get("effects")
    if not isinstance(effects, list) or not effects or any(e not in EFFECTS for e in effects):
        out.append("effects: a list with at least one of " + ", ".join(EFFECTS))
        effects = []
    undo = tpl.get("undo") or {}
    given = [k for k in ("how", "cannot", "nothing", "new_only") if _s(undo.get(k))]
    changing = bool(set(effects) & CHANGING)
    if len(given) != 1:
        out.append("undo: fill exactly one of how, cannot, nothing, new_only (the way back, or the plain reason)")
    elif given[0] == "nothing" and changing:
        out.append("undo.nothing: it changes things, so say how to undo it (how), why it cannot be (cannot), or new_only")
    if tpl.get("cost") not in COSTS:
        out.append("cost: one of " + ", ".join(COSTS))
    plats = tpl.get("platforms")
    if not isinstance(plats, list) or not plats:
        out.append("platforms: a list, normally [windows, linux]")
    elif not {"windows", "linux"} <= set(plats) and not _s(tpl.get("platforms_why")):
        out.append("platforms_why: the plain reason it runs on one system only")
    for k in ("plain_en", "plain_ro"):
        if _words(tpl.get(k)) < 4:
            out.append(f"{k}: the sentence a person finds it by, at least 4 words")
    out += core.person_problems(tpl.get("person"))
    rat = tpl.get("rationale") or {}
    for k in RATIONALE_FIELDS:
        if _words(rat.get(k)) < (1 if k == "it_term" else 5):
            out.append(f"rationale.{k}: fill it in plain words (at least {1 if k == 'it_term' else 5} words)")
    sig = tpl.get("ci_signature") or {}
    if any(_s(v) for v in sig.values()):
        for k in ("pattern", "cause", "fix", "source"):
            if not _s(sig.get(k)):
                out.append(f"ci_signature.{k}: a signature needs it (or empty the whole ci_signature block)")
        try:
            re.compile(_s(sig.get("pattern")) or ".")
        except re.error as e:
            out.append(f"ci_signature.pattern: not a valid regular expression ({e})")
    return out


def card_of(tpl):
    """The tool card the template stands for, as a plain mapping."""
    cmd, effects = _s(tpl["command"]), list(tpl["effects"])
    undo = tpl["undo"]
    changing = bool(set(effects) & CHANGING)
    card = {"id": cmd, "title": _s(tpl["title"]), "harness": "fieldkit", "entry": ["python", "-m", "fieldkit", cmd],
            "path": "${FIELDKIT}/" + _s(tpl["module"]), "inputs": [], "effects": effects,
            "safety": "reversible" if _s(undo.get("how")) else ("irreversible" if changing else "read-only"),
            "output": "own", "platforms": list(tpl["platforms"]), "cost": tpl["cost"],
            "test": ["python", "-m", "pytest", "-q", "${FIELDKIT}/" + _s(tpl["test"])]}
    card["person"] = {"holds": [_s(h) for h in tpl["person"]["holds"]], "twice": _s(tpl["person"]["twice"])}
    if _s(tpl.get("platforms_why")):
        card["platforms_why"] = _s(tpl["platforms_why"])
    if _s(undo.get("how")):
        card["modes"] = {"undo": shlex.split(_s(undo["how"]))}
    return card


def _append(root, rel, text):
    old = fix._read(root, rel)
    if old is None:
        raise FileNotFoundError(rel)
    fix._write(root, rel, old.rstrip("\n") + "\n" + text)


def _mark(root, key, cid, reason):
    """Insert `  cid: "reason"` as the first row under the top-level `key:` of undo_marks.yaml."""
    text = fix._read(root, MARKS)
    m = re.search(rf"^{key}:[ \t]*\n", text, re.M)
    if not m:
        raise ValueError(f"{MARKS} has no {key}:")
    quoted = json.dumps(_s(reason), ensure_ascii=False)
    row = f"  {cid}: {quoted}\n"
    fix._write(root, MARKS, text[:m.end()] + row + text[m.end():])


def write(root, tpl):
    """Write every piece. -> the files written, in order. Call only when problems() is empty."""
    root = Path(root)
    cid, card = _s(tpl["command"]), card_of(tpl)
    wrote = []
    block = yaml.safe_dump([card], sort_keys=False, allow_unicode=True, width=10**6)
    _append(root, CARDS, "\n" + block)
    wrote.append(CARDS)
    rat = {k: _s(tpl["rationale"][k]) for k in RATIONALE_FIELDS}
    rdir = root / RATIONALE_DIR
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / f"{cid}.yaml").write_text(yaml.safe_dump(rat, sort_keys=False, allow_unicode=True, width=10**6),
                                      encoding="utf-8", newline="\n")
    wrote.append(f"{RATIONALE_DIR}/{cid}.yaml")
    undo = tpl["undo"]
    for k, key in UNDO_KEYS.items():
        if _s(undo.get(k)):
            _mark(root, key, cid, undo[k])
            wrote.append(MARKS)
    if fix._read(root, PLAIN) is not None:
        _append(root, PLAIN, f"command:{cid}|{_s(tpl['plain_en'])}|{_s(tpl['plain_ro'])}")
        wrote.append(PLAIN)
    sig = tpl.get("ci_signature") or {}
    if any(_s(v) for v in sig.values()):
        entry = {"id": f"ci-{cid}", "pattern": _s(sig["pattern"]), "whole_log": True, "gate": _s(sig.get("gate")) or None,
                 "source": _s(sig["source"]), "cause": _s(sig["cause"]), "fix": _s(sig["fix"])}
        _append(root, SIGNATURES, "\n" + yaml.safe_dump([entry], sort_keys=False, allow_unicode=True, width=10**6))
        wrote.append(SIGNATURES)
    return wrote


def run(root, tpl, regen=fix.regenerate):
    """-> {"ok", "refused": [lines], "wrote": [files], "left": [gap lines], "error"}. Refuses before writing anything."""
    root = Path(root)
    bad = problems(tpl, root)
    if bad:
        return {"ok": False, "refused": bad, "wrote": [], "left": [], "error": ""}
    wrote = write(root, tpl)
    cid = _s(tpl["command"])
    rest = fix.fix(root, None, None, regen)
    wrote += [f"{s}: {', '.join(n)}" for s, n in rest["wrote"].items() if n]
    left = [ln for ln in rest["left"] if f":{cid} " in ln or f":{cid}[" in ln]
    return {"ok": not left and not rest["error"], "refused": [], "wrote": wrote, "left": left, "error": rest["error"]}
