"""The lesson loop: a CI failure seen twice becomes a gate (lessons-loop G11.23 f; docs/VISION.md "The learning loop").

    fieldkit lessons record --log FILE [--pr N] [--branch B] [--sha S]   count the CI signatures a red log shows
    fieldkit lessons check     exit 3 when a signature seen 2+ times names no gate that exists (the loop is broken)
    fieldkit lessons slip ID --evidence TEXT   an agent's own mistake seen again (conduct.yaml); fk slip
    fieldkit lessons causes    the top three causes of the week and whether a gate holds each, in plain words
    fieldkit lessons fixcheck  exit 3 when this branch fixes a red main and adds no signature (preflight gate main-fix-lesson)
    fieldkit lessons rate      the repeat-failure rate: reds whose signature already had a gate (target 0)
    fieldkit lessons add TEXT [--session NAME]   one lesson line into the shared lessons folder, from any worktree
    fieldkit lessons collect   every lesson note: the shared folder plus the agents' notes folders (lessons.yaml)
    fieldkit lessons mistake ID   record a repeated mistake from the YAML template (fk mistake ID)
    fieldkit lessons dont [WORDS] what NOT to build and what works instead (fk dont; fieldkit/method/dont.yaml)
    fieldkit lessons proofs   how many rules, cookbook steps and mistakes have a check that runs (G19.544)
    fk lessons / fk lesson TEXT / fk lesson-notes / fk causes   the same, short

Signatures: fieldkit/build/signatures/ci-gates.yaml (every agent reads the same file; nothing lives in one session's
memory). `ship ci-wait` records every red it sees (strikes.count_red). A signature's `gate:` is a gate id in
fieldkit/method/preflight.yaml or a test file; `lessons check` proves it exists.
Sightings are kept per computer in state/lessons-sightings.jsonl, next to the strikes, one line per
(signature, commit), never rewritten.

Written lessons (G11.32, owner order 2026-12-10): a session's own errors and fixes go to
state/coordination/lessons/<session>.md of the MAIN checkout (settings.state_root). A session in a linked worktree could
not write there: the agent app refuses an editor write outside the session's worktree, so almost no session kept its
lessons. `lessons add` is a shell command, so every agent (Claude, OpenCode, Codex, Gemini) runs it from any folder;
`lessons collect` also reads the notes folders the agents fall back to (globs in fieldkit/method/lessons.yaml).
"""
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

SET = "ci-gates"
CONDUCT = Path(__file__).resolve().parents[1] / "build" / "signatures" / "conduct.yaml"
ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT = Path(__file__).resolve().parent / "preflight.yaml"
NOTES_DATA = Path(__file__).resolve().parent / "lessons.yaml"
NOTES_ENV = "FIELDKIT_LESSON_NOTES_DIR"            # the shared lessons folder (tests move it)
GLOBS_ENV = "FIELDKIT_LESSON_NOTES_GLOBS"          # extra notes globs, os.pathsep-separated (tests, other agents)
SESSION_ENVS = ("FIELDKIT_SESSION", "CLAUDE_SESSION_ID", "CODEX_SESSION_ID", "GEMINI_SESSION_ID", "OPENCODE_SESSION")
REPEAT_TARGET = 0.0


def ledger():
    """Next to the strikes registry (state/parked.json), so a test's FIELDKIT_PARKED_FILE moves both."""
    if os.environ.get("FIELDKIT_LESSONS_DIR"):
        return Path(os.environ["FIELDKIT_LESSONS_DIR"]) / "lessons-sightings.jsonl"
    from . import strikes
    return strikes.path().parent / "lessons-sightings.jsonl"


def signatures():
    from ..build import triage
    return {s["id"]: s for s in triage.load_signatures(SET)}


def gate_ids(path=PREFLIGHT):
    from ..core import settings
    return {g["id"] for g in (settings.read_file(path) or {}).get("gates", []) if isinstance(g, dict) and g.get("id")}


