"""The research page's three-month citation check (plan row G17.6).

docs/research/WHY-FIELDKIT-EXISTS.md carries one line `Last checked: YYYY-MM-DD`. Every design choice it justifies
rests on those citations, so they are re-checked every three months. This module reads the date offline and says
when the check is due; `fieldkit review` shows the line, so the owner and every agent see it without remembering.
Nothing here goes online or changes a file; a missing page or date is reported, never an error.
"""
import datetime as dt
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = Path("docs") / "research" / "WHY-FIELDKIT-EXISTS.md"
EVERY_DAYS = 92                                      # three months
_LINE = re.compile(r"Last checked:\s*(\d{4}-\d{2}-\d{2})")


def last_checked(text):
    """The date on the page's `Last checked:` line, or None."""
    m = _LINE.search(text or "")
    if not m:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def status(root=None, today=None, every=EVERY_DAYS):
    """{'page', 'last', 'age', 'due'}; due is True when the page or its date is missing or older than `every` days."""
    page = Path(root or ROOT) / PAGE
    today = today or dt.date.today()
    try:
        text = page.read_text(encoding="utf-8")
    except OSError:
        return {"page": str(page), "last": None, "age": None, "due": True}
    last = last_checked(text)
    age = (today - last).days if last else None
    return {"page": str(page), "last": last, "age": age, "due": last is None or age > every}


def review_lines(root=None, today=None, lang="en"):
    """The lines `fieldkit review` shows; empty while the check is not due."""
    s = status(root, today)
    if not s["due"]:
        return []
    from .review_blocks import tell as _tell
    if s["last"] is None:
        why = _tell("rd_never", "it has no 'Last checked: YYYY-MM-DD' line", lang)
    else:
        why = _tell("rd_last", "last checked {day}, {n} days ago", lang, day=s["last"].isoformat(), n=s["age"])
    return [_tell("rd_head", "The research page's citations are due for their three-month check ({why}):", lang, why=why),
            _tell("rd_do", "    {page}: re-read each source, update its Status line and the 'Last checked' date.", lang,
                  page=PAGE.as_posix())]
