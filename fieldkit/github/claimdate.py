"""G16.9: the README's first-of-its-kind claim carries a 'Checked in MONTH YEAR' date; it must be at most 3 months old.

A web check of agent harnesses, local agent apps and neurodivergent AI add-ons is due every 3 months. This reads the date
from the front page, no network, and says plainly when the check is due. If a similar product appears, the claim text
changes the same day (the person or model doing the check edits README.md and the date together).

    python -m fieldkit.github.claimdate     exit 0 fine or DUE (time alone never fails a run), 3 when the date is missing
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")
MAX_MONTHS = 3
README = Path(__file__).resolve().parents[2] / "README.md"


def checked_on(text):
    """-> (year, month) of the 'Checked in MONTH YEAR' line, or None."""
    m = re.search(r"Checked in (" + "|".join(MONTHS) + r") (\d{4})", " ".join(text.split()), re.I)
    return (int(m.group(2)), MONTHS.index(m.group(1).lower()) + 1) if m else None


def months_old(checked, now=None):
    t = time.gmtime(now or time.time())
    return (t.tm_year - checked[0]) * 12 + (t.tm_mon - checked[1])


def status(text, now=None):
    """-> (ok, plain line)."""
    c = checked_on(text)
    if not c:
        return False, "the front page has no 'Checked in MONTH YEAR' date: add it after the web check"
    n = months_old(c, now)
    if n > MAX_MONTHS:
        return False, (f"the first-of-its-kind claim was checked {n} months ago (limit {MAX_MONTHS}): search the web for "
                       "agent harnesses, local agent apps and neurodivergent AI add-ons; change the claim the same day if "
                       "something similar exists; then set the date in README.md")
    return True, f"the first-of-its-kind claim was checked {n} month(s) ago; next check by {MAX_MONTHS} months"


def main(argv=None):
    ok, why = status(README.read_text(encoding="utf-8"))
    print(("ok: " if ok else "DUE: ") + why)
    return 0 if ok or checked_on(README.read_text(encoding="utf-8")) else 3   # an old date is DUE, never red


if __name__ == "__main__":
    sys.exit(main())
