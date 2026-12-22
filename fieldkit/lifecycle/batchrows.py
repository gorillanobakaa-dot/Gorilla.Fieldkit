"""A job with many plan rows goes on until every row has an outcome (2026-12-22: a job was given 19 rows, ended after 7
steps with none of them touched and was booked "done"; another closed 6 of 19 and stopped).

Two places use this, no model judges anything:
  refusal(task, note)    `fieldkit task report ID --status done` is refused while a row has no outcome, and names the rows
  go_on(...)             the runner (autopilot/job.py) starts the job again where it stopped when it ended with rows left
                         and never reported; it goes on while each round gives more rows an outcome (progress), never by a
                         clock or a number of tries

An outcome is a word in the note's `ROWS:` line: done, partly (its first stage is in a PR) or blocked (the note says by
what). `open`, or no word at all, is a row nobody worked on.
"""
import re

HEAD = re.compile(r"^#\s*Rows?\s+(.+?)\s+of the master\s+plan", re.M | re.S)
ID = re.compile(r"(?<![\w.])[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?(?![\w.]*\w)")
SAID = re.compile(r"(?<![\w.])([A-Z]{1,2}\d+(?:\.\d+)*[a-z]?)\s*=\s*(\w+)")
OUTCOME = ("done", "partly", "blocked")


def ids(brief):
    """-> the row ids of a batch brief (`# Rows A, B of the master plan`), in order; [] for any other brief."""
    m = HEAD.search((brief or "")[:4000])
    return list(dict.fromkeys(ID.findall(m.group(1)))) if m else []


def outcomes(text):
    """-> {row: word} from every `ROWS:` line; the last word about a row counts."""
    return {r: w.lower() for line in re.findall(r"ROWS:([^\n]*)", text or "") for r, w in SAID.findall(line)}


def left(rows, text):
    said = outcomes(text)
    return [r for r in rows if said.get(r) not in OUTCOME]


def refusal(task, note):
    """-> why a batch job is not done yet, or ''."""
    from .slotfill import _row_ids_of_brief
    rows = _row_ids_of_brief((task or {}).get("brief"))
    if len(rows) < 2:
        return ""
    todo = left(rows, note)
    if not todo:
        return ""
    return (f"{len(todo)} of {len(rows)} rows have no outcome: {' '.join(todo)}. Work on {todo[0]} now, then the next. "
            "Report when each row is done, partly (its first stage is in a PR) or blocked (say by what), and end the note "
            f"with one line: ROWS: {rows[0]}=done {rows[1]}=partly ...")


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
    todo = left(rows, said)
    return todo if todo and (before is None or len(todo) < len(before)) else []


def prompt(todo, job_id):
    tid = re.sub(r"-work$", "", str(job_id))
    return (f"You stopped, but {len(todo)} rows of this job have no outcome yet: {' '.join(todo)}. Go on now: {todo[0]} first, "
            "then the next, each with its own branch, test and `fieldkit ship push --auto`. End every answer with the line "
            "`ROWS: A=done B=partly C=blocked` for the rows you worked on. When every row has one, run "
            f"`fieldkit task report {tid} --status done --note \"... ROWS: ...\"`.\n\n")
