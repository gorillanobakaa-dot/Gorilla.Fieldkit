"""What a job window says it is, in plain words (plan G11.39, owner 2026-12-11).

The owner saw a console titled "claude" whose first line was `[1/1] work: task T-20261210-230449-e60a94`: nobody can
tell from that what the job is, who started it or what it belongs to. So every job started by `fieldkit task start`
has a card, written next to its runbook (<id>.card.json). The window (buildh/window.py) takes its title from it and
prints its header before anything else; `fieldkit task status` shows the same title and PART OF line.

    plain_title    --title, else the brief's first heading; neither plain -> no start (tasks.start refuses)
    part_of        the plan row the brief serves and its plain name
    started_by     the keeper, Zero, a session, or a terminal
    hold_title     the agent CLI renames the shared console to its own name ("claude"); the runner puts ours back
"""
import contextlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WINDOW_PREFIX = "Fieldkit job: "
TITLE_MAX = 90
MIN_WORDS = 3
#: a title made only of these says nothing about the job
NOISE = {"claude", "codex", "gemini", "task", "job", "brief", "work", "fieldkit", "runbook", "session", "the", "new"}
HEADING = re.compile(r"^#{1,3}[ \t]+(\S.*)$", re.M)
TAG = re.compile(r"^\s*\[[A-Z0-9][A-Z0-9-]*\]\s*")
ASIDE = re.compile(r"\s*\((?:owner|zero)\b[^()]*\)\s*$", re.I)           # "(owner, 2026-12-11)"
IDS = re.compile(r"\bT-[\w-]+|\b[A-Z]\d+(?:\.\d+[a-z]?)?\b|\b(?=[0-9a-f]*\d)[0-9a-f]{6,}\b")
WORD = re.compile(r"[^\W\d_]{2,}")
DOTTED = re.compile(r"\b[A-Z]\d{1,2}\.\d{1,3}[a-z]?\b")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def clean(text):
    """One line, without markdown, machine tag or the trailing "(owner, date)"."""
    s = CONTROL.sub(" ", str(text or "")).replace("`", "").replace("**", "")
    s = TAG.sub("", s.strip().lstrip("#").strip())
    return ASIDE.sub("", TAG.sub("", s).lstrip("#")).strip()


def is_plain(title):
    words = [w.lower() for w in WORD.findall(IDS.sub(" ", title))]
    return len(words) >= MIN_WORDS and any(w not in NOISE for w in words)


def plain_title(text, title=None):
    """-> (the plain title or '', what was found). --title wins; else the brief's first heading."""
    m = HEADING.search(text or "")
    found = clean(title) if title else clean(m.group(1)) if m else ""
    return (found[:TITLE_MAX].rstrip() if is_plain(found) else ""), found


def refusal(path, found):
    return (f"the job has no plain title ({'found ' + repr(found[:60]) if found else 'no heading, no --title'}). "
            f"Fix: make this the first line of {path}, saying in plain words (3 or more) what the job does:  "
            "# Publish the local tools as public cards    (or start with --title \"...\")")


def why_line(text):
    """-> one line: the brief's `WHY:` line, else the first sentence of its first paragraph."""
    m = re.search(r"^\s*WHY\s*:\s*(\S.*)$", text or "", re.M)
    if m:
        return clean(m.group(1))[:200]
    for block in re.split(r"\n\s*\n", text or ""):
        s = " ".join(line.strip() for line in block.splitlines() if not line.lstrip().startswith("#"))
        if s and not s.startswith(("```", "|", "---", "PLAN ITEM", "SESSION TITLE")):
            return clean(re.split(r"(?<=[.!?])\s", s)[0])[:200]
    return "the brief gives no reason"