def gate_exists(gate, root=ROOT, gates=None):
    if not gate:
        return False
    if "/" in str(gate) or str(gate).endswith(".py"):
        return (Path(root) / gate).is_file()
    return gate in (gate_ids() if gates is None else gates)


def sightings(path=None):
    p = Path(path or ledger())
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


FAILED_TEST = re.compile(r"^(?:FAILED|ERROR)\s+\S+::\S+", re.M)


def _hits(text):
    """-> the ids of the CI signatures a red log shows."""
    from ..build import triage
    found = triage.triage_text(text, SET)["matches"]
    if FAILED_TEST.search(text):
        # G18.44: a log that names its failing test is counted by the failure's own lines; a lesson found only
        # elsewhere in the log (a line every run prints) is no sighting of this red.
        found = [m for m in found if m.get("matched_in") != "log"]
    return [m["id"] for m in found]


def _unseen(hits, sha, seen):
    """-> the signatures of this red that the ledger (`seen`) does not hold for this commit; [""] for a red with no known
    cause. Left out, the repeat rate read 99% (119 of 120, 2026-12-24): only reds of a known cause were ever counted."""
    if not sha:
        return hits
    have = {s.get("sig") for s in seen if s.get("sha") == sha}
    return [sid for sid in hits if sid not in have] if hits or have else [""]


def _append(p, rows):
    if not rows:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
    except OSError:
        pass


def record(text, pr=None, branch="", sha="", now=time.time, path=None, sigs=None, gates=None):
    """Triage a red log against the CI set; append one sighting per (signature, commit) not seen yet.
    -> {"matched": [ids], "new": [ids], "repeats": [ids whose gate already existed]}"""
    hits = _hits(text or "")
    sigs = signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    p = Path(path or ledger())
    rows = [{"at": round(now()), "sig": sid, "pr": pr, "branch": branch, "sha": sha,
             "gated": gate_exists((sigs.get(sid) or {}).get("gate"), gates=gates)}
            for sid in _unseen(hits, sha, sightings(p) if sha else [])]
    _append(p, rows)
    return {"matched": hits, "new": [r["sig"] for r in rows if r["sig"]], "repeats": [r["sig"] for r in rows if r["gated"]]}


def record_lines(lines, **kw):
    """strikes.count_red's door: never raises (a red is counted whatever the ledger does)."""
    try:
        return record("\n".join(lines or []), **kw)
    except Exception:  # noqa: BLE001
        return {"matched": [], "new": [], "repeats": []}


def check(rows=None, sigs=None, gates=None, root=ROOT):
    """-> findings: signatures seen on 2+ commits whose gate is missing or does not exist."""
    rows = sightings() if rows is None else rows
    sigs = signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    seen = {}
    for r in rows:
        seen.setdefault(r.get("sig"), set()).add(r.get("sha") or r.get("at"))
    out = []
    for sid, shas in sorted(seen.items()):
        if len(shas) < 2 or sid not in sigs:
            continue
        gate = sigs[sid].get("gate")
        if not gate_exists(gate, root=root, gates=gates):
            out.append({"sig": sid, "seen": len(shas), "gate": gate,
                        "fix": f"add a gate to fieldkit/method/preflight.yaml or a test, and set `gate:` of {sid} "
                               f"in fieldkit/build/signatures/ci-gates.yaml" if not gate else
                               f"gate {gate!r} of {sid} does not exist: add it or correct the name"})
    return out


# ---------------------------------------------------------------- conduct slips (an agent's own mistakes, G15.46)

def conduct_ledger():
    return ledger().with_name("conduct-sightings.jsonl")


def conduct_signatures(path=None):
    from ..core import settings
    return {s["id"]: s for s in (settings.read_file(path or CONDUCT) or {}).get("signatures", [])
            if isinstance(s, dict) and s.get("id")}


