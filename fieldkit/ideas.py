# Version: 1.0.0 · updated 26-10-29-20-40
"""fieldkit ideas: a suggestion made mid-job is parked, never added to the plan that is running (owner, 2026-10-29: the
finish line kept moving because every suggestion went into the current plan).

    fieldkit ideas add "TITLE" --why "what it would do" [--what "2-3 plain sentences"] [--from owner|agent:NAME]
    fieldkit ideas list [--status parked|accepted|forgotten] [--json]
    fieldkit ideas park [on|off]   today or park: while on, no command adds a plan row (on|off: the owner)
    fieldkit ideas brief           the review brief: each parked idea, its title and what it would do (read only)
    fieldkit ideas add "TITLE" --why W --from agent:NAME --defect   a DEFECT: never reaches the owner's review
    fieldkit ideas defect I-NN     move an idea that is really a defect out of the owner's review; list --defects shows them
    fieldkit ideas built I-NN --pr URL   an agent: the idea is already built (shown in the review; status unchanged)
    fieldkit ideas review          the owner's, at a real terminal: the same as `fieldkit review` (ideas AND inbox)

The store is state/ideas/ideas.json (the truth, for tools) and state/ideas/TODO.Features.Plan.md (the same, written
for a person, rewritten from the json on every change). Both are git-ignored until the owner says "add it to git".
An idea has an id (I-01), a date, a title, what it would do, a source, and a status: parked, accepted or forgotten.
Nothing is ever deleted: a forgotten idea stays in the file, struck through.

Only a person at a terminal changes a status (the same guard as `build-harness decide`: task.owner_terminal(), which
refuses an AI agent's shell even when it has a pty). Accepting assigns the next plan id (P1, P2, ...) and writes a
its row of the master plan (docs/plan/rows/PNNN.md, OPEN) and a small brief for `fieldkit task start` naming it (P144). The store is
never created by a read: `list`, `brief` and the hook on a missing store say so or stay silent.
"""
from fieldkit import asking
import argparse
import json
import re
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

from .core.settings import state_root

ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("parked", "accepted", "forgotten")
JSON_NAME = "ideas.json"


def docs_root(root=None):
    """P141: the folder whose docs/ (plan, rows) the ideas and the review read. An installed (site-packages) fieldkit has
    no docs/, so it reads the checkout it came from (rules_root), never package data."""
    if root:
        return Path(root)
    from .core.rulesroot import rules_root
    return Path(rules_root(ROOT))
MD_NAME = "TODO.Features.Plan.md"


class Refused(Exception):
    pass


def store_dir(root=None):
    return state_root(root or ROOT) / "state" / "ideas"


def _load(root=None):
    p = store_dir(root) / JSON_NAME
    if not p.is_file():
        return {"ideas": []}
    return json.loads(p.read_text(encoding="utf-8"))


def ensure_md(root=None):
    """Rewrite TODO.Features.Plan.md from ideas.json when it is missing or differs (edited by hand, half-written, lost).
    The json is the truth. -> True when it rewrote. A missing json is never created here: nothing to write from."""
    d = store_dir(root)
    if not (d / JSON_NAME).is_file():
        return False
    try:
        want = render(_load(root))
        m = d / MD_NAME
        if m.is_file() and m.read_text(encoding="utf-8") == want:
            return False
        m.write_text(want, encoding="utf-8", newline="\n")
        return True
    except (OSError, ValueError):
        return False


def _stamp(now):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(now() if callable(now) else (now or time.time())))


def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def render(data):
    out = ["# Parked ideas (TODO.Features.Plan)", "",
           "Written by `fieldkit ideas`; rewritten from ideas.json on every change. An idea changes status only when the",
           "owner answers `fieldkit review` at a terminal. Forgotten ideas stay here, struck through.", ""]
    for i in data["ideas"]:
        t = f"~~{i['title']}~~" if i["status"] == "forgotten" else i["title"]
        out += [f"## {i['id']}: {t}", "",
                f"- date: {i['date']}", f"- source: {i['source']}", f"- status: {i['status']}"
                + (f" ({i['plan_id']})" if i.get("plan_id") else "") + (f", decided {i['decided']}" if i.get("decided") else ""),
                f"- why: {i['why']}"] + ([f"- owner's note: {i['note']}"] if i.get("note") else []) + ["", i["what"], ""]
    return "\n".join(out)


