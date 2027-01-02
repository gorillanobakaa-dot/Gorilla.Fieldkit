# Version: 1.0.0 · updated 26-12-13
"""SLOT FILL (plan W3): a free job slot with open plan rows is filled by the keeper, with no model and no Zero turn.

    fieldkit queue [list]            what the keeper starts next (fk queue)
    fieldkit queue add BRIEF         put a brief at the end of state/coordination/QUEUE.yaml
    fieldkit queue remove BRIEF      take it out

2026-12-12, 18:20 to 00:35: all 3 job slots were empty for over 6 hours while 79 plan rows were open. The keeper logged
its progress line, but nothing started a job: that depended on one model remembering to look. This is the deterministic
step, three parts:

    1. the QUEUE file (QUEUE.yaml, one brief path per line, oldest first) is started first (keeper rule queue_start);
    2. when it is empty, the oldest open row of the one master plan (anchor, plan 1) and of docs/plan/rows/*.md gets a brief from a template (the
       row, its repository, the five tests, the DONE steps) and a job; never a row marked OWNER (or HELD, WAITING,
       NOTED); a row is tried twice at most, and never while a live job names it;
    3. a free slot and nothing to start: Zero is woken ONCE per empty period (the slot is free because the pool
       admits a start, never because of a clock).

And the plan stays true by itself (`rule_plan_flip`): a job the keeper started from a row that ends with a MERGED PR
gets DONE, the PR number and the merge commit written into that row's Status cell of the master plan (path from
`fieldkit zero anchor`, master plan 1); an old MASTER-PLAN-STATUS file, if there is one, is only recounted. An unmerged job
changes nothing.
"""
import contextlib
import functools
import json
import re
import sys
import threading
import time
from pathlib import Path

QUEUE_REL = "state/coordination/QUEUE.yaml"
# Every open row is startable unless its state word parks it (Zero 2026-12-16: a list of startable words left 20 of the
# oldest rows - PLANNED, PARTIAL, IN PROGRESS, BUILT, TEST - unstarted for a week, because no job could ever pick them).
PARKED = ("OWNER", "HELD", "WAITING", "NOTED", "PARKED", "BLOCKED", "DONE", "DROPPED")
FINISHED = ("DONE", "DROPPED", "PARKED")      # nobody works on these and nobody is asked: a row that waits for the owner is not one


def _open(state):
    return bool(state) and state not in PARKED
ROW_ID = re.compile(r"^[A-Z]{1,3}\d+(?:\.\d+[a-z]?)*$")
# G15.2: a gap row of `fieldkit gaps` (G11.45-<kind>-<key>-<hash>) is a plan row too, so the keeper starts it
GAP_ROW_ID = re.compile(r"^G11\.45-[a-z0-9-]+$")
ROWS_REL = "docs/plan/rows"
MAX_TRIES = 4               # owner 2026-12-14: try 1 on the triaged model, every later try on opus at once
AGAIN_AFTER_TRIES_S = 86400  # not measured (G19.250); past MAX_TRIES a row is never dropped: tried again once a day, Zero told once
REWAKE_MIN = 60              # an empty pool with open rows is said to Zero again after this long
CLOSED_RECHECK_S = 3600      # not measured (G19.250); G15.20: a row the keeper closed but the plan still calls open is looked at again after this long
REFUSED_AGAIN_S = 3600       # a refused row waits an hour and is tried again: queued, never dropped (was a day)
OPEN_HEAD = re.compile(r"^#+\s*Open rows", re.I)


PASS_ENDS = ("no free slot", "starts when it cools")   # a start not made for the computer's state (full room, heat): the pass ends, no row is marked


def ends_pass(what):
    """True when a start was not made because of the whole computer, not the row (2026-12-27: thirteen rows slept one hour for 86 °C)."""
    return any(w in what for w in PASS_ENDS)


def norm_queue(items):
    """The queue file is a list; an entry is a path (one per line) or {brief, on, title}. -> list of dicts."""
    out = []
    for it in items if isinstance(items, list) else []:
        if isinstance(it, str) and it.strip():
            out.append({"brief": it.strip()})
        elif isinstance(it, dict) and it.get("brief"):
            out.append(it)
    return out


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def false_row_ids():
    """The ids `fk roadmap rows --write` left in state/roadmap/false_rows.json; a missing or unreadable file is no ids.
    A list only orders and names the job: it never writes DONE (a merged pull request proves the merge, not the row)."""
    try:
        from ..roadmap import core as roadmap
        d = json.loads(roadmap.false_rows_file().read_text(encoding="utf-8"))
        return {str(x["id"]) for x in d.get("rows") or []}
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        return set()


def open_rows(text):
    """-> the rows of the 'Open rows' table of a MASTER-PLAN-STATUS file: [{row, repo, state, line, what}]."""
    rows, on = [], False
    for ln in text.splitlines():
        if OPEN_HEAD.match(ln):
            on = True
            continue
        if on and ln.startswith("#"):
            break
        if not on or not ln.startswith("|"):
            continue
        c = _cells(ln)
        if len(c) < 5 or c[0] in ("Row", "") or set(c[0]) <= set("-: "):
            continue
        rows.append({"row": c[0], "repo": c[1], "state": c[2].upper().split()[0] if c[2] else "", "line": c[3], "what": c[4]})
    return rows


def _word(cell):
    m = re.match(r"[A-Za-z]+", (cell or "").strip("*` _"))
    return m.group(0).upper() if m else ""


def master_rows(text):
    """-> every row of the master plan: a table line whose first cell is a row id (P59, G11.4, E5) and whose last
    cell is the Status. [{row, repo, state, line, what}]; the first line of an id wins."""
    rows, seen, repo_col = [], set(), None
    for n, ln in enumerate(text.splitlines(), 1):
        if not ln.startswith("|"):
            repo_col = None
            continue
        c = _cells(ln)
        if c and c[0].lower() in ("row", "step", "item"):
            repo_col = next((i for i, h in enumerate(c) if h.lower().startswith("repo")), None)
            continue
        rid = c[0].strip("*` ") if c else ""
        if len(c) < 3 or not ROW_ID.match(rid) or rid in seen:
            continue
        seen.add(rid)
        repo = c[repo_col] if repo_col is not None and repo_col < len(c) else ""
        rows.append({"row": rid, "repo": repo or "Fieldkit", "state": _word(c[-1]), "line": str(n), "what": c[1]})
    return rows


INBOX_N = re.compile(r"\binbox \[?(\d+)")
OWNER_YES = "[the owner approved inbox {ns}: this row no longer waits for the owner] "


def inbox_approved(n):
    """-> True when the owner approved inbox item `n` on this computer (its file says approved); unread or absent: False."""
    try:
        from ..autopilot import inbox
        files = sorted(inbox.INBOX.glob(f"{int(n):04d}-*.json"))
        return bool(files) and json.loads(files[0].read_text(encoding="utf-8")).get("approved") is True
    except (OSError, ValueError):
        return False


def owner_answered(raw, approved=None):
    """G19.548 step 7 -> the inbox numbers a row's OWNER state names when the owner approved EVERY one, else [].
    2026-12-29 11:12: five rows said "OWNER: ... (inbox N)" for up to a day after the owner had approved item N. No
    job is started for an OWNER row, nobody edited the state line, and the owner found it by asking. The approval is
    the fact; the state line is a note about it. A row with no number, or with one item not approved, waits as before."""
    from .. import planrows
    owner = _word(planrows._unquoted((raw or "").strip())) == "OWNER"   # a PARKED or HELD row is never opened by an approval
    ns = INBOX_N.findall(raw or "") if owner else []
    ok = approved or inbox_approved
    return ns if ns and all(ok(int(n)) for n in ns) else []


def row_of_text(row_id, txt):
    """-> one row from the text of its docs/plan/rows/<ID>.md file."""
    from .. import planrows
    m = re.match(r"---\s*\n(.*?)\n---\s*\n?(.*)", txt, re.S)
    head, body = (m.group(1), m.group(2)) if m else ("", txt)
    st = re.search(r"^state:\s*(.*)$", head, re.M)
    what = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
    yes = owner_answered(st.group(1)) if st else []
    if yes:                                            # the row is read as open work; the job is told why in its first line
        st, what = re.match(r"(.*)", "OPEN"), OWNER_YES.format(ns=", ".join(yes)) + what
    wt = re.search(r"^waits:[ \t]*(\d{4}-\d\d-\d\d|release)[ \t]*$", head, re.M)   # G19.501: a row that only waits for a date
    return {"row": row_id, "repo": "Fieldkit", "state": _word(planrows._unquoted(st.group(1).strip())) if st else "", "line": "", "what": what,
            "judged": judged(body), "open": open_steps(body), **({"waits": wt.group(1)} if wt else {})}


STEP_OPEN = re.compile(r"\s*\d+\.\s*(OPEN|PARTLY|MISSING)\b")


def open_steps(body):
    """-> the numbered steps a row file marks OPEN, PARTLY or MISSING, without the release step: work a job can do."""
    return [short_step(ln.strip()) for ln in body.splitlines()
            if STEP_OPEN.match(ln) and "release" not in ln.lower() and not records_step(ln)]


COUNT_STEP = re.compile(r"MOVED to row|\bwith the date\b.*\b(here|in row)\b|\bread it from the (journal|CI runs)\b", re.I)


def records_step(line):
    """G19.567: a step only time can fill (a count over a week, a night) is no work for a job: it is read from the records
    row (`waits for records, in row G19.567`), never started as a job and never held against a release."""
    return bool(COUNT_STEP.search(line))


def short_step(line, limit=200):
    """A step line for the job order, at most `limit` characters, cut at a space and never inside a `command`:
    2026-12-29 row G19.475 was cut in the middle of a command name, the order was refused as naming a command that does not
    exist, and the row could not start (G19.539)."""
    if len(line) <= limit:
        return line
    cut = line[:limit].rsplit(" ", 1)[0]
    if cut.count("`") % 2:                           # the cut fell inside a command: the whole command goes
        cut = cut.rsplit("`", 1)[0].rstrip()
    return cut + " ... (the row file has the whole step)"


def judged(body):
    """True when the row lists findings and every one has its verdict, none of them "partly" or "needs a decision"."""
    said = re.findall(r"^Verdict:[ \t]*(.*)$", body, re.M)
    return bool(said) and not any(re.match(r"$|not judged|partly|needs a decision", v, re.I) for v in said)


def file_rows(directory):
    """-> the rows of docs/plan/rows/<ID>.md (front matter `state:`, body = the row text); a file wins over the plan table."""
    out = []
    for f in sorted(Path(directory).glob("*.md")):
        if not (ROW_ID.match(f.stem) or GAP_ROW_ID.match(f.stem)):
            continue
        try:
            txt = f.read_text(encoding="utf-8")
        except OSError:
            continue
        out.append(row_of_text(f.stem, txt))
    return out


def merge_rows(master, files):
    """Plan rows in plan order, a row file replacing the table row of the same id (a DONE file closes it); new ids last."""
    by = {r["row"]: r for r in files}
    out = []
    for r in master:
        f = by.pop(r["row"], None)
        # a row file whose body is empty keeps the master plan's text: a row with no text gives a job with no title
        out.append({**f, "what": f["what"] or r["what"]} if f else r)
    return out + list(by.values())


def still_open_plan(repo, table):
    """The rows of a plan table without those a closed master plan holds (docs/plan/closed/*/rows). 2026-12-30: an old
    table came first in the Zero anchor, still said TODO for rows done weeks ago, and 18 jobs started on them in 7
    minutes. A row that lives on has its own file in docs/plan/rows, which merge_rows adds."""
    held = {f.stem for f in (Path(repo) / ROWS_REL).parent.glob("closed/*/rows/*.md")} if table else set()
    return [r for r in table if r["row"] not in held]


def plan_problem(master_path, rows):
    """-> '' or one plain line: the master plan file is missing/moved, or nothing in it reads as a row (format moved)."""
    if not master_path:
        return "the Zero anchor names no master plan (`fieldkit zero anchor`)"
    if not Path(master_path).is_file():
        return f"the master plan file is missing or moved: {master_path}"
    if not rows:
        return f"no plan row could be read from {master_path} (format changed?)"
    return ""


UNDEFINED = re.compile(r"definition not recoverable|row missing from the file", re.I)


def startable(rows):
    """OWNER, HELD, WAITING, NOTED, PARKED, BLOCKED, DONE, DROPPED: never; every other state word is open work. A row with no definition (2026-12-14: P12-P30 say "row missing from the
    file; definition not recoverable") is never started either: a job has nothing to build and closes 1 row of 15."""
    return [r for r in rows if _open(r["state"]) and not UNDEFINED.search(r.get("what") or "")]


def startable_today(rows, now):
    """-> the open rows a free place could serve now: a row whose own file waits for the release or a day is not one."""
    return [r for r in startable(rows) if not waits_date(r, now)]


def undefined(rows):
    """-> the open rows with no definition: said to Zero (rule slot_fill), never started, never counted as work."""
    return [r for r in rows if _open(r["state"]) and UNDEFINED.search(r.get("what") or "")]


def plan_line(plan_text, row):
    """-> (index, line) of the row in the master plan: the table line whose first cell is the id."""
    for i, ln in enumerate(plan_text.splitlines()):
        if ln.startswith("|") and _cells(ln)[0].strip("*` ") == row["row"]:
            return i, ln
    return None, ""


#: G17.23: 197 pushes in one day were refused because `&& `, `| grep` or `timeout` stood on the same line, 20 because the
#: job's folder has no branch at the start. Every text that starts a job says it with these words.
PUSH_ALONE = ("commit; then, as a call of its own with nothing before or after it (no `&&`, `;`, `timeout`, `| tail`): "
              "`fieldkit ship push --auto`")
FIRST_BRANCH = "Before the first commit: `git switch -c fix/<row>-<two words>` (this folder starts with no branch)."
REFUSED_CALLS = ("Refused every time, so never typed: `sleep` (use `fieldkit task watch`), `pytest` (CI runs it), a loop that "
                 "starts one program per file (use `fieldkit many`), `git push`.")

# What a job is told about a row of several steps. 2026-12-29: the order said "do its first stage that fits in one PR";
# every job built one step and said partly, the row then waited 20 to 40 minutes for that merge, and a six-step row
# took six rounds with job places empty (places used: 23 to 47 percent). One job, every step it can, one pull request.
ALL_STEPS = """Build EVERY open step you can in this one job and send them together as ONE pull request: each
   pull request waits 20 to 40 minutes for its merge, so one step per pull request makes a six-step row take six rounds.
   Leave a step only when it needs what no job can get (the owner's answer, a public release, a night or a week of
   records): name each step you left and why in your report note (`ROWS: X=partly:PR_NUMBER`, the number of the PR you sent).
   Add NO new plan row (owner 2026-12-29: the list must end): a fault you find that is not this row's work is parked
   with `fieldkit ideas add TITLE --why WORDS --defect --costs "WHAT IT COSTS THE GOAL, with a number" --from agent:NAME`
   (or `--costs "nothing-measured WHY"`), for the next version."""

BRIEF = """# {row} ({repo}): {short}

THE REAL QUESTION: what the owner asked for in plan row {row}: {short}

Generated by the keeper (rule slot_fill): a job slot was free and this is the oldest open row of the master plan.

## The row (master plan)

{text}

Repository: {repo}. Plan item: {row}. Status now: {state}.

## The five tests (docs/VISION.md): check your result against every one

1. Long horizon: it keeps working with no model awake and no approval from a person.
2. Lay users: easy for people with ADHD or no IT background, also from the terminal.
3. Small models: as easy for a small model as for a person (a file, a command, not memory).
4. Every agent and provider, never one vendor only.
5. Every command has a short `fk` alias with a plain line.

## Do (DONE steps, in order)

1. Run `fieldkit plan row {row}` first: it prints the merged commits and what the owner already said about the row. If it
   looks finished, write no code: report that evidence. Then check live state: the branch, the PR, whether another
   session has the row. Finish existing code; do not rewrite it.
2. Do the row on a `fix/` or `feat/` branch (the mandate refuses `g/`) with a test that fails on the old code (`fieldkit mutate`). Tests run in CI.
   The guard reads the whole command line: a branch name or commit message holds none of the words clean, reset, rebase,
   stash. Never `git commit --amend`: make a second commit.
   A large row is never skipped. """ + ALL_STEPS + """
   "Too big" alone is not a result.
   """ + FIRST_BRANCH + """
3. Next: """ + PUSH_ALONE + """ (PR, auto-merge on green CI).
   """ + REFUSED_CALLS + """
4. `fieldkit task report <your job id> --status done --branch <branch> --pr <url> --note "<line>"` (the keeper then writes DONE, the PR
   and the merge commit into the row of the plan by itself: do not edit the plan row).
5. `fieldkit size recycle` your leftovers; stop your own background jobs by PID; exit.

A question only the owner can answer: `fieldkit inbox add TITLE WHY COMMAND --kind hardline`, then do the rest.
Read GitHub with Fieldkit's reader, which works in a job: `fk gh pr N` (every check of a pull request), `fk gh runs`, `fk gh log RUN` (why a run failed). Plain `gh` has no sign-in in a job, by design: "gh is not signed in" is never a reason to call a row blocked.
A GitHub read or download the reader cannot make (an artifact, a sign-in): write one line `need: run N`, `need: pull request N` or `need: artifact NAME of run N` into `../needs.txt` (the job folder above your work folder), go on with what does not need it; the keeper reads GitHub with its own sign-in and the answer is in `../needs-answers.txt` after its next pass. Never wait for Zero, never the owner's inbox.

PLAN ITEM: {row}
"""


def mend_brief(text, row_id, short=""):
    """G12.3: a brief the NEWER lint refuses (no THE REAL QUESTION near the top, no plan item) gets
    the missing lines, so an old or hand-edited brief is regenerated for the same rows, never left UNHANDLED.
    It never invents an ACCEPT command: one that always passes (`git status --short`) would call any job done. A row job
    with no ACCEPT line is judged by job_truth: its pull request."""
    from . import brieflint
    if not brieflint.has_real_question(text):
        lines = text.splitlines()
        at = 1 if lines and lines[0].startswith("#") else 0
        lines.insert(at, f"\nTHE REAL QUESTION: what the owner asked for in plan row {row_id}: {short or row_id}\n")
        text = "\n".join(lines)
    if "PLAN ITEM:" not in text:
        text += f"\n\nPLAN ITEM: {row_id}\n"
    return text


