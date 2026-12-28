# Version: 1.0.0 · updated 26-10-28-17-28
"""fieldkit plan next: where the harness plan stands, so no session forgets it (owner, 2026-10-28: "Just make sure
noone forgets stuff . It costs us a lot of money").

Reads docs/HARNESS-PLAN.md (the item tables and the Order table) and the merge commits on origin/main since that file
was added. An item id in the trailing parenthesis of a merged pull request's title marks the item done: "(R5)",
"(O2, C6)", "(R4 + O5)". Name an id there only when the pull request finishes the item. A merge counts only while the
item's status cell says PLANNED: a status written by hand (PARTIAL ..., WINDOWS DONE ...) wins over it. Merges older
than the plan are not read: they used O1-O4 for other stages.

    fieldkit plan next [--json] [--write]
    fieldkit plan progress [...]    is the plan shrinking or growing (fieldkit/plan_progress.py; fk progress)

--write sets each PLANNED status cell the merges finished to "DONE (PR #N)". Every run saves the one-line summary to
state/plan-next.json; `fieldkit zero`, both handovers and the room hook show that line (the hook reads only the file,
no git call per tool call).

The line also counts the lessons in docs/LESSONS.yaml with no tool yet (no `tool`, or a `test` file this checkout does
not have): a mistake written down but not made a check stays on every session's screen until it is one (I8).
"""
import argparse
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path
from .core import heldfile

from . import planrows
from .core.settings import state_root
from fieldkit.core.settings import load_yaml

from fieldkit.core.rulesroot import rules_root

ROOT = rules_root(Path(__file__).resolve().parents[1])    # G19.506: from a wheel the plan is in the checkout, not in site-packages
PLAN = "docs/HARNESS-PLAN.md"
LESSONS = "docs/LESSONS.yaml"
ID = re.compile(r"\b([RLOCIWPZG]\d+)\b")
# 2026-11-10: W, Z and G rows were never read, so W10's "FINAL GOAL, not now" was invisible and the hook said "open W10"
ROW_ID = re.compile(r"^\|\s*([RLOCIWPZG]\d+)\s*\|")
TAIL_PAREN = re.compile(r"\(([^()]*)\)\s*$")
# 2026-11-10: "P24: Zero as commander ..." (#415) was never seen as P24's merge: only a trailing "(P24)" counted
HEAD_IDS = re.compile(r"^\s*((?:[RLOCIWPZG]\d+)(?:\s*[,/+&]\s*[RLOCIWPZG]\d+)*)\s*:")


def state_file(root=None):
    return Path(os.environ.get("FIELDKIT_PLAN_STATE") or (state_root(root or ROOT) / "state" / "plan-next.json"))


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def items(text):
    """-> {id: status cell} for every item row (first cell R1, O2, ...; status is the last cell)."""
    out = {}
    for line in text.splitlines():
        m = ROW_ID.match(line)
        if m:
            out[m.group(1)] = _cells(line)[-1]
    return out