def _journal(verb, root, **fmt):
    """One line in the action journal (fk undo) around a change to the ideas folder."""
    from .method import undo
    return undo.record(verb, [store_dir(root)], root=root, **fmt)

def _save(data, root=None):
    d = store_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / JSON_NAME).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (d / MD_NAME).write_text(render(data), encoding="utf-8", newline="\n")
    try:
        from . import review
        review.refresh(root)
    except Exception:  # noqa: BLE001 - the page never breaks the store
        pass


class NeedsCosts(Refused):
    """A defect parked without saying what leaving it unbuilt costs the goal (exit 2)."""
    code = 2


COSTS_FIX = ('fix: add --costs "what leaving it unbuilt costs, with a number (merges a day, minutes, hours, money)" '
             'or the exact words --costs "nothing-measured WHY"')


def cost_lines(title, costs):
    """The three plain lines to show in the chat when the cost holds a number; [] for nothing-measured."""
    if not re.search(r"\d", costs or ""):
        return []
    return ["!! Parked, and it costs the goal", f"   {title}: {costs}",
            "   Say to the AI: build it today, or: leave it parked."]


def _check_costs(costs):
    costs = _clean(costs)
    if costs.startswith("nothing-measured") and len(costs.split()) > 1:
        return costs
    if costs and re.search(r"\d", costs):
        return costs
    from .method import projectgoal
    raise NeedsCosts("--defect needs --costs: what leaving this unbuilt costs the goal, "
                     + projectgoal.cost_ask(Path.cwd()) + ", or the words nothing-measured WHY\n" + COSTS_FIX)


def _defect_fields(defect, source, costs):
    """The extra record fields of a defect (empty for an idea); refuses an owner defect and a defect with no cost."""
    if not defect:
        return {"costs": _clean(costs)} if costs else {}   # an idea may carry its cost too: fk review shows it
    if source == "owner":
        raise Refused("--defect is for what an agent found broken: --from agent:NAME (an owner suggestion is an idea)")
    return {"defect": True, "costs": _check_costs(costs)}


def add(title, why, what=None, source="owner", root=None, now=None, defect=False, costs=None):
    """Park an idea, or with defect=True queue a defect an agent found (never shown to the owner; a fix job under the
    plan row it breaks). -> the new entry. The store is created here, by an add and by nothing else."""
    title, why = _clean(title), _clean(why)
    if not title or not why:
        raise Refused("an idea needs a title and --why (what it would do)")
    if not re.fullmatch(r"owner|agent:[\w.@-]+", source):
        raise Refused("--from is owner or agent:NAME")
    extra = _defect_fields(defect, source, costs)
    ensure_md(root)
    data = _load(root)
    n = max([int(m.group(1)) for e in data["ideas"] if (m := re.fullmatch(r"I-(\d+)", e["id"]))] or [0]) + 1
    e = {"id": f"I-{n:02d}", "date": _stamp(now), "title": title, "why": why, "what": _clean(what) or why,
         "source": source, "status": "parked", **extra}
    data["ideas"].append(e)
    with _journal("idea-add", root, id=e["id"], title=title):
        _save(data, root)
    return e


def listing(status=None, root=None, defects=False):
    """The owner's ideas. A DEFECT (an agent found something broken: work to fix, not a suggestion) is never in this list
    unless defects=True (2026-11-12, owner: "a lot of crap" in `fieldkit review`): it never reaches the owner's review."""
    if status and status not in STATUSES:
        raise Refused(f"status is one of {', '.join(STATUSES)}")
    ensure_md(root)
    return [e for e in _load(root)["ideas"] if (status in (None, e["status"])) and bool(e.get("defect")) == bool(defects)]


def defects(root=None):
    """The defect queue: what an agent found broken and nobody has fixed yet (not built, not forgotten)."""
    return [e for e in listing(None, root, defects=True) if not e.get("built") and e["status"] == "parked"]