def _stamp_of(t):
    import time
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t or 0))


def row_title(row):
    """-> a plain job title for a plan row; never the bare id (tasks.start refuses a title without plain words)."""
    what = re.sub(r"[`*|]", "", row.get("what") or "").strip()
    return f"{row['row']} {what[:60]}" if len(what.split()) >= 3 else f"{row['row']}: work on this row of the master plan"


ROWS_PER_JOB = 50   # owner 2026-12-14: up to 50 rows per job (big = over 100: split), even with no keeper.yaml key

BATCH_HEAD = """# Rows {rows} of the master plan: one job, one PR per row

THE REAL QUESTION: finish rows {rows} the way the owner asked for each one in the master plan.

Generated by the keeper (rule slot_fill). Do the rows below in order. Each row gets its own branch, test and
`fieldkit ship push --auto`, so each merges on its own. A row you cannot finish does not hold the others.
End your report note with one line naming every row: `ROWS: {first}=done:PR_NUMBER {second}=partly:PR_NUMBER` (done
or partly, each with the number of the PR you sent for it; or blocked with what blocks it, like `X=blocked:owner-test`).
A row whose work is already on main: `X=done verified: commit HASH on main`, the hash that
`git log origin/main --oneline -1 -- A_FILE_OF_THE_ROW` prints. A bare `X=done` proves nothing and uses a try.
A row you did not get to is `X=blocked:not-reached`: it goes to the next job and has lost no try.
The job is not over while a row has no such word: go on with the next row; `task report` refuses done until then.
Only a row marked done is set DONE in the master plan; the others stay open and are tried again.
Every row gets real work: a large row gets its first stage in one PR (mark it partly), never "not started, too big".

"""


REPO_ALIASES = {"g": "Gorilla.Opencode", "f": "Fieldkit", "g+f": "Fieldkit"}   # the master plan's short Repo codes


def repo_cwd(name, projects=None):
    """-> the local folder of the row's repository (projects/*/project.yaml), or '' for Fieldkit or an unknown repo.
    A job for a Gorilla.Opencode row starts in that checkout, not in Fieldkit (owner 2026-12-14: B3.2 job found no code)."""
    from ..cookbook import registry
    n = REPO_ALIASES.get(str(name or "").strip().lower(), str(name or "").strip())
    if not n or n.lower() in ("fieldkit", "gorilla.fieldkit"):
        return ""
    for proj in (projects if projects is not None else registry.load_all()):
        for r in proj.get("repos") or []:
            slug = (r.get("github") or "").split("/")[-1].lower()
            if slug == n.lower() or (str(proj.get("name") or "").lower() == n.lower() and r.get("name") == "source"):
                path = registry.repo_path(proj, r.get("name"))
                return str(path) if path and path.is_dir() else ""
    return ""


def opus_allowed():
    """-> True when a worker may run on opus now: the owner's `models allow` or a signed mandate names an opus model.
    Asked about the model a start of `opus` really gets (jobmodel.typed_model), never about the bare word: from 2026-12-23
    the word meant Opus 5.6 while the owner's yes named Opus 5.5, so no failed row climbed (0 of 1,281 jobs in 3 days)."""
    try:
        from . import jobmodel, models
        return bool(models.check_model(jobmodel.typed_model("opus"), "worker", log=False, hint=False)["ok"])
    except Exception:  # noqa: BLE001 - unreadable = not allowed (fail closed): the row starts on sonnet
        return False


def _opus_for(p, ready):
    """The question about Opus reads the signed mandate again: asked only when a row is about to start."""
    return bool(ready) and getattr(p, "opus_allowed", opus_allowed)()


def kind_of_row(row, row_text):
    """-> the kind of task of a plan row, by the scorecard's own words (scorecard.yaml kinds), so the start model is
    chosen with the same classification the success rates were measured with. Unreadable -> "other"."""
    try:
        from . import scorecard
        return scorecard.kind_of(row.get("what") or "", row_text or "", scorecard.config())
    except Exception:  # noqa: BLE001 - no scorecard data: the plain start rules decide
        return "other"


def triage(row, row_text, tries, opus_ok, data=None, outside=0):
    """Dynamic risk assessment, once per row at the start (owner 2026-12-14): -> (model, effort, why).
    The row's own text picks the start (routing.yaml triage.start); a failed try climbs at once (triage.climb), never a
    day per rung. Fable is never chosen here: it stays the owner's yes. Without opus allowed, an opus step runs as
    triage.no_opus: a job is never parked for its model."""
    from . import routing
    d = data or routing.load()
    tr = d["triage"]
    a = routing.assess(row_text, data=d)
    hard = a["score"] > int(d["score"]["sonnet_max"])
    kind = kind_of_row(row, row_text)
    by_kind = (tr.get("by_kind") or {}).get(kind)
    base = "opus" if (hard or (by_kind or [""])[0] == "opus") and opus_ok else "sonnet"
    own = max(0, tries - max(0, int(outside or 0)))  # G14.32: only the model's own failures climb; a try stopped by
                                                     # an outside cause (push refused, usage limit, main red) re-runs
                                                     # on the same rung, never paid for at a higher one
    if own:
        steps = tr["climb"][base]
        m, e = steps[min(own, len(steps)) - 1]
        why = f"try {tries + 1}: an earlier try failed, so it climbs at once"
    elif tries and not (by_kind and not hard):
        m, e = tr["start"][base]
        why = f"try {tries + 1}: the earlier try stopped for an outside cause, so the same rung again"
    elif tries:
        m, e = by_kind
        why = f"try {tries + 1}: the earlier try stopped for an outside cause, so the same rung again"
    elif by_kind and not hard:
        m, e = by_kind
        why = f"a {kind} row: {m} {e} has the lowest real $ per finished job (routing.yaml triage.by_kind, fk scorecard)"
    else:
        m, e = tr["start"][base]
        why = f"risk score {a['score']}" + (f" ({'; '.join(a['reasons'])})" if hard else "")
    if m == "opus" and not opus_ok:
        m, e = tr["no_opus"]
        why += "; opus is not allowed now"
    return m, e, why


def group_rows(rows, per_job):
    """Consecutive startable rows of the same repository, at most per_job each, oldest first."""
    out = []
    for r in rows:
        if out and len(out[-1]) < per_job and out[-1][0]["repo"] == r["repo"]:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def short_what(what, limit=70):
    """-> the row text cut at a word, before any bracket the cut leaves open. A cut inside
    "(fieldkit integration check)" left "(fieldkit in", which the brief command check refused (row G15.17)."""
    what = " ".join((what or "").split())
    if len(what) <= limit:
        return what
    cut = what[:limit].rsplit(" ", 1)[0]
    for opener, closer in (("(", ")"), ("`", "`"), ("[", "]")):
        open_at = cut.rfind(opener)
        if open_at >= 0 and (cut.count(opener) > cut.count(closer) if opener != closer else cut.count(opener) % 2):
            cut = cut[:open_at]
    return cut.rstrip(" ,;:-")


#: G15.5 gap 7: a gap row the keeper found lives only on this computer (state/gaps/rows); the job that takes it makes it
#: a tracked row in the same pull request, so the plan on GitHub knows it and the keeper can close it there
GAP_ROW_TRACK = ("\n\nThis row is a gap the keeper found; it lives only on this computer (state/gaps/rows/{row}.md). "
                 "If {rows}/{row}.md is not on origin/main, add it in your pull request: `fieldkit gaps rows --write` "
                 "writes it (home folder shown as ~), so the plan on GitHub tracks the row.\n")


def brief_text(row, plan_row_text=""):
    text = plan_row_text or row["what"]
    out = BRIEF.format(row=row["row"], repo=row["repo"], short=short_what(row["what"]), text=text,
                       state=row["state"]) + open_text(row)
    if GAP_ROW_ID.match(str(row["row"])):
        out += GAP_ROW_TRACK.format(row=row["row"], rows=ROWS_REL)
    from fieldkit.lifecycle import needs, runlogs
    return out + runlogs.line(row["row"]) + needs.proofs_line(text)       # G19.509 step 1; G19.555 the log it asked for


OPEN_TEXT = """

## Steps the row file marks open

{steps}

Do ALL of these steps in this job, in one pull request. Never end with "nothing left to do" or "done" while the row file marks a step OPEN: a step that is
already on main is marked DONE in the row file, with its commit, in your pull request.
"""


def open_text(row):
    """The open steps of the row file, said in the job's order; '' when the file marks none."""
    steps = row.get("open") or []
    return OPEN_TEXT.format(steps="\n".join(f"- {s}" for s in steps)) if steps else ""


def flip_row(plan_text, row_id, pr, sha, cell=""):
    """Master plan text with the Status cell (last cell) of the row set to DONE + PR + merge commit; -> (text, changed)."""
    lines = plan_text.split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("|") and _cells(ln)[0].strip("*` ") == row_id:
            body = ln.rstrip()
            if not body.endswith("|"):
                return plan_text, False
            inner = body[:-1]
            cut = inner.rfind("|")
            if cut <= 0:
                return plan_text, False
            lines[i] = f"{inner[:cut + 1]} {cell or f'DONE: PR {pr} (merge {str(sha)[:8]}), NOT verified until released'} |"
            return "\n".join(lines), True
    return plan_text, False


def refresh_counts(status_text, closed_ids=()):
    """The two SITREP counts of a status file from its Open rows table, after dropping the rows now closed."""
    rows = [ln for ln in status_text.split("\n")]
    out, on = [], False
    for ln in rows:
        if OPEN_HEAD.match(ln):
            on = True
        elif on and ln.startswith("#"):
            on = False
        if on and ln.startswith("|") and _cells(ln)[0] in closed_ids:
            continue
        out.append(ln)
    text = "\n".join(out)
    left = open_rows(text)
    g = sum(1 for r in left if r["row"].startswith("G"))
    text = re.sub(r"(original plan \(stages A-F\): )\d+( left)", lambda m: f"{m.group(1)}{len(left) - g}{m.group(2)}", text)
    text = re.sub(r"(added \(stage G\): )\d+( left)", lambda m: f"{m.group(1)}{g}{m.group(2)}", text)
    return text


def pr_number(value):
    m = re.search(r"(\d+)\s*$", str(value or ""))
    return int(m.group(1)) if m else 0


# --- keeper rules -----------------------------------------------------------------------------------------------

def _live(led, row):
    pat = re.compile(rf"(?<![\w.]){re.escape(row)}(?![\w.])")
    return any(t.get("status") == "started" and pat.search(f"{t.get('title') or ''} {t.get('plan') or ''}") for t in led.values())


NAMED_PLAN = re.compile(r"\(\s*plan (?:row|item)\s+([A-Z]{1,3}\d+(?:\.\d+[a-z]?)*)\s*\)", re.I)


def owned_by_named_plan(led, row_text):
    """P77: a row that says "(plan row P77)" is the same work as P77: a live job of that id owns it."""
    return any(_live(led, m.group(1).upper()) for m in NAMED_PLAN.finditer(row_text or ""))


def _row_ids_of_brief(brief):
    return list(_row_ids_cached(str(brief or "")))     # one regex split per brief text, not one per row x job


@functools.lru_cache(maxsize=65536)
def _row_ids_cached(brief):
    name = Path(brief).name
    if not (name.startswith("row-") and name.endswith(".md")):
        return ()
    # cut only where the next id begins: G11.45-skill-trash-9a96cb is ONE row. Cut at every "-" it was never found in the
    # ledger, so its tries were never counted and the same finished row was started again and again (2026-12-22)
    return tuple(re.split(r"-(?=[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?(?:-|$))", name[4:-3]))


def ledger_jobs(led, row):
    """-> the ledger's jobs for a plan row: every job started from a row brief naming it (row-P49.md, row-P39-P49.md)
    or carrying its plan id. The ledger is written by `task start` itself, so it remembers a start even when the keeper
    pass that made it was cut off before it saved its own state (2026-12-14: P49 started three times)."""
    return [t for t in led.values()
            if row in _row_ids_of_brief(t.get("brief")) or (t.get("plan") or "") == row]


NEVER_RAN = re.compile(r"prepare|not-this-platform|start gate|gate refused|refused at the start", re.I)
PART_WORDS = re.compile(r"\b(stage\s*\d+|slice|part\s*\d+|step\s*\d+\s*of|partial(ly)?|first half|WIP|first stage|next stages?|remaining (?:stages?|parts?|work)|still (?:left|open)|to follow)\b", re.I)


def says_part(text):
    """G15.21: True when the PR title, body or commit headlines say it is only a part of the row (stage 2, slice, WIP...)."""
    return bool(PART_WORDS.search(text or ""))


def _epoch(at):
    from ..core import stamp
    try:
        return stamp.seconds(str(at)[:19])
    except (ValueError, OverflowError):
        return 0.0


def died_before_model(t):
    """G15.21: a job that ended before any model ran (the prepare gate refused it) is never a used try."""
    return t.get("status") in ("failed", "died", "blocked", "stopped") and (
        t.get("model_ran") is False or bool(NEVER_RAN.search(str(t.get("note") or ""))))


def merged_a_part(t, row, merged):
    """True when the job `t` named a pull request for `row` (`row=partly:123`, `row=done:123`) and it is merged: the
    row moved a step. `merged`: n -> is pull request n merged."""
    from . import batchrows
    word, n = batchrows.outcomes(t.get("note") or "").get(row, ("", ""))
    return word in ("partly", "done") and (n or "").isdigit() and bool(merged(int(n)))


def _part_no(t, row):
    from . import batchrows
    return batchrows.outcomes(t.get("note") or "").get(row, ("", ""))[1]


def parts_moved(jobs, row, merged):
    """How many DIFFERENT merged pull requests the jobs named for `row`: the steps the row really moved. The same
    number named again is no new step. 2026-12-28 08:03 to 08:18: row G19.483 (left: a week of numbers and the next
    release) got four model jobs in 16 minutes; each answered `partly:3909`, each was "a merged part, no used try",
    and the row started again at once, without end."""
    if not merged:
        return 0
    return len({_part_no(t, row) for t in jobs if merged_a_part(t, row, merged)})


def _jobs_of(led, row, since):
    """The jobs of the ledger that named `row` in their brief and started after `since`."""
    return [t for t in led.values() if row in _row_ids_cached(str(t.get("brief") or "")) and _epoch(t.get("at")) > since]


def _unused(jobs, row):
    """How many of `jobs` never used their try on `row`: died before a model ran, or passed the row over."""
    from . import batchrows
    return sum(1 for t in jobs if died_before_model(t) or batchrows.passed_over(t.get("note") or "", row))


def real_tries(led, row, mine, ltries, merged=None):
    """The tries a row really used. The keeper counts a try at every START; a job that never reached the row, or that
    died before a model ran, used none. 2026-12-27: 27 open rows stood for a day as "all tries used" with one to three
    real tries each, because jobs of several rows were counted for every row they named.

    Nor is a job that merged a part of the row a used try (`merged` given): a row of seven steps is done a step a
    job. 2026-12-28 02:05: 30 rows waited 16 to 24 hours with every try used; in 22 of them one to four of the
    counted tries had merged a part, and two of eight job places were busy."""
    kept = mine.get("tries", 0)
    if max(kept, ltries) < MAX_TRIES or (kept <= ltries and not merged):   # the rare case only: one more pass per stuck row
        return max(kept, ltries)
    mine_now = _jobs_of(led, row, mine.get("reset_at", 0))
    moved = parts_moved(mine_now, row, merged)
    spared = _unused(mine_now, row)
    return max(ltries - moved, kept - spared - moved, 0)


def pr_waits(p, n):
    """True while the job's PR is open or merged (rule plan_flip flips the row). A PR CLOSED unmerged waits for
    nothing: the row starts again as a new try. 2026-12-15: 8 rows sat for days behind closed PRs
    (1518, 1574, 1616, 297). Unreadable: it waits (never a second job on a guess)."""
    return pr_state(p, n) != "CLOSED"


def _request_word(p, n):
    """Why a finished row waits: for the merge, or, once pull request `n` is merged, for the pass that marks the row.
    G19.552, 2026-12-29 11:54: 20 rows read "waits for the merge" up to seven hours after their merges; the row pass had
    failed 15 times and the idle alarm sent everybody to the merge line."""
    return WAITS_MARK if pr_state(p, n) == "MERGED" else WAITS_MERGE


def _states(p):
    """-> {number: state} of the list this pass read; {} outside a pass, where one question about one is cheaper."""
    every = getattr(p, "pr_states", None)
    return _once(("pr_states",), every) if every and _ROUND is not None else {}


def _merged(p, n):
    """pr_merged, asked only when the list does not say the pull request is open or closed."""
    return (p.pr_merged(n) or {}) if _states(p).get(n, "MERGED") == "MERGED" else {}


def pr_state(p, n):
    """-> OPEN, MERGED or CLOSED; "" when it cannot be read. One question per pull request per pass (`_once`): the
    pass asked again for every row and every look (2026-12-23: 65 s of `gh pr view` in four minutes of one pass). The
    states of all of them come in one list first (22:44 the same day: 366 of 420 sampled seconds of a pass were
    `gh pr view`, one after another, while job places stood empty)."""
    known = _states(p).get(n)
    if known:
        return known
    look = getattr(p, "pr_merged", None)
    if not look:
        return ""

    def ask():
        try:
            info = look(n) or {}
        except Exception:  # noqa: BLE001 - gh down: not known
            return ""
        return str(info.get("state") or ("MERGED" if info.get("merged") else ""))
    return _once(("pr_state", n), ask)


def pr_of_row(t, row):
    """-> the number of the pull request the ended job `t` names for `row`, or 0. A job says it row by row
    (`ROWS: row=done:123`); a job of one row may carry it only in its pr field."""
    from . import batchrows
    word, detail = batchrows.outcomes(t.get("note") or "").get(row, ("", ""))
    if word:
        return int(detail) if word == "done" and (detail or "").isdigit() else 0
    return pr_number(t.get("pr")) if len(_row_ids_cached(str(t.get("brief") or ""))) <= 1 else 0


