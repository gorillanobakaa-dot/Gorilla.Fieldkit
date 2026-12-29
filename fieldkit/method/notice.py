"""G19.551 step 3 (first pair kind): two records of one fact that disagree, found with no person and no model.
Pair 1: the owner approved inbox item N, but the plan row that names it still reads OWNER (waiting). Each pair is a
finding with the text of a mistake record. One read of the row files, one read of N inbox files: bounded."""
import re

from ..lifecycle import slotfill

ID = "plan.approved-in-inbox-still-waiting-in-plan"


def pairs(rows, approved=slotfill.inbox_approved):
    """rows: {row id: state line text} -> [{row, items, id, what_happened}] for each row still OWNER with every named item approved."""
    out = []
    for rid, state in sorted(rows.items()):
        ns = slotfill.owner_answered(state, approved)
        if ns:
            out.append({"row": rid, "items": [int(n) for n in ns], "id": ID,
                        "what_happened": f"inbox item(s) {', '.join(ns)} approved, row {rid} still says OWNER"})
    return out


def rows_of(root):
    """-> {row id: state line} from the open row files (docs/plan/rows/*.md), read one file at a time."""
    from pathlib import Path
    got = {}
    for p in sorted((Path(root) / "docs" / "plan" / "rows").glob("*.md")):
        m = re.search(r"^state:\s*(.*)$", p.read_text(encoding="utf-8", errors="replace")[:2000], re.M)
        if m:
            got[p.stem] = m.group(1).strip()
    return got


ID_MERGED = "plan.merged-pr-row-still-waiting-for-the-merge"
ID_JOB = "zero.job-closed-anchor-still-open"
WAITS = re.compile(r"(wait\w*|queue\w*)\s+(for\s+)?(the\s+)?merge", re.I)
PRS = re.compile(r"(?:pull request|PR|#)\s*#?(\d+)", re.I)


def merged_waiting(rows, merged):
    """G19.558 pair 2. rows: {row id: state line}; merged: set of merged pull request numbers.
    -> a finding for each row whose state says it waits for the merge while a pull request it names is merged."""
    out = []
    for rid, state in sorted(rows.items()):
        hit = sorted({int(n) for n in PRS.findall(state)} & set(merged)) if WAITS.search(state) else []
        if hit:
            out.append({"row": rid, "prs": hit, "id": ID_MERGED,
                        "what_happened": f"pull request {', '.join(map(str, hit))} merged, row {rid} still waits for the merge"})
    return out


def job_closed_open(anchor_open, closed):
    """G19.558 pair 3. anchor_open: job ids the Zero anchor lists as open; closed: job ids whose ledger says ended.
    -> a finding for each job both lists name."""
    return [{"job": j, "id": ID_JOB, "what_happened": f"job {j} is closed in the ledger, the Zero anchor still lists it as open"}
            for j in sorted(set(anchor_open) & set(closed))]


def record(found, path=None):
    """Open a mistake record for each finding that has none yet (one per kind id; later ones add evidence to `seen`).
    -> the ids newly opened."""
    from . import mistakes
    opened = []
    for f in found:
        try:
            e = mistakes.new(f["id"], path, what=f["what_happened"])
        except ValueError:                       # already recorded: its seen list is for a person, never rewritten here
            continue
        opened.append(f["id"])
    return opened