def mark_defect(iid, root=None):
    """Move an idea that is really a defect out of the owner's review into the defect queue. Nothing is deleted."""
    data = _load(root)
    for e in data["ideas"]:
        if e["id"] == iid:
            e["defect"] = True
            with _journal("idea-defect", root, id=iid):
                _save(data, root)
            return e
    raise Refused(f"no idea {iid}")


def parked_count(root=None):
    try:
        return len(listing("parked", root))
    except Exception:  # noqa: BLE001 - a broken store never breaks the command that mentions it
        return None                    # not 0: nobody counted


def line(root=None):
    n = parked_count(root)
    if n is None:
        return "the ideas could not be read - fieldkit ideas list"
    return f"{n} parked ideas - fieldkit review" if n else ""


def brief(root=None):
    ps = listing("parked", root)
    if not ps:
        return "No parked ideas."
    out = [f"{len(ps)} parked ideas. Each is what the owner (or an agent) suggested while a job ran:"]
    for k, e in enumerate(ps, 1):
        out += ["", f"{k}. {e['id']}  {e['title']}  ({e['source']}, {e['date']})", f"   Would do: {e['what']}"]
        if built_note(e):
            out.append(f"   {built_note(e)}")
    out += ["", "Choices at a terminal (`fieldkit review`): a = accept (becomes a plan row), p = keep parked,",
            "f = forget; a, p or f alone applies to all; numbers (\"1,3\") pick a subset."]
    return "\n".join(out)


def hook_text(session_id, root=None):
    """The session-start text for the hooks: the one line, and on a session's first prompt the brief as well. Reads only
    (plus one marker file per session in the store); "" when nothing is parked or the store is missing."""
    ln = line(root)
    if not ln:
        return ""
    d = store_dir(root)
    mark = d / "briefed" / (re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "") + ".txt")
    if not session_id or mark.exists():
        return ln
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(_stamp(None), encoding="utf-8")
    except OSError:
        return ln
    return ln + "\n" + brief(root)


def _owner_only(what="accepts or forgets an idea"):
    from .buildh import task
    if not task.owner_terminal():
        why = task.owner_terminal_why() or "not a person's terminal"
        raise Refused(f"only the owner, at a real terminal, {what}; an assistant's shell has none, "
                      f"and an AI never records this answer (refused because: {why})")


def _next_plan_id(data, root):
    """-> the P number above every one in use: the store, the old table, the row files (open, finished, private) and
    the closed plans. A finished row's number is never given again (G19.166, G19.167)."""
    from . import planclose, planrows
    used = [int(m.group(1)) for e in data["ideas"] if e.get("plan_id") and (m := re.fullmatch(r"P(\d+)", e["plan_id"]))]
    p = docs_root(root) / "docs" / "HARNESS-PLAN.md"
    if p.is_file():
        used += [int(x) for x in re.findall(r"^\|\s*P(\d+)\s*\|", p.read_text(encoding="utf-8"), re.M)]
    ids = {ident for _, ident, *_ in planrows.files(docs_root(root))} | planclose.closed_ids(docs_root(root))
    used += [int(m.group(1)) for ident in ids if (m := re.fullmatch(r"P(\d+)", ident))]
    return f"P{max(used or [0]) + 1}"


def set_status(ids, status, root=None, now=None, note=""):
    """Owner terminal only; journaled for `fk undo` (the brief file and the store go back together)."""
    _owner_only()
    with _journal("idea-decide", root, status=status, ids=" ".join(ids)):
        return _set_status(ids, status, root, now, note)

