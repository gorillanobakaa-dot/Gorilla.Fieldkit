"""The pull requests of one repository, kept on disk and brought up to date with ONE question per keeper round.

2026-12-28: the job check of a keeper round asked GitHub 37 times (19 `gh pr view`, 18 `gh pr list --head`), once for
each finished job whose pull request was not among the newest 1,000 or whose branch had none. One question, "which pull
requests changed since my last look", took 0.7 s and answered all of them. The first look reads the whole list once
(4,007 pull requests in 18 s); after that the cost of a round no longer grows with the age of the repository.

2026-12-30: the 4,792 requests were 4,792 tables in memory (6.4 MB of a round's 94) and the whole file was written again in
each round, changed or not. Now they are ONE text with a line for each request; a question finds its line in the text,
and the file is written only when a line changed.
"""
import json
import os
from pathlib import Path

FIELDS = ("url,state,number,headRefOid,headRefName,updatedAt,"
          "baseRefName,isCrossRepository")   # the last two: `ship status` and `prune`; the head's owner follows from the last
PAGE = 1000           # GitHub's search answers at most this many: a full page may be a cut answer, the whole list is read
ALL = 1_000_000       # the mark of "the whole list", as in method/shiprefs.py: gh pages it by itself
KEEP = 20000          # rows kept on disk (about 3 MB); past it the oldest go and the copy no longer counts as whole
WHOLE = "whole:"      # the key under which a `known` table says which repository it holds whole


def path():
    """A name of its own: the old copy (pr-mirror.json) has another shape, and an older program may still write it."""
    from ..core import settings
    return Path(settings.state_root()) / "state" / "keeper" / "pr-lines.json"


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


def _line(r):
    """One request as one line. A field that is missing raises: a line that hides it would answer wrongly later."""
    return "\n" + "\t".join((str(r["number"]), r["state"], r["headRefOid"] or "", r["headRefName"] or "", r["updatedAt"] or "",
                             r["baseRefName"] or "", "1" if r["isCrossRepository"] else "0"))


class Copy:
    """The kept requests of one repository: `text` holds a line for each, oldest change first; `whole`: none is missing."""

    def __init__(self, slug, text="", whole=False):
        self.slug, self.text, self.whole = slug, text, whole
        self.home = f"https://github.com/{slug}/pull/"

    def __len__(self):
        return self.text.count("\n")

    def _at(self, i):
        """-> (start, end) of the line that holds place `i`."""
        end = self.text.find("\n", i + 1)
        return self.text.rfind("\n", 0, i + 1), len(self.text) if end < 0 else end

    def _row(self, line):
        n, state, sha, branch, at, base, fork = line.strip("\n").split("\t")
        return {"url": self.home + n, "state": state, "number": int(n), "headRefOid": sha, "headRefName": branch,
                "updatedAt": at, "baseRefName": base, "isCrossRepository": fork == "1"}

    def rows(self):
        return [self._row(line) for line in self.text.split("\n")[1:]]

    def states(self):
        """-> {number: OPEN, MERGED or CLOSED}."""
        return {int(n): state for n, state in (line.split("\t", 2)[:2] for line in self.text.split("\n")[1:])}

    def get(self, url, default=None):
        """The row of one address; the key WHOLE answers which repository this copy holds whole (jobtruth._ask_branch)."""
        if url == WHOLE:
            return {"repo": self.slug} if self.whole else default
        i = self.text.find(f"\n{url[len(self.home):]}\t") if url.startswith(self.home) else -1
        return default if i < 0 else self._row(self.text[slice(*self._at(i))])

    def of_branch(self, repo, branch):
        """-> the rows whose head branch is `branch`; none for another repository."""
        out, i = [], self.text.find(f"\t{branch}\t") if repo == self.slug else -1
        while i >= 0:
            start, end = self._at(i)
            row = self._row(self.text[start:end])
            out += [row] if row["headRefName"] == branch else []         # the same word may be the base of a request
            i = self.text.find(f"\t{branch}\t", end)
        return out

    def joined(self, rows, whole):
        """-> the copy after one look: the changed rows leave their old place and stand at the end."""
        text = "" if whole else self.text
        for r in rows:
            i = text.find(f"\n{r['number']}\t")
            if i >= 0:
                end = text.find("\n", i + 1)
                text = text[:i] + (text[end:] if end >= 0 else "")
        text += "".join(map(_line, sorted(rows, key=lambda r: r["updatedAt"] or "")))
        over = text.count("\n") - KEEP
        for _ in range(over):
            text = text[text.index("\n", 1):]
        return Copy(self.slug, text, (whole or self.whole) and over <= 0)

    def since(self):
        """-> the newest change in the copy: the next look asks from here."""
        return self.text.rsplit("\n", 1)[-1].split("\t")[4] if self.text else ""


def changed(ask, slug, since):
    """-> (rows, whole): the pull requests changed since `since`, or every one (whole True) when there is no `since`
    or the answer filled a page. `ask(*gh words)` -> the parsed JSON; it raises when GitHub does not answer."""
    if since:
        rows = ask("pr", "list", "-R", slug, "--state", "all", "--search", f"updated:>={since} sort:updated-desc",
                   "--limit", str(PAGE), "--json", FIELDS) or []
        if len(rows) < PAGE:
            return rows, False
    return ask("pr", "list", "-R", slug, "--state", "all", "--limit", str(ALL), "--json", FIELDS) or [], True


def _copy(book, slug):
    d = book.get(slug) or {}
    return Copy(slug, str(d.get("lines") or ""), bool(d.get("whole")))


def kept(slug, p=None):
    """-> the copy as the last round left it, with NO question to GitHub."""
    return _copy(load(p or path()), slug)


def refresh(ask, slug, p=None):
    """-> the copy of `slug` after one question. Raises what `ask` raises: the caller then asks as before."""
    p = Path(p or path())
    book = load(p)
    old = _copy(book, slug)
    new = old.joined(*changed(ask, slug, old.since() if old.whole else ""))
    if (new.text, new.whole) != (old.text, old.whole):         # the newest change is answered again in every round
        _save(p, {**book, slug: {"lines": new.text, "whole": new.whole}})
    return new


def stored_index(slug, p=None):
    """-> {head branch: [PRs]} read from the kept copy with NO question to GitHub, or None when the copy is not whole
    (method/shiprefs.py, G19.511 step 5). Safe side only: a copy that is behind can say open or none for a branch
    (kept), never merged for work that is not (a merge does not undo)."""
    copy = kept(slug, p)
    if not copy.whole or not copy.text:
        return None
    by = {}
    for r in copy.rows():
        by.setdefault(r["headRefName"], []).append(r)
    return by
