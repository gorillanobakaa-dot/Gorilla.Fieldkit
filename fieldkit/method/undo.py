"""undo: one action journal and one `fk undo` for everything that changes something.

    fieldkit undo                  the last 10 actions in plain words; type a number to reverse it
    fieldkit undo last             reverse the last action, after one yes
    fieldkit undo N                reverse action number N from the list
    fieldkit undo --json           the same list for a model: id, time, words, reversible, why not
    fk undo   (Romanian: fk anuleaza)

How it works: a command that changes something calls `record(verb, roots)` (or `record_command` for a tool that has its
own undo). Before it acts, the journal gets a line with a copy of every file it may touch; when it is done, a second
line with the fingerprint of the result. `fk undo` puts the copies back, and refuses, with a plain reason, when the
files are no longer what the action left (something changed since: undo the newer action first).

The verbs are data: fieldkit/desk/undo_verbs.yaml (which can be undone, the words shown, who may undo them). A verb
that cannot be undone (push, publish, send) is marked there, and `final_warning(verb)` gives the sentence a prompt
shows BEFORE the yes: "This cannot be undone."

The journal is append-only, one file per month (state/undo/journal-YYYY-MM.jsonl); copies are stored once by content
(state/undo/blobs/); a file over 5 MB is not copied and its action is listed as not reversible. An undo of an owner
decision is the owner's own act at a real terminal, like `decide`: a model's shell is refused.
Exit 0 done or nothing to do, 1 refused (changed since, not allowed), 2 bad usage.
"""
from fieldkit import asking
import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).resolve().parent
VERBS_FILE = HERE.parent / "desk" / "undo_verbs.yaml"
MAX_COPY = 5 * 1024 * 1024
SHOW = 10


class Refused(Exception):
    pass


def verbs():
    return (load_yaml(VERBS_FILE.read_text(encoding="utf-8")) or {}).get("verbs", {})


def journal_dir(root=None, journal=None):
    """FIELDKIT_UNDO_DIR (tests), else an explicit folder, else state/undo of the checkout that owns state/."""
    env = os.environ.get("FIELDKIT_UNDO_DIR")
    if env:
        return Path(env)
    if journal:
        return Path(journal)
    from fieldkit.core.settings import state_root
    return state_root(root) / "state" / "undo"


def final_warning(verb):
    """The sentence to show BEFORE the yes for a verb that cannot be undone, else ''."""
    v = verbs().get(verb) or {}
    return "" if v.get("reversible", True) else "This cannot be undone."


def cannot_undo(card_id):
    """True when the card is marked in fieldkit/desk/undo_marks.yaml as one that cannot be undone (push, publish, send)."""
    marks = (load_yaml((Path(__file__).resolve().parent.parent / "desk" / "undo_marks.yaml").read_text(encoding="utf-8"))
             or {}).get("cannot_undo") or {}
    return card_id in marks


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(roots):
    """-> {path: sha or None for too big}, every file under the roots (a root may be a file or a folder)."""
    out = {}
    for r in roots:
        r = Path(r)
        if r.is_file():
            out[str(r)] = _sha(r)
        elif r.is_dir():
            for p in sorted(r.rglob("*")):
                if p.is_file():
                    out[str(p)] = _sha(p)
    return out


def _append(d, row):
    d.mkdir(parents=True, exist_ok=True)
    with open(d / f"journal-{time.strftime('%Y-%m')}.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _blob(d, src, sha):
    b = d / "blobs" / sha
    if not b.exists():
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, b)
    return str(b.name)


def _new_id():
    return time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid() % 10000:04d}{int(time.time() * 1000) % 1000:03d}"