def _set_status(ids, status, root=None, now=None, note=""):
    """Owner terminal only. accepted -> a plan id and a brief file; forgotten -> struck through; parked -> as it was.
    -> [{"id", "status", "plan_id", "brief"}]."""
    _owner_only()
    if status not in STATUSES:
        raise Refused(f"status is one of {', '.join(STATUSES)}")
    from . import parkswitch
    if status == "accepted" and parkswitch.is_on(root):
        raise Refused("park switch is on: no plan row added, the idea stays parked (fieldkit ideas park off)")
    data = _load(root)
    by = {e["id"]: e for e in data["ideas"]}
    miss = [i for i in ids if i not in by]
    if miss:
        raise Refused(f"no such idea: {' '.join(miss)}")
    out = []
    for i in ids:
        e = by[i]
        if e["status"] != "parked":
            raise Refused(f"{i} is {e['status']} already; only a parked idea is decided")
        b, partly = None, []
        if status != "parked":
            e["status"], e["decided"] = status, _stamp(now)
            if note:
                e["note"] = note
        if status == "accepted":
            day = str(e.get("date") or "")[:10]
            row = _row_naming(i, root, day)
            if not row and not e.get("built"):
                pr, partly = find_built(e, merged_work(root, day))
                if pr:
                    e["built"] = {"pr": pr, "at": _stamp(now)}
            if row or e.get("built"):          # 2026-11-10: accepting a built idea made a brief for a duplicate row
                e["plan_id"] = row or ""
                e["closed_as"] = "already built" if e.get("built") else f"already in the plan as {row}"
            else:
                e["plan_id"] = _next_plan_id(data, root)
                e["row"] = _write_row(e, root, partly)
                b = _write_brief(e, root, partly)
        out.append({"id": i, "status": e["status"], "plan_id": e.get("plan_id"), "brief": b, "partly": partly,
                    "built": (e.get("built") or {}).get("pr", "")})
    _save(data, root)
    return out


def _row_naming(iid, root, day):
    """-> the id of the plan row that names this idea ("idea I-01") AND its date (ids were reused across months), or ""."""
    p = docs_root(root) / "docs" / "HARNESS-PLAN.md"
    if not p.is_file() or not day:
        return ""
    for m in re.finditer(rf"(?m)^\|\s*([A-Z]\d+)\s*\|[^\n]*\bidea {re.escape(iid)}\b[^\n]*", p.read_text(encoding="utf-8")):
        if day in m.group(0):
            return m.group(1)
    return ""


def _write_row(e, root, partly=()):
    """P144: an accepted idea becomes a row file of the master plan (docs/plan/rows/PNNN.md), state OPEN. -> its path."""
    from . import planrows
    text = " ".join(f"{e['title']}: {e['what']} Why: {e['why']} - idea {e['id']} accepted {e['decided']}".split())
    if partly:
        text += f" - partly built in PR {', '.join(partly)}"
    p, _ = planrows.put(e["plan_id"], state="OPEN", text=text, root=root)
    return f"{planrows.FOLDER}/{p.name}"

def _write_brief(e, root, partly=()):
    d = store_dir(root) / "briefs"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{e['plan_id']}.md"
    row = e.get("row") or f"docs/plan/rows/{e['plan_id']}.md"
    p.write_text(
        f"# Plan item {e['plan_id']}: {e['title']}\n\n"
        f"The owner accepted idea {e['id']} on {e['decided']}. Its row of the master plan is {row} (state OPEN, "
        "written at the accept; `fk master` counts it). Do the row as that file says, on a fix/ or feat/ branch "
        "with a test, then `fieldkit ship push --auto`. Do not edit docs/HARNESS-PLAN.md (history only).\n\n"
        f"{e['what']}\n\nWhy: {e['why']}\n\n"
        + (f"Already merged work names this idea (PR {', '.join(partly)}): do only what is left.\n\n" if partly else ""),
        encoding="utf-8", newline="\n")
    return str(p)


SAYS_BUILT = re.compile(r"\balready (?:built|done|merged) (?:in|by) (?:PR )?(#\d+)", re.I)


