"""G15.4: a job that said "done" is counted done only when its work reached main (`fieldkit task truth`, `fk truth`).

The raw ledger "done" is a claim. This reads every PR the job names (its report, its branch, the repos its brief and
worktree name) and sorts each done job: merged, open, closed, no PR, acceptance failed. Plain Python, no model, Windows and
Linux. Exit 3 when a done job is neither merged nor passed by its acceptance. The full list is written to a file."""
import functools
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from .. import proc
from . import tasks

SINCE = "2026-12-19 10:00"
KINDS = ("merged", "open", "closed", "no PR", "acceptance failed")
_PR = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
_REPO = re.compile(r"github\.com[/:]([\w.-]+/[\w.-]+?)(?:\.git)?(?=[\s/)\"'`,]|$)")
_PASS = re.compile(r"^\s*(pass|passed|ok|green)", re.I)
_FAIL = re.compile(r"^\s*(fail|failed|red|refused)", re.I)

@functools.lru_cache(maxsize=20000)          # a ledger of thousands asks for the same stamps over and over
def _t(s):
    try:
        return time.mktime(time.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S" if len(str(s)) > 16 else "%Y-%m-%d %H:%M"))
    except (ValueError, TypeError):
        return 0.0

def repos_of(t):
    """Every 'owner/Repo' the job names: PR URLs in its report, URLs in its brief, the remote of its worktree."""
    found = [m.group(1) for m in _PR.finditer(f"{t.get('pr') or ''} {t.get('note') or ''}")]
    for key in ("brief", "runbook"):
        try:
            text = Path(t[key]).read_text(encoding="utf-8", errors="replace")
        except (OSError, KeyError, TypeError):
            continue
        found += [m.group(1) for m in _REPO.finditer(text)] + [m.group(1) for m in _PR.finditer(text)]
    wt = t.get("worktree")
    if wt and Path(wt).is_dir():
        try:
            r = proc.run(["git", "-C", str(wt), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=15)
            found += [m.group(1) for m in _REPO.finditer(r.stdout or "")]
        except (OSError, subprocess.SubprocessError):
            pass
    return list(dict.fromkeys(found))

def _gh(argv):
    try:
        r = proc.run(["gh", *argv], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout or "null")
    except ValueError:
        return None

def _merged_path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "jobtruth" / "merged.json"


_KEEP = threading.Lock()                     # several jobs are asked about at once and share one file


def _kept():
    try:
        kept = json.loads(_merged_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _view(url):
    """gh pr view of one pull request URL. A MERGED answer never changes, so it is kept and GitHub is not asked again
    (the done list only grows: every truth run asked once per done job)."""
    with _KEEP:
        kept = _kept()
    if url in kept:
        return kept[url]
    d = _gh(["pr", "view", url, "--json", "url,state,number,headRefOid"])
    if isinstance(d, dict) and d.get("state") == "MERGED":
        _keep(url, d)
    return d


def _keep(url, d):
    path = _merged_path()
    with _KEEP:
        kept = {**_kept(), url: d}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(dict(list(kept.items())[-5000:])), encoding="utf-8")
            from ..core import heldfile
            heldfile.replace(tmp, path, reopen=False)
        except OSError:
            pass


def _worktree_branch(wt):
    """The branch a job's worktree is on ('' when gone, detached or unreadable): a job that never said its branch."""
    if not wt or not Path(wt).is_dir():
        return ""
    try:
        r = proc.run(["git", "-C", str(wt), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    b = (r.stdout or "").strip()
    return "" if r.returncode or b in ("HEAD", "main", "master") else b

_REPAIRS = re.compile(r"^#\s*Repair (?:the )?PR (\d+) \(")            # the first line of keeper.conflict_brief


def repaired(t):
    """-> the number of the pull request this job was started to repair (the first line of the keeper's brief), or None.
    2026-12-22: a repair job whose PR merged meanwhile said "done", named no PR of its own, and was started again."""
    try:
        with open(t["brief"], encoding="utf-8", errors="replace") as f:
            m = _REPAIRS.match(f.readline())
    except (OSError, KeyError, TypeError):
        return None
    return int(m[1]) if m else None


def lookup(t):
    """-> [{url, state, repo, number, head}]: the PRs of this job in every repo it names; state OPEN/MERGED/CLOSED.
    None for a repo gh cannot read (unknown is not 'no PR')."""
    out, seen, unknown = [], set(), False
    for m in _PR.finditer(t.get("pr") or ""):
        d = _view(m.group(0))
        if d is None:
            unknown = True
        elif d["url"] not in seen:
            seen.add(d["url"])
            out.append({**d, "head": d.get("headRefOid", ""), "repo": m.group(1)})
    n = repaired(t)
    homes = repos_of(t)[:1] if n else []
    unknown = unknown or bool(n and not homes)            # its worktree is gone and no text names the repository: not known
    for repo in homes:
        d = _gh(["pr", "view", str(n), "--repo", repo, "--json", "url,state,number,headRefOid"])
        if d is None:
            unknown = True
        elif d["url"] not in seen:
            seen.add(d["url"])
            out.append({**d, "head": d.get("headRefOid", ""), "repo": repo})
    branch = t.get("branch") or _worktree_branch(t.get("worktree"))
    if branch:
        for repo in repos_of(t):
            d = _gh(["pr", "list", "--repo", repo, "--head", branch, "--state", "all", "--json", "url,state,number,headRefOid"])
            if d is None:
                unknown = True
                continue
            for x in d:
                if x["url"] not in seen:
                    seen.add(x["url"])
                    out.append({**x, "head": x.get("headRefOid", ""), "repo": repo})
    if unknown and not out:
        return None
    return out

def acceptance(t):
    """'pass', 'fail' or '' (the ledger holds no acceptance result)."""
    v = str(t.get("verdict") or t.get("acceptance") or "")
    return "pass" if _PASS.match(v) else "fail" if _FAIL.match(v) else ""

def classify(t, prs):
    """-> (kind, ok). ok = the job's claim stands (merged, or passed by its acceptance)."""
    acc = acceptance(t)
    if any(p["state"] == "MERGED" for p in prs):
        return "merged", True
    if acc == "fail":
        return "acceptance failed", False
    if any(p["state"] == "OPEN" for p in prs):
        return "open", acc == "pass"
    if prs:
        return "closed", acc == "pass"
    return "no PR", acc == "pass"

def _answers(x, t):
    """-> True when job `x` came after job `t`, from the same brief, and runs or said done."""
    brief = str(t.get("brief") or "")
    return (bool(brief) and str(x.get("brief") or "") == brief and str(x.get("at") or "") > str(t.get("at") or "")
            and x.get("status") in ("started", "done"))


def superseded(led, t):
    """-> the id of a later job started from the same brief that runs or said done, or "". Such a job answers for
    the work now: the older job's "done, no pull request" is not started again (2026-12-23: three old jobs of one row
    were each started again, 60 minutes after they ended, while a newer job of that row had its pull request open)."""
    later = [i for i, x in (led or {}).items() if i != t.get("id") and _answers(x, t)]
    return max(later, default="")


def done_jobs(led, since=SINCE):
    lo = _t(since)
    return [t for t in led.values() if t.get("status") == "done" and _t(t.get("reported") or t.get("at")) >= lo]

def truth(led=None, since=SINCE, find=None):
    """-> {counts, rows:[{id, title, kind, ok, prs}], bad: n, unknown: [ids]}. find(t) -> list of PRs, or None when unreadable."""
    led = tasks.ledger() if led is None else led
    find = find or lookup
    rows, counts, unknown = [], dict.fromkeys(KINDS, 0), []
    for t in sorted(done_jobs(led, since), key=lambda x: x["id"]):
        prs = find(t)
        if prs is None:
            unknown.append(t["id"])
            continue
        kind, ok = classify(t, prs)
        counts[kind] += 1
        rows.append({"id": t["id"], "title": (t.get("title") or "")[:90], "kind": kind, "ok": ok,
                     "prs": [p["url"] for p in prs], "reported": t.get("reported") or t.get("at") or ""})
    return {"since": since, "total": len(rows), "counts": counts, "rows": rows, "unknown": unknown,
            "bad": sum(1 for r in rows if not r["ok"])}

def render(res, path=""):
    c = res["counts"]
    L = [f"{res['total']} jobs said done since {res['since']} -> {c['merged']} PR merged, {c['open']} PR still open, "
         f"{c['closed']} PR closed, {c['no PR']} with no PR at all, {c['acceptance failed']} acceptance failed"]
    L.append(f"NOT counted as done: {res['bad']} (not merged and no passing acceptance)")
    if res["unknown"]:
        L.append(f"NOT verified (GitHub unreadable): {len(res['unknown'])} job(s)")
    if path:
        L.append(f"Full list: {path}")
    return L

def write_list(res, directory=None):
    d = Path(directory) if directory else tasks.state_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / "job-truth.json"
    p.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return str(p)

def counted_done(led=None, since=SINCE, find=None):
    """The number sitreps and `fk progress` show instead of the raw 'done' count: (merged-or-accepted, claimed)."""
    r = truth(led, since, find)
    return r["total"] - r["bad"], r["total"]

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit task truth", description=__doc__)
    ap.add_argument("--since", default=SINCE)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = truth(since=a.since)
    path = write_list(res)
    if a.json:
        print(json.dumps({**res, "list": path}, indent=1, ensure_ascii=False))
    else:
        print("\n".join(render(res, path)))
        for r in res["rows"]:
            if not r["ok"]:
                print(f"  {r['kind']:<17} {r['id']}  {r['title']}  {' '.join(r['prs'])}")
        print("NEXT: the keeper (rule job_truth) puts open PRs through ci-wait --merge; fieldkit task truth --json for all rows")
    return 3 if res["bad"] else 0

def last_line():
    """One line for sitreps and `fk progress`, from the list `task truth` wrote last (no GitHub call): '' when none."""
    try:
        r = json.loads((tasks.state_dir() / "job-truth.json").read_text(encoding="utf-8"))
        return (f"jobs: {r['total'] - r['bad']} of {r['total']} said-done jobs reached main or passed acceptance "
                f"(merged {r['counts']['merged']}, open {r['counts']['open']}, no PR {r['counts']['no PR']}); run fk truth to refresh")
    except (OSError, ValueError, KeyError):
        return ""