@contextlib.contextmanager
def record(verb, roots, root=None, journal=None, **fmt):
    """Journal an action that changes files: copies before, fingerprint after. Never breaks the action itself."""
    spec = verbs().get(verb)
    if spec is None:
        raise KeyError(f"undo: verb {verb!r} is not in fieldkit/desk/undo_verbs.yaml")
    d = journal_dir(root, journal)
    rid, why_not = _new_id(), ""
    roots = [str(r) for r in roots]
    try:
        before = _files(roots)
        for p, sha in before.items():
            if Path(p).stat().st_size > MAX_COPY:
                why_not = "a file is too big to keep a copy"
        copies = {} if why_not else {p: _blob(d, p, sha) for p, sha in before.items()}
        _append(d, {"id": rid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verb": verb, "roots": roots,
                    "words": spec["words"].format(**fmt), "owner_only": bool(spec.get("owner_only")),
                    "reversible": not why_not, "why_not": why_not, "kind": "files",
                    "before": {p: {"sha": s, "blob": copies.get(p, "")} for p, s in before.items()}})
        ok = True
    except Exception:  # noqa: BLE001 - the journal never breaks what it watches
        ok = False
    try:
        yield rid
    finally:
        if ok:
            try:
                after = _files(roots)
                _append(d, {"id": rid, "noop": True} if after == before else {"id": rid, "end": True, "after": after})
                if after != before and not why_not:
                    say_done(spec["words"].format(**fmt))
            except Exception:  # noqa: BLE001
                pass


def say_done(words, quiet=None):
    """Every command that changes something ends with the way back (owner 2026-12-11): the number is always 1, the
    newest action. Said on the error stream of a person's terminal only, so a pipe or --json output stays clean."""
    if quiet is None:
        quiet = bool(os.environ.get("FIELDKIT_QUIET")) or not sys.stderr.isatty()
    if not quiet:
        print(f"Done: {words}. Type: fk undo 1 to put it back.", file=sys.stderr)


def record_command(verb, words, inverse, root=None, journal=None, owner_only=False):
    """Journal a change a tool already knows how to reverse: `inverse` is the argv that reverses it."""
    d = journal_dir(root, journal)
    rid = _new_id()
    _append(d, {"id": rid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verb": verb, "words": words,
                "owner_only": owner_only, "reversible": True, "why_not": "", "kind": "command", "inverse": list(inverse)})
    say_done(words)
    return rid


def record_value(path, was, words, root=None, journal=None):
    """Journal a one-file setting that something else already changed (the menu's language file): `was` is the old text
    or None when the file did not exist. Call it right AFTER the change."""
    d = journal_dir(root, journal)
    rid, p = _new_id(), str(path)
    before = {}
    if was is not None:
        h = hashlib.sha256(was.encode("utf-8")).hexdigest()
        (d / "blobs").mkdir(parents=True, exist_ok=True)
        (d / "blobs" / h).write_bytes(was.encode("utf-8"))
        before = {p: {"sha": h, "blob": h}}
    _append(d, {"id": rid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verb": "setting", "roots": [p], "words": words,
                "owner_only": False, "reversible": True, "why_not": "", "kind": "files", "before": before})
    _append(d, {"id": rid, "end": True, "after": _files([p])})
    return rid


def record_final(verb, words, root=None, journal=None):
    """Journal an action that cannot be undone (so the list says so, plainly)."""
    d = journal_dir(root, journal)
    rid = _new_id()
    _append(d, {"id": rid, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verb": verb, "words": words, "owner_only": False,
                "reversible": False, "why_not": "this cannot be undone", "kind": "final"})
    return rid


def entries(root=None, journal=None):
    """-> every action, oldest first, begin and end lines folded, with `undone` set."""
    d = journal_dir(root, journal)
    by, order = {}, []
    for p in sorted(d.glob("journal-*.jsonl")) if d.is_dir() else []:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            e = by.get(r.get("id"))
            if "noop" in r and e is not None:
                by.pop(r["id"])
                order.remove(r["id"])
            elif "end" in r and e is not None:
                e["after"] = r["after"]
            elif "undone" in r and e is not None:
                e["undone"] = r["undone"]
            elif "verb" in r:
                by[r["id"]] = r
                order.append(r["id"])
    return [by[i] for i in order]


def _clock(e):
    return str(e.get("at", ""))[11:16]


def listing(root=None, journal=None, n=SHOW):
    """-> the last n actions not yet undone, newest first, each with a plain line."""
    out = [e for e in reversed(entries(root, journal)) if not e.get("undone")][:n]
    for e in out:
        e["line"] = f"{_clock(e)} {e['words']}" + ("" if e["reversible"] else f"  (cannot be undone: {e['why_not']})")
    return out


def _owner_ok(e):
    if not e.get("owner_only"):
        return ""
    from fieldkit.buildh import task
    return "" if task.owner_terminal() else (
        "this was the owner's decision: only the owner, at a real terminal, undoes it "
        f"(refused because: {task.owner_terminal_why() or 'not a person terminal'})")