def merged_work(root=None, since="", run=fkproc.run):
    """Merged pull requests since a day, from local refs only (offline). -> [(pr "#N", title, commit texts, day)]."""
    root = str(root or ROOT)

    def git(*args):
        try:
            r = run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=20)
        except Exception:  # noqa: BLE001 - no git: nothing is claimed as built
            return ""
        return r.stdout if r.returncode == 0 else ""
    tip = "origin/main" if git("rev-parse", "--verify", "-q", "origin/main").strip() else "HEAD"
    log = git("log", *([f"--since={since} 00:00"] if since else []), "--format=%H%x1f%P%x1f%cs%x1f%B%x1e", tip)
    commits, order = {}, []
    for rec in log.split("\x1e"):
        parts = rec.strip("\r\n ").split("\x1f")
        if len(parts) == 4:
            commits[parts[0]] = (parts[1].split(), parts[2], parts[3])
            order.append(parts[0])
    chain, at = [], order[0] if order else None
    while at in commits:
        chain.append(at)
        at = (commits[at][0] or [None])[0]
    seen, out = set(chain), []
    for sha in reversed(chain):                             # oldest first: a stacked branch is claimed by the first PR
        parents, day, message = commits[sha]
        pr = re.match(r"Merge pull request (#\d+)", message)
        if not pr or len(parents) < 2:
            continue
        lines = [x.strip() for x in message.splitlines()[1:] if x.strip()]
        texts, todo = [message], [parents[1]]
        while todo:
            c = todo.pop()
            if c in commits and c not in seen:
                seen.add(c)
                texts.append(commits[c][2])
                todo += commits[c][0]
        out.append((pr.group(1), lines[0] if lines else "", "\n".join(texts), day))
    return out


def find_built(e, work):
    """-> (the PR that built this idea, or "", [PRs that only name it]). Only an explicit claim closes an idea: its own
    text says "already built in PR #N", a PR carries its exact title, or says "closes/builds/completes idea I-NN". A bare
    "(I-41)" is also how partial work is labelled, so it only counts as partly built."""
    said = SAYS_BUILT.search(" ".join(str(e.get(k) or "") for k in ("title", "why", "what")))
    if said:
        return said.group(1), []
    iid, day, partly = re.escape(e["id"]), str(e.get("date") or "")[:10], []
    for pr, title, text, when in work:
        if not day or when < day:                           # ids were reused across months
            continue
        if _clean(title).lower() == _clean(e["title"]).lower() or \
                re.search(rf"\b(?:closes|builds|completes) idea {iid}\b", text, re.I):
            return pr, []
        if re.search(rf"(?<![\w-]){iid}\b", text):
            partly.append(pr)
    return "", partly


def mark_built(iid, pr, root=None, now=None):
    """An agent records that a parked idea was already built (C7, 2026-11-01: I-09 was built in PR #264 while it sat
    parked). The status stays the owner's; `fieldkit review` and the brief show it as BUILT so the owner can close it."""
    data = _load(root)
    for e in data["ideas"]:
        if e["id"] == iid:
            e["built"] = {"pr": pr, "at": _stamp(now)}
            _save(data, root)
            return e
    raise Refused(f"no idea {iid}")


def built_note(e):
    b = e.get("built") or {}
    return f"ALREADY BUILT ({b.get('pr')}, {b.get('at')}): accepting it closes it as done" if b else ""


def parse_choice(text, n):
    """-> ("a"|"p"|"f", None) for all, ("pick", [indexes]) for numbers, or None when the answer is not understood.
    A key pressed twice ("aa") is the same key once: a double tap is one answer (owner, 2026-12-24)."""
    t = re.sub(r"^([apf])\1+$", r"\1", text.strip().lower())
    if t in ("", "p"):
        return ("p", None)
    if t in ("a", "f"):
        return (t, None)
    if re.fullmatch(r"\d+(\s*,\s*\d+)*", t):
        ix = [int(x) for x in t.split(",")]
        if all(1 <= x <= n for x in ix):
            return ("pick", list(dict.fromkeys(ix)))
    return None


def parse_answer(text, n):
    """-> (action, indexes or None) for "NUMBERS ACTION" and "ACTION NUMBERS" (1,2 a / a 1,2 / 1 f), else parse_choice."""
    t = text.strip().lower()
    m = re.fullmatch(r"([\d,\s]+?)\s+([apf])", t) or re.fullmatch(r"([apf])\s+([\d,\s]+)", t)
    if m:
        nums, act = (m.group(1), m.group(2)) if m.group(1)[0] in "0123456789," else (m.group(2), m.group(1))
        c = parse_choice(nums, n)
        return (act, c[1]) if c and c[0] == "pick" else None
    return parse_choice(t, n)


