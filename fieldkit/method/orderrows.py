"""An owner order must name a plan row (mistake order.kept-in-brief-not-plan, row G17.31).

An order written only into one job's brief is lost when that job ends. A brief section whose heading says
"Owner addition" or "owner order" must carry a plan row id (G17.29, F5 ...) in its own text.
Three barriers use this one reader: `task start` (brieflint), the tool router (warns on a Write/Edit into
state/briefs/) and `fieldkit plan master check` (lists the unrowed orders in state/briefs)."""
import re
from pathlib import Path

HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$|^\s*\*\*([^*]+)\*\*\s*:?\s*$")
ORDER = re.compile(r"owner[ -]+(addition|order)", re.I)
ROW = re.compile(r"\b[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?\b")


def known_rows(root=None):
    """-> set of plan row ids (one docs/plan/rows/ID.md each), or None when that folder is not here (shape only then)."""
    plan = Path(root or Path(__file__).resolve().parents[2]) / "docs" / "plan"
    if not (plan / "rows").is_dir():
        return None
    return {p.stem for d in ("rows", "done") for p in (plan / d).glob("*.md")}     # open and finished rows (G19.166)


def _sections(text):
    """-> [[heading, [line]]] of a text; what stands before the first heading belongs to none."""
    secs = []
    for ln in str(text or "").splitlines():
        m = HEADING.match(ln)
        if m:
            secs.append([(m.group(1) or m.group(2) or "").strip(), []])
        elif secs:
            secs[-1][1].append(ln)
    return secs


def unrowed(text, root=None, known=None):
    """-> [heading] of each owner-order section of `text` that names no plan row id that exists in docs/plan/rows.
    `known`: the row ids when the caller has them; else they are read once, and only for a text with an order in it."""
    if not ORDER.search(str(text or "")):
        return []
    known = known_rows(root) if known is None else known
    out = []
    for head, body in _sections(text):
        ids = ROW.findall(head + "\n" + "\n".join(body))
        if ORDER.search(head) and not any(known is None or i in known for i in ids):
            out.append(head)
    return out


def refusal(heads):
    return (f"owner order section {', '.join(repr(h) for h in heads)} names no plan row: an order kept only in a "
            "brief is lost when the job ends. Add the row first (fk master add / docs/plan/rows) and write its id "
            "(e.g. G17.31) in that section")


def in_briefs(root):
    """-> [(file, [heading])] for every brief under state/briefs with an unrowed owner order. A keeper round keeps the
    answer until a brief, or the list of plan rows, changes: 2,100 briefs were read again every hour (2026-12-31)."""
    from ..lifecycle import filekept
    folder = Path(root) / "state" / "briefs"
    if not folder.is_dir():
        return []
    briefs = sorted(folder.rglob("*.md"))
    known = known_rows()                               # once: 1,451 briefs asked for the same 972 names (2026-12-24)
    return [tuple(x) for x in filekept.ask(f"brief-orders:{root}", [*briefs, Path(__file__)],
                                           lambda: _in_briefs(root, briefs, known), beside=known or ["no plan here"])]


def _in_briefs(root, briefs, known):
    out = []
    for p in briefs:
        try:
            heads = unrowed(p.read_text(encoding="utf-8"), known=known)
        except (OSError, UnicodeError):
            continue
        if heads:
            out.append((p.relative_to(root).as_posix(), heads))
    return out