def check(e):
    """-> '' when the action can be undone now, else the plain reason it cannot."""
    if e.get("undone"):
        return "it was already undone"
    if not e.get("reversible"):
        return e.get("why_not") or "this cannot be undone"
    if e["kind"] == "command":
        return ""
    if "after" not in e:
        return "it never finished, so what it left is not known"
    now = _files(e["roots"])
    if now != e["after"]:
        gone = sorted(set(now) ^ set(e["after"]) | {p for p in now if p in e["after"] and now[p] != e["after"][p]})
        return "something changed since (" + ", ".join(Path(p).name for p in gone[:3]) + "): undo the newer action first"
    return ""


def undo(e, root=None, journal=None, run=None):
    """Reverse one action. -> a plain line. Raises Refused with the reason."""
    why = _owner_ok(e) or check(e)
    if why:
        raise Refused(why)
    d = journal_dir(root, journal)
    if e["kind"] == "command":
        from fieldkit import proc as fkproc
        r = (run or fkproc.run)(e["inverse"], capture_output=True, text=True)
        if r.returncode != 0:
            said = [x for x in ((r.stderr or "") + (r.stdout or "")).splitlines() if x.strip()]
            raise Refused(f"the tool's own undo refused (exit {r.returncode})" + (f": {said[-1][:160]}" if said else ""))
    else:
        now = _files(e["roots"])
        trash = d / "trash" / e["id"]
        for p in now:                                    # made by the action: moved aside, never deleted
            if p not in e["before"]:
                t = trash / Path(p).name
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(p, t)
        for p, b in e["before"].items():
            Path(p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(d / "blobs" / b["blob"], p)
            if _sha(p) != b["sha"]:
                raise Refused(f"{Path(p).name} did not come back exactly; copies are in {d / 'blobs'}")
    _append(d, {"id": e["id"], "undone": time.strftime("%Y-%m-%dT%H:%M:%S")})
    e["undone"] = True
    return _w("undone", words=e["words"])


def _w(key, **blanks):
    """One sentence of the screen in the chosen language (undo_words.yaml, G17.50)."""
    from fieldkit.core import uilang
    return uilang.say(Path(__file__).with_name("undo_words.yaml"), key, **blanks)


def main(argv=None, prog="fieldkit undo"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="?", default="", help="last | a number from the list")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--yes", action="store_true", help="skip the one question (a person's own script)")
    ap.add_argument("--note-setting", metavar="PATH", help=argparse.SUPPRESS)      # the menu: a setting file was just changed
    ap.add_argument("--was", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--words", default="", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.note_setting:
        record_value(a.note_setting, a.was, a.words or f"you changed the setting {Path(a.note_setting).name}")
        return 0
    rows = listing()
    if a.json:
        print(json.dumps([{"n": i + 1, "id": e["id"], "at": e["at"], "words": e["words"], "reversible": e["reversible"],
                           "owner_only": e["owner_only"], "why_not": e["why_not"] or check(e)}
                          for i, e in enumerate(rows)], indent=1, ensure_ascii=False))
        return 0
    if not rows:
        print(_w("nothing"))
        return 0
    pick = None
    if a.what == "last":
        pick = rows[0]
    elif a.what.isdigit() and 1 <= int(a.what) <= len(rows):
        pick = rows[int(a.what) - 1]
    elif a.what:
        print(_w("no_action", what=a.what) + "\n  fk undo")
        return 2
    if pick is None:
        listed = [f"{i:>2}. {e['line']}" for i, e in enumerate(rows, 1)]
        if not sys.stdin.isatty():
            print("\n".join(listed))
            print(_w("next_n"))
            return 0
        typed = asking.question(_w("type_number"), listed, enter=True)
        if not typed.isdigit() or not 1 <= int(typed) <= len(rows):
            print(_w("unchanged"))
            return 0
        pick = rows[int(typed) - 1]
    if not a.yes:
        if not sys.stdin.isatty():
            print(_w("to_undo", words=pick["words"]) + f"\nNEXT: fk undo {rows.index(pick) + 1} --yes")
            return 0
        if not asking.yes(_w("ask", words=pick["words"]), words=("y", "yes", "da", "s", "si", "sí", "sim")):
            print(_w("unchanged"))
            return 0
    try:
        print(undo(pick))
    except Refused as r:
        print(_w("not_undone", why=r))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