def review(root=None, ask=asking.read, say=print, now=None):
    """The owner's walk: the one review of everything that waits (parked ideas and inbox items), see review.py."""
    from . import review as _r
    try:
        return _r.review(root, ask=ask, say=say, now=now)
    except _r.Refused as ex:
        raise Refused(str(ex)) from None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit ideas", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    pa = sub.add_parser("add", help="park a new idea")
    pa.add_argument("title")
    pa.add_argument("--why", required=True)
    pa.add_argument("--what")
    pa.add_argument("--from", dest="source", default="owner")
    pa.add_argument("--defect", action="store_true", help="a defect an agent found: never shown in the owner's review")
    pa.add_argument("--costs", help="with --defect: what leaving it unbuilt costs the goal, with a number "
                    "(merges a day, minutes, hours, money), or: nothing-measured WHY")
    pd = sub.add_parser("defect", help="move an idea that is really a defect out of the owner's review")
    pd.add_argument("id")
    pl = sub.add_parser("list", help="list the parked and decided ideas")
    pl.add_argument("--status", choices=STATUSES)
    pl.add_argument("--defects", action="store_true", help="list the defect queue instead of the owner's ideas")
    sub.add_parser("brief", help="each parked idea with what it would do")
    sub.add_parser("review", help="decide on the parked ideas")
    pk = sub.add_parser("park", help="today or park: the switch that stops new plan rows")
    pk.add_argument("switch", nargs="?", choices=("on", "off"), help="the owner only; leave out to read it")
    pv = sub.add_parser("vision-check", add_help=False, help="does an idea work against the project's goal? (fk vision)")
    pv.add_argument("rest", nargs=argparse.REMAINDER)
    pb = sub.add_parser("built", help="record that a parked idea is already built (the status stays the owner's)")
    pb.add_argument("id")
    pb.add_argument("--pr", required=True)
    for p in (pa, pl):
        p.add_argument("--json", action="store_true")
    if argv and argv[0] == "vision-check":
        from . import vision_check
        return vision_check.main(argv[1:])
    a = ap.parse_args(argv)
    try:
        if a.action == "add":
            e = add(a.title, a.why, a.what, a.source, defect=a.defect, costs=a.costs)
            from . import vision_check
            from .core import uilang
            hits = vision_check.gate(e)
            if a.json:
                print(json.dumps({**e, "vision_hits": hits}, indent=1))
            else:
                print(f"parked as {e['id']}")
                for ln in cost_lines(e["title"], e.get("costs")) + list(
                        vision_check.warning_lines(hits, sys.stdout.isatty(), uilang.screen())):
                    print(ln)
            return 0
        if a.action == "park":
            from . import parkswitch
            if a.switch:
                parkswitch.set_on(a.switch == "on")
            print(parkswitch.say(parkswitch.is_on()))
            print("NEXT: fieldkit ideas list")
            return 0
        if a.action == "list":
            es = listing(a.status, defects=a.defects)
            if a.json:
                print(json.dumps(es, indent=1))
            else:
                for e in es:
                    print(f"{e['id']}  {e['status']:<9}  {e['title']}")
                print("NEXT: fieldkit review (the owner, at a terminal)" if any(e["status"] == "parked" for e in es)
                      else "NEXT: nothing parked")
            return 0
        if a.action == "defect":
            e = mark_defect(a.id)
            print(f"{e['id']} is a defect now: it leaves the owner's review and waits as a fix job\nNEXT: fix it, then "
                  "`fieldkit ideas built " + e["id"] + " --pr URL`")
            return 0
        if a.action == "brief":
            print(brief())
            return 0
        if a.action == "built":
            e = mark_built(a.id, a.pr)
            print(f"{e['id']}: {built_note(e)}\nNEXT: the owner closes it in fieldkit review")
            return 0
        review()
        return 0
    except Refused as ex:
        print(f"fieldkit ideas: {ex}", file=sys.stderr)
        return getattr(ex, "code", 1)
    except (OSError, ValueError) as ex:
        print(f"fieldkit ideas: the store could not be read or written: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
