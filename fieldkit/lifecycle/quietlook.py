"""A resting keeper's pass asks GitHub one question and ends there when nothing moved (G19.518).

2026-12-30: four short looks (green pull requests, merged rows, red pull requests, free places) ran every five minutes,
each with a list of its own: 60 programs and 23 CPU-seconds a pass, 276 a hour, and for hours the answer was the same.
Now the pass reads the open pull requests once, all looks share that list, and when it says what it said before the last
pass that found nothing to do, the four looks are not run. The whole round of the keeper is not touched: it comes at its
own time and reads everything."""
import contextlib
import json

NAME = "keeper queue look"       # its own loop in loops.jsonl
AGAIN_S = 900                    # G19.518: a row can become startable by the clock alone (a date, a pause that ends)


class Shared:
    """The keeper's ports for one pass: every look reads the same list of the open pull requests; after a look did
    something the list is asked again."""

    def __init__(self, ports):
        self._ports, self._listed = ports, None

    def __getattr__(self, name):
        return getattr(self._ports, name)

    def prs(self):
        if self._listed is None:
            self._listed = self._ports.prs()
        return self._listed

    def after(self, did):
        if did:
            self._listed = None
        return did


def _queue(p):
    """-> what the looks decide by, of every open pull request: a check that merely goes on changes nothing."""
    from ..method import train
    slug = p.gh().slug
    return sorted([r["number"], r["headRefOid"], bool(r.get("isDraft")), r.get("mergeable") == "CONFLICTING",
                   sorted(x.get("name") or "" for x in r.get("labels") or []),
                   (train.rollup_verdict(r.get("statusCheckRollup"), r["headRefOid"], slug) or ("ended",))[0]]
                  for r in p.prs() or [])


def _stamp(path):
    with contextlib.suppress(OSError):
        st = path.stat()
        return [st.st_size, st.st_mtime_ns]
    return None


def _here(p):
    """-> what the looks read on this computer: the job list, what Zero and the merge train asked for, the free places."""
    from . import keeper, slotfill, tasks
    d = keeper.state_dir()
    return [_stamp(tasks.ledger_path()), _stamp(d / slotfill.RETRY_FILE), _stamp(d / keeper.MERGE_MARK),
            p.free_slots(p.ledger())]


def _file():
    from . import keeper
    return keeper.state_dir() / "quiet-look.json"


def moved(p, now):
    """-> "" when everything is as it was before the last pass that found nothing to do, else the signature of now
    ("?" when it could not be read: the looks run, and nothing is remembered)."""
    from ..hog import registry as _hog
    _hog.count_children()
    try:
        sig = json.dumps([_here(p), _queue(p)])
    except Exception:  # noqa: BLE001 - not read is not quiet
        sig = "?"
    _hog.note_loop(NAME, part=True)
    try:
        last = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    return "" if last.get("sig") == sig and 0 <= now - last.get("at", 0) < AGAIN_S else sig


def nothing_to_do(sig, now):
    """Every look of this pass ran and did nothing for `sig`."""
    if sig != "?":
        with contextlib.suppress(OSError):
            _file().write_text(json.dumps({"sig": sig, "at": now}), encoding="utf-8", newline="\n")
