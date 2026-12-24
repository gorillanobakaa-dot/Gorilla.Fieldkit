"""A job with many plan rows goes on until every row has an outcome (2026-12-22: a job was given 19 rows, ended after 7
steps with none of them touched and was booked "done"; another closed 6 of 19 and stopped).

Two places use this, no model judges anything:
  refusal(task, note)    `fieldkit task report ID --status done` is refused while a row has no outcome, and names the rows
  go_on(...)             the runner (autopilot/job.py) starts the job again where it stopped when it ended with rows left
                         and never reported; it goes on while each round gives more rows an outcome (progress), never by a
                         clock or a number of tries

An outcome is a word in the note's `ROWS:` line with its proof: done, partly:PR_NUMBER (its first stage is in that new PR) or
blocked:WHAT. `open`, no word, or a word without its proof, is a row nobody worked on.
"""
import re
from pathlib import Path

from .slotfill import PUSH_ALONE

HEAD = re.compile(r"^#\s*Rows?\s+(.+?)\s+of the master\s+plan", re.M | re.S)
#: a row id; a row `fk gaps` added has a name after it (G11.45-skill-trash-9a96cb), which is part of the id
_ID = r"[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?(?:-[a-z]\w*(?:-[a-z0-9]\w*)*)?"
ID = re.compile(rf"(?<![\w.]){_ID}(?![\w.]*\w)")
SAID = re.compile(rf"(?<![\w.])({_ID})\s*=\s*(\w+)(?::#?([\w./-]+))?")
CHECK_ONLY = re.compile(r"^Merged commits on origin/main already name (.+?): .*Do NOT build", re.M)
OUTCOME = ("done", "partly", "blocked")
#: G17.100 (2026-12-23): `task report` refuses done while a row has no word, so a job that ran out of room wrote
#: `blocked:not-started-this-try` for the rows it never reached. The keeper read "blocked" and held 24 rows until
#: somebody changed their text, with job places empty. A row nobody worked on is blocked by nothing.
NOT_REACHED = re.compile(r"^not$|not[-_]?(?:started|reached|attempted|begun|touched)|^worker[-_]next|"
                         r"^next[-_](?:worker|job|try|round)|^out[-_]of[-_](?:time|budget|context|turns)|"
                         r"^no[-_](?:time|budget|context|turns)[-_]left", re.I)
#: G17.109 (2026-12-23): a job writes a sentence after `blocked:`, and only its first word was kept. "sub-verbs of 53
#: verbs are declared nowhere, needs a generated table, not started" was read as "sub-verbs": the row was held as
#: blocked although its job says it never began. In a sentence the words count at the start of its first or its last
#: part ("owner-test not started" names a block; ", not started" at the end says nobody worked on the row).
NOT_REACHED_PART = re.compile(r"(?:(?:not|never)[-_ ](?:started|reached|attempted|begun|touched)|worker[-_ ]next|"
                              r"next[-_ ](?:worker|job|try|round)|out[-_ ]of[-_ ](?:time|budget|context|turns)|"
                              r"no[-_ ](?:time|budget|context|turns)[-_ ]left)\b", re.I)
WHY_MAX = 200                                              # letters of a reason kept in the keeper's state and wake line


def ids(brief):
    """-> the row ids of a batch brief (`# Rows A, B of the master plan`), in order; [] for any other brief."""
    m = HEAD.search(brief or "")
    return list(dict.fromkeys(ID.findall(m.group(1)))) if m else []


def check_only(brief):
    """The rows this brief only compares with main (slotfill.VERIFY_HITS_TEXT): a worker takes what is left of them."""
    m = CHECK_ONLY.search(brief or "")
    return set(ID.findall(m.group(1))) if m else set()


def proved(word, detail, brief):
    """A word counts only with its proof (2026-12-22: 3 batches in a row said partly for every row and sent nothing):
    partly names the pull request this job sent (one the brief already quotes is an older job's), blocked names what blocks."""
    if word == "partly":
        n = re.search(r"\d+$", detail.rstrip("."))
        return bool(n) and not re.search(rf"(?:#|PR |pull/){n.group(0)}\b", brief or "")
    return word == "done" or (word == "blocked" and len(detail) > 2)


