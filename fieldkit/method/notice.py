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