def own_request(t, row):
    """-> (n, plain_done) for the job `t` the keeper wrote down for `row`: the pull request `row` waits on (0: none),
    and whether the job ended done with nothing said against the row.

    2026-12-27: job T-20261227-170501-a5445e got seven rows, did one (`G19.258=partly:3634`) and said
    `blocked:not-reached` for the six others. All seven stood behind pull request 3634 as "waits for the merge": the
    pass read the job's one pr field for every row of the job. At 19:30, 48 of 117 open rows waited that way on a pull
    request that was not theirs, and nothing could start. The job's word about the row counts first: done or partly
    with a number waits on that number; blocked waits on nothing and is no "done with no pull request" either."""
    ended_done = t.get("status") == "done"            # a job that runs, failed or was stopped speaks for no row
    if not ended_done:
        return 0, False
    from . import batchrows
    said, detail = batchrows.outcomes(t.get("note") or "").get(row, ("", ""))
    if not said:
        return pr_number(t.get("pr")), True
    return (int(detail) if (detail or "").isdigit() else 0), said == "done"


WAITS_DROPPED = "dropped by a decision"


def _dropped(jobs):
    """G19.214: -> why the newest job of the row was dropped by an owner decision, or ""."""
    return f"{WAITS_DROPPED}: {jobs[0]['dropped']}" if jobs and jobs[0].get("dropped") else ""


def jobs_of_row(led, row):
    """-> the jobs whose brief or plan field names `row`, newest first."""
    mine = [t for t in led.values()
            if row in _row_ids_cached(str(t.get("brief") or "")) or (t.get("plan") or "") == row
            or row in (t.get("rows") or ())]
    return sorted(mine, key=lambda t: t.get("at") or "", reverse=True)


def flip_request(t, row):
    """-> the pull request whose merge decides `row` for the rule plan_flip: the one the job named for this row
    (`ROWS: row=done:123`, `row=partly:123`), else the job's one pr field.

    2026-12-28 01:25: job T-20261227-210743-2227d8 had six rows and one pull request each. The pull requests of
    G19.317, G19.323 and G19.324 merged at 22:09 and 22:34; the job's pr field named the sixth (3637), still open.
    plan_flip read that field for every row and did nothing; the starter read each row's own number, saw it merged
    and waited for plan_flip. Five rows stood three hours as "waits for the merge" behind a pull request not theirs."""
    return own_request(t, row)[0] or pr_number(t.get("pr"))


def taken_now(p, led, row, since=0):
    """Why `row` gets no new job at this moment, or "". Asked on the ledger as it is NOW, right before a start and
    before a row gets its tries back, never on what the pass saw when it began.

    2026-12-23: gap row G11.45-rules-principles-md got seven jobs in two and a half hours. Its third job opened pull
    request 2722; the pass then gave the row a "fresh look" (every try used, a slot idle) and a fourth job found the
    pull request green and waiting. The rule that reads "its pull request waits for the merge" looked only at the one
    job the keeper had written down for the row, and not at all on the fresh-look road. That day 42 of 146 jobs named
    a pull request another job also named.

    Taken: a job of the row runs; or the newest job of the row that says anything but "done, no pull request" said
    done and its pull request is still OPEN. A job that failed, was blocked or was stopped after it frees the row (the
    next job continues that pull request). `since`: jobs started before it do not count (`fk queue retry` wins)."""
    jobs = jobs_of_row(led, row)
    dropped = _dropped(jobs)
    if dropped:
        return dropped
    running = next((t for t in jobs if t.get("status") == "started"), None)
    if running:
        return f"{WAITS_RUNNING}: {next((i for i, t in led.items() if t is running), '?')}"          # G19.161: the reason names the job
    for t in (t for t in jobs if _epoch(t.get("at")) > since):
        if t.get("status") != "done":
            return ""
        n = pr_of_row(t, row)
        if n:
            return WAITS_MERGE if pr_state(p, n) == "OPEN" else ""
    return ""


ZERO_MARKS = "zero-rows.json"


