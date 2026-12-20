# Version: 1.0.0 · updated 26-12-20
"""A count is never printed without the list behind it (plan G15.4; mistake report.count-without-list).

`save(kind, rows)` writes EVERY finding (not the first 20 a screen shows) to state/scans/KIND-DATE.txt and to
state/scans/KIND-latest.txt, and returns the path to print next to the count. One line per finding, plain text, so a
person, a model or a small script can open it with no network. Windows and Linux alike.
"""
import time
from pathlib import Path

from .settings import state_root


def folder():
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "scans"


def save(kind, rows, header=""):
    """rows: iterable of plain strings (one finding each). -> the path of the dated file (a str), '' if it cannot be written."""
    rows = [str(r) for r in rows]
    text = (header + "\n" if header else "") + f"{len(rows)} finding(s)\n" + "\n".join(rows) + ("\n" if rows else "")
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        dated = d / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.txt"
        dated.write_text(text, encoding="utf-8")
        (d / f"{kind}-latest.txt").write_text(text, encoding="utf-8")
        return str(dated)
    except OSError:
        return ""


def count_line(kind, n, where, rows):
    """-> the count sentence followed by the list path, for every scan that prints a count."""
    path = save(kind, rows)
    return where + (f"\nFull list of {n} finding(s): {path}" if path else "\n(the full list could not be written: check the disk)")


def findings_rows(report):
    """{file: [{line, kind, excerpt}]} -> one line per finding, all of them."""
    return [f"{f}:{h.get('line', 0)}  {h.get('kind', '')}  {h.get('excerpt', '')}" for f, hits in report.items() for h in hits]
