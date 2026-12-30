"""A plan row the keeper marks DONE reaches main, and never against main's own newer word (plan row G19.232).

2026-12-26 14:41 to 2026-12-27: no plan change of the keeper reached main. It wrote `state: DONE` into
docs/plan/rows/ID.md, the push gate wants a finished row in docs/plan/done, and every shipment was refused (51 journal
lines name that gate). Each pass decided the same rows again. One of them (G19.230) would have been shipped as DONE by
a pull request that had itself written the row down as PARTLY, so the shipment is repaired together with this guard.
"""
import subprocess

from .. import planrows
from .. import proc as fkproc

PARTLY_NOTE = "\npartial: main still calls this row PARTLY"     # words slotfill.says_part knows


def _git(repo, run, *args):
    """-> (exit code, output). No clock: a slow disk only takes longer. Git that cannot start answers 99."""
    try:
        r = (run or fkproc.run)(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                                errors="replace", stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 99, ""
    return r.returncode, r.stdout or ""


def _blob(repo, run, rev, path):
    """-> the id of the file's text at `rev`, "" when the file is not there."""
    return _git(repo, run, "rev-parse", "--verify", "-q", f"{rev}:{path}")[1].strip()


def _partly(text):
    try:
        state = str(planrows.parse(text)["state"])
    except (planrows.RowError, KeyError, TypeError):
        return False
    return state.lstrip("*` ").upper().startswith("PARTLY")


def left_partly(repo, row, sha, run=None):
    """Is main's own word about the row PARTLY, and as new as the merged pull request `sha`? -> True or False; None
    when this checkout does not have the merge yet (asked again next pass, nothing is written).
    True when the row's file on origin/main says PARTLY and the pull request itself, or a commit after it, wrote that
    file: whoever wrote it knew of the pull request and still left the row unfinished. A row that was PARTLY before
    the pull request and has not been written since is finished by it, as before."""
    from . import slotfill
    key = ("left_partly", str(repo), row, sha)       # G19.132: up to 4 git starts per row, the same answer all round
    kept = slotfill.round_kept(key) if run is None else None
    if kept:
        return kept[0]
    got = _left_partly(repo, row, sha, run)
    if got is not None and run is None:
        slotfill.round_keep(key, (got,))
    return got


def _left_partly(repo, row, sha, run):
    path = f"{planrows.FOLDER}/{row}.md"
    if _git(repo, run, "cat-file", "-e", f"{sha}^{{commit}}")[0] != 0:
        return None
    rc, text = _git(repo, run, "show", f"origin/main:{path}")
    if rc != 0 or not _partly(text):
        return False
    return _blob(repo, run, f"{sha}^1", path) != _blob(repo, run, "origin/main", path)


def judged(p, row, m):
    """-> what GitHub said of the row's merged pull request, read against main's own word about the row.
    Main still calls the row PARTLY (left_partly): the answer carries PARTLY_NOTE, so the rule notes a part and keeps
    the row open. The merge is not in this checkout yet: an empty answer, which reads as "not merged"; nothing is
    written and it is asked again next pass. Ports that cannot ask main change nothing."""
    ask = getattr(p, "row_left_partly", None)
    if not (ask and m.get("merged") and m.get("sha")):
        return m
    got = ask(row, m["sha"])
    if got is None:
        return {}
    return dict(m, text=(m.get("text") or "") + PARTLY_NOTE) if got else m
