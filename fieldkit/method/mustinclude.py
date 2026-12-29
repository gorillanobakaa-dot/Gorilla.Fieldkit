"""No release without every fix on the must-include list (plan W8, owner 2026-12-15).

The list is a markdown table (state/coordination/RELEASE-MUST-INCLUDE.md, or "release": {"must_include": PATH} in
fieldkit.local.json). A row's second cell names PRs and/or commits. A row passes when each commit is an ancestor of the
release commit, or (PR only) the PR is merged and its merge commit is an ancestor. A row containing
`NOT IN THIS RELEASE: WHY` is skipped and printed. No file = gate skipped (other users are never blocked).
`--hotfix` does not skip this gate. The caller exits 3 when check() returns ok False.
"""
import json
import re
from pathlib import Path

from .. import proc as fkproc

DEFAULT = Path("state") / "coordination" / "RELEASE-MUST-INCLUDE.md"
SKIP = re.compile(r"NOT IN THIS RELEASE\s*:?\s*(.*)", re.I)
# One short hash in a hundred has digits only: it is a commit too (a PR number has at most 5 digits), else the row is
# dropped and the gate says ok without looking (main red 2026-12-22). A date (20261215) and a plain word are not commits.
COMMIT = re.compile(r"\b(?!20\d{6}\b)(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")
# A number is a pull request when a marker names it (PR, PRs, pull request, #, a /pull/ link; a list "PRs 1, 2" counts
# each number), or when the whole cell is only numbers. A date or time in the cell (2026, 14:00) is never one.
MARK = re.compile(r"(?:\bpull requests?|\bPRs?(?![a-z])|/pull/|#)\s*((?:\d{1,5}(?!\d)(?:\s*(?:,|/|\+|&|and)\s*)?)+)", re.I)
BARE = re.compile(r"\d{1,5}(?:\s*(?:,|/|\+|&|and)\s*\d{1,5})*", re.I)

def _prs(cell):
    if BARE.fullmatch(cell.strip()):
        return re.findall(r"\d+", cell)
    return [n for m in MARK.findall(cell) for n in re.findall(r"\d+", m)]

def checklist_path(repo="."):
    try:
        from ..handoff import find_local_json
        f = find_local_json()
        if f:
            p = (json.loads(f.read_text(encoding="utf-8")).get("release") or {}).get("must_include")
            if p:
                return Path(p)
    except Exception:  # noqa: BLE001 - an unreadable local file falls back to the default
        pass
    here = Path(repo) / DEFAULT
    if here.is_file():
        return here
    common = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")  # a work folder: the main folder holds the list
    main = Path(common.stdout.strip()).parent / DEFAULT if common.returncode == 0 and common.stdout.strip() else here
    return main if main.is_file() else here


def _refs(cell):
    """-> (commits, pull requests) of a row's second cell; a row with a commit needs no pull request."""
    commits = COMMIT.findall(cell)
    return commits, [] if commits else _prs(COMMIT.sub(" ", cell))


def _title(lines, i):
    """True for a table's title row: the line under it is made of dashes."""
    return i + 1 < len(lines) and lines[i + 1].startswith("|") and set(lines[i + 1]) <= set("|-: ")


def _rows(lines):
    """-> (line number, cells) of every table row; the line of dashes under a title is none."""
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) > 1 and not set(cells[0]) <= set("-: "):
            yield i, cells


def parse(text, unread=None):
    """-> [{"fix", "commits", "prs", "skip"}] one per table row that names a PR or a commit. The first cell of every other
    row (a table's own title row left out) goes to the list `unread`: nothing can be checked for it."""
    rows, lines, dropped = [], text.splitlines(), [] if unread is None else unread
    for i, cells in _rows(lines):
        m = SKIP.search(lines[i])
        commits, prs = _refs(cells[1])
        if not commits and not prs:
            dropped += [] if m or _title(lines, i) else [cells[0]]
            continue
        skip = (m.group(1).strip().rstrip("|").strip() or "no reason given") if m else ""
        rows.append({"fix": cells[0], "commits": commits, "prs": prs, "skip": skip, "text": lines[i]})
    return rows


def _git(repo, *args):
    return fkproc.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def _ancestor(repo, commit, release):
    return _git(repo, "merge-base", "--is-ancestor", commit, release).returncode == 0