def slip(sig, evidence, now=time.time, path=None, sigs=None, who=""):
    """Record one sighting of a conduct signature on this computer. -> the row. An unknown id is an error (ValueError)."""
    sigs = conduct_signatures() if sigs is None else sigs
    evidence = " ".join(str(evidence or "").split())
    if sig not in sigs:
        raise ValueError(f"unknown conduct signature {sig!r}; known: {', '.join(sorted(sigs))}")
    if not evidence:
        raise ValueError("a slip needs --evidence: where it happened and what showed it")
    row = {"at": round(now()), "sig": sig, "evidence": evidence[:300], "who": who or session_name()}
    p = Path(path or conduct_ledger())
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def conduct_check(rows=None, sigs=None, gates=None, root=ROOT):
    """-> findings: conduct signatures seen 2+ times whose gate is missing or does not exist (same rule as `check`)."""
    rows = sightings(conduct_ledger()) if rows is None else rows
    sigs = conduct_signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    count = {}
    for r in rows:
        count[r.get("sig")] = count.get(r.get("sig"), 0) + 1
    out = []
    for sid, n in sorted(count.items()):
        if n < 2 or sid not in sigs:
            continue
        gate = sigs[sid].get("gate")
        if not gate_exists(gate, root=root, gates=gates):
            out.append({"sig": sid, "seen": n, "gate": gate,
                        "fix": f"write the gate for {sid} (a test that fails on it) and set `gate:` in "
                               f"fieldkit/build/signatures/conduct.yaml" if not gate else
                               f"gate {gate!r} of {sid} does not exist: add it or correct the name"})
    return out


def conduct_repeats(rows=None, sigs=None, gates=None, days=7, now=time.time, root=ROOT):
    """-> how many slips of the window repeat a signature that already had a gate (the gate did not hold; target 0)."""
    rows = sightings(conduct_ledger()) if rows is None else rows
    sigs = conduct_signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    since = now() - days * 86400
    return sum(1 for r in rows if (r.get("at") or 0) >= since and gate_exists((sigs.get(r.get("sig")) or {}).get("gate"),
                                                                              root=root, gates=gates))


def conduct_notice(now=time.time):
    """One line for Zero's turn hook: '' when the count is 0 (target) or on any error."""
    try:
        n = conduct_repeats(now=now)
        f = conduct_check()
    except Exception:  # noqa: BLE001
        return ""
    if not n and not f:
        return ""
    return (f"CONDUCT REPEATS (7 days, target 0): {n} slip(s) repeated a mistake that already had a gate; "
            f"{len(f)} seen twice with no gate. Run: fk lessons check")


def rate(rows=None, days=7, now=time.time):
    """-> {"reds", "repeats", "rate", "target", "days"}: red commits in the window, and those of them that show a
    signature which already had a gate. One commit counts once, however many signatures its log shows."""
    rows = sightings() if rows is None else rows
    since = now() - days * 86400
    win = {}
    for i, r in enumerate(rows):
        if (r.get("at") or 0) >= since:
            key = r.get("sha") or i
            win[key] = win.get(key, False) or bool(r.get("gated"))
    rep = sum(win.values())
    return {"reds": len(win), "repeats": rep, "rate": round(rep / len(win), 3) if win else 0.0,
            "target": REPEAT_TARGET, "days": days}


def _cause(sid, count, state, gate, lang):
    """What one repeated failure needs next, in one sentence."""
    from ..review_blocks import tell as _tell
    if state == "gate":
        return _tell("le_gate", "{sig} seen {n} time(s): a gate stops it before the push ({gate}), so each new sighting is a "
                     "gate that did not hold", lang, sig=sid, n=count, gate=gate)
    if state == "missing":
        return _tell("le_missing", "{sig} seen {n} time(s): a gate is named ({gate}) but does not exist: add it", lang,
                     sig=sid, n=count, gate=gate)
    return _tell("le_none", "{sig} seen {n} time(s): no gate yet: write the test that fails on it and name it in the "
                 "signature", lang, sig=sid, n=count)