def zero_marks(path=None):
    """G19.540 step 2: -> {row: folder} of the rows Zero works in its own folder. A mark ends on proof: the folder is
    gone (its request merged or closed and the folder was recycled). Written by `mark_row`."""
    from . import keeper
    try:
        d = json.loads((path or keeper.state_dir() / ZERO_MARKS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {r: f for r, f in d.items() if isinstance(f, str) and Path(f).exists()}


def mark_row(row, folder, path=None):
    """Zero takes `row` in `folder`: one line in the keeper's state; the filler reads it."""
    from . import keeper
    path = path or keeper.state_dir() / ZERO_MARKS
    d = zero_marks(path)
    d[row] = str(folder)
    path.write_text(json.dumps(d), encoding="utf-8")


def _zero_held(open_rows, held, waits):
    """G19.540: `held` plus the open rows Zero has marked (waits says in which folder)."""
    marks = {r: f for r, f in zero_marks().items() if r not in held and any(o["row"] == r for o in open_rows)}
    waits.update({r: f"{WAITS_MERGE} (Zero works it in {f})" for r, f in marks.items()})
    return {**held, **marks}


def not_in_a_request(p, open_rows, waits, again=False):
    """-> the rows of `open_rows` whose file no open pull request changes; the others go into `waits`.

    2026-12-24: at 01:03 one job got eleven rows that were finished in pull requests 2954 and 2930, and another eleven
    beside it. The plan on main still said "open", and the ledger knew nothing, because a session had done the rows, not
    a job. Whoever sent it, the row waits for the merge, or for the pull request to be closed or parked.
    `again`: GitHub is asked now, not the list this pass began with. 2026-12-24: the pass read the list at 06:00, pull
    request 3091 repaired row G19.117 at 06:01, and at 06:03 the row got a job that did the same work again."""
    ask = getattr(p, "row_requests", None)
    first = getattr(p, "row_requests_listed", None) or ask        # G19.132: read from the list the pass already has
    try:
        held = ((ask() if again else _once(("row_requests",), first)) or {}) if ask else {}
    except Exception as e:  # noqa: BLE001 - G19.481: a list that could not be read never says "nothing is held"
        why = f"GitHub not read, no row started: {type(e).__name__} {e}".strip()
        waits.update({r["row"]: why for r in open_rows})
        return []
    # G19.498 step 5: the line names the pull request that holds the row
    waits.update({r["row"]: f"{WAITS_MERGE} (pull request {held[r['row']]})" for r in open_rows if r["row"] in held})
    held = _zero_held(open_rows, held, waits)
    return [r for r in open_rows if r["row"] not in held]


def _note_held(st, ready):
    """G19.481 step 1: what the held list said for each row the round starts (a double build is read from this line)."""
    st["start_held"] = {r["row"]: "held list read: no open pull request holds it" for r in ready}


UNREAD_WORDS = "GitHub not read"


def github_unread_said(st, waits):
    """G19.493 step 3: when every row answers "GitHub not read" in two passes running, say once, plainly, where to look
    first: the changes live on this computer. -> the line, or '' (st["github_unread"] counts the passes)."""
    every = bool(waits) and all(str(w).startswith(UNREAD_WORDS) for w in waits.values())
    n = st["github_unread"] = (st.get("github_unread", 0) + 1) if every else 0
    if n != 2:
        return ""
    line = ("Every plan row says GitHub was not read, twice in a row. Look first at the changes live on this computer: "
            "`fieldkit installed live --list`.")
    st["github_unread_line"] = line
    print(line, file=__import__("sys").stderr)
    return line


def ledger_says(led, row, since=0):
    """-> (live, tries, done_without_pr) for a row, from the ledger alone. Any job of the row makes it live; only the
    slot filler's own row briefs count as tries (a job Zero started by hand with --plan is not a used try)."""
    return ledger_look(led, row, since)[:3]


def gave_answer(t, row):
    """True when a job that ended done with no pull request gave an answer for THIS row: its ROWS line names the row
    (and not as never reached), or the row was its only one. 2026-12-28 04:10: a job of several rows wrote "Nothing was
    finished in this session"; each of its rows was read as "nothing left to do" and waited for a change in its text:
    eight open rows stood so for up to a day, with seven of eight job places free."""
    from . import batchrows
    word, detail = batchrows.whole(t.get("note") or "").get(row, ("", ""))
    if word:
        return batchrows.reached(word, detail)
    return _row_ids_cached(str(t.get("brief") or "")) == (row,)


def ledger_look(led, row, since=0, job=""):
    """ledger_says, and the newest ENDED job of the row (a row brief, or the job the keeper recorded for it) with its id
    -> (live, tries, done_without_pr, (id, task) or None). Still one pass over the ledger (G14.47)."""
    from . import batchrows
    live, jobs, ended = False, [], None
    for i, t in led.items():
        named = row in _row_ids_cached(str(t.get("brief") or ""))
        if named or (t.get("plan") or "") == row:
            live = live or t.get("status") == "started"
        if named and not died_before_model(t) and _epoch(t.get("at")) > since \
                and not batchrows.passed_over(t.get("note") or "", row):   # G15.21: reset_at and gate deaths do not count;
            jobs.append(t)                                                # G17.100: nor does a job that never reached the row
        if (named or (job and i == job)) and t.get("status") in ("done", "failed", "died", "blocked", "stopped") \
                and (ended is None or (t.get("at") or "") >= (ended[1].get("at") or "")):
            ended = (i, t)
    last = max(jobs, key=lambda t: t.get("at") or "", default=None)
    done_no_pr = bool(last and last.get("status") == "done" and not pr_number(last.get("pr"))
                      and gave_answer(last, row))
    return live, len(jobs), done_no_pr, ended


PARTLY_SAID = re.compile(r"(^\S+ PARTLY\b|\bstays? PARTLY\b|\b(is|still) PARTLY\b|\bnot (complete|finished)\b|\bnot DONE\b)", re.I)
NAMES_A_BLOCK = re.compile(r"\b(owner|inbox|waits?|until|release|needs?|missing|blocked by|pull request|PR ?\d+|run \d+|guard|refus\w*|hard line)\b", re.I)


def only_partly(note):
    """True when a job's last words say its row is partly done or not complete and name nothing that blocks it: the
    row is work for the next job, never a blocked row.
    G19.515, 2026-12-28 14:08: of 22 rows the keeper held as blocked, eight had a last job that only checked the row,
    said "stays PARTLY, verified, not complete" and stopped, as its order told it; no job was started on them again."""
    first = (note or "").split(". ")[0]
    return bool(PARTLY_SAID.search(first)) and not NAMES_A_BLOCK.search(first)


def said_alone(t, row):
    """The words of a job of this one row that ended `blocked` without the ROWS line. 2026-12-24, 02:51 to 02:59: row
    G18.107 got three jobs one after another, each with the same answer."""
    note = t.get("note") or ""
    if t.get("status") != "blocked" or "ROWS:" in note or _row_ids_cached(str(t.get("brief") or "")) != (row,):
        return ""
    return "" if only_partly(note) else (note or "no reason given").split(". ")[0][:200]


def said_blocked(ended, row):
    """-> what blocks the row, in the words of its newest ended job (`ROWS: row=blocked:WHY`); '' when it said no such thing."""
    from . import batchrows
    if not ended:
        return ""
    word, detail = batchrows.whole(ended[1].get("note") or "").get(row, ("", ""))   # G17.109: the sentence, not its first word
    if not word:
        return said_alone(ended[1], row)
    return (detail or "no reason given") if word == "blocked" and batchrows.reached(word, detail) else ""


def earlier_work(led, row, keep=3):
    """What ended jobs left for `row`, newest first -> [{job, status, verdict, pr, url, branch, report}]: the pull request
    a job named for THIS row (`ROWS: row=partly:N`, or the job's own when the row was its only one), the reviewer's
    verdict and the file of the whole report. A job counts when its brief names the row or it was started for the row
    (`--plan`): a round started by hand is work on the row too. (G17.83, 2026-12-23: row G17.71 had an open pull request
    and a three-point review; the next job got neither, wrote the same function again and opened a second one.)"""
    from . import batchrows
    out = []
    for i, t in led.items():
        if t.get("status") not in ("done", "failed", "died", "blocked", "stopped"):
            continue
        ids = _row_ids_cached(str(t.get("brief") or ""))
        if not (row in ids or (t.get("plan") or "") == row):
            continue
        word, detail = batchrows.outcomes(t.get("note") or "").get(row, ("", ""))
        n = int(detail.lstrip("#")) if re.fullmatch(r"#?\d+", detail or "") else 0
        if not n and len(ids) <= 1 and word != "blocked":
            n = pr_number(t.get("pr"))                # the row was the job's only one: its pull request is the row's
        own = bool(n) and pr_number(t.get("pr")) == n
        verdict = t.get("verdict") if t.get("verdict") in ("send_back", "fix_itself") else ""
        report = str(t.get("note_file") or "")
        if n or verdict or report:
            out.append({"job": i, "status": t.get("status") or "", "verdict": verdict, "pr": n, "report": report,
                        "url": str(t.get("pr") or "") if own else "", "branch": str(t.get("branch") or "") if own else "",
                        "at": t.get("at") or ""})
    return sorted(out, key=lambda w: w["at"], reverse=True)[:keep]


CONTINUE_HEAD = """

## Continue this work: do not start over

Earlier jobs worked on these rows. What they left is your starting point. A second pull request for the same row is
wasted work, and the two collide when they merge.

"""


def continue_text(p, led, ids):
    """-> (the brief section that names each earlier job's pull request, its state, its branch and its whole review,
    the open pull request numbers). '' when no earlier job left anything."""
    lines, open_prs, asked = [], [], {}
    for row in ids:
        for w in earlier_work(led, row):
            line = f"- {row}: job {w['job']} ended `{w['status']}`"
            if w["verdict"]:
                line += ", and the reviewer sent it back"
            if w["report"]:
                line += f". Its whole report, read all of it first: {w['report']}"
            if w["pr"]:
                if w["pr"] not in asked:
                    asked[w["pr"]] = pr_state(p, w["pr"])
                state, name = asked[w["pr"]], w["url"] or f"pull request {w['pr']}"
                branch = f" (branch {w['branch']})" if w["branch"] else ""
                if state == "MERGED":
                    line += f". {name} is merged: that part is on main, do only what is left"
                elif state == "CLOSED":
                    line += f". {name} was closed without a merge: read on it why before you take the same road"
                else:
                    if state == "OPEN" and w["pr"] not in open_prs:
                        open_prs.append(w["pr"])
                    line += (f". {name}{branch} is {'open' if state == 'OPEN' else 'there (its state could not be read: look first)'}: "
                             "work on THAT branch and push to THAT pull request (git fetch origin, git switch to the branch), "
                             "repair what the review names, open no second one")
            lines.append(line + ".")
    return (CONTINUE_HEAD + "\n".join(lines) + "\n") if lines else "", open_prs


SECOND_LOOK = """

## Second look: an earlier job called this row blocked

{lines}

Nobody else reads a blocked row, so this job is its reader. Take the first step below that fits.

1. Check the reason now. Read main, the pull request, the CI run and the inbox yourself. If it is no longer true,
   do the row.
2. The reason is true and the step is the owner's alone (a secret, a signature, money, a physical act, a hard line).
   Look for the inbox item first (`fieldkit inbox list`). File one only when there is none. Then set the row's
   `state:` line to `OWNER: <the step> (inbox N)` and ship that change.
3. The reason is true and the row waits for another row, a pull request or a CI run. End your report with
   `ROWS: {first}=blocked:<what you saw>, waits for pull request N` (or `waits for row ID`). The keeper reads that
   number and starts this row again when it is merged or done.

Name what the row waits for so a program can read it: "pull request N", "run N", "commit HASH" or a row id.
Never end with the earlier sentence alone. Say what you checked and what you saw.
"""


def second_look_text(led, ids):
    """-> the brief section for rows whose newest ended job called them blocked: the reason, and the three ways out.
    '' when no row of the job is such a row. The job that gets a parked row must be told it is the reader."""
    said = [(row, ledger_look(led, row)[3]) for row in ids]
    lines = [f"- {row}: job {ended[0]} said: {said_blocked(ended, row)}" for row, ended in said if said_blocked(ended, row)]
    return SECOND_LOOK.format(lines="\n".join(lines), first=lines[0][2:].split(":")[0]) if lines else ""


VERIFY_TEXT = """

## Verify first (G15.20)

An earlier job for {rows} ended with no PR and the keeper closed the row as "already on main". Check that this is true:
find a commit on main that names the row. If there is one, flip the row DONE in the plan with that commit as evidence.
If there is none, reopen the row with a note and do the work.
End with one line: ROWS: ID=done verified: merge commit HASH on main, or ROWS: ID=open:<what is missing>.
"""


VERIFY_HITS_TEXT = """

## Verify first (W8)

Merged commits on origin/main already name {rows}: {hits}. Do NOT build. Compare the row text with those commits
(`git show COMMIT`). If the row is complete, flip it DONE in the plan with the commit ids as evidence. If not, write
what is missing into the row, set it PARTLY, and stop: a worker takes it next.
"""


def row_pattern(row):
    """-> an extended regex matching the row id as a whole word (G14.3 must not match G14.35 or G14.3.1)."""
    rid = row.replace(".", r"\.")
    return r"(^|[^[:alnum:]._])" + rid + r"([^[:alnum:]_.]|[.]([^[:alnum:]]|$)|$)"


_ROUND = None            # a dict while a keeper round runs (G14.47), else None: git is asked each question once per round


def round_begin():
    global _ROUND
    _ROUND = {}


def round_end():
    global _ROUND
    _ROUND = None


@contextlib.contextmanager
def one_round():
    """The answers of git and GitHub are kept from here to the end of the block, and dropped then, also after an error."""
    round_begin()
    try:
        yield
    finally:
        round_end()


def _once(key, fn):
    if _ROUND is None:
        return fn()
    if key not in _ROUND:
        _ROUND[key] = fn()
    return _ROUND[key]


def in_round():
    return _ROUND is not None


def round_kept(key):
    """What this round kept under `key`; None outside a round or when nothing is kept."""
    return _ROUND.get(key) if _ROUND is not None else None


def round_keep(key, value):
    """Keep a non-empty `value` for the rest of this round, never outside one. -> value. An empty answer (not logged
    in, a failed read) is never kept: the next ask tries again."""
    if _ROUND is not None and value:
        _ROUND[key] = value
    return value


_ORIGIN = threading.Lock()                # job_truth asks for several jobs at once


def origin_url(repo, ask):
    """-> the address of `repo`'s origin, `ask()`ed once per REPOSITORY per round: every work folder of one clone has the
    same one (G19.132: `git remote get-url` ran 7 to 18 times a round, once per job folder). No round, no kept answer.
    Git's own settings file is read first, no program."""
    from ..core import installed
    key = ("origin", str(installed.common_of(repo) or repo))
    with _ORIGIN:
        return round_kept(key) or round_keep(key, installed.origin_of(repo) or ask())


def round_forget(name):
    """Drop every answer this round kept under a key whose first part is `name`: the round changed something."""
    if _ROUND is not None:
        for k in [k for k in _ROUND if isinstance(k, tuple) and k and k[0] == name]:
            del _ROUND[k]


def round_changed(actions):
    """A rule of the round did something, or broke halfway (a merge, a label, a push may be in it): what the round kept
    about GitHub goes, and the next part that needs it asks again."""
    if actions:
        for name in ("remote_main", "open_prs", "row_requests", "left_partly"):
            round_forget(name)


def git_row_hits(repo, row, limit=5):
    return list(_once(("hits", str(repo), row, limit), lambda: _git_row_hits(repo, row, limit)))


def _git_row_hits(repo, row, limit=5):
    """W8: no-model check, -> short ids of origin/main commits whose message names the row id as a whole word.
    The commit that wrote the row down is not work on it (2026-12-24: two paid jobs "verified" rows one hour old)."""
    named = _log_ids(repo, "-E", "--grep=" + row_pattern(row), f"-n{limit + 1}")
    if not named:
        return []
    born = _log_ids(repo, "--diff-filter=A", "--", f"docs/plan/rows/{row}.md", f"docs/plan/done/{row}.md")
    return [c for c in named if c not in born][:limit]


def _log_ids(repo, *args):
    from . import mainkept
    return mainkept.ask(repo, " ".join(("log", *args)), lambda: _log_asked(repo, *args)) or []


def _log_asked(repo, *args):
    """-> the ids `git log` gives, None when it did not answer."""
    import subprocess
    from fieldkit import proc as fkproc
    cmd = ["git", "-C", str(repo), "log", "origin/main", "--format=%h", *args]
    try:
        r = fkproc.run(cmd, capture_output=True, text=True, timeout=120)   # waiter: proc.run counts only time without progress
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.split() if r.returncode == 0 else None


def git_main_text(repo, path):
    return _once(("text", str(repo), str(path)), lambda: None if _row_gone(repo, path) else _git_main_text(repo, path))


def _row_gone(repo, path):
    """This round read every row file of main and `path` is none of them: a finished row, no question to git."""
    p = Path(path)
    return (round_kept(("rowfiles", str(repo), ROWS_REL)) is not None and p.parent == Path(repo) / ROWS_REL
            and p.suffix == ".md" and bool(ROW_ID.match(p.stem)))


def _git_main_text(repo, path):
    """W8: -> the text of `path` on origin/main (`git show`), or None when it is not there or not in this repository.
    A local checkout may be dirty or behind; GitHub is the truth. Kept until main moves (mainkept)."""
    from . import mainkept
    return (mainkept.ask(repo, f"text {path}", lambda: _show_main(repo, path)) or [None])[0]


GONE = re.compile(r"does not exist in|exists on disk, but not in")      # git's words for "main has no such file"


def _show_main(repo, path):
    """-> [the text], [None] when main has no such file, None when git did not answer."""
    import subprocess
    from fieldkit import proc as fkproc
    from fieldkit.core import installed
    p = Path(path).resolve()
    try:
        top = repo if installed.common_of(repo) else _once(("toplevel", str(repo)), lambda: fkproc.run(      # G19.462
            ["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
            timeout=60, stdin=subprocess.DEVNULL).stdout.strip())   # waiter: proc.run counts only time without progress
        rel = p.relative_to(Path(top).resolve()).as_posix()
        r = fkproc.run(["git", "-C", str(repo), "show", f"origin/main:{rel}"], capture_output=True, timeout=120,
                           stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    said = [x if isinstance(x, str) else (x or b"").decode("utf-8", "replace") for x in (r.stdout, getattr(r, "stderr", ""))]
    if r.returncode != 0:                          # a stand-in for git may already hand back text
        return [None] if GONE.search(said[1]) else None
    return [said[0]]


def main_file_rows(repo, rel=None):
    return _once(("rowfiles", str(repo), rel or ROWS_REL), lambda: _main_file_rows(repo, rel or ROWS_REL))


def _main_file_rows(repo, rel):
    """The row files as origin/main has them -> rows, or None (see _main_file_texts). Kept until main moves (mainkept)."""
    from . import mainkept
    texts = mainkept.ask(repo, f"rows {rel}", lambda: _main_file_texts(repo, rel))
    if texts is None:
        return None
    for stem, text in texts if _ROUND is not None else ():    # git_main_text answers from here: `git show`
        _ROUND.setdefault(("text", str(repo), str(Path(repo) / rel / f"{stem}.md")), text)     # ran 9 times a round (G19.132)
    return [row_of_text(stem, text) for stem, text in texts]


def _main_file_texts(repo, rel):
    """The row files as origin/main has them -> [[id, text]], or None when origin/main cannot be read (no remote, no git): then
    the caller falls back to the files of the checkout. Two git calls whatever the number of rows: the list of files,
    then every text through one `git cat-file --batch`. Read from the checkout, a row merged DONE an hour ago was
    still OPEN there and went to a new job (2026-12-22: four jobs on rows that were done, dropped or in work)."""
    import subprocess
    from fieldkit import proc as fkproc
    try:
        want = _main_row_blobs(repo, rel, fkproc.run)
        if not want:
            return want
        r = fkproc.run(["git", "-C", str(repo), "cat-file", "--batch"], input="".join(f"{sha}\n" for _, sha in want).encode(),
                       capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return None
    texts = _batch_texts(r.stdout, len(want)) if r.returncode == 0 else None
    return None if texts is None else [[stem, text] for (stem, _), text in zip(want, texts)]


def _main_row_blobs(repo, rel, run):
    """-> [(row id, blob id)] of the row files origin/main has, None when git did not answer."""
    import subprocess
    try:
        ls = run(["git", "-C", str(repo), "ls-tree", "origin/main", str(rel).replace("\\", "/").rstrip("/") + "/"],
                 capture_output=True, text=True, stdin=subprocess.DEVNULL)   # no clock: a slow disk only takes longer
        if ls.returncode != 0:
            return None
        want = []
        for line in ls.stdout.splitlines():
            meta, _, name = line.partition("\t")
            kind, stem = meta.split(), Path(name).stem
            if len(kind) == 3 and kind[1] == "blob" and name.endswith(".md") and (ROW_ID.match(stem) or GAP_ROW_ID.match(stem)):
                want.append((stem, kind[2]))
    except (OSError, subprocess.SubprocessError):
        return None
    return want


def _batch_texts(data, count):
    """-> the `count` texts of a `git cat-file --batch` answer, or None: half an answer is no answer, never a plan with
    rows missing. Each one is "SHA blob SIZE", a line end, SIZE bytes, a line end."""
    out, at = [], 0
    for _ in range(count):
        end = data.find(b"\n", at)
        head = data[at:end].split() if end >= 0 else []
        if len(head) != 3 or head[1] != b"blob" or not head[2].isdigit():
            return None
        size = int(head[2])
        out.append(data[end + 1:end + 1 + size].decode("utf-8", "replace"))
        at = end + 1 + size + 1
    return out


def recheck_closed(mine, now):
    """G15.20: drop the keeper's `closed` mark on a row the plan still calls open. A row closed for "done with no PR"
    gets ONE verify job (the job flips it DONE with evidence, or reopens it); the rest simply start again."""
    keep = {k: v for k, v in mine.items() if k not in ("closed", "why", "kind", "closed_for", "evidence_checked")}
    keep["job"] = ""
    if mine.get("kind") == "nopr" and not mine.get("verify"):
        keep["verify"] = now
        keep["verify_pending"] = True
    return keep


WAITS_BLOCKED = "blocked, said twice: looked at again once a day and when what it names is merged or done"
WAITS_MERGE = "done: its pull request waits for the merge"
WAITS_MARK = "done and merged: the next whole keeper pass marks the row done"
WAITS_RUNNING = "a job runs on it"
WAITS_NAMED_PLAN = "its named plan has a job"
WAITS_ANSWERED = "its last job found nothing left to do: waits for a change in the row's text"
WAITS_ORDER = "order refused: it names a command that does not exist, tried again after the refusal wait"
WAITS_GAP_GONE = "closed: this computer no longer has the gap"


def _refused_word(m):
    """G19.539 step 2: a refused order that names a command that does not exist is counted apart from other refusals."""
    return WAITS_ORDER if "command" in str(m.get("refused_why") or "").lower() else "refused, waits"


def _tries_word(led, row, mine):
    """G19.472: the idle line says "all tries used" only when the real tries (not the starts) are used."""
    jobs = _jobs_of(led, row, mine.get("reset_at", 0))
    reached = len(jobs) - _unused(jobs, row)         # G19.500: the jobs that DID work on the row are its real tries
    if max(reached, real_tries(led, row, mine, 0)) >= MAX_TRIES:
        return "all tries used"
    return "tries counted by starts, real tries fewer: starts again"


WAITS_RELEASE = re.compile(r"(?i)(left: |waits? )(for )?(the )?(next )?(public )?release|NOT verified until released")


def _waits_release(r):
    """G19.494 step 4: a row whose open step waits for the release is said apart from rows a job can work on."""
    text = f"{r.get('what') or ''} {r.get('state') or ''}"
    return "waits for the release" if WAITS_RELEASE.search(text) else "other"


BLOCKED_ON = ((re.compile(r"(?i)owner|inbox"), "blocked, said twice: waits for the owner (an inbox answer or the owner's words)"),
              (re.compile(r"(?i)release"), "blocked, said twice: waits for the public release"),
              (re.compile(r"(?i)proofs? (audit )?run|waits for run"), "blocked, said twice: waits for a green proofs run on main"))


def blocked_on(why):
    """G19.527: WHO a blocked row waits for, from the words of its last job; no model asked.
    2026-12-28 18:37: the alarm said "25 blocked, said twice". Eight waited for an owner answer, seven for the public
    release, four for one green proofs run: three different doors, and the line named none of them."""
    return next((word for rx, word in BLOCKED_ON if rx.search(why or "")), WAITS_BLOCKED)


def _said_word(k, mine):
    """The reason the rule wrote down, with the door a blocked row waits for (G19.527)."""
    return blocked_on(mine.get("blocked_why")) if k == WAITS_BLOCKED else k


# G19.556: the doors a row with every try used may wait behind; its own readers open them, never a moved main
HELD_FOR = ((re.compile(r"(?i)owner|inbox"), "every try used: waits for the owner"),
            (re.compile(r"(?i)release"), "every try used: waits for the public release"),
            (re.compile(r"(?i)records? count|\b\d+ records\b"), "every try used: waits for a records count"))
OUTSIDE_DOORS = tuple(w for _, w in BLOCKED_ON + HELD_FOR) + (
    "waits for the release", WAITS_MERGE, WAITS_MARK, WAITS_RUNNING, WAITS_GAP_GONE, "has a job")   # a merge or a job that stands has its own alarm
DATED = "the row waits for "                             # waits_date: the public release, or a day


def only_outside(c):
    """G19.527 step 3: True when every counted row waits for the owner, the release, a day, a merge or its own running
    job: no job can work on one."""
    return bool(c) and all(k in OUTSIDE_DOORS or k.startswith(DATED) for k in c)


def _door(said, r, m, now):
    """-> the day or release a row's own file names, else the reason the rule wrote down for it, else ''. A file that says
    `waits: release` is read before the tries: a finished row that waits is not one that failed (2026-12-30)."""
    word = waits_date(r, now) or said.get(r["row"])       # the file first: an old note hid it
    return _said_word(word, m) if word else ""


def _state_word(r, m, ctx):
    """-> why a row nobody wrote a reason for could not start, from what the keeper holds about it."""
    if m.get("closed"):
        return {"nopr": "closed: done with no PR", "done": "closed: already done"}.get(m.get("kind"), "closed: plan_flip")
    if m.get("tries", 0) >= MAX_TRIES:
        return _tries_word(ctx["led"], r["row"], m)
    if _live(ctx["led"], r["row"]) or (ctx["led"].get(m.get("job") or "") or {}).get("status") == "started":
        return "has a job"
    if ctx["now"] - m.get("refused", -REFUSED_AGAIN_S) < REFUSED_AGAIN_S:
        return _refused_word(m)
    return _waits_release(r)


ALARM_ROW = "G11.45-slots-unacted"      # the repair row of the empty-places alarm (keeper.write_unacted_row)
PLACE_ROW = "G11.45-places-low"         # the repair row of a day with few job places used (keeper.rule_place_day)


def without_alarm_row(rows):
    """2026-12-30: the alarm about empty places wrote itself down as an open row, counted that row as work nobody could
    start, and so kept itself alive: six paid jobs over a finished plan. Its own row is never the work it asks for. 2027-01-02: the
    daily count of used places did the same, and its row, every try used, rang the alarm over two repairs already sent."""
    return [r for r in rows if r["row"] not in (ALARM_ROW, PLACE_ROW)]


def idle_reasons(p, st, ctx):
    """G15.20: why the open rows could not start, in counts, for the SLOTS IDLE line.
    G17.87 (2026-12-23): the line said "51 other" of 80 open rows. Most were rows whose job was DONE and whose pull
    request waited in the merge train behind a red main; the rest waited for a change in their own text. "Other" sent
    Zero to look for a fault in the slot keeper when the queue to look at was the merge train. The rule that passes a
    row over writes down why (st["slot_waits"]); this line repeats it: no second reading of GitHub, no second opinion."""
    c, marked = {}, []
    said = st.get("slot_waits") or {}
    for r in without_alarm_row(startable(p.plan_rows())):
        m = (st.get("rows") or {}).get(r["row"]) or {}
        k = _reason_group(_door(said, r, m, ctx["now"]) or _state_word(r, m, ctx))
        c[k] = c.get(k, 0) + 1
        marked.append((r, k))
    st["idle_counts"] = c                                # G19.527 step 3: _idle reads the groups
    return ", ".join(f"{n} {k}" for k, n in sorted(c.items(), key=lambda x: -x[1])) + _open_note(marked)


def _open_note(marked):
    """G19.515 step 4: the idle line says how many waiting rows mark steps open in their file, so a reader sees the cause."""
    n = sum(1 for r, k in marked if r.get("open") and k != "has a job")
    return f"; {n} of the waiting rows mark steps open in their file" if n else ""


def outside_stops(led, row, cfg=None):
    """G14.32: -> how many of the row's slot-fill jobs ended for an OUTSIDE cause (scorecard.judge: push refused, gate,
    usage limit, main red), not a failure of the model. Those never climb the effort ladder. Unreadable -> 0."""
    try:
        from . import scorecard
        cfg = cfg or scorecard.config()
        jobs = [t for t in led.values() if row in _row_ids_of_brief(t.get("brief"))]
        return sum(1 for t in jobs if scorecard.judge({"status": t.get("status"), "note": t.get("note"),
                                                       "evidence": t.get("evidence")}, cfg, {})[0]
                   == scorecard.HARNESS_STOP)
    except Exception:  # noqa: BLE001 - no verdict: every try counts as the model's (the old, safe climb)
        return 0


def row_mark(p, r):
    """-> a short hash of everything the plan says about a row: the same mark means nothing about the work changed."""
    import hashlib
    with_ = getattr(p, "plan_row_text", None)
    text = f"{r.get('what') or ''}\n{r.get('state') or ''}\n{(with_(r) or '') if with_ else ''}"
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def stuck_rows(p, st):
    """-> the open rows whose tries AND fresh look are used while their text stayed the same: a person or Zero must say
    what is missing, or close them. They are still tried once a day, never dropped."""
    mine = st.get("rows") or {}
    return [r["row"] for r in startable(p.plan_rows())
            if (mine.get(r["row"]) or {}).get("tries", 0) >= MAX_TRIES and not mine[r["row"]].get("closed")
            and mine[r["row"]].get("looked") == row_mark(p, r)]


def _why_passed_over(p, ctx, r, mine, live):
    """-> {row: reason} for a row the rule pass leaves out because a job or a named plan has it; the job is named (G19.161)."""
    busy = live or mine.get("closed") or _live(ctx["led"], r["row"])
    if not busy and owned_by_named_plan(ctx["led"], r.get("what")):
        return {r["row"]: WAITS_NAMED_PLAN}
    why = taken_now(p, ctx["led"], r["row"], mine.get("reset_at", 0)) if live or _live(ctx["led"], r["row"]) else ""
    return {r["row"]: why} if why.startswith(WAITS_RUNNING) else {}


def _reason_group(k):
    """One count for every running job, and one for every waiting merge, on the SLOTS IDLE line; the ids stay in slot_waits."""
    return next((w for w in (WAITS_RUNNING, WAITS_MERGE) if k.startswith(w)), k)


def waits_date(r, now):
    """-> why a row whose file says `waits: YYYY-MM-DD` is not started before that day (G19.501), else ''. No model asked."""
    import time
    day = r.get("waits") or ""
    if day == "release":   # ends when the release flow marks the row done: the row then leaves the open list
        return "the row waits for the public release: no job until it is done"
    try:
        until = time.mktime(time.strptime(day, "%Y-%m-%d"))
    except ValueError:
        return ""
    return f"the row waits for {day}: no job before then" if now < until else ""


WAITS_WORD = re.compile(r"(?i)\bwaits? (?:for |until )?(?:the )?(?:public )?(release|\d{4}-\d\d-\d\d)\b")


def waits_word(said):
    """G19.501: -> the word a row file gets (`release` or YYYY-MM-DD) from a job's blocked reason, else ''.
    `blocked: waits for the release` or `waits for 2027-01-04` becomes `waits: release` / `waits: 2027-01-04`, so
    waits_date keeps the next jobs off the row. No model asked."""
    m = WAITS_WORD.search(said or "")
    return m.group(1).lower() if m else ""


def waits_note(p, row, word, pend):
    """G19.501 step 2: write `waits: WORD` into the head of the row's file (read as origin/main has it), shipped with
    the other plan changes. -> True when the file now carries the word."""
    from .. import planrows
    repo = Path(getattr(p, "repo", "") or ".")
    f = getattr(p, "row_file", None)
    path = Path(f(row) if f else repo / planrows.FOLDER / f"{row}.md")
    t = pend.held.get(str(path))
    if t is None and not f:
        t = git_main_text(repo, path)
    if t is None:
        t = path.read_text(encoding="utf-8") if path.is_file() else None
    m = re.match(r"---\n(.*?)\n---\n", t or "", re.S)
    if not m:
        return False
    head = re.sub(r"^waits:.*\n?", "", m.group(1) + "\n", flags=re.M).rstrip("\n")
    new = f"---\n{head}\nwaits: {word}\n---\n" + t[m.end():]
    if new != t:
        pend.write(path, new, row)
    return True


def waits_mark(p, led, mine, row=""):
    """WAITS_MARK between the merge of a row's pull request and the keeper pass that judges it, else "".

    2026-12-27 17:45 and 18:06: the look for free places (which runs while the keeper rests, without the rule that marks
    rows) gave ten jobs to rows whose pull request was merged minutes before; the row file on main still said "open".
    Each job found nothing to do (G19.294: "verified done, the fix is on main"). `mine` is the keeper's record of the row:
    it names the row's last job until rule_plan_flip marks the row done, notes a part or frees it (job ""), so the wait
    ends with the next whole pass, never on time. `row` (G19.461): a job of several rows speaks row by row; a row it
    called blocked waits for no mark of the pull request its other row merged."""
    t = led.get(mine.get("job") or "") or {}
    judged = mine.get("closed") or mine.get("evidence_checked") or _epoch(t.get("at")) <= mine.get("reset_at", 0)
    n = 0 if judged else own_request(t, row)[0]
    return WAITS_MARK if n and pr_state(p, n) == "MERGED" else ""


WAITS_PARKED = "its earlier job's branch {branch} is parked (its own failed tests beat every model allowed now)"


def waits_parked(led, r, named=None):
    """G19.548 -> why a row cannot start: the branch or pull request its earlier job left is parked by strikes, else "".
    The job start refuses any brief that names a parked branch (tasks.Parked), and the brief of a GROUP names what
    every row's earlier job left. 2026-12-29 10:13: row G19.249's branch was parked since 27 December; the group
    G19.230 + G19.233 + G19.249 + G19.253 was refused whole, pass after pass, with places empty. The parked row waits
    alone, said by name; the other rows of the group start."""
    work = earlier_work(led, r["row"])
    if not work:
        return ""
    if named is None:
        from ..method import strikes
        named = strikes.named_in
    hits = named(" ".join(f"{w.get('branch') or ''} #{w.get('pr') or 0}" for w in work))
    return WAITS_PARKED.format(branch=hits[0]) if hits else ""


def _mark_already_done(rows, ids, now):
    """The job start answered AlreadyDone: every row of the brief is closed as done once more."""
    for i in ids:
        rows[i] = {**(rows.get(i) or {}), "closed": now, "kind": "done", "why": "already done",
                   "again_done": (rows.get(i) or {}).get("again_done", 0) + 1}


def _still_free(p, ctx, group, rows, waits):
    """-> the rows of `group` no job and no open pull request has NOW, not when the pass began (G18.113); the reason of
    every other row goes into `waits`."""
    free = []
    for r in group:
        mine = rows.get(r["row"]) or {}
        why_not = (waits_date(r, ctx["now"]) or taken_now(p, ctx["led"], r["row"], mine.get("reset_at", 0))
                   or waits_mark(p, ctx["led"], mine, r["row"]) or waits_parked(ctx["led"], r))
        if why_not:
            waits[r["row"]] = why_not
        else:
            free.append(r)
    return not_in_a_request(p, free, waits, again=True) if free else free


def _held_outside(p, r, mine, mark):
    """G19.556 -> why a used-up row is left to its own readers (the owner, the public release, a records count); ''
    when it names none of them, when its text changed since its job said so, or when a reader says the wait is over."""
    text = f"{r.get('what') or ''} {r.get('state') or ''}"
    if _waits_release(r) != "other" and not _release_over(p, text):
        return HELD_FOR[1][1]
    if mine.get("blocked_mark") != mark or _reason_over(p, r, mine):
        return ""
    return next((words for rx, words in HELD_FOR if rx.search(mine.get("blocked_why") or "")), "")


def _what_changed(p, r, mine, mark, head):
    """G19.556 -> what is new for a used-up row since its LAST try, in plain words; '' when nothing is known to be."""
    if head and mine.get("look_head") and head != mine["look_head"]:
        return "main moved"
    seen = mine.get("try_mark") or mine.get("looked")
    if seen != mark:
        return "the row's text changed" if seen else "its text at the last try was not recorded"
    # only a wait that was still open when the job named it: what was over by then is no news, and would free it for ever
    return _reason_over(p, r, mine) if mine.get("blocked_open") else ""


def _used_up_waits(p, ctx, r, mine):
    """True while a row with every try used is no ordinary row: for a day after its last try, and longer while main and
    the row are proven the same as at that try (G19.556). Main unreadable or not recorded: the look once a day stays."""
    if mine.get("tries", 0) >= MAX_TRIES and ctx["now"] - mine.get("at", 0) < AGAIN_AFTER_TRIES_S:
        return True
    if mine.get("tries", 0) < MAX_TRIES or not mine.get("look_head"):
        return False
    head = _main_head(p)
    return head == mine["look_head"] and not _what_changed(p, r, mine, row_mark(p, r), head)


def _fresh_looks(p, ctx, exhausted, rows, waits, want):
    """-> at most `want` rows that used every try and for which something changed since their last try (main, their
    text, or what they waited for), oldest last try first; each gets its tries back. One whose pull request waits or
    that has a job is left alone. Nothing changed: it keeps waiting, no try is burnt, and the reason says so."""
    out = []
    head = _main_head(p)
    for _at, r in sorted(exhausted, key=lambda x: x[0]):
        if len(out) >= want:
            break
        mine, mark = rows.get(r["row"]) or {}, row_mark(p, r)
        held = _held_outside(p, r, mine, mark)
        why = "" if held else _what_changed(p, r, mine, mark, head)
        if not why:
            waits[r["row"]] = held or _unchanged_words(mine, head)
            rows[r["row"]] = {**mine, "look_head": mine.get("look_head") or head}
        elif (back := _tries_back(mine, why, ctx["now"])) is None:
            waits[r["row"]] = MOVED_SPENT
        elif _still_free(p, ctx, [r], rows, waits):
            rows[r["row"]] = {**mine, **back, "reset_at": ctx["now"], "looked": mark, "again_why": why,
                              "again_at": ctx["now"],
                              "reset_why": f"a slot was idle and every try of this row was used: a fresh look, because {why}"}
            out.append(r)
    return out


MOVED_A_DAY = 3   # Zero 2026-12-29, not measured: main moves about every 20 minutes; without a bound a hopeless row gets
#                   four jobs per move for ever (G14.101: 22 resets, 93 jobs). One more try per move, three a day per row.
MOVED_SPENT = f"tried again {MOVED_A_DAY} times today after main moved; next look tomorrow or when its text changes"


def _tries_back(mine, why, now):
    """-> what a restart writes into the row. Main moved: ONE more try and the day's count; None when the day's three
    are spent. Anything else that changed (its text, what it waited for): every try back."""
    if why != "main moved":
        return {"tries": 0}
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    n = mine.get("moved_n", 0) if mine.get("moved_day") == day else 0
    return None if n >= MOVED_A_DAY else {"tries": MAX_TRIES - 1, "moved_n": n + 1, "moved_day": day}


def _main_head(p):
    """-> main's head on GitHub; "" when it cannot be read (never an error: a start must not be lost for it)."""
    ask = getattr(p, "main_head", None)
    with contextlib.suppress(Exception):
        return (ask() if ask else "") or ""
    return ""


def _unchanged_words(mine, head):
    tried = f"tried {mine.get('tries', MAX_TRIES)} times; "
    if not head:
        return tried + "main could not be read; next look when it can be, or a day after the last try"
    if not mine.get("look_head"):
        return tried + "main at the last try was not recorded; next look when main moves"
    return tried + "main has not changed since; next look when main moves"


def _seen_at_start(p, r, old, head):
    """G19.556: what EVERY try starts from, kept in the row's record: main's head and the row's text. An unreadable head
    keeps the older one. The head of the last RESTART is not enough: main moves during the four tries after it, and the
    row would get four more for a main that stood still since its last try."""
    return {"look_head": head or old.get("look_head") or "", "try_mark": row_mark(p, r)}


def _count_the_try(p, rows, group, tries, head, start):
    """Write-ahead: each row's try is counted BEFORE its start, so a pass cut off mid-start still counts it,
    with what the try starts from (_seen_at_start)."""
    for r in group:
        i = r["row"]
        old = rows.get(i) or {}
        rows[i] = {**old, **_seen_at_start(p, r, old, head), "tries": tries[i] + 1, **start}


def _again_lines(row, old, head):
    """G19.556 -> the journal line of a used-up row, written only once its job HAS started, in this pass or a later one.
    `fk queue retry` in between makes it that command's start: reset_at is then another time."""
    from . import keeper
    if not old.get("again_why") or old.get("again_at") != old.get("reset_at"):
        return []
    was, now = (old.get("look_head") or "not recorded")[:12], (head or "not read")[:12]
    return [keeper._act("slot_fill", "again-after-tries", f"row {row}: {old['again_why']}; main {was} -> {now}; started again")]


def _tell(p, text):
    wake = getattr(p, "wake_zero", None)
    if wake:
        with contextlib.suppress(Exception):
            wake(text)


RELEASE_PR = re.compile(r"(?:pull request|\bPR)\s*#?(\d{2,6})\b|#(\d{2,6})\b", re.I)
RELEASE_ROW = re.compile(r"(?<![\w.])([A-Z]{1,3}\d+(?:\.\d+[a-z]?)+)(?![\w.])")
RELEASE_INBOX = re.compile(r"\binbox(?:\s+item)?\s*#?(\d{1,6})\b", re.I)
RELEASE_RUN = re.compile(r"\brun\s*#?(\d{9,13})\b", re.I)
RELEASE_VERSION = re.compile(r"\b(?:release|version)\s+v?(\d+\.\d+\.\d+)\b|\bv(\d+\.\d+\.\d+)\b", re.I)
RELEASE_COMMIT = re.compile(r"\b(?:commit|fixed in)\s+([0-9a-f]{7,40})\b", re.I)
BLOCK_KEYS = ("blocked_job", "blocked_mark", "blocked_why", "blocked_n", "blocked_at", "blocked_open")


def _run_or_commit_over(p, why):
    """-> "run N is green", "commit H is on main" or an answered inbox item for the first one the reason names that is so; '' otherwise."""
    ask = getattr(p, "run_state", None)
    green = [n for n in (RELEASE_RUN.findall(why) if ask else ()) if ask(n) == "success"]
    if green:
        return f"run {green[0]} is green"
    on = [h for h in RELEASE_COMMIT.findall(why) if p.on_main(commit=h) == "yes"]
    return f"commit {on[0]} is on main" if on else _inbox_over(p, why)


def _inbox_over(p, why):
    """G19.231 (8): "inbox 649" in a reason ends when the owner approved or closed that item."""
    ask = getattr(p, "inbox_answered", None)
    return next((f"inbox item {n} is answered" for n in (RELEASE_INBOX.findall(why) if ask else ()) if ask(n)), "")


def _pr_over(p, why):
    """-> "pull request N is merged/closed" for the first one the reason names that is over; '' otherwise."""
    states = ((n, pr_state(p, n)) for n in (int(a or b) for a, b in RELEASE_PR.findall(why)))
    return next((f"pull request {n} is {st.lower()}" for n, st in states if st in ("MERGED", "CLOSED")), "")


def _release_over(p, why):
    """G19.553 (1): "release 0.12.4" in a reason ends when GitHub shows it published. One list a pass, never one ask a row."""
    ask = getattr(p, "published_releases", None)
    named = [a or b for a, b in RELEASE_VERSION.findall(why)] if ask else []
    if not named:
        return ""
    have = _once(("published_releases",), lambda: {str(t).lstrip("v") for t in (ask() or ())})
    return next((f"release {v} is published" for v in named if v in have), "")


def released(p, row, why):
    """-> what the blocked reason names that is over now: a merged pull request, or a row the plan no longer calls open.
    '' while it is still there, and when the reason names nothing a program can read. A look, never a job."""
    over = _pr_over(p, why) or _release_over(p, why) or _run_or_commit_over(p, why)
    if over:
        return over
    named = [i for i in RELEASE_ROW.findall(why) if i != row]
    if not named:
        return ""
    states = _once(("plan_states",), lambda: {x["row"]: x["state"] for x in p.plan_rows()})   # one read a pass
    over = [i for i in named if states.get(i, "DONE") in ("DONE", "DROPPED")]   # a done row leaves the open rows' folder
    return f"row {over[0]} is done" if over else ""


def _reason_over(p, r, mine):
    """-> what the row's blocked reason names that is over now; ''. The one reader for _look_again and a used-up row."""
    why = mine.get("blocked_why") or ""
    # G19.553 (2): a release is read always; a reason over at the block (a merged request) frees the row only when it was open then
    over = released(p, r["row"], why) if mine.get("blocked_open") else _release_over(p, why)
    return over


def _look_again(p, r, mine, now):
    """-> why a row its job called blocked gets a job again while its text is the same; '' while it waits.
    2026-12-27: eight rows had waited up to five days for "a change in the row's text". The only reader of that
    sentence was Zero, among 100 to 1,000 notes a day, and Zero acknowledged it. Four of the reasons had come true
    by themselves (a run turned green, a pull request merged, a release check passed). A wait that only a person
    can end is a stop. So: the first blocked answer gets one second job that checks the reason; what the reason
    names (a pull request, a row) is read by this program every pass; and the row is looked at again once a day."""
    last = max(mine.get("blocked_at", 0), mine.get("at", 0))
    if mine.get("blocked_n", 1) < 2 and mine.get("at", 0) < mine.get("blocked_at", 0):
        return "one job called it blocked: a second job checks that reason"
    got = _run_log(p, r["row"], mine)
    if got:
        return f"the kept logs of the run it names are in {got}"
    over = _reason_over(p, r, mine)
    if over:
        return f"{over}: what the row waited for is over"
    return "a day passed: the reason is checked again" if now - last >= AGAIN_AFTER_TRIES_S else ""


def _run_log(p, row, mine):
    """G19.555 -> the folder with the kept logs of the GitHub run the blocked reason names, fetched by the keeper; ''
    when it names none or GitHub gave none. Asked once for a blocked answer, never a download a round; the row is
    free until a newer job answers."""
    from . import runlogs
    run, ask = runlogs.named(mine.get("blocked_why") or ""), getattr(p, "run_log", None)
    if not run or not ask:
        return ""
    if mine.get("run_log_job") != mine.get("blocked_job"):
        mine.update(run_log_job=mine.get("blocked_job"), run_log=ask(run) or "")
        if mine["run_log"]:
            runlogs.give(row, run, mine["run_log"])
    return mine.get("run_log") or ""


def _forget_block(rows, r, ended, live):
    """The newest job of the row ended and did not call it blocked: the count of blocked answers starts again."""
    mine = rows.get(r["row"]) or {}
    if ended and not live and mine.get("blocked_job") not in (None, ended[0]):
        rows[r["row"]] = {k: v for k, v in mine.items() if k not in BLOCK_KEYS}


def _blocked(p, r, rows, ended, why, now=0):
    """True while the row waits for what its last job named.
    2026-12-22: row G17.55 waits for a command only the owner types. Four jobs in two hours got it, three
    answered "blocked: owner" again and one filed the same inbox item twice. The job said what blocks the row:
    a new job is paid to say it again. So a blocked row is never given out round after round.
    2026-12-27: but it is never left to one reader either (`_look_again`): one second job, the release the reason
    names, once a day. Zero hears of it when two jobs in a row agree, with what frees the row now."""
    mine, mark = rows.get(r["row"]) or {}, row_mark(p, r)
    if mine.get("blocked_job") != ended[0]:
        n = (mine.get("blocked_n", 1) if mine.get("blocked_mark") == mark else 0) + 1
        mine = rows[r["row"]] = {**mine, "blocked_job": ended[0], "blocked_mark": mark, "blocked_why": why,
                                 "blocked_n": n, "blocked_at": now, "blocked_open": not released(p, r["row"], why)}
        if n == 2:
            _tell(p, f"slot_fill: row {r['row']}: two jobs in a row call it blocked, the last {ended[0]}: {why}. "
                     "The keeper looks again once a day, and at once when the pull request or row the reason names "
                     f"is merged or done. To free it now: `fk queue retry {r['row']} --why WORDS`, or write into "
                     "the row what unblocks it.")
    if mine.get("blocked_mark") == mark and not _look_again(p, r, mine, now):
        return True
    if mine.get("job") == ended[0]:
        rows[r["row"]] = {**mine, "job": ""}         # the row changed: it starts as a new try, never as "verify it is on main"
    return False


def _ended_for(ended, row):
    """-> `ended`, or None when that job never reached the row: it gave no answer for it (G19.494)."""
    from . import batchrows
    if not ended or gave_answer(ended[1], row):
        return ended
    said = batchrows.whole(ended[1].get("note") or "")
    word, detail = said.get(row, ("", ""))
    return None if ended[1].get("status") == "done" or (word and not batchrows.reached(word, detail)) else ended


def _last_job_says(p, led, r, rows, live, done_no_pr, ended, now=0):
    """-> (why the row waits for a change in its text or "", done_no_pr): the last job already gave the answer a new job
    would be paid for."""
    ended = _ended_for(ended, r["row"])
    why = "" if live else said_blocked(ended, r["row"])
    if why:                                          # it ended with no PR because it was blocked, not because main has the work
        return (WAITS_BLOCKED if _blocked(p, r, rows, ended, why, now) else ""), False
    _forget_block(rows, r, ended, live)
    mine = rows.get(r["row"]) or {}
    checked = mine.get("verify") and not mine.get("verify_pending")
    if done_no_pr and checked and not live and _answered(p, led, r, rows, ended, now):
        return WAITS_ANSWERED, done_no_pr
    return "", done_no_pr


def _unmerged_request(p, led, row):
    """True when a job of `row` named a pull request that is not merged: "nothing left to do" was said about that
    request, not about main. Open: the row waits for the merge (taken_now). Closed: the row is work again."""
    n = next((n for n in (pr_of_row(t, row) for t in jobs_of_row(led, row)) if n), 0)
    return bool(n) and pr_state(p, n) != "MERGED"


def _once_more(p, rows, r):
    """True once for a row as it reads now: its job said nothing is left and the row file marks steps open. The row gets
    one more job, with those steps in its order. The same answer again waits as before (2026-12-24: five paid jobs for
    one answer), so never job after job.
    G19.515, 2026-12-28 13:39: 4 of 8 places stood free while 12 rows waited on "nothing left to do"; seven of them
    listed OPEN steps (code or tests, not the release)."""
    mine, mark = rows.get(r["row"]) or {}, row_mark(p, r)
    if not r.get("open") or mine.get("open_mark") == mark:
        return False
    rows[r["row"]] = {**mine, "open_mark": mark}
    return True


def _answered(p, led, r, rows, ended, now=0):
    """True when the verify job of this row ended with nothing to do and the row says the same as then: the next job would
    be paid for the same answer (2026-12-24: five times in a row for one row). Zero is told once: close the row, or
    write into it what is missing. Changed text is new work. A job that says the row is still open answered nothing."""
    from . import batchrows
    said = batchrows.whole(ended[1].get("note") or "").get(r["row"], ("", ""))[0] if ended else "open"
    if said in ("open", "partly") or _unmerged_request(p, led, r["row"]) or _once_more(p, rows, r):
        return False
    mine, mark = rows.get(r["row"]) or {}, row_mark(p, r)
    if mine.get("answered_job") != ended[0]:
        mine = rows[r["row"]] = {**mine, "answered_job": ended[0], "answered_mark": mark, "answered_at": now}
    # G19.232: never left to a reader. A proof on main closes the row (rule plan_flip); without one the row gets
    # one job a day, with the verify sentence in its order. No note to Zero is the release.
    return mine.get("answered_mark") == mark and now - mine.get("answered_at", now) < AGAIN_AFTER_TRIES_S


def _due(ready, waits, now):
    """-> the rows of `ready` whose own file names no later day and no release; the reason of the others goes into
    `waits`. 2026-12-30: the status line said "starts row G19.132 next" at every pass while that row waits for
    31 December; only the last look before the start knew it, so the alarm for empty places rang for nothing."""
    late = {r["row"]: why for r in ready if (why := waits_date(r, now))}
    waits.update(late)
    return [r for r in ready if r["row"] not in late]


def _gaps_still_there(p, ready, waits):
    """-> `ready` without the gap rows whose gap is gone. The look is a program and costs a second, a job costs money.
    2026-12-24: a gap repaired at 12:57 was looked at once a day, so its row stayed open and six paid jobs, one every
    five minutes, each answered "already fixed"."""
    ask = getattr(p, "gaps_gone", None)
    ids = [r["row"] for r in ready if GAP_ROW_ID.match(r["row"])]
    if not ask or not ids:
        return ready
    gone = set()
    with contextlib.suppress(Exception):             # the look failed: the rows stay, as before
        gone = set(ask(ids))
    waits.update({i: WAITS_GAP_GONE for i in gone})
    return [r for r in ready if r["row"] not in gone]


def _still_open(rows, waits):
    """-> how many of the open rows are work: a gap that is gone is none."""
    return sum(waits.get(r["row"]) != WAITS_GAP_GONE for r in rows)


HELD_FOR_QUEUE = "the plan waits: a queued brief has not been tried yet and the queue goes first"
HELD_FOR_QUEUE_START = "the plan waits: a queued brief took a place in this pass; the look after it fills the rest"


def rule_slot_fill(p, cfg, st, ctx):
    from . import keeper
    if any(f"queue:{i['brief']}" not in st["queue"] and f"queue:{i['brief']}" not in st["done"]
           for i in norm_queue(p.queue(cfg.get("queue_file", QUEUE_REL)))):
        st["slots_next"] = HELD_FOR_QUEUE            # G19.456 2b: a hold says its reason in the status line, never silence
        return []                                    # the queue goes first (rule queue_start)
    if any(a.get("rule") == "queue_start" and a.get("ok") for a in ctx["actions"]):
        st["slots_next"] = HELD_FOR_QUEUE_START
        return []                                    # the queue start of this pass took a slot; the next pass fills the rest
    alarm = _plan_alarm(p, st, ctx)
    ok, why = p.admit(ctx["led"], None)
    st["slots_next"] = next_words(ok, why, [], 0) if not ok else st.get("slots_next", "")
    if not ok:
        _idle_over(st, ctx)                          # a full pool is working: the next empty period is a new one
        return []
    rows = st.setdefault("rows", {})
    out = []
    per_job = max(1, int(cfg.get("rows_per_job", ROWS_PER_JOB)))
    ready, exhausted = [], []
    waits = st["slot_waits"] = {}                    # row -> why this pass left it: the idle line reads it (idle_reasons)
    open_rows_now = not_in_a_request(p, startable(p.plan_rows()), waits)
    github_unread_said(st, waits)
    for r in open_rows_now:
        mine = rows.get(r["row"]) or {}
        live, ltries, done_no_pr, ended = ledger_look(ctx["led"], r["row"], mine.get("reset_at", 0), mine.get("job") or "")
        tries = real_tries(ctx["led"], r["row"], mine, ltries, lambda n: pr_state(p, n) == "MERGED")
        if tries != mine.get("tries", 0):
            mine = rows[r["row"]] = {**mine, "tries": tries, "at": mine.get("at") or ctx["now"]}   # the ledger remembers
                                                     # starts the keeper state lost, and starts that used no try
        waits_for, done_no_pr = _last_job_says(p, ctx["led"], r, rows, live, done_no_pr, ended, ctx["now"])
        mine = rows.get(r["row"]) or {}
        if waits_for:
            waits[r["row"]] = waits_for
            continue
        if mine.get("closed") and ctx["now"] - mine["closed"] >= mine.get("closed_for", CLOSED_RECHECK_S):
            mine = rows[r["row"]] = recheck_closed(mine, ctx["now"])   # G15.20: the plan says open: the keeper's word loses
        if done_no_pr and not mine.get("closed") and not mine.get("verify"):
            rows[r["row"]] = {**mine, "closed": ctx["now"], "kind": "nopr", "why": "job done with no PR: already on main (ledger)"}
            continue
        if _used_up_waits(p, ctx, r, mine):
            if not (live or mine.get("closed") or _live(ctx["led"], r["row"])):
                exhausted.append((mine.get("at", 0), r))
            continue                                 # every try used: looked at again when something changed (_fresh_looks)
        if (live or mine.get("closed") or _live(ctx["led"], r["row"])
                or owned_by_named_plan(ctx["led"], r.get("what"))
                or ctx["now"] - mine.get("refused", -REFUSED_AGAIN_S) < REFUSED_AGAIN_S):
            waits.update(_why_passed_over(p, ctx, r, mine, live))
            continue
        job = mine.get("job")
        jt = ctx["led"].get(job) or {} if job else {}
        n, plain_done = own_request(jt, r["row"])     # G19.461: what the job said about THIS row, not about its others
        if jt.get("status") == "started" or (n and pr_waits(p, n)):
            if jt.get("status") == "done":
                waits[r["row"]] = _request_word(p, n)
            continue                                 # running, or its PR waits for the merge (rule plan_flip)
        if plain_done and not mine.get("verify"):
            rows[r["row"]] = {**mine, "closed": ctx["now"], "kind": "nopr", "why": "job done with no PR: already on main"}
            continue                                 # never restarted: the start would be refused as AlreadyDone
        hits = []
        if not mine.get("verified") and getattr(p, "row_hits", None):
            hits = p.row_hits(r["row"])              # W8: main's history already names this row: verify, never build
        if hits:
            mine = rows[r["row"]] = {**mine, "hits": hits}
        ready.append(r)
    listed = false_row_ids()
    ready.sort(key=lambda r: r["row"] not in listed)   # G17.34: rows whose words are out of date (fk roadmap rows) go first, order kept
    free =getattr(p, "free_slots", None)
    n_free = free(ctx["led"]) if free else 1
    if not ready and exhausted and cfg.get("idle_takes_used_rows", True):
        # 2026-12-15: slots sat idle 17:55-22:00 with 56 open rows, 33 of them "all tries used" and waiting a whole day.
        # An idle slot does no work at all; a fresh look at the oldest such rows (tries given back, brief says read the
        # earlier reports) does. Proof, not time: the pool has a free slot and nothing else can start.
        # Only when something changed since the row's last try (main, its text): the old loop gave G14.101 its tries back
        # 22 times (93 jobs, 2026-12-14..20) and nothing had changed in between.
        ready += _fresh_looks(p, ctx, exhausted, rows, waits, max(1, n_free) * per_job)
    ready = _gaps_still_there(p, _due(ready, waits, ctx["now"]), waits)
    _note_held(st, ready)
    st["slots_next"] = next_words(True, "", ready, _still_open(open_rows_now, waits))   # G12.3: the hook shows it every turn
    if ready and n_free > 1:                         # owner 2026-12-14: few rows are split over every free slot,
        per_job = max(1, min(per_job, len(ready) // n_free))   # one row per slot while rows last: a refused brief must not leave a slot idle
    with_ = getattr(p, "plan_row_text", None)
    ok_opus = _opus_for(p, ready)
    picked = {}
    for r in ready:                                  # triage each row once; one job holds rows of one model only
        picked[r["row"]] = triage(r, (with_(r) or "") if with_ else r.get("what", ""),
                                  (rows.get(r["row"]) or {}).get("tries", 0), ok_opus,
                                  outside=outside_stops(ctx["led"], r["row"]))
        if (rows.get(r["row"]) or {}).get("hits"):
            picked[r["row"]] = ("haiku", "low", "W8: merged commits on main already name this row, so a short verify job")
        elif r["row"] in listed:
            picked[r["row"]] = ("haiku", "low", "G17.34: the row names a pull request or job as unfinished that is over: a short verify job")
    # one job holds rows of ONE model and ONE repository: a Gorilla.Opencode row batched behind a Fieldkit head ran in
    # the Fieldkit tree and was left open as "not checked out here" (2026-12-15, G14.101)
    key_of = lambda r: (*picked[r["row"]][:2], r.get("repo") or "")   # noqa: E731
    order = list(dict.fromkeys(key_of(r) for r in ready))
    groups = [g for k in order for g in group_rows([r for r in ready if key_of(r) == k], per_job)]
    groups, no_e2e = e2e_split(groups, lambda r: brief_text(r, (with_(r) or "") if with_ else ""))
    if no_e2e:                                       # G15.2: said once; the rows wait for an `E2E: JOB` line in their own text
        for i in no_e2e:
            rows[i] = {**(rows.get(i) or {}), "refused": ctx["now"]}
        if not st.get("no_e2e_said") == sorted(no_e2e):
            st["no_e2e_said"] = sorted(no_e2e)
            out.append(keeper._act("slot_fill", "no_e2e", f"rows {', '.join(no_e2e)} port a feature to an OS but have no "
                                   "`E2E: JOB` line in the plan row: skipped, the other rows start", False))
    if groups:                                       # the rows were chosen on the ledger the pass began with, and the
        with contextlib.suppress(Exception):         # rules before this one may have taken minutes: read it again
            ctx["led"] = p.ledger()
    queue = list(groups)
    while queue:
        chosen = queue.pop(0)
        if out and not p.admit(ctx["led"], None)[0]:
            break                                    # every free slot is filled: the six-slot cap and the heat gate stay in admit
        group = _still_free(p, ctx, chosen, rows, waits)
        if not group:
            continue
        parts = [brief_text(r, (with_(r) or "") if with_ else "") for r in group]
        ids = [r["row"] for r in group]
        head = group[0]
        name = f"row-{'-'.join(ids)}.md"
        text = parts[0] if len(parts) == 1 else (BATCH_HEAD.format(rows=", ".join(ids), first=ids[0], second=ids[1]) + "\n\n---\n\n".join(parts))
        tries = {i: (rows.get(i) or {}).get("tries", 0) for i in ids}
        extra = sum((rows.get(i) or {}).get("again_done", 0) for i in ids)
        if tries[head["row"]] or extra:              # a retry is a new brief, never refused as the same one already done
            text += f"\n\n## Try {tries[head['row']] + extra + 1}\n\nAn earlier job left these rows open. Read its report first, then finish what it did not.\n"
        hit_ids = [i for i in ids if (rows.get(i) or {}).get("hits")]
        if hit_ids:
            text += VERIFY_HITS_TEXT.format(rows=", ".join(hit_ids), hits="; ".join(
                f"{i}: {' '.join(rows[i]['hits'])}" for i in hit_ids))
        pend = [i for i in ids if (rows.get(i) or {}).get("verify_pending")]
        if pend:
            text += VERIFY_TEXT.format(rows=", ".join(pend))
        reset = [i for i in ids if (rows.get(i) or {}).get("reset_at")]
        if reset:                                    # `fk queue retry`: a new brief, never refused as already done
            last = max((rows.get(i) or {}).get("reset_at", 0) for i in reset)
            text += (f"\n\n## Started again by `fk queue retry` ({_stamp_of(last)})\n\n"
                     f"{(rows.get(reset[0]) or {}).get('reset_why', '')}. Read the earlier reports first, then finish the rows.\n")
        more, open_prs = continue_text(p, ctx["led"], ids)
        text += more + second_look_text(ctx["led"], ids)   # the pull request and the review an earlier job left, by name
        bp = p.write_brief(name, text)
        key = f"row:{'+'.join(ids)}:{tries[head['row']] + 1}"
        title = row_title(head) if len(group) == 1 else f"Rows {', '.join(ids)} of the master plan, one PR each"
        again = {"again": f"try {tries[head['row']] + 1}: an earlier job left row(s) {', '.join(ids)} open"} if tries[head["row"]] else {}
        if open_prs:
            again = {"again": (again.get("again") or "an earlier job left work open")
                     + f"; continue pull request {', '.join(map(str, open_prs))}, do not open a second one"}
        if reset and not again:
            again = {"again": f"fk queue retry: {(rows.get(reset[0]) or {}).get('reset_why', 'tries given back')}"[:200]}
        model, effort, why_model = picked[head["row"]]
        again.update(agent="claude", model=model, thinking=effort, pin=True)   # the triage decides: no default effort
        if model == "opus":
            again["allow_expensive"] = True          # chosen under the owner's `models allow` (opus_allowed)
        text += f"\n\n## Model\n\n{model}, effort {effort}: {why_model}\n"
        text = mend_brief(text, head["row"], short_what(head["what"]))
        bp = p.write_brief(name, text)
        where = repo_cwd(head["repo"])
        if where:
            again["cwd"] = where                     # the job works in the row's own repository
        main_now = _main_head(p)                     # read before the start: a move during it counts as a change, never as none
        before = {i: rows.get(i) for i in ids}
        _count_the_try(p, rows, group, tries, main_now, {"at": ctx["now"], "starting": key})
        keeper.persist(st)                           # mid-start never starts this row again on the next pass
        a = keeper._start(p, "slot_fill", key, bp, f"free slot: started row {', '.join(ids)} ({head['repo']})", ctx, title=title,
                          **again)                   # a retry names why, so the finished first job does not refuse it
        if not a["ok"] and "BriefRefused" in a["what"]:      # G12.3: the newer lint refused it: a fresh brief, same rows, once
            bp = p.write_brief(name, mend_brief(text, head["row"], short_what(head["what"])))
            a = keeper._start(p, "slot_fill", key, bp, f"free slot: started row {', '.join(ids)} ({head['repo']}, brief regenerated)",
                              ctx, title=title, **again)
        if not a["ok"]:
            for i in ids:                            # not started: the try was not used
                if before[i] is None:
                    rows.pop(i, None)
                else:
                    rows[i] = before[i]
        if a["ok"]:
            rec = [k for k in (ctx.get("own") or {}) if (ctx["own"][k] or {}).get("key") == key]
            for i in ids:
                old = rows.get(i) or {}
                out += _again_lines(i, before[i] or {}, main_now)
                rows[i] = {"job": rec[-1] if rec else "", "tries": tries[i] + 1, "at": ctx["now"],
                           **{k: old[k] for k in ("verify", "again_done", "reset_at", "look_head", "try_mark", "moved_n", "moved_day", "looked", "open_mark", *BLOCK_KEYS)
                              if old.get(k)},
                           **({"verified": ctx["now"]} if old.get("hits") else {})}   # one verify, then a worker
            keeper.persist(st)
            _idle_over(st, ctx)
            out.append(a)
            keeper.after_start(p, ctx)               # P59: the next free slot is filled in this same pass
            continue
        if ends_pass(a["what"]):
            return out + [a]                         # the computer's state, not the row's: no row is marked, the next pass tries again
        if "AlreadyDone" in a["what"]:
            _mark_already_done(rows, ids, ctx["now"])
            out.append(a)
            continue                                 # a done row never holds the free slot from the next rows
        if len(group) > 1:                           # G19.548 step 4: any refusal of a GROUP is asked again row by row,
            queue[:0] = [[r] for r in group]         # so the one row the start refuses never holds the others
            continue
        for i in ids:
            rows[i] = {**(rows.get(i) or {}), "refused": ctx["now"], "refused_why": " ".join(a["what"].split())}   # the other rows get the slot in this same tick
        out.append(a)
        note = getattr(p, "finding", None)           # keeper item 1: a refused brief is a findings row, never a stop
        if note:
            with contextlib.suppress(Exception):
                note(f"keeper slot_fill: brief for {', '.join(ids)} refused: {a['what'][:160]}")
        continue
    return out or alarm or _idle(p, st, ctx, cfg)


def _plan_alarm(p, st, ctx):
    """P59: a moved or unreadable master plan wakes Zero ONCE per problem (named with the path), never silently starves."""
    from . import keeper
    check = getattr(p, "plan_problem", None)
    why = check() if check else ""
    if not why:
        st.pop("plan_alarm", None)
        return []
    if st.get("plan_alarm") == why:
        return []
    msg = f"PLAN NOT READABLE (keeper slot_fill): {why}. No row can be started until it is fixed: `fieldkit zero anchor`."
    try:
        wake = getattr(p, "wake_zero", None)
        if wake:
            wake(msg)
        st["plan_alarm"] = why
        return [keeper._act("slot_fill", "plan", f"woke Zero: {msg[:140]}")]
    except Exception as e:  # noqa: BLE001
        return [keeper._act("slot_fill", "plan", f"plan alarm NOT sent ({e}); tried again next tick"[:200], False)]


def _idle_over(st, ctx):
    """The pool works again: the idle period ends and its alarm closes on the ladder (a cause gone closes it)."""
    if st.pop("slots_idle", None) is None:
        return
    try:
        from ..github import alarmladder
        alarmladder.cleared("slots-idle", ctx["now"])
    except Exception:  # noqa: BLE001 - a diary that fails never stops a start
        pass


def _idle_ladder(msg, now):
    """G19.246: the note repeats, so its next step runs with it: the alarm ladder (voice and owner inbox, at most once an
    hour, alarmladder.yaml) climbs while the same idle period stands. Never costs the pass."""
    try:
        from ..github import alarmladder
        from ..watchdog import speak
        from ..github import alarmscreen
        alarmladder.tick({"slots-idle": msg[:200]}, now, speak, alarmladder.owner_item, show=alarmscreen.show_alarm)
    except Exception:  # noqa: BLE001 - the note to Zero already went out
        pass


def full_machine_note(read=None):
    """G19.518 step 4: a free place that starts nothing may be a full processor: say it, with the live number. "" when it has room."""
    try:
        from . import routing
        why = routing.held_to_one(*(read() if read else (routing.MACHINE(), routing.load()["parallel"])))
    except Exception:  # noqa: BLE001 - no reading: no claim
        return ""
    return f" The computer is full now ({why}): no new job starts beside a running one." if "processor" in why else ""


def _idle_repeats(p, st, ctx, msg):
    """W54: -> (reason, how often this reason was said, msg with the count when it repeats)."""
    why = idle_reasons(p, st, ctx) or "queue is empty"
    again = st.get("slots_idle_n", 0) + 1 if st.get("slots_idle_why") == why else 1
    return why, again, msg + (f" Said {again} times with the same reason." if again > 1 else "")


def _quiet(p, st, ctx, every):
    """No idle note: one was sent less than `every` seconds ago, or (G19.527 step 3) nothing a job could work on is open."""
    last = st.get("slots_idle")
    return bool(last and ctx["now"] - last < every) or _only_outside_now(p, st, ctx)


def _only_outside_now(p, st, ctx):
    """G19.527 step 3: no alarm when every open row waits for the owner, the release or a proofs run; said once in the state."""
    st["slots_idle_outside"] = idle_reasons(p, st, ctx)
    return only_outside(st["idle_counts"]) or plan_finished(p.plan_rows())


def plan_finished(rows):
    """Rows were read and each is done, dropped or parked: there is nothing to start (2026-12-30: 0 rows left, the alarm came every hour).
    No row at all is not a finished plan: it may be one that could not be read."""
    return bool(rows) and all(r["state"] in FINISHED for r in rows)


def _idle(p, st, ctx, cfg=None):
    """A free slot and nothing to start: Zero hears it, and again every rewake_min while the pool stays empty
    (P112: a single note Zero missed left the pool empty for 6 h with 79 open rows). A note that failed is retried."""
    from . import keeper
    every = float(((cfg or {}).get("rules", {}).get("slot_fill") or {}).get("rewake_min", REWAKE_MIN)) * 60
    if _quiet(p, st, ctx, every):
        return []
    allrows = p.plan_rows()
    rows, blank = len(startable(allrows)), [r["row"] for r in undefined(allrows)]
    msg = (f"SLOTS IDLE (keeper): a job slot is free, {rows} plan row(s) are open and nothing could be started "
           f"({idle_reasons(p, st, ctx) or 'queue is empty'}): fill the slots (`fk queue`)."
           + full_machine_note()
           + (f" {len(blank)} open row(s) have no definition and are never started: {', '.join(blank[:12])}." if blank else ""))
    stuck = stuck_rows(p, st)
    if stuck:
        msg += (f" {len(stuck)} row(s) used every try and nothing in their text changed: write what is missing in the row, "
                f"or close it: {', '.join(stuck[:12])}.")
    why, again, msg = _idle_repeats(p, st, ctx, msg)
    wake = getattr(p, "wake_zero", None)
    try:
        if wake:
            wake(msg)
        st["slots_idle_why"], st["slots_idle_n"] = why, again
        st["slots_idle"] = ctx["now"]
        _idle_ladder(msg, ctx["now"])
        return [keeper._act("slot_fill", "idle", f"woke Zero: {msg[:120]}")]
    except Exception as e:  # noqa: BLE001
        return [keeper._act("slot_fill", "idle", f"note to Zero NOT sent ({e}); tried again next tick"[:200], False)]


NOT_DONE = re.compile(r"\b(not done|not started|no bounded|open|left|waits?|PARTLY|slice)\b", re.I)
DONE_WORDS = re.compile(r"\b(merged|already on main|DONE|done)\b")


def row_done_in_note(note, row, mates):
    """A batch job reports several rows in one note: True only when the part about this row says it is done."""
    said = re.search(rf"ROWS:.*?(?<![\w.]){re.escape(row)}=(\w+)", note)
    if said:                                       # the batch brief asks for `ROWS: G1.1=done G1.2=open`
        return said.group(1).lower() == "done"
    ids = "|".join(re.escape(r) for r in mates)
    parts = re.split(rf"(?<![\w.])(?=(?:{ids})(?![\w.]))", note)
    mine = " ".join(x for x in parts if re.match(rf"{re.escape(row)}(?![\w.])", x))
    return bool(mine) and bool(DONE_WORDS.search(mine)) and not NOT_DONE.search(mine)


def names_row(text, row):
    """G15.19: True only when `text` (PR title, body, branch, commit messages) holds the row id as a whole word."""
    return bool(re.search(rf"(?<![\w.]){re.escape(row)}(?![\w]|\.\w)", text or ""))


EVIDENCE = re.compile(r"(/pull/\d+|\bPR\s*#?\d+|\bmerge(?:d)?\b[^.\n]{0,20}\b[0-9a-f]{7,40}\b|\b[0-9a-f]{7,40}\b"
                      r"|[\w./-]+\.(?:py|yml|yaml|md|rs|json)\b[^.\n]{0,60}\btests?\b|\btests?/[\w./-]+)", re.I)
NO_EVIDENCE_S = 24 * 3600    # G15.2: a row a job calls done with no evidence is skipped this long, Zero told once


def done_evidence(note, row, mates):
    """G15.2: -> the evidence text when the job note says `ROWS: row=done` AND names evidence (merge commit, PR link, or
    file + test); else ''. Bare "done" proves nothing."""
    if not row_done_in_note(note or "", row, mates):
        return ""
    # drop only the `ROWS:` word and its `row=state` pairs: evidence written on the same line still counts
    m = EVIDENCE.search(re.sub(r"ROWS:|(?<![\w.])[\w.]+=\w+", "", note or ""))
    return m.group(0).strip() if m else ""


RANGE = re.compile(r"(?<![\w.])([A-Z]{1,3}(?:\d+\.)?)(\d+)-(\d+)(?![\w.-]*\w)")


def row_evidence(note, row):
    """-> the evidence a batch job names for THIS row, when its ROWS line names several rows and calls it done; else ''.
    Only the part of the note that names the row counts (`G17.41-43 PR 2312` names three): one row's proof never
    closes another."""
    from . import batchrows
    said = batchrows.outcomes(note)
    if len(said) < 2 or said.get(row, ("", ""))[0] != "done":
        return ""
    text = re.sub(r"ROWS:[^\n]*", "", note)
    text = RANGE.sub(lambda m: " ".join(f"{m[1]}{i}" for i in range(int(m[2]), min(int(m[3]), int(m[2]) + 50) + 1)), text)
    for part in re.split(r"[,;]\s+(?=[A-Z]{1,3}\d)|\.\s+(?=[A-Z])", text):
        m = EVIDENCE.search(part) if names_row(part, row) else None
        if m:
            return m.group(0).strip()
    return ""


def e2e_split(groups, text_of):
    """G15.2: a batch brief the lint refuses for a missing `E2E: JOB` line is split so the rows that need no line start.
    -> (groups to start, [row ids skipped: the row ports to an OS and its own text has no E2E line])."""
    from . import brieflint
    keep, skipped = [], []
    for g in groups:
        text = "\n".join(text_of(r) for r in g)
        if len(g) < 2 and not (brieflint.ports_to_os(text) and not brieflint.e2e_named(text)):
            keep.append(g)
            continue
        if not (brieflint.ports_to_os(text) and not brieflint.e2e_named(text)):
            keep.append(g)
            continue
        ok = []
        for r in g:
            t = text_of(r)
            if brieflint.ports_to_os(t) and not brieflint.e2e_named(t):
                skipped.append(r["row"])
            else:
                ok.append(r)
        if ok:
            keep.append(ok)
    return keep, skipped


def keeper_act_skip(row, n):
    from . import keeper
    return keeper._act("plan_flip", f"row:{row}", f"row {row}: NOT flipped, PR {n} never names the row; row stays open", False)


class _Pending:
    """G15.19: changes to tracked plan files are held here and shipped as ONE PR; the main checkout is never written.
    Without p.ship_flips (a test fake) or outside the repo's docs/ (the untracked master plan) the file is written at once."""

    def __init__(self, p):
        self.p, self.held, self.rows = p, {}, []
        self.repo = Path(getattr(p, "repo", "") or ".").resolve()

    def _tracked(self, path):
        if not hasattr(self.p, "ship_flips"):
            return False
        try:
            Path(path).resolve().relative_to(self.repo / "docs")
            return True
        except ValueError:
            return False

    def read(self, path):
        return self.held[str(path)] if str(path) in self.held else Path(path).read_text(encoding="utf-8")

    def write(self, path, text, row=""):
        if self._tracked(path):
            self.held[str(path)] = text
            if row and row not in self.rows:
                self.rows.append(row)
        else:
            Path(path).write_text(text, encoding="utf-8")

    def flush(self):
        """-> one act line when a PR was made, else None. Nothing in the main checkout is touched."""
        from . import keeper
        if not self.held:
            return None
        files = {str(Path(k).resolve().relative_to(self.repo)).replace("\\", "/"): v for k, v in self.held.items()}
        ok, why = self.p.ship_flips(files, list(self.rows))
        return keeper._act("plan_flip", "ship:" + ",".join(self.rows), f"plan flips for {', '.join(self.rows)}: {why}", bool(ok))


def _part_note(p, row, n, text, pend=None):
    """G15.21: one plain line in the row's file: which part is merged. Never twice for the same PR.
    The file is the one of the repository the keeper works for (p.repo), read as origin/main has it, so the line is
    shipped with the other plan changes. 2026-12-23: the path was built from this code's own folder; the line was
    written into the installed copy, which then refused every update ("uncommitted changes") until a person looked."""
    from .. import planrows
    m = PART_WORDS.search(text)
    line = f"- {m.group(0).lower() if m else 'part'} merged, PR {n}: the row stays open until the rest is done."
    f = getattr(p, "row_file", None)
    repo = Path(getattr(p, "repo", "") or ".")
    path = Path(f(row)) if f else repo / planrows.FOLDER / f"{row}.md"
    t = pend.held.get(str(path)) if pend is not None else None
    if t is None and not f:
        t = git_main_text(repo, path)                  # main's text: the local checkout may be behind or lack the row
    if t is None:
        if not path.is_file():
            return
        t = path.read_text(encoding="utf-8")
    if f"PR {n}:" not in t:
        new = t.rstrip("\n") + "\n" + line + "\n"
        pend.write(path, new, row) if pend is not None else path.write_text(new, encoding="utf-8")


def _mark_done(p, pend, row, master, cell):
    """Mark one row DONE. A row with its own file (docs/plan/rows) is marked THERE, from origin/main's text, and
    shipped; the owner's copy of the plan is generated from the rows, so it is left alone. Marked in the copy, it
    looked like an edit by hand and `masterplan.adopt` wrote it into the main checkout: the checkout was dirty and
    fell behind main (2026-12-22, three rows in one night). -> True when a mark was made or main already has it."""
    from .. import planrows
    repo = Path(getattr(p, "repo", "") or ".")
    f = repo / planrows.FOLDER / f"{row}.md"
    if hasattr(p, "ship_flips"):
        try:
            text = pend.held.get(str(f)) or git_main_text(repo, f) or pend.read(f)
            r = planrows.parse(text)
        except (OSError, planrows.RowError):
            r = None
        if r:
            if not r["state"].startswith("DONE"):
                pend.write(f, planrows.render(dict(r, state=cell)), row)
            return True
    if not (master and Path(master).is_file()):
        return False
    new, ch = flip_row(pend.read(master), row, "", "", cell)
    if ch:
        pend.write(master, new, row)
    return ch


JUDGED = "DONE: every finding below has its verdict (closed by the keeper)"
PR_NAMED = re.compile(r"/pull/(\d+)|\bPR\s*#?(\d+)", re.I)
FILE_NAMED = re.compile(r"[\w./-]+\.(?:py|yml|yaml|md|rs|json)\b|\btests?/[\w./-]+")
COMMIT_NAMED = re.compile(r"\b[0-9a-f]{7,40}\b", re.I)


def on_main(repo, commit="", paths=(), run=None):
    """Does origin/main of this project have the commit, or every one of the files? Local git only, no clock.
    -> "yes", "no", "later" (origin/main cannot be read now) or "elsewhere" (a commit this project does not have)."""
    import subprocess
    from fieldkit import proc as fkproc

    def git(*a):
        try:
            r = (run or fkproc.run)(["git", "-C", str(repo), *a], capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", stdin=subprocess.DEVNULL)      # no clock: a slow disk only takes longer
        except (OSError, subprocess.SubprocessError):
            return 99, ""
        return r.returncode, r.stdout or ""
    if git("rev-parse", "--verify", "-q", "origin/main^{commit}")[0] != 0:
        return "later"
    if commit:
        if git("cat-file", "-e", commit + "^{commit}")[0] != 0:
            return "elsewhere"
        rc = git("merge-base", "--is-ancestor", commit, "origin/main")[0]
        return "yes" if rc == 0 else "no" if rc == 1 else "later"
    rc, out = git("ls-tree", "-r", "-z", "--name-only", "origin/main")
    if rc != 0:
        return "later"
    have = set(filter(None, out.split("\0")))
    names = {h.rsplit("/", 1)[-1] for h in have}
    for raw in paths:
        x = raw.replace("\\", "/").strip().rstrip(".-/")
        x = x[2:] if x.startswith("./") else x
        if not (x in have or ("/" not in x and x in names) or any(h.startswith(x + "/") for h in have)):
            return "no"
    return "yes" if paths else "no"


def evidence_holds(p, ev):
    """The note of a job NAMES a proof; this asks whether main has it -> (answer, why). Until 2026-12-22 the row was
    written "verified already on main" on the note alone (16 rows; all 16 held when asked, by luck, not by a check).
    "yes": asked, main has it. "no": asked, main does not. "later": could not be asked now, asked again next round.
    "elsewhere": a commit this project does not have (another project's), so it cannot be asked here."""
    m = PR_NAMED.search(ev or "")
    if m:
        n = int(m.group(1) or m.group(2))
        r = p.pr_merged(n) or {}
        if r.get("merged"):
            return "yes", f"PR {n} is merged"
        state = str(r.get("state") or "").lower()
        return ("no", f"PR {n} is {state}, not merged") if state else ("later", f"PR {n} could not be read")
    ask = getattr(p, "on_main", None)
    if ask is None:
        return "later", "this keeper cannot ask main"
    paths = FILE_NAMED.findall(ev or "")
    if paths:
        got = ask(paths=paths)
        return got, {"yes": "main has ", "no": "main does not have "}.get(got, "main could not be read for ") + ", ".join(paths)
    m = COMMIT_NAMED.search(ev or "")
    if not m:
        return "no", "it names no pull request, commit or file"
    got = ask(commit=m.group(0))
    if got == "elsewhere" and (m.group(0).isdigit() or m.group(0).isalpha()):
        return "no", f"{m.group(0)} is a plain number or word, and no commit of this project"
    return got, {"yes": f"commit {m.group(0)} is on main", "no": f"commit {m.group(0)} is not on main",
                 "elsewhere": f"this project does not have commit {m.group(0)}"}.get(got, "main could not be read")


def _proved_cell(holds, how, ev, job):
    """The words of the row: "verified" only when main was asked and has it."""
    if holds == "yes":
        return f"DONE: verified already on main ({ev[:80]}) by job {job}"
    return f"DONE: named by job {job} ({ev[:80]}), NOT checked: {how}"


def _tell_unchecked(p, row, ev, how, job):
    """G19.253 step 4: a job ends the wait (one re-check row per closed row), the note to Zero stays as extra."""
    from . import keeper
    keeper.write_gap_row(f"G19.253-recheck-{row}".replace("/", "-")[:60], "OPEN (a row closed on an unchecked proof, NOT started)",
                         f"Row {row} was closed on a proof that could not be checked here: {ev[:200]} ({how}). "
                         f"Job {job} named it. Check the proof in the project it belongs to; open the row again if it is wrong. "
                         f"Done when the proof is read on main.")
    wake = getattr(p, "wake_zero", None)
    if wake:
        wake(f"plan_flip: row {row} is closed on a proof that could not be checked here ({ev[:80]}): {how}. "
             f"Job {job} named it. Check it in the project it belongs to; open the row again if it is wrong.")


def _close_judged(p, pend):
    """Rows whose every finding has its verdict on main, still "OPEN": the worker wrote the verdicts and forgot the state.
    2026-12-24: twelve such rows stood open and were given to new jobs."""
    from . import keeper
    look = getattr(p, "plan_rows", None) if hasattr(p, "ship_flips") else None
    rows = [r for r in (look() if look else []) if r.get("judged") and r["state"] == "OPEN"]
    out = []
    for r in not_in_a_request(p, rows, {}):            # sent in the last pass and not merged yet: not a second time
        if _mark_done(p, pend, r["row"], "", JUDGED):
            out.append(keeper._act("plan_flip", f"row:{r['row']}", f"row {r['row']}: DONE, every finding has its verdict", True))
    return out


def _merged_kept(p, rec, n):
    """G19.132: MERGED never changes: the answer is kept on the row, one `gh pr view` per pull request, not per round."""
    kept = rec.get("merged_pr") or {}
    if kept.get("n") == n and kept.get("sha"):
        return {"merged": True, "state": "MERGED", "sha": kept["sha"], "text": kept.get("text") or ""}
    return _merged(p, n)


def _judged_once(p, row, rec, n):
    """rowproof.judged of the row's pull request. G19.132: one closed unmerged is asked once, then marked on the row
    (older than the newest-1000 list, it was asked with `gh pr view` every round); its row's next job names another."""
    from . import rowproof
    if rec.get("pr_closed") == n:
        return {}
    m = rowproof.judged(p, row, _merged_kept(p, rec, n))     # G19.232: main's own newer word (PARTLY) counts before the PR
    if m.get("merged") and m.get("sha") and (rec.get("merged_pr") or {}).get("n") != n:
        rec["merged_pr"] = {"n": n, "sha": m["sha"], "text": m.get("text") or ""}      # kept only once main's judgement lets it count
    if not m.get("merged") and m.get("state") == "CLOSED":
        rec["pr_closed"] = n
    return m


def _every_step_done(p, row):
    """True when the row's file on main lists numbered steps, none open, and is not DONE yet."""
    from .. import planrows
    repo = Path(getattr(p, "repo", "") or ".")
    try:
        text = git_main_text(repo, repo / planrows.FOLDER / f"{row}.md") or ""
    except OSError:
        return False
    r = row_of_text(row, text)
    return bool(text) and not r["open"] and r["state"] != "DONE" and bool(re.search(r"^\s*\d+\.\s*DONE\b", text, re.M))


def close_finished_answered(p, pend, st, ctx):
    """G19.539 step 3: a row whose last job answered "nothing left to do" and whose own file lists numbered steps with
    none open is closed here (marked DONE in its file, shipped by the pull request), not left to wait for a change in
    its text. The row file is the proof; a file with no numbered step proves nothing and stays."""
    from . import keeper
    out = []
    for row, rec in list((st.get("rows") or {}).items()):
        if rec.get("answered_job") and not rec.get("closed") and _every_step_done(p, row):
            cell = f"DONE ({ctx['now']}: every step of the row file is DONE; job {rec['answered_job']} found nothing left)"
            if _mark_done(p, pend, row, "", cell):
                rec.update(closed=ctx["now"], kind="done")
                out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: every step DONE in its file, closed", True))
    return out


def _waits_written(p, row, rec, t, pend):
    """G19.501: a blocked job's "waits for the release / a date" is written into the row's file. -> act lines."""
    from . import batchrows, keeper
    word = waits_word(batchrows.whole(t.get("note") or "").get(row, ("", ""))[1]) if t.get("status") == "blocked" else ""
    if not word or rec.get("waits_done") == word or not waits_note(p, row, word, pend):
        return []
    rec["waits_done"] = word
    return [keeper._act("plan_flip", f"row:{row}", f"row {row}: job {rec['job']} waits for {word}; "
                        f"`waits: {word}` written, no model is asked before then", True)]


def rule_plan_flip(p, cfg, st, ctx):
    """A keeper job from a plan row that ended with a MERGED PR: DONE + PR + merge commit into the plan row, counts redone."""
    from . import keeper
    from . import batchrows, rowproof
    pend = _Pending(p)
    out = close_finished_answered(p, pend, st, ctx)
    was = {row: dict(rec) for row, rec in (st.get("rows") or {}).items()}   # a refused shipment puts these back
    for row, rec in list((st.get("rows") or {}).items()):
        if not rec.get("job") or (rec.get("closed") and rec.get("kind") != "nopr") or rec.get("evidence_checked"):
            continue
        t = ctx["led"].get(rec["job"]) or {}
        if t.get("status") not in ("done", "failed", "died", "blocked", "stopped"):
            continue
        n = flip_request(t, row)
        if t.get("status") == "done" and not n:        # G15.2: "ROWS: X=done", no PR: done only with evidence named
            mates = [r for r, x in (st.get("rows") or {}).items() if x.get("job") == rec["job"]] or [row]
            ev = done_evidence(t.get("note") or "", row, mates)
            holds, how = evidence_holds(p, ev) if ev else ("no", "")       # the proof is asked of main, not believed
            if holds == "later":
                continue                               # main could not be asked now: nothing written, asked again next round
            rec["evidence_checked"] = ctx["now"]
            if not ev or holds == "no":
                if row_done_in_note(t.get("note") or "", row, mates):
                    rec.update(closed=ctx["now"], kind="noevidence", closed_for=NO_EVIDENCE_S)
                    said = "with NO evidence" if not ev else f"and names {ev[:60]}, but {how}"
                    out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: job {rec['job']} says done {said}; "
                                           "row stays open, skipped 24 h", False))
                    wake = getattr(p, "wake_zero", None)
                    if wake:
                        wake(f"plan_flip: job {rec['job']} calls row {row} done but names no merge commit, PR or file+test."
                             if not ev else f"plan_flip: job {rec['job']} calls row {row} done and names {ev[:80]}, but {how}.")
                continue
            master, status = p.plan_files()
            if (master and Path(master).is_file()) or hasattr(p, "ship_flips"):
                if _mark_done(p, pend, row, master, _proved_cell(holds, how, ev, rec["job"])):
                    if status and Path(status).is_file():
                        pend.write(status, refresh_counts(pend.read(status), (row,)), row)
                    rec["closed"] = ctx["now"]
                    rec["kind"] = "done"
                    out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: DONE, {how} ({ev[:60]}), job {rec['job']}", True))
                    if holds != "yes":
                        _tell_unchecked(p, row, ev, how, rec["job"])
            continue
        out += _waits_written(p, row, rec, t, pend)
        if t.get("status") != "done" or not n:
            continue
        # a batch job reports one PR, and rows it found finished on main are not in it: each closes on its own proof
        # (2026-12-22: 14 finished rows stayed open and were given out again, job after job)
        ev = row_evidence(t.get("note") or "", row)
        if ev and pr_number(ev) != n and rec.get("proof_no") != ev:
            holds, how = evidence_holds(p, ev)                 # the proof is asked of main, not believed
            if holds == "later":
                continue                               # main could not be asked now: asked again next round
            if holds == "no":                          # said once; the row then goes the way of the job's own PR, below
                rec["proof_no"] = ev
                out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: job {rec['job']} names {ev[:60]}, but {how}; "
                                       "not closed on that", False))
            else:
                master, status = p.plan_files()
                if _mark_done(p, pend, row, master, _proved_cell(holds, how, ev, rec["job"])):
                    if status and Path(status).is_file():
                        pend.write(status, refresh_counts(pend.read(status), (row,)), row)
                    rec.update(closed=ctx["now"], kind="done")
                    out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: DONE, {how} ({ev[:60]}), job {rec['job']}", True))
                    if holds != "yes":
                        _tell_unchecked(p, row, ev, how, rec["job"])
                    continue
        m = _judged_once(p, row, rec, n)
        if not m.get("merged"):
            continue                                   # an unmerged job changes nothing; it is looked at again next tick
        if not names_row(m.get("text") or "", row):
            rec["job"] = ""                            # G15.19: the PR never names this row: it stays open, tried again
            out.append(keeper_act_skip(row, n))
            continue
        # G17.113: the job's own word about the row counts before its pull request's. 2026-12-23: "row P76: DONE,
        # PR 2649" was decided while the job that made PR 2649 reported P76=partly:2649.
        own = batchrows.outcomes(t.get("note") or "").get(row, ("", ""))[0]
        if own in ("partly", "blocked"):
            _part_note(p, row, n, "part", pend)
            rec["job"] = ""
            out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: its job says {own}; PR {n} noted, row stays open", True))
            continue
        if says_part(m.get("text") or ""):             # G15.21: a part of the row is merged: say so, keep the row open
            _part_note(p, row, n, m.get("text") or "", pend)
            rec["job"] = ""
            out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: PR {n} is a part; noted, row stays open", True))
            continue
        mates = [r for r, x in (st.get("rows") or {}).items() if x.get("job") == rec["job"]]
        if len(mates) > 1 and not row_done_in_note(t.get("note") or "", row, mates):
            rec["job"] = ""                            # a batch job's PR is not this row's: the row stays open and is tried again
            continue
        master, status = p.plan_files()
        done_plan = _mark_done(p, pend, row, master, f"DONE: PR {n} (merge {str(m.get('sha') or '')[:8]}), NOT verified until released")
        if status and Path(status).is_file():
            pend.write(status, refresh_counts(pend.read(status), (row,)), row)
        rec.update(closed=ctx["now"], kind="done")     # a kept "nopr" let every round close the same row again
        from . import keeper
        out.append(keeper._act("plan_flip", f"row:{row}", f"row {row}: DONE, PR {n}, merge {str(m.get('sha'))[:8]}"
                               + ("" if done_plan else " (row not found in the master plan: counts only)"), done_plan))
    out += _close_judged(p, pend)
    last = pend.flush()
    if last:
        out.append(last)
        if not last.get("ok"):
            # G17.113: the rows were marked closed above, before the shipment. Refused, they stayed closed here and open
            # on main, were never shipped again, and after the recheck time a new job was paid for a finished row.
            for row in pend.rows:
                if row in was:
                    st["rows"][row] = was[row]
    return out


def idle_row(cfg=None, ports=None, led=None):
    """-> a doctor row when slot_fill is disabled while a slot is free and rows are startable; else None."""
    from . import keeper, routing
    cfg = cfg or keeper.load()
    if ((cfg.get("rules") or {}).get("slot_fill") or {}).get("enabled"):
        return None
    p = ports or keeper.Ports()
    n = len(startable_today(p.plan_rows(), time.time()))
    ok, _why = p.admit(led if led is not None else p.ledger(), None)
    if not n or not ok:
        return None
    return {"kind": "keeper", "name": "idle-slots", "ok": False,
            "detail": f"a job slot is free and {n} plan row(s) are open, but the keeper step slot_fill is off",
            "install": "set rules.slot_fill.enabled: true in fieldkit/lifecycle/keeper.yaml, then `fk keeper install`"}


# --- fk queue ---------------------------------------------------------------------------------------------------

def _file(repo=None):
    from ..core import settings
    return Path(repo or settings.state_root()) / QUEUE_REL


def read_lines(path):
    try:
        return [ln.strip()[2:].strip() if ln.strip().startswith("- ") else ln.strip()
                for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        return []


RETRY_FILE = "retry-requests.jsonl"


def apply_retry_requests(st, now=None):
    """Called by the keeper tick under its lock, right after load_state: every `fk queue retry` request gets its tries
    back. -> the rows reset. The file is removed only after the state holding them is saved by the caller."""
    import time
    from . import keeper
    req = keeper.state_dir() / RETRY_FILE
    try:
        lines = req.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows, done = st.setdefault("rows", {}), []
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        for r in d.get("rows") or []:
            rows[r] = {k: v for k, v in (rows.get(r) or {}).items() if k not in ("closed", "refused", "why", *BLOCK_KEYS)}
            rows[r].update(tries=0, reset_at=d.get("at") or now or time.time(), reset_why=d.get("why", ""))
            done.append(r)
    return done


def clear_retry_requests():
    from . import keeper
    (keeper.state_dir() / RETRY_FILE).unlink(missing_ok=True)


def retry(a, repo=None):
    """G15.21: `fk queue retry ROW... --why WORDS`: the tries of the rows start again from now (a reset_at time)."""
    import time
    from . import keeper
    why = ""
    if "--why" in a:
        i = a.index("--why")
        why, a = " ".join(a[i + 1:]).strip(), a[:i]
    if not a or not why:
        print("fk queue retry ROW... --why WORDS: start the tries of these rows again (WORDS: why)", file=sys.stderr)
        return 2
    # A keeper tick holds its own copy of the state and saves it at the end, so a direct write here was lost
    # (2026-12-15: 26 rows reset at 06:40 were back at 4 tries by 08:00). The request goes to a file the keeper
    # applies under its own lock at the start of its next tick (keeper.apply_retry_requests).
    req = keeper.state_dir() / RETRY_FILE
    with req.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"rows": a, "why": why, "at": time.time()}) + "\n")
    print(f"queue: tries reset for {', '.join(a)} ({why}), applied at the keeper's next tick\nNEXT: the keeper starts them when a slot is free")
    return 0


def ran_from(led, name):
    """-> the jobs whose brief has this file name. The text is looked at first: a path is taken apart only when the name
    stands in it (2026-12-31: every queued brief took all 2,300 job paths apart, twice in each round)."""
    return [t for t in led.values() if name in str(t.get("brief") or "") and Path(str(t.get("brief"))).name == name]


def queue_state_of(brief, qstate, led):
    """G17.95: -> 'waits', 'started JOB' or 'refused WHY' for one queued brief (read only)."""
    v = (qstate or {}).get(f"queue:{brief}")
    if v is None:
        return "waits"
    if str(v).startswith("refused"):
        return str(v)
    name = Path(str(brief)).name
    ran = ran_from(led or {}, name)
    return f"started {ran[-1].get('id')}" if ran else f"started {v}"


def queue_lines(cur):
    """-> [(brief, state)] from the keeper's saved state and the job ledger; unreadable state means all wait."""
    try:
        from . import keeper
        q, led = keeper.load_state().get("queue", {}), keeper.Ports().ledger()
    except Exception:  # noqa: BLE001
        q, led = {}, {}
    return [(b, queue_state_of(b, q, led)) for b in cur]


def main(argv=None, repo=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if any(x in ("-h", "--help") for x in a):
        print("fk queue [list] | add BRIEF.md ... [--first] | remove BRIEF.md ... | retry ROW... --why WORDS\n"
              "  retry: give rows their tries back (only jobs after now count)\n"
              "  the keeper starts the first brief when a job slot is free; --first puts an emergency at the front")
        return 0
    first = "--first" in a
    a = [x for x in a if x != "--first"]
    if a and a[0] == "retry":
        return retry(a[1:], repo)
    verb = a.pop(0) if a and a[0] in ("list", "add", "remove") else "list"
    bad = [x for x in a if x.startswith("-")]
    if bad:                                    # 2026-12-14: `queue add -h` queued a brief named -h
        print(f"fk queue {verb}: unknown option {bad[0]}; see fk queue --help", file=sys.stderr)
        return 2
    path = _file(repo)
    cur = read_lines(path)
    if verb == "list":
        if not cur:
            print("queue is empty: the keeper takes the oldest open row of the master plan.")
        lines = queue_lines(cur)
        waiting = sum(1 for _, s in lines if s == "waits")
        if cur:                                    # an empty queue has nothing to count
            print(f"{waiting} brief(s) wait, {len(cur) - waiting} already started or refused")
        for i, (b, s) in enumerate(lines, 1):
            print(f"{i}. [{s}] {b}")
        print("NEXT: fk queue add BRIEF.md   (the keeper starts the first one when a slot is free)")
        return 0
    if not a:
        print(f"fk queue {verb}: needs a brief path.", file=sys.stderr)
        return 2
    new = list(cur)
    for b in (reversed(a) if first else a):        # G17.101 (2026-12-23): `queue add A B C` kept A, dropped B and C, said nothing
        if verb == "add":
            new = ([b] + [x for x in new if x != b]) if first else (new if b in new else new + [b])
        else:
            new = [x for x in new if x != b]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"- {x}\n" for x in new), encoding="utf-8")
    print(f"queue: {len(new)} brief(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# --- the SLOTS line (G12.3): Zero sees the free slots every turn ---------------------------------------------------

_ADMIT_FULL = re.compile(r"runs (\d+) job\(s\) at once")
_ADMIT_FREE = re.compile(r"(\d+) of (\d+) running")


NO_OPEN_ROW = "no open row in the plan"


def none_can_start(st):
    """-> True when the starter's last look found no open row. It asks each row, so a row that is built and waits for its
    merge is not open there. Every alarm about a free place asks here: three of them counted the rows themselves, and on
    2026-12-30 each one in turn woke the AI over a finished plan."""
    return str((st or {}).get("slots_next") or "").startswith(NO_OPEN_ROW)


def next_words(ok, why, ready, n_open):
    """-> the plain words for a free slot, kept by rule slot_fill in its state (the hook only reads them: it starts
    no program): what slot_fill starts next, or why it cannot (hot, capped, no open row). The reason is said whole, on
    one line: its end names the command to run, and a cut at 110 characters dropped it."""
    if not ok:
        whole = " ".join(str(why or "").split())
        return f"cannot start now: {whole}"
    if not n_open:
        return f"{NO_OPEN_ROW}: nothing to start"
    if ready:
        return f"slot_fill starts row {ready[0]['row']} next"
    return f"slot_fill cannot start a row: all {n_open} open row(s) wait (closed, refused, tries used or running)"


def slots_line(p=None, led=None, st=None, now=None, waiting=None, unhandled=None):
    """ONE line, the same count `task start` uses (routing.admit): `SLOTS n of N busy (ids); m waiting; k ended
    unhandled`, and, while a slot is free with nothing waiting, what slot_fill does about it."""
    import time as _t
    from . import keeper, routing, tasks, watch
    now = _t.time() if now is None else now
    led = (p.ledger() if p else tasks.ledger()) if led is None else led       # the hook: a file read, no ingest, no git
    st = keeper.load_state() if st is None else st
    ok, why = p.admit(led, None) if p else routing.admit(led, None, now)
    live = [t["id"] for t in routing.running(led, now)] if led else []
    m = _ADMIT_FREE.search(why or "") or None
    cap = int(m.group(2)) if m else None
    if cap is None:
        m = _ADMIT_FULL.search(why or "")
        d = routing.load()
        cap = int(m.group(1)) if m else int(d["parallel"][routing.choice(d)["mode"]])
    if waiting is None:
        try:
            from . import waiting as queue            # the briefs that wait for a job slot (not heavy commands)
            waiting = len(queue.items())
        except Exception:  # noqa: BLE001 - no queue folder: nothing waits
            waiting = 0
    if unhandled is None:
        try:
            unhandled = sum(1 for f in watch.findings(led, now=now) if f["state"] in ("UNHANDLED", "DIED"))
        except Exception:  # noqa: BLE001
            unhandled = 0
    ids = ", ".join(i[-6:] for i in live[:6])
    line = f"SLOTS {len(live)} of {cap} busy ({ids or '-'}); {waiting} waiting; {unhandled} ended unhandled"
    if len(live) < cap and (ok or not _ADMIT_FULL.search(why or "")):     # `task start` says full: no slot is idle
        line += " - IDLE SLOT: " + (next_words(ok, why, [], 0) if not ok else
                                    "the keeper starts a waiting job on its next pass" if waiting else
                                    st.get("slots_next") or "the keeper has not looked yet: its next pass fills it")
    return line