def order(text):
    """-> [(phase, [ids])] from the "## Order" table, in its order."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.startswith("## Order")
            continue
        if not inside or not line.startswith("|") or set(line) <= set("|- "):
            continue
        c = _cells(line)
        if len(c) >= 2 and c[0] != "phase":
            out.append((c[0], list(dict.fromkeys(ID.findall(c[1])))))
    return out


def _git(root, *args, run=fkproc.run):
    try:
        r = run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def merged(root, run=fkproc.run):
    """-> {id: "#N"} from the merge commits since the plan was added (origin/main, else HEAD). Offline: local refs."""
    added = _git(root, "log", "--diff-filter=A", "--format=%H", "--", PLAN, run=run).split()
    if not added:
        return {}
    tip = "origin/main" if _git(root, "rev-parse", "--verify", "-q", "origin/main", run=run).strip() else "HEAD"
    log = _git(root, "log", "--merges", "--reverse", "--format=%s%x1f%b%x1e", f"{added[-1]}..{tip}", run=run)
    out = {}
    for rec in log.split("\x1e"):
        subj, _, body = rec.strip().partition("\x1f")
        pr = re.search(r"Merge pull request (#\d+)", subj)
        title = (body.strip().splitlines() or [""])[0]
        m = TAIL_PAREN.search(title) or HEAD_IDS.match(title)
        if pr and m:
            for i in ID.findall(m.group(1)):
                out.setdefault(i, pr.group(1))
    return out


def lessons(root):
    """-> {"total", "untooled": [ids]} from docs/LESSONS.yaml; None when the file is missing or unreadable."""
    try:
        data = load_yaml((Path(root) / LESSONS).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError, ImportError):
        return None
    rows = [r for r in (data.get("lessons") or []) if isinstance(r, dict)]
    bad = [str(r.get("id") or r.get("what", "?")[:30]) for r in rows
           if not str(r.get("tool") or "").strip() or not r.get("test") or not (Path(root) / str(r["test"])).is_file()]
    return {"total": len(rows), "untooled": bad}


def lessons_note(ls):
    if ls is None:
        return f"; {LESSONS} missing"
    return f"; lessons with no tool yet: {len(ls['untooled'])} of {ls['total']}" if ls["untooled"] else ""


def is_done(status):
    return status.upper().startswith("DONE")


def is_held(status):
    """An item the owner holds back (W10: "FINAL GOAL, not now"): never the next thing to start."""
    u = status.upper()
    return u.startswith("FINAL GOAL") or "NOT NOW" in u


def master_next(root):
    """-> next_()'s dict from the master plan (docs/plan/rows), the same on every machine and from any folder."""
    from . import masterplan
    rows = masterplan.entries(root)
    openr = sorted((i for i, r in rows.items() if masterplan.kind(r["state"]) == "open"), key=planrows.natural)
    held = [i for i in openr if is_held(rows[i]["state"])]
    work = [i for i in openr if i not in held]
    done = [i for i, r in rows.items() if masterplan.kind(r["state"]) == "done"]
    first = ""
    if work:
        first = " ".join(str(rows[work[0]]["text"]).split()).removeprefix(f"{work[0]}: ")   # a row that opens with its own name
        if len(first) > 90:
            first = first[:90].rsplit(" ", 1)[0] + " ..."
    line = masterplan.left_line(root, earlier=False) + (f". Next: {work[0]}: {first}" if work else ". Nothing open to start") \
        + ". Type: fk master"
    ls = lessons(root)
    line += lessons_note(ls)
    phases = [{"phase": "master plan", "items": openr, "done": [], "held": held, "open": work}]
    return {"ok": True, "lessons": ls, "parked_ideas": 0, "phase": "master plan" if work else None, "open": work,
            "done": done, "merged": {}, "statuses": {i: r["state"] for i, r in rows.items()}, "phases": phases,
            "line": line, "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def next_(root=None, run=fkproc.run):
    """-> {"phase", "open", "done", "line", ...}: the first phase with an open item, and the plan's one line."""
    root = Path(root or ROOT)
    if (root / planrows.FOLDER).is_dir():            # the ONE master plan (fk master); HARNESS-PLAN.md is history
        return master_next(root)
    p = root / PLAN
    if not p.is_file():
        return {"ok": False, "line": "PLAN: no plan rows found here. Type: fk master", "phases": []}
    text = planrows.plan_text(PLAN, root)           # row files (docs/plan/rows) win over the table
    st, mg = items(text), merged(root, run=run)
    phases = []
    for name, ids in order(text):
        done = [i for i in ids if is_done(st.get(i, "")) or (i in mg and st.get(i, "PLANNED") == "PLANNED")]
        held = [i for i in ids if i not in done and is_held(st.get(i, ""))]
        phases.append({"phase": name, "items": ids, "done": done, "held": held,
                       "open": [i for i in ids if i not in done and i not in held]})
    cur = next((ph for ph in phases if ph["open"]), None)
    held = [i for ph in phases for i in ph["held"]]
    if cur is None:
        line = ("PLAN: every phase of the Order table is done (docs/HARNESS-PLAN.md)" if not held else
                f"PLAN: nothing open to start; held by the owner, never started by an agent: {' '.join(held)}"
                " - docs/HARNESS-PLAN.md")
    else:
        line = (f"PLAN: phase {cur['phase']}: open {' '.join(cur['open'])}"
                + (f" (done {' '.join(cur['done'])})" if cur["done"] else "")
                + (f"; held by the owner: {' '.join(held)}" if held else "")
                + " - docs/HARNESS-PLAN.md, fieldkit plan next")
    ls = lessons(root)
    line += lessons_note(ls)
    try:
        from . import ideas
        parked = ideas.parked_count(root)
    except Exception:  # noqa: BLE001
        parked = None                  # not 0: nobody counted
    return {"ok": True, "lessons": ls, "parked_ideas": parked, "phase": cur and cur["phase"], "open": cur["open"] if cur else [],
            "done": cur["done"] if cur else [], "merged": mg, "statuses": st, "phases": phases, "line": line,
            "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def write_statuses(root, mg):
    """Set each PLANNED status cell whose item a merge finished to "DONE (PR #N)". -> the ids written."""
    p = Path(root) / PLAN
    lines, out = p.read_text(encoding="utf-8").split("\n"), []
    for k, line in enumerate(lines):
        m = ROW_ID.match(line)
        if m and m.group(1) in mg and line.rstrip().endswith("| PLANNED |"):
            lines[k] = line.rstrip()[:-len("PLANNED |")] + f"DONE (PR {mg[m.group(1)]}) |"
            out.append(m.group(1))
    if out:
        from .method import undo
        with undo.record("setting", [p], what="of the plan (items marked DONE)"):
            heldfile.write_text(p, "\n".join(lines))
    return out


def save(r, root=None):
    f = state_file(root)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({k: r.get(k) for k in ("line", "phase", "open", "done", "lessons", "at")}, indent=1),
                     encoding="utf-8")
    except OSError:
        pass
    return f


def line(root=None, live=True, progress=True):
    """The plan's one line: computed (live) and saved, or read from the saved file (the hook: no git). "" on none.
    The progress line (fieldkit plan progress) rides under it, the same way; progress=False where space is capped."""
    try:
        from . import plan_progress
        extra = "" if not progress else plan_progress.refresh(root) if live else plan_progress.saved(root).get("line", "")
        if live:
            r = next_(root)
            if r.get("ok"):
                save(r, root)
            return "\n".join(x for x in (r["line"], extra) if x)
        out = json.loads(state_file(root).read_text(encoding="utf-8")).get("line") or ""
        out = "\n".join(x for x in (out, extra) if x)
        try:                          # P26: a capture about to lapse rides the same hook line (asked of the owner once)
            from .capture import switch
            out = "\n".join(x for x in (out, switch.ask_extension()) if x)
        except Exception:  # noqa: BLE001
            pass
        return out
    except Exception:  # noqa: BLE001 - the plan line never breaks the command that carries it
        return ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["progress"]:                      # its own options: --since, --by, --plan (--write means a report)
        from . import plan_progress
        return plan_progress.main(argv[1:])
    if argv[:1] == ["master"]:                        # P77: the one master plan (count, generated copy, second-list gate)
        from . import masterplan
        return masterplan.main(argv[1:])
    if argv[:1] == ["board"]:
        from . import lifecycle
        return lifecycle.main(["board", *argv[1:]])
    if argv[:1] == ["next-order"]:
        from .lifecycle import nextorder
        return nextorder.main(argv[1:])
    if argv[:1] == ["queue"]:
        from .lifecycle import slotfill
        return slotfill.main(argv[1:])
    if argv[:1] == ["pool"]:
        from .lifecycle import pool
        return pool.main(argv[1:])
    if argv[:1] == ["gaps"]:
        from . import gaps
        return gaps.main(argv[1:])
    if argv[:1] == ["idle"]:
        from .lifecycle import idle
        return idle.main(argv[1:])
    ap = argparse.ArgumentParser(prog="fieldkit plan", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["next", "progress", "row", "rows", "master", "board", "next-order", "queue", "pool", "gaps", "idle"])
    ap.add_argument("id", nargs="?", help="row: the row id, e.g. G11.44")
    ap.add_argument("--state", help="row: the new state, e.g. 'DONE (PR #12)'")
    ap.add_argument("--text", help="row: what the row asks for")
    ap.add_argument("--check", metavar="BASE", help="rows: exit 3 when this branch edits rows inside a plan table")
    ap.add_argument("--move", metavar="BASE", help="rows: move those edits into row files")
    ap.add_argument("--tidy", action="store_true", help="rows: move each row to the folder its state names (done/dropped: docs/plan/done)")
    ap.add_argument("--dups", action="store_true", help="rows: exit 3 when a plan table holds one row id twice")
    ap.add_argument("--write", action="store_true", help="mark the items merges finished DONE in the plan file")
    ap.add_argument("--repo", help="the Fieldkit checkout (default: the one you stand in for row and rows, else this one)")
    ap.add_argument("--json", action="store_true")
    # listed here so `fieldkit plan --help`, the command tree and the tool card see them; `progress` parses its own above
    ap.add_argument("--plan", help="progress: the plan file (default: docs/P53-ACTION-PLAN.md)")
    ap.add_argument("--since", help="progress: only this time, 48h, 7d or 2026-12-09")
    ap.add_argument("--every", choices=["day", "hour", "commit"], help="progress: one table row per ...")
    ap.add_argument("--by", choices=["stage"], help="progress: rows left and done per stage letter")
    a = ap.parse_args(argv)
    if a.action in ("row", "rows"):
        a.repo = a.repo or str(planrows.standing_in() or ROOT)      # a row is written where its writer stands
        return planrows.cli(a.action, a.id, a)
    a.repo = a.repo or str(ROOT)
    r = next_(a.repo)
    if not r["ok"]:
        print(r["line"])
        return 1
    r["written"] = write_statuses(a.repo, r["merged"]) if a.write else []
    from .method import strikes
    r["parked"] = strikes.parked_line()
    save(r, a.repo)
    if a.json:
        print(json.dumps(r, indent=1))
        return 0
    print(r["line"])
    if r["parked"]:
        print(r["parked"])
    for ph in r["phases"]:
        mark = ("NOW " if ph["phase"] == r["phase"] else "open") if ph["open"] else ("held" if ph["held"] else "done")
        print(f"  {mark}  {ph['phase']}: " + " ".join(
            i + ("*" if i in ph["done"] else " (held by the owner, not work to do)" if i in ph["held"] else "")
            for i in ph["items"]))
    if r.get("lessons") and r["lessons"]["untooled"]:
        print(f"  lessons with no tool yet ({LESSONS}): {' '.join(r['lessons']['untooled'])}")
    stale = [i for i in r["merged"] if r["statuses"].get(i) == "PLANNED" and i not in r["written"]]
    if r["written"]:
        print(f"written DONE: {' '.join(r['written'])} in {PLAN}")
    if r.get("parked_ideas"):
        print(f"  {r['parked_ideas']} parked ideas (not plan work): fieldkit review")
    print("NEXT: " + (f"work on {r['open'][0]} (phase {r['phase']})" if r["open"] else "nothing open")
          + ("" if a.write or not stale else f"; fieldkit plan next --write marks merged items in {PLAN}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
