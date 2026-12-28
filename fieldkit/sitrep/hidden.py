"""Hidden sessions and plain asks (owner order 2026-12-16 04:50, row G15.47).

Hidden session = a running headless job (`fieldkit task status`). A sitrep or AAR lists each one in the section
"Hidden sessions": job id, its rows in plain words, state, PR. `check` FAILS a report that leaves a running job
out, and FAILS an ask that only counts items ("9 items wait for you"). Offline, no model.
"""
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml


SECTION = "Hidden sessions"
_COUNT_EN = r"\d+\s+(?:items?|things|requests|decisions|questions|tasks)\s+(?:wait|are waiting|await)"


def running_jobs(ledger=None, plan_file=None):
    """-> [{id, rows, state, pr}] for every running headless job, from the task ledger (no network)."""
    from . import gather
    t = gather.tasks(hours=1, ledger=ledger, plan_file=plan_file)
    return [job_row(x) for x in t.get("running", [])]


def job_row(x):
    rows = " ".join(re.sub(r"\s+", " ", r).strip("| ") for r in (x.get("board") or []))[:120] or (x.get("title") or "")
    return {"id": x.get("id") or "", "rows": rows, "state": x.get("status") or "started", "pr": x.get("pr") or "none"}


def _mentions(lines, job):
    """One line names the job and its pull request (a number, or that there is none)."""
    jid = str(job.get("id") or "")
    return bool(jid) and any(jid[-6:] in x and re.search(PR_WORDS, x) for x in lines)


# The accepted forms of "its pull request": the short form, a link, a number, or the plain words (any case).
PR_WORDS = r"(?i)\bPR\b|/pull/\d|#\d|\bpull request\b"
PR_FORMS = "PR, /pull/N, #N or the words 'pull request'"


def hidden_problems(sections, jobs):
    """FAIL lines for a running job the report leaves out of 'Hidden sessions'. jobs None or empty = no FAIL."""
    out = []
    if not jobs:
        return out
    mine = sections.get(SECTION, [])
    if SECTION not in sections:
        out.append(f"FAIL missing section: '{SECTION}' ({len(jobs)} running headless job(s): fieldkit task status)")
    for j in jobs:
        if not _mentions(mine, j):
            out.append(f"FAIL running job {str(j.get('id'))[-6:]} is not listed under '{SECTION}': "
                       f"one line with its id, its rows in plain words, its state and its PR "
                       f"(write it as {PR_FORMS}; 'none' or 'no pull request yet' also pass)")
    return out


def _count_regex():
    pats = [_COUNT_EN]
    try:
        d = load_yaml((Path(__file__).parent / "templates" / "common.yaml").read_text(encoding="utf-8"))
        for ph in (d.get("phrases") or {}).values():
            s = (ph or {}).get("n_inbox")
            if s:
                pats.append(re.escape(s.replace("{n}", "NNN").rstrip(".")).replace("NNN", r"\d+"))
    except (OSError, ValueError, AttributeError):
        pass
    return re.compile(r"(?i)^\W*(?:" + "|".join(pats) + r")\W*$")


def ask_problems(asks):
    """FAIL for an ask that only counts items: it must say what the item is, why, and what yes and no do."""
    rx = _count_regex()
    return [f"FAIL ask {i} only counts items: '{a.strip()[:60]}'. List each item by itself: what it is in plain "
            f"words, why, what yes does, what no does" for i, a in enumerate(asks, 1) if rx.match(a.strip())]