def reached(word, detail):
    """False when the job says in its own words that it never worked on the row (`blocked:not-reached`). `detail` is
    one word as a job is told to write it, or the whole sentence it wrote instead (`whole`)."""
    if word != "blocked":
        return True
    detail = (detail or "").strip()
    if " " not in detail:
        return not NOT_REACHED.search(detail)
    parts = [p.strip() for p in re.split(r"[,;]", detail) if p.strip()]
    return not any(NOT_REACHED_PART.match(p) for p in parts[:1] + parts[-1:])


def passed_over(note, row):
    """The job worked on another of its rows and says it never reached this one: the row lost no try to it. A job that
    reached none of its rows did nothing: that try counts for every row."""
    said = whole(note)
    return row in said and not reached(*said[row]) and any(w in OUTCOME and reached(w, d)
                                                           for r, (w, d) in said.items() if r != row)


def outcomes(text):
    """-> {row: (word, detail)} from every `ROWS:` line; the last word about a row counts."""
    return {r: (w.lower(), d) for line in re.findall(r"ROWS:([^\n]*)", text or "") for r, w, d in SAID.findall(line)}


def whole(text):
    """-> {row: (word, the WHOLE reason)}: what the job wrote after `row=word:` up to the next row's word or the end of
    the line, at most WHY_MAX letters. `outcomes` keeps the first word only (a pull request number, a short reason)."""
    out = dict(outcomes(text))
    for line in re.findall(r"ROWS:([^\n]*)", text or ""):
        found = list(SAID.finditer(line))
        for m, nxt in zip(found, found[1:] + [None]):
            tail = line[m.end(2):nxt.start() if nxt else len(line)]
            if tail.startswith(":"):
                out[m.group(1)] = (m.group(2).lower(), tail[1:].lstrip("#").strip()[:WHY_MAX].strip())
    return out


def left(rows, text, brief=""):
    said, only = outcomes(text), check_only(brief)
    return [r for r in rows if not (said.get(r, ("", ""))[0] in OUTCOME and (r in only or proved(*said[r], brief)))]


def refusal(task, note):
    """-> why a batch job is not done yet, or ''."""
    from .slotfill import _row_ids_of_brief
    rows = [r for r in _row_ids_of_brief((task or {}).get("brief")) if ID.fullmatch(r)]
    if len(rows) < 2:
        return ""
    try:
        text = Path(task["brief"]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    todo = left(rows, note, text)
    if not todo:
        return ""
    return (f"{len(todo)} of {len(rows)} rows have no outcome: {' '.join(todo)}. Work on {todo[0]} now, then the next. "
            "Report when each row is done, partly with the number of the pull request you sent for it, or blocked with what "
            f"blocks it, and end the note with one line: ROWS: {rows[0]}=done {rows[1]}=partly:PR_NUMBER X=blocked:owner-test "
            "(a row you did not get to: X=blocked:not-reached, it goes to the next job)")


def reported(job_id, led=None):
    """Did this job report to the task ledger? True as well when it is no ledger job: then nobody waits for rows."""
    m = re.match(r"(T-[\w]+-[\w]+-[0-9a-f]+)", str(job_id or ""))
    if not m:
        return True
    if led is None:
        from . import tasks
        led = tasks.ledger()
    return (led.get(m.group(1)) or {}).get("status") != "started"


def go_on(brief, said, before, job_id, led=None):
    """The rows to go on with after a run that ended well, or [] to stop. `said`: every result text so far; `before`: the
    rows left after the round before (None: the first round). No row more than last time = no progress = stop."""
    rows = ids(brief)
    if len(rows) < 2 or reported(job_id, led):
        return []
    todo = left(rows, said, brief)
    return todo if todo and (before is None or len(todo) < len(before)) else []


def prompt(todo, job_id):
    tid = re.sub(r"-work$", "", str(job_id))
    return (f"You stopped, but {len(todo)} rows of this job have no outcome yet: {' '.join(todo)}. Go on now: {todo[0]} first, "
            f"then the next, each with its own branch and test: {PUSH_ALONE}. End every answer with the line "
            "`ROWS: A=done B=partly:PR_NUMBER C=blocked:owner-test` (the number of the PR you sent, what blocks it) for the rows you worked on; a row you did not get to: `D=blocked:not-reached`. When every row has one, run "
            f"`fieldkit task report {tid} --status done --note \"... ROWS: ...\"`.\n\n")