def top_causes(rows=None, sigs=None, gates=None, days=7, n=3, now=time.time, root=ROOT, lang="en"):
    """-> the n signatures seen most in the window: [{"sig", "count", "state", "gate", "plain"}]. state is `gate` (a gate
    exists and a repeat is a gate that did not hold), `missing` (a gate is named but not there) or `none`."""
    rows = sightings() if rows is None else rows
    sigs = signatures() if sigs is None else sigs
    gates = gate_ids() if gates is None else gates
    since = now() - days * 86400
    count = {}
    for r in rows:
        if (r.get("at") or 0) >= since and r.get("sig"):
            count[r["sig"]] = count.get(r["sig"], 0) + 1
    out = []
    for sid, c in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))[:n]:
        gate = (sigs.get(sid) or {}).get("gate")
        state = "gate" if gate_exists(gate, root=root, gates=gates) else ("missing" if gate else "none")
        out.append({"sig": sid, "count": c, "state": state, "gate": gate, "plain": _cause(sid, c, state, gate, lang)})
    return out


def review_lines(rows=None, now=time.time, lang="en"):
    """One block for `fieldkit review`; never raises."""
    try:
        live = rows is None
        rows = sightings() if live else rows              # each ledger is read once for the whole review
        crows = sightings(conduct_ledger()) if live else []
        r = rate(rows, now=now)
        f = check(rows) if live else []
        cr = conduct_repeats(crows, now=now)
        cf = conduct_check(crows)
    except Exception:  # noqa: BLE001
        return []
    from ..review_blocks import tell as _tell
    mw = mistake_lines(lang=lang) if rows is None else []
    if not r["reds"] and not f and not cr and not cf and not mw:
        return []
    out = [_tell("le_rate", "Repeat-failure rate ({days} days): {rate:.0%} - {repeats} of {reds} CI failure(s) came back "
                 "although a gate existed (target 0).", lang, days=r["days"], rate=r["rate"], repeats=r["repeats"],
                 reds=r["reds"])]
    out += [_tell("le_lost", "    lesson not kept: {sig} seen {n} times, no gate", lang, sig=x["sig"], n=x["seen"]) for x in f]
    if cr or cf:
        out.append(_tell("le_conduct", "Conduct repeats (7 days, target 0): {n} slip(s) came back although a gate existed.",
                         lang, n=cr))
        out += [_tell("le_conduct_lost", "    conduct lesson not kept: {sig} seen {n} times, no gate", lang, sig=x["sig"],
                      n=x["seen"]) for x in cf]
    out += mw
    try:
        out += [_tell("le_top", "    top cause {i}: {what}", lang, i=i, what=t["plain"])
                for i, t in enumerate(top_causes(rows, now=now, lang=lang), 1)]
    except Exception:  # noqa: BLE001 - the review never fails on a line
        pass
    return out


def mistake_lines(data=None, lang="en"):
    """G17.12: each agent mistake seen twice that is not yet verified, with its empty barriers (never raises)."""
    try:
        from ..review_blocks import tell as _tell
        from . import mistakes
        data = mistakes.load() if data is None else data
        out = []
        for e in data.get("entries") or []:
            if e.get("status") == "verified" or len(e.get("seen") or []) < 2:
                continue
            b = e.get("barriers") or {}
            empty = [k for k in mistakes.BARRIERS if not str(b.get(k) or "").strip()
                     or str(b.get(k)).lower().startswith("pending:")]
            left = (_tell("mi_empty", "barriers still empty: {names}", lang, names=", ".join(empty)) if empty else
                    _tell("mi_full", "all barriers filled, not yet verified", lang))
            out.append(_tell("mi_seen", "    mistake seen {n} times: {id} ({status}); {left}", lang, n=len(e["seen"]),
                             id=e.get("id"), status=e.get("status"), left=left))
        return out
    except Exception:  # noqa: BLE001
        return []