def row_name(plan, roots):
    """-> the plain name of plan row `plan`: the start of its second cell, from the plan files under `roots`."""
    row = re.compile(rf"^\|\s*{re.escape(plan)}\s*\|\s*([^|]+)\|", re.M)
    for root in roots:
        docs = Path(root) / "docs"
        for f in [docs / "HARNESS-PLAN.md", *sorted(docs.glob("*ACTION-PLAN.md"))]:
            try:
                m = row.search(f.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            if m:
                return _short(m.group(1))
    return _master_row_name(plan, roots)


def _short(cell):
    name = re.split(r": |\. | \(|; ", clean(cell))[0]
    return name if len(name) <= TITLE_MAX else name[:TITLE_MAX].rsplit(" ", 1)[0] + " ..."


def _master_row_name(plan, roots):
    """The rows that live in master plan 1 (the Zero anchor) and in docs/plan/rows, as keeper.plan_rows reads them
    (G11.45: the card said "no row with this id" for every such row)."""
    from . import slotfill
    from ..zero import anchor
    rows = []
    try:
        master = (anchor.load().get("plan") or [""])[0]
        if master and Path(master).is_file():
            rows += slotfill.master_rows(Path(master).read_text(encoding="utf-8", errors="replace"))
    except Exception:  # noqa: BLE001 - no anchor on this machine: the other sources still count
        pass
    from .. import planrows
    for root in roots:                              # the one file of this row: all 972 were read for each job card
        with contextlib.suppress(OSError, planrows.RowError):       # open or finished folder (G19.166)
            rows.append(slotfill.row_of_text(plan, planrows.path_of(plan, root).read_text(encoding="utf-8")))
    for r in rows:
        if r.get("row") == plan and r.get("what"):
            return _short(r["what"])
    return ""


def part_of(title, plan, text, roots):
    """-> "G11.36: turn the local tools into experience". The most exact id wins: one in the title, then the given
    plan id, then the first the brief names."""
    from . import brieflint
    m = DOTTED.search(title or "")
    pid = m.group(0) if m else plan or brieflint.plan_id_of(text or "", roots[0])
    if not pid:
        return "no plan row named"
    return f"{pid}: {row_name(pid, roots) or '(no row with this id in the plan files)'}"


def started_by(by=None, env=None, zero=None):
    if by:
        return by
    sid = (os.environ if env is None else env).get("CLAUDE_CODE_SESSION_ID") or ""
    if not sid:
        return "a person or a script at a terminal"
    if zero is None:
        from .readrun import is_zero as zero
    return f"{'Zero' if zero(sid) else 'a session'} ({sid[:8]})"


def window_title(title, tid):
    return f"{WINDOW_PREFIX}{title} - {tid.rsplit('-', 1)[-1]}"


def build(tid, title, part, by, at, why):
    return {"title": window_title(title, tid), "header": [
        window_title(title, tid),
        f"WHAT:         {title}",
        f"PART OF:      {part}",
        f"STARTED BY:   {by}, {at}",
        f"WHY:          {why}",
        f"STOP IT:      fk task stop {tid}",
        "SEE ALL JOBS: fk task status",
        "",
    ]}


def path_of(runbook):
    return Path(runbook).with_suffix(".card.json")


def write(runbook, card):
    path_of(runbook).write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")


def read(runbook):
    """-> the card of this runbook, or None (a runbook written by hand has none)."""
    try:
        d = json.loads(path_of(runbook).read_text(encoding="utf-8"))
        return {"title": CONTROL.sub(" ", d["title"]), "header": [CONTROL.sub(" ", x) for x in d["header"]]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def of_args(args):
    """The card of a window's command (`runbook run FILE`), or None."""
    return read(args[2]) if list(args[:2]) == ["runbook", "run"] and len(args) > 2 else None


def _set_console_title(title):
    import ctypes
    ctypes.windll.kernel32.SetConsoleTitleW(title)


def hold_title(runbook, every=2.0, platform=None, setter=None, sleep=time.sleep):
    """Keep the window's title ours while the job runs (Windows; a Linux job has no window of its own: the header is
    in its log). -> the thread, or None."""
    card = read(runbook)
    if not card or (platform or sys.platform) != "win32":
        return None
    setter = setter or _set_console_title

    def keep():
        while True:
            try:
                setter(card["title"])
            except (OSError, AttributeError):
                return
            sleep(every)

    t = threading.Thread(target=keep, daemon=True, name="job-title")
    t.start()
    return t
