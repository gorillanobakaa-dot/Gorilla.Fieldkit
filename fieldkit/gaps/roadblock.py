"""A roadblock said in a note gets a plan row, whether Zero reads the note or not (G19.149).

2026-12-25: three roadblocks went to a Zero that had written nothing for 12 hours and stood in no plan. The row is
written beside the rows of the daily look (state/gaps/rows, in no git folder: a tracked file here would hold up the
update of the folder the programs run from). The keeper reads it as an open row, and the job that takes it adds the
tracked file in its own pull request (`fieldkit gaps rows --write`).
"""
import hashlib
import re
from pathlib import Path

from .. import parkswitch, planrows
from ..core import heldfile, settings

PREFIX = "G11.45-roadblock-"
SAID = re.compile(r"^\W*roadblock\b", re.I)      # a note that begins with the word is one, with or without the flag


def folder():
    return settings.state_root() / "state" / "gaps" / "rows"


def _ident(text, n):
    slug = "-".join(re.findall(r"[a-z0-9]+", SAID.sub("", text).lower())[:5])[:40].strip("-")
    key = hashlib.sha1(f"{text.lower()}{n if n > 1 else ''}".encode()).hexdigest()[:6]
    return PREFIX + (f"{slug}-" if slug else "") + key


def _tracked_done(ident, rows):
    try:
        return planrows.kind(planrows.parse((rows / f"{ident}.md").read_text(encoding="utf-8"))["state"]) != "open"
    except (OSError, planrows.RowError):
        return False


def write(text, by, where=None):
    """-> (row id, True when it is new). The same words are the same row; after that row was closed they are a new one."""
    from . import ROWS, public_text
    text, n = " ".join(str(text).split()), 1
    while _tracked_done(ident := _ident(text, n), ROWS):
        n += 1
    f = Path(where or folder()) / f"{ident}.md"
    if f.is_file() or (ROWS / f.name).is_file():
        return ident, False
    if parkswitch.hold(ident, f"A roadblock found by {by}: {text}"):
        return ident, False
    f.parent.mkdir(parents=True, exist_ok=True)
    heldfile.write_text(f, public_text(planrows.render({"state": "OPEN (a roadblock said in a note, NOT started)",
                                                        "plan": planrows.DEFAULT,
                                                        "text": f"A roadblock found by {by}: {text}"})))
    return ident, True


def waiting(where=None):
    """-> [{id, row}] of the roadblocks here that main has no tracked file for yet."""
    from . import ROWS
    return [{"id": f.stem, "row": f.read_text(encoding="utf-8")} for f in sorted(Path(where or folder()).glob(f"{PREFIX}*.md"))
            if not (ROWS / f.name).is_file()]