def notes_dir():
    """The shared lessons folder: state/coordination/lessons of the main checkout, also from a linked worktree."""
    if os.environ.get(NOTES_ENV):
        return Path(os.environ[NOTES_ENV])
    from ..core import settings
    return Path(settings.state_root()) / "state" / "coordination" / "lessons"


def session_name(cwd=None, env=None):
    """-> a file-safe name: the agent's session id variable, else the folder the session works in."""
    env = os.environ if env is None else env
    raw = next((env[k] for k in SESSION_ENVS if env.get(k)), "") or Path(cwd or os.getcwd()).name
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(raw)).strip("-.")[:80] or "session"


def add(text, session=None, now=time.time, folder=None, cwd=None, env=None):
    """Append one lesson line to <folder>/<session>.md (a header first when the file is new). -> the file."""
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("an empty lesson: say what failed and what fixed it")
    name = session_name(env={"FIELDKIT_SESSION": session}) if session else session_name(cwd, env)
    d = Path(folder or notes_dir())
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.md"
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now()))
    new = not p.exists()
    with p.open("a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write(f"# Lessons: {name}\n\n")
        f.write(f"- {stamp} {text}\n")
    return p


def note_globs(path=None, env=None, local=None):
    """-> the notes globs, expanded: lessons.yaml `notes_globs`, fieldkit.local.json lessons.notes_globs, the env.
    A glob whose variable is not set on this computer is left out (never a literal search for the variable)."""
    env = os.environ if env is None else env
    out = []
    try:
        from ..core import settings
        out += list((settings.read_file(path or NOTES_DATA) or {}).get("notes_globs") or [])
        if local is None:
            local = settings.local_settings()
    except Exception:  # noqa: BLE001 - a broken data file is no notes, never a crash
        pass
    out += list(((local or {}).get("lessons") or {}).get("notes_globs") or [])
    out += [g for g in str(env.get(GLOBS_ENV) or "").split(os.pathsep) if g]
    done = []
    for g in out:
        x = os.path.expanduser(re.sub(r"\$\{(\w+)\}", lambda m: env.get(m.group(1)) or m.group(0), str(g)))
        if "${" not in x and x not in done:
            done.append(x)
    return done


SEPARATOR = re.compile(r"^\s*\|[\s:|-]+\|\s*$")


def count_lessons(lines):
    """-> list items plus table body rows (a table's header row, the one above its |---| line, is not a lesson)."""
    n = 0
    for i, ln in enumerate(lines):
        if re.match(r"^\s*(?:[-*]|\d+[.)])\s+\S", ln):
            n += 1
        elif ln.lstrip().startswith("|") and not SEPARATOR.match(ln):
            n += not (i + 1 < len(lines) and SEPARATOR.match(lines[i + 1]))
    return n


def collect(folder=None, globs=None):
    """-> [{"file", "source": "shared"|"notes", "lessons": n, "modified"}], newest first: every lesson file."""
    files = {}
    d = Path(folder or notes_dir())
    for p in (sorted(d.glob("*.md")) if d.is_dir() else []):
        files[str(p.resolve())] = (p, "shared")
    for g in (note_globs() if globs is None else globs):
        for f in sorted(glob.glob(g)):
            p = Path(f)
            if p.is_file():
                files.setdefault(str(p.resolve()), (p, "notes"))
    out = []
    for p, src in files.values():
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            mod = p.stat().st_mtime
        except OSError:
            continue
        out.append({"file": str(p), "source": src, "lessons": count_lessons(lines), "modified": round(mod)})
    return sorted(out, key=lambda r: -r["modified"])


def _cmd_collect(a):
    rows = collect()
    total = sum(r["lessons"] for r in rows)
    if a.json:
        print(json.dumps({"files": rows, "lessons": total, "shared": str(notes_dir())}))
    else:
        for r in rows:
            print(f"{r['lessons']:4d}  {r['source']:6s}  {r['file']}")
        print(f"LESSONS: {total} in {len(rows)} file(s); shared folder {notes_dir()}\nNEXT: "
              + ("turn a repeated one into a gate (docs/LESSONS.md)" if rows else
                 'fieldkit lessons add "WHAT FAILED - WHAT FIXED IT"'))
    return 0


def _cmd_learned(a):
    from . import learned
    try:
        res = learned.learned(days=a.days)
    except RuntimeError as e:
        nxt = "run it inside the Fieldkit checkout"
        print(json.dumps({"error": str(e), "not_checked": True, "next": nxt}) if a.json
              else f"NOT CHECKED: {e}\nNEXT: {nxt}")
        return 3
    print(json.dumps(res) if a.json else "\n".join(learned.lines(res)))
    return 3 if res["not_checked"] else 0


def _cmd_brakes(a):
    from . import brakes
    rows, known = brakes.scan(), brakes.baseline()
    fresh = brakes.new_bare(rows, known)
    print(json.dumps({"brakes": rows, "new_without_reason": fresh}) if a.json else "\n".join(brakes.lines(rows, known)))
    return 3 if fresh else 0


def _cmd_wire(a):
    from . import lessonwire
    entries = lessonwire.all_entries()
    tab = lessonwire.table(entries, ROOT)
    if a.json:
        print(json.dumps({"table": tab, "offers": lessonwire.offers(entries, ROOT)}))
        return 0
    print("\n".join(lessonwire.lines(tab)))
    for n, offered in lessonwire.offers(entries, ROOT).items():
        for o in offered[:3]:
            print(f"OFFER {n}: add a check for {o['id']} ({o['why']})")
    return 0


def _cmd_notice(a):
    from . import notice
    found = notice.pairs(notice.rows_of(ROOT))
    print(json.dumps(found) if a.json else "\n".join([f"{f['row']}: {f['what_happened']}" for f in found] + [f"{len(found)} pair(s) disagree"]))
    return 3 if found else 0


def _cmd_proofs(a):
    from . import ruleproofs
    return ruleproofs.main(a.json)


def main(argv=None, prog="fieldkit lessons"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["record", "check", "rate", "add", "collect", "causes", "fixcheck", "slip", "mistake",
                                           "dont", "learned", "proofs", "wire", "notice", "brakes"])
    ap.add_argument("text", nargs="*", help="add: the lesson, what failed and what fixed it ('-' reads stdin)")
    ap.add_argument("--session", help="add: the file name (default: the agent's session id, else this folder)")
    ap.add_argument("--log", help="record: the red log file ('-' for stdin)")
    ap.add_argument("--evidence", default="", help="slip: where it happened and what showed it")
    ap.add_argument("--pr", type=int)
    ap.add_argument("--branch", default="")
    ap.add_argument("--sha", default="")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "add":
        text = sys.stdin.read() if a.text == ["-"] else " ".join(a.text)
        try:
            p = add(text, session=a.session)
        except ValueError as e:
            ap.error(str(e))
        except OSError as e:
            print(f"LESSON NOT WRITTEN: {e}\nNEXT: set {NOTES_ENV} to a folder you can write")
            return 1
        print(json.dumps({"file": str(p)}) if a.json else f"LESSON KEPT in {p}\nNEXT: fieldkit lessons collect")
        return 0
    if a.action == "collect":
        return _cmd_collect(a)
    if a.action == "slip":
        if len(a.text) != 1:
            ap.error("slip takes one signature id (fieldkit lessons slip ID --evidence TEXT)")
        try:
            row = slip(a.text[0], a.evidence)
        except ValueError as e:
            ap.error(str(e))
        n = sum(1 for r in sightings(conduct_ledger()) if r.get("sig") == row["sig"])
        print(json.dumps(row) if a.json else f"SLIP KEPT: {row['sig']} seen {n} time(s) on this computer\n"
              f"NEXT: " + ("fk lessons check" if n > 1 else "none"))
        return 0
    if a.action == "dont":
        from . import mistakes
        rules = mistakes.dont_load()
        words = [w.lower() for w in a.text]
        if a.json:
            print(json.dumps({"rules": [r for r in rules
                                        if all(w in " ".join(str(v) for v in r.values()).lower() for w in words)]}))
        else:
            from fieldkit.ui import layout
            layout.say(mistakes.dont_lines(words, rules))
        return 0
    if a.action in ("learned", "proofs", "wire", "notice", "brakes"):
        return {"learned": _cmd_learned, "proofs": _cmd_proofs, "wire": _cmd_wire, "notice": _cmd_notice,
                "brakes": _cmd_brakes}[a.action](a)
    if a.action == "mistake":
        from . import mistakes
        if len(a.text) != 1:
            ap.error("mistake takes one ID, e.g. fk mistake release.bypassed-procedure")
        try:
            mistakes.new(a.text[0])
        except ValueError as e:
            ap.error(str(e))
        print(f"MISTAKE {a.text[0]} recorded in fieldkit/method/mistakes.yaml (blank template, today's date)")
        print("\n".join(mistakes.STEPS) + "\nNEXT: fieldkit lessons check")
        return 0
    if a.text:
        ap.error(f"{a.action} takes no text")
    if a.action == "causes":
        top = top_causes(days=a.days)
        if a.json:
            print(json.dumps({"days": a.days, "causes": top}))
        else:
            for i, t in enumerate(top, 1):
                print(f"{i}. {t['plain']}")
            print(f"CAUSES: {len(top)} in the last {a.days} days\nNEXT: " +
                  ("write the gate for the first one without a gate (docs/LESSONS.md)" if any(t["state"] != "gate" for t in top)
                   else "fieldkit lessons check"))
        return 0
    if a.action == "fixcheck":
        from . import mainfix
        f = mainfix.gate(ROOT)
        print(json.dumps({"ok": not f, "finding": f}) if a.json else
              (f"FAIL: {f}\nNEXT: add the signature, commit, push" if f else
               "PASS: not a fix of a red main, or it carries its lesson\nNEXT: none"))
        return 3 if f else 0
    if a.action == "record":
        if not a.log:
            ap.error("record needs --log FILE")
        text = sys.stdin.read() if a.log == "-" else Path(a.log).read_text(encoding="utf-8", errors="replace")
        r = record(text, pr=a.pr, branch=a.branch, sha=a.sha)
        print(json.dumps(r) if a.json else
              f"LESSONS: {len(r['matched'])} signature(s) matched, {len(r['new'])} new sighting(s), "
              f"{len(r['repeats'])} repeat(s) past a gate\nNEXT: " +
              ("fieldkit lessons check" if r["new"] else "none"))
        return 0
    if a.action == "check":
        f = check() + [dict(x, conduct=True) for x in conduct_check()]
        from . import mistakes
        mf = mistakes.check() + mistakes.dont_check()
        if a.json:
            print(json.dumps({"ok": not f and not mf, "findings": f, "mistakes": mf}))
        else:
            for x in f:
                print(f"LESSON NOT KEPT: {x['sig']} seen {x['seen']} times"
                      f"{'' if x.get('conduct') else ' (commits)'}; fix: {x['fix']}")
            print(f"{'FAIL' if f else 'PASS'}: {len(f)} signature(s) seen twice without a gate\nNEXT: "
                  + ("add the gate in the same PR as the fix" if f else "none"))
            if mf:
                print(mistakes.report(mf))
        return 3 if f or mf else 0
    r = rate(days=a.days)
    print(json.dumps(r) if a.json else
          f"REPEAT-FAILURE RATE ({r['days']} days): {r['rate']:.0%} ({r['repeats']} of {r['reds']}; target 0)\n"
          f"NEXT: " + ("fieldkit lessons check" if r["repeats"] else "none"))
    return 3 if r["repeats"] else 0


if __name__ == "__main__":
    sys.exit(main())