def _known(repo, commit):
    return _git(repo, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


# A row that says its commit belongs to another repository (G19.542 step 2): the commit is not in this one.
OTHER_REPO = re.compile(r"another repository|other repository", re.I)


_MERGED = {}  # (slug, PR number) -> merge commit. Only a MERGED PR is kept: a merged pull request never changes back.
_LOADED = []  # one entry once the state file was read in this process


def _state_file():
    return Path.home() / ".fieldkit" / "must-include-merged.json"


def _load_merged():
    """The merged PRs seen on an earlier release run, read once per process (one small file, bounded by the list)."""
    if not _LOADED:
        _LOADED.append(True)
        try:
            for k, oid in json.loads(_state_file().read_text(encoding="utf-8")).items():
                slug, _, n = k.rpartition("#")
                _MERGED.setdefault((slug, n), oid)
        except (OSError, ValueError):
            pass


def _remember(slug, n, oid):
    _MERGED[(slug, n)] = oid
    try:
        rows = {f"{s}#{k}": v for (s, k), v in _MERGED.items()}
        _state_file().parent.mkdir(parents=True, exist_ok=True)
        _state_file().write_text(json.dumps(rows, indent=1), encoding="utf-8")
    except OSError:
        pass                                              # the file is a cache: a failed write only costs a gh call


def _pr_merge(slug, n):
    """A merged PR answers from memory or the state file; an open or unreadable one asks GitHub again."""
    n = str(n)
    _load_merged()
    if (slug, n) in _MERGED:
        return _MERGED[(slug, n)], ""
    oid, why = _pr_merge_gh(slug, n)
    if oid:
        _remember(slug, n, oid)
    return oid, why


def _pr_merge_gh(slug, n):
    r = fkproc.run(["gh", "pr", "view", str(n), "-R", slug, "--json", "state,mergeCommit"], capture_output=True, text=True)
    if r.returncode != 0:
        return None, "unreadable on GitHub"
    d = json.loads(r.stdout or "{}")
    if d.get("state") != "MERGED":
        return None, "not merged"
    return (d.get("mergeCommit") or {}).get("oid"), ""


def _say(skipped, unread):
    say = f"every must-include row that names a pull request or a commit is in this release ({len(skipped)} left out on purpose)"
    if unread:
        say += f"; NOT CHECKED, they name neither: {len(unread)} row(s): " + "; ".join(x[:80] for x in unread[:5])
    return say


def _row_failures(repo, row, release, pr_merge, skipped):
    """-> the reasons one row is not in the release; a commit of another repository is said in `skipped` instead."""
    out = []
    for c in row["commits"]:
        if not _known(repo, c) and OTHER_REPO.search(row["text"]):
            skipped.append(f"{row['fix']}: commit {c} is other repository, not checked here")
        elif not _ancestor(repo, c, release):
            out.append(f"{row['fix']}: commit {c} is not in this release")
    for n in row["prs"]:
        oid, why = pr_merge(n)
        if not oid:
            out.append(f"{row['fix']}: pull request {n} is {why or 'not merged'}")
        elif not _ancestor(repo, oid, release):
            out.append(f"{row['fix']}: pull request {n} merged as {oid[:8]}, which is not in this release")
    return out


def check(repo=".", slug="", release="HEAD", path=None, pr_merge=None):
    """-> {"ok", "state", "failed", "skipped", "say"|"error"}. `release` is a tag or commit (HEAD if it does not resolve)."""
    p = Path(path) if path else checklist_path(repo)
    if not p.is_file():
        return {"ok": True, "state": "must-include-skipped", "failed": [], "skipped": [],
                "say": f"no must-include list at {p}: that check was skipped"}
    if _git(repo, "rev-parse", "--verify", "--quiet", f"{release}^{{commit}}").returncode != 0:
        release = "HEAD"
    asked = {}                                       # one gh call per PR number, however many rows name it
    raw = pr_merge or (lambda n: _pr_merge(slug, n))
    pr_merge = lambda n: asked.setdefault(n, raw(n))  # noqa: E731
    failed, skipped, unread = [], [], []
    for row in parse(p.read_text(encoding="utf-8", errors="replace"), unread):
        if row["skip"]:
            skipped.append(f"{row['fix']}: left out on purpose ({row['skip']})")
            continue
        failed += _row_failures(repo, row, release, pr_merge, skipped)
    if failed:
        return {"ok": False, "state": "must-include-missing", "failed": failed, "skipped": skipped,
                "error": f"{len(failed)} fix(es) on the must-include list are not in this release: " + "; ".join(failed[:20]),
                "next": f"merge them, or mark the row in {p.name} with NOT IN THIS RELEASE: WHY"}
    return {"ok": True, "state": "must-include-ok", "failed": [], "skipped": skipped, "unread": unread,
            "say": _say(skipped, unread)}
