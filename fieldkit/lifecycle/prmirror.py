"""The pull requests of one repository, kept on disk and brought up to date with ONE question per keeper round.

2026-12-28: the job check of a keeper round asked GitHub 37 times (19 `gh pr view`, 18 `gh pr list --head`), once for
each finished job whose pull request was not among the newest 1,000 or whose branch had none. One question, "which pull
requests changed since my last look", took 0.7 s and answered all of them. The first look reads the whole list once
(4,007 pull requests in 18 s); after that the cost of a round no longer grows with the age of the repository.
"""
import json
import os
from pathlib import Path

FIELDS = ("url,state,number,headRefOid,headRefName,updatedAt,"
          "baseRefName,isCrossRepository,headRepository,headRepositoryOwner")   # the last four: `ship status` and `prune`
PAGE = 1000           # GitHub's search answers at most this many: a full page may be a cut answer, the whole list is read
ALL = 1_000_000       # the mark of "the whole list", as in method/shiprefs.py: gh pages it by itself
KEEP = 20000          # rows kept on disk (about 4 MB); past it the oldest go and the copy no longer counts as whole
WHOLE = "whole:"      # the key under which a `known` table says which repository it holds whole


def path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "keeper" / "pr-mirror.json"


def load(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(p, d):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    from ..core import heldfile
    heldfile.replace(tmp, p, reopen=False)


def changed(ask, slug, since):
    """-> (rows, whole): the pull requests changed since `since`, or every one (whole True) when there is no `since`
    or the answer filled a page. `ask(*gh words)` -> the parsed JSON; it raises when GitHub does not answer."""
    if since:
        rows = ask("pr", "list", "-R", slug, "--state", "all", "--search", f"updated:>={since} sort:updated-desc",
                   "--limit", str(PAGE), "--json", FIELDS) or []
        if len(rows) < PAGE:
            return rows, False
    return ask("pr", "list", "-R", slug, "--state", "all", "--limit", str(ALL), "--json", FIELDS) or [], True


def joined(old, rows, whole):
    """-> the copy after one look: {"prs": {number: row}, "since": newest change seen, "whole": bool}."""
    prs = {} if whole else dict(old.get("prs") or {})
    prs.update({str(r["number"]): r for r in rows})
    kept = dict(sorted(prs.items(), key=lambda kv: kv[1].get("updatedAt") or "")[-KEEP:])
    since = max((r.get("updatedAt") or "" for r in kept.values()), default="")
    return {"prs": kept, "since": since, "whole": bool((whole or old.get("whole")) and len(kept) == len(prs))}


def refresh(ask, slug, p=None):
    """-> (rows, whole) of `slug` after one question. Raises what `ask` raises: the caller then asks as before."""
    p = Path(p or path())
    book = load(p)
    old = book.get(slug) or {}
    rows, whole = changed(ask, slug, old.get("since") if old.get("whole") else "")
    new = joined(old, rows, whole)
    _save(p, {**book, slug: new})
    return list(new["prs"].values()), new["whole"]


def known(rows, slug, whole):
    """-> {url: row} for jobtruth.lookup; when the copy is whole it says so, and a branch not in it has no request."""
    out = {r["url"]: r for r in rows}
    if whole:
        out[WHOLE] = {"repo": slug}
    return out


def stored_index(slug, p=None):
    """-> {head branch: [PRs]} read from the kept copy with NO question to GitHub, or None when the copy is not whole
    or its rows lack the fields `ship status` needs (method/shiprefs.py, G19.511 step 5). Safe side only: a copy that
    is behind can say open or none for a branch (kept), never merged for work that is not (a merge does not undo)."""
    d = load(p or path()).get(slug) or {}
    rows = list((d.get("prs") or {}).values())
    if not d.get("whole") or not rows or any("baseRefName" not in r for r in rows):
        return None
    by = {}
    for r in rows:
        by.setdefault(r.get("headRefName"), []).append(r)
    return by
