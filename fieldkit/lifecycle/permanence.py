# Version: 1.0.0 · updated 26-11-15
"""PERMANENCE: no session's work is lost when the session ends (owner, 2026-11-15: "All these fixes, I bloody hope they
become a permanent part of Fieldkit and don't get lost as soon as the session ends. We do have a deterministic tool to
enforce that, don't we? If not it should be built.").

    fieldkit permanence check [--session SID|TRANSCRIPT] [--repo PATH ...] [--stale-hours H] [--json]

Work is permanent only when it is on main through a merged pull request. The check walks every git worktree of the
repositories `fieldkit sync` knows (Fieldkit, the hub, gorilla-firefox, Gorilla.Opencode, fieldkit.local.json sync.repos,
and --repo) and prints one line per finding:

    UNCOMMITTED  tracked changes, or untracked files not ignored by .gitignore (nothing under state/)
    UNPUSHED     commits not on the branch's upstream, or on no remote at all
    UNMERGED     a pushed branch not in main whose PR is open with no live ci-wait, closed without merge, or never opened
    WAITING      listed, no failure: an open PR with a live (or handed) ci-wait
    PARKED       listed, no failure: three OWN red rounds on the strongest allowed model parked the branch (fieldkit/method/strikes.py)

Every failure line ends with NEXT: the command that makes the work permanent. Exit 3 when there is a failure.
With --session only the worktrees that session touched count (the transcript's Edit / Write / NotebookEdit paths, its
first working folder when that is a linked worktree, and the folder of any Bash call that ran git commit/add/push or
`ship push`); in the shared main checkout only the files it edited itself count (another session's edits are not its own).

Hooks (all fail open: a broken check never traps a session):
    Stop hook (tokens/rotate.py stop_hook)   UNCOMMITTED or UNPUSHED blocks the turn's end once (stop_hook_active never
                                             loops); UNMERGED never blocks (ENDCHECK covers the open PR, ci-wait the rest)
    tool router (autopilot/toolrouter.py)    archive_session of a session, self included, is refused while its check
                                             has UNCOMMITTED or UNPUSHED findings
    keeper tick (lifecycle/keeper.py)        UNPUSHED or UNMERGED work older than 2 h is said in the room for Zero
                                             ("not mine" is no outcome), never a headless model

Reads git and, for a pushed branch that is not in main, `gh pr list`. Writes nothing. Windows and Linux.
"""
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
GIT_WORDS = re.compile(r"\bgit\s+(commit|add|push)\b|\bship\s+push\b")
BLOCKING = ("UNCOMMITTED", "UNPUSHED")
STALE_HOURS = 2.0
MAIN_NAMES = ("main", "master")


def _git(root, *args, timeout=30):
    """-> stdout of a git command in root, or None when it failed."""
    return _run_git(root, args, timeout)


def _status(root):
    """-> {branch, head, up, ahead, files}: all a scan always needs, from ONE git program. It was six side by side, at
    the end of every turn and for every work folder (2026-12-30). up is None without an upstream that exists."""
    got = {"branch": "", "head": "", "up": None, "ahead": 0, "files": []}
    upstream = ""
    for ln in (_git(root, "status", "--porcelain=v2", "--branch", "--ahead-behind", "-uall", "--no-renames") or "").splitlines():
        kind, _, rest = ln.partition(" ")
        if kind == "#":
            name, _, value = rest.partition(" ")
            if name == "branch.oid":
                got["head"] = "" if value == "(initial)" else value
            elif name == "branch.head":
                got["branch"] = value if got["head"] and value != "(detached)" else ""
            elif name == "branch.upstream":
                upstream = value
            elif name == "branch.ab":                     # said only when the upstream is still there
                got["up"], got["ahead"] = upstream, int(value.split()[0])
        elif kind in _BEFORE_PATH:
            got["files"].append(rest.split(" ", _BEFORE_PATH[kind])[-1])
    return got


_BEFORE_PATH = {"1": 7, "u": 9, "?": 0}                   # how many words git writes between the kind and the path


def _run_git(root, args, timeout=30):
    try:
        r = fkproc.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _gh_prs(root, branch):
    """-> [{number, state, url, headRefOid}] of the PRs whose head is the branch, or None when gh cannot say."""
    try:
        r = fkproc.run(["gh", "pr", "list", "--head", branch, "--state", "all", "--limit", "10", "--json",
                            "number,state,url,headRefOid,mergedAt"], cwd=str(root), capture_output=True, text=True,
                           timeout=40, encoding="utf-8", errors="replace")
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _gh_open_prs(root):
    """-> set of open PR headRefName strings for the repository, or None when gh cannot say."""
    try:
        r = fkproc.run(["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "headRefName"],
                       cwd=str(root), capture_output=True, text=True, timeout=40,
                       encoding="utf-8", errors="replace")
        if r.returncode != 0:
            return None
        return {p["headRefName"] for p in json.loads(r.stdout) if isinstance(p, dict) and p.get("headRefName")}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _head(wt):
    """-> the branch a worktree stands on, or its commit when it stands on none, read from its files (no subprocess);
    '' = unreadable."""
    dot = Path(wt) / ".git"
    try:
        if dot.is_file():
            dot = Path(wt) / dot.read_text(encoding="utf-8").strip()[7:].strip()
        head = (dot / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return head[16:] if head.startswith("ref: refs/heads/") else head if _COMMIT.fullmatch(head) else ""


_COMMIT = re.compile(r"[0-9a-f]{40,64}")
ASK_AT_ONCE = 400                                         # commits on one command line: Windows takes 32,000 characters


def _commits(repo, heads):
    """-> {commit: (its time, is it in origin/main)} for work folders that stand on no branch, in two git calls per 400.
    127 such folders were asked three things each, every half hour: 440 of the 568 programs of a scan (2026-12-30)."""
    default, out = _default_ref(repo) if heads else None, {}
    for i in range(0, len(heads) if default else 0, ASK_AT_ONCE):
        some = heads[i:i + ASK_AT_ONCE]
        times = _git(repo, "log", "--no-walk", "--format=%H %ct", *some)
        outside = _git(repo, "rev-list", *some, "--not", default)
        if times is None or outside is None:              # one commit git does not have: those folders are asked one by one
            continue
        left = set(outside.split())
        out.update({sha: (int(ct), sha not in left) for sha, ct in (row.split() for row in times.splitlines())})
    return out


def _branches(repo):
    """-> {branch: (time of its last commit, is it in origin/main)} for the whole repository, in two git calls. One pass
    asked git four things about each of 390 worktrees: 112 s before the keeper went on (2026-12-22)."""
    default = _default_ref(repo)
    every = _git(repo, "for-each-ref", "--format=%(committerdate:unix) %(refname:lstrip=2)", "refs/heads")
    merged = _git(repo, "for-each-ref", "--merged", default, "--format=%(refname:lstrip=2)", "refs/heads") if default else ""
    if every is None or merged is None:
        return {}
    inside = set(merged.splitlines())
    rows = (line.split(" ", 1) for line in every.splitlines() if " " in line)
    return {name: (int(ct), name in inside) for ct, name in rows if ct.isdigit()}


def _should_skip_keeper(wt, now, open_branches, known=None):
    """True when keeper should skip wt: under fieldkit-scratch, merged into origin/main, or >7d old with no open PR."""
    if "fieldkit-scratch" in wt.parts or "fieldkit-scratch" in wt.resolve().parts:
        return True
    branch = _head(wt)
    fact = (known or {}).get(branch)
    if fact:                                              # known from the two calls for the whole repository
        if branch in MAIN_NAMES:
            return False
        return fact[1] or (open_branches is not None and branch not in open_branches and now - fact[0] > 7 * 86400)
    branch = (_git(wt, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    if not branch or branch in MAIN_NAMES:
        return False
    default = _default_ref(wt)
    if default and _git(wt, "merge-base", "--is-ancestor", "HEAD", default) is not None:
        return True
    if open_branches is not None and branch not in open_branches:
        ct = (_git(wt, "log", "-1", "--format=%ct") or "").strip()
        if ct.isdigit() and (now - int(ct)) > 7 * 86400:
            return True
    return False


# ------------------------------------------------------------------ what a session touched

def _toplevel(path):
    """The worktree root holding a path (walks up to a .git file or folder; no subprocess), or None."""
    p = Path(path)
    if not p.is_absolute():                               # "C:/work" on Linux is relative: never the current folder
        return None
    for d in [p, *p.parents]:
        if (d / ".git").exists():
            return d
    return None


def _linked(root):
    """True for a linked worktree (its .git is a file): a worktree made for one job, whose changes are all its own."""
    return (Path(root) / ".git").is_file()


def transcript_for(session):
    """-> the transcript path for a session id (or a path), or None."""
    if not session:
        return None
    if Path(str(session)).is_file():
        return Path(session)
    base = Path.home() / ".claude" / "projects"
    hits = sorted(base.glob(f"*/{session}.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)
    return hits[0] if hits else None


def session_scope(transcript):
    """-> (roots, edited): the worktree roots a transcript touched and the absolute paths it edited. Never raises."""
    roots, edited, first = set(), set(), True
    try:
        with open(transcript, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"tool_use"' not in line and not (first and '"cwd"' in line):
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                cwd = d.get("cwd")
                if first and cwd:
                    first = False
                    top = _toplevel(cwd)
                    if top and _linked(top):
                        roots.add(top.resolve())
                c = (d.get("message") or {}).get("content")
                for b in c if isinstance(c, list) else []:
                    if b.get("type") != "tool_use":
                        continue
                    ti = b.get("input") or {}
                    if b.get("name") in EDIT_TOOLS:
                        fp = ti.get("file_path") or ti.get("notebook_path")
                        if fp:
                            top = _toplevel(Path(fp).parent)
                            if top:
                                roots.add(top.resolve())
                                edited.add(str(Path(fp).resolve()))
                    elif b.get("name") in ("Bash", "PowerShell") and cwd and GIT_WORDS.search(str(ti.get("command") or "")):
                        top = _toplevel(cwd)
                        if top:
                            roots.add(top.resolve())
    except OSError:
        pass
    return roots, edited


# ------------------------------------------------------------------ the findings

def worktrees(repo):
    """-> the worktree roots of one repository (the main checkout and every linked one)."""
    out = _git(repo, "worktree", "list", "--porcelain")
    roots = [Path(x[9:]) for x in (out or "").splitlines() if x.startswith("worktree ")]
    return [r for r in roots if r.is_dir()] or [Path(repo)]


def _common(root):
    """-> the git directory a worktree root shares with its repository, read from the files (no subprocess), or None."""
    dot = Path(root) / ".git"
    try:
        if dot.is_file():
            text = dot.read_text(encoding="utf-8").strip()
            if not text.startswith("gitdir:"):
                return None
            dot = Path(root) / text[7:].strip()
            shared = dot / "commondir"
            if shared.is_file():
                dot = dot / shared.read_text(encoding="utf-8").strip()
        return dot.resolve() if dot.is_dir() else None
    except OSError:
        return None


def _candidates(repos, scope):
    """-> the worktrees to look at. Without a session scope git lists every one. With it, only the touched roots that
    belong to a known repository, matched from files: the Stop hook has no time for a `git worktree list` per repo."""
    if scope is None:
        for repo in repos:
            yield from worktrees(repo)
        return
    if not scope:
        return
    for repo in repos:
        common = _common(repo)
        if common:
            yield from (r for r in sorted(scope) if _common(r) == common)


def _default_ref(root):
    for ref in ("origin/main", "origin/master"):
        if _git(root, "rev-parse", "--verify", "--quiet", ref) is not None:
            return ref
    return None


def _after(merged_at, commit_ts):
    """True when the PR was merged at or after the commit was made: a merged PR's headRefOid may be the merge commit."""
    try:
        import datetime
        t = datetime.datetime.fromisoformat(str(merged_at).replace("Z", "+00:00")).timestamp()
        return t >= int(commit_ts)
    except (ValueError, TypeError):
        return False


def _in_main(root):
    """True or False, one git call; None = there is no origin/main or origin/master to ask about."""
    for ref in ("origin/main", "origin/master"):
        left = _git(root, "rev-list", "--count", "--max-count=1", "HEAD", "--not", ref)
        if left is not None:
            return left.strip() == "0"
    return None


def _age_h(root, now, t=None):
    t = (_git(root, "log", "-1", "--format=%ct") or "").strip() if t is None else t
    return round((now - int(t)) / 3600, 1) if t.isdigit() else 0.0


def _changes(root, seen, edited, only_edited):
    """-> the changed paths (relative) of a worktree: tracked changes and untracked, not ignored, nothing under state/."""
    files = []
    for path in seen:
        rel = path.strip().strip('"')
        if not rel or rel.replace("\\", "/").startswith("state/"):
            continue
        if only_edited and str((Path(root) / rel).resolve()) not in edited:
            continue
        files.append(rel)
    return files


def _alive(num, alive):
    from ..method import ci_wake
    return ci_wake.running(num, None, alive or ci_wake.pid_alive) or (ci_wake.waits_dir() / "handed" / f"pr-{num}.json").is_file()


def scan_worktree(root, edited=None, only_edited=False, now=None, gh=None, alive=None, parked=None, blocking_only=False):
    """-> the findings of one worktree: [{kind, root, branch, detail, next, age_h, blocking}]. blocking_only: the caller
    reads only UNCOMMITTED and UNPUSHED (the Stop hook, the archive refusal, the pool), so the gh pr list is never asked."""
    now = time.time() if now is None else now
    gh = gh or _gh_prs
    root = Path(root)
    here = _status(root)
    branch, head, up = here["branch"], here["head"], here["up"]
    label = branch or "(detached)"
    out = []

    def add(kind, detail, nxt, age=0.0):
        out.append({"kind": kind, "root": str(root), "branch": branch, "detail": detail, "next": nxt, "age_h": age,
                    "blocking": kind in BLOCKING})
    files = _changes(root, here["files"], edited or set(), only_edited)
    if files:
        add("UNCOMMITTED", f"{len(files)} file(s): {', '.join(files[:4])}{' ...' if len(files) > 4 else ''}",
            f'cd "{root}" && git add -A && git commit -m "WHY" && fieldkit ship push --auto')
    if up is not None:
        n = str(here["ahead"])
        why = f"{n} commit(s) ahead of {up}"
    else:
        n = (_git(root, "rev-list", "--count", "HEAD", "--not", "--remotes") or "0").strip()
        why = f"{n} commit(s) on no remote (no upstream)"
    if n.isdigit() and int(n) > 0:
        add("UNPUSHED", why, f'cd "{root}" && fieldkit ship push --auto', _age_h(root, now))
    elif not blocking_only and branch and branch not in MAIN_NAMES and _in_main(root) is False \
            and (up == f"origin/{branch}" or _git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}") is not None):
        prs = gh(root, branch)
        if prs is None:
            return out                                    # gh cannot say: no finding (fail open), the keeper tries again
        ct = (_git(root, "log", "-1", "--format=%ct") or "0").strip()
        merged = [p for p in prs if p.get("state") == "MERGED" and (p.get("headRefOid") == head or _after(p.get("mergedAt"), ct))]
        if merged:
            return out
        age = _age_h(root, now, ct)
        op = [p for p in prs if p.get("state") == "OPEN"]
        if parked and parked(branch):
            add("PARKED", f"{label}: parked: its own CI failures beat every model allowed now, left for the owner or a stronger model", "fieldkit ship ci-wait --help", age)
        elif op:
            num = op[0]["number"]
            if _alive(num, alive):
                add("WAITING", f"{label}: {op[0]['url']} has a ci-wait", f"fieldkit ship ci-wait --merge {num}", age)
            else:
                add("UNMERGED", f"{label}: {op[0]['url']} is open and no ci-wait is running", f"fieldkit ship ci-wait --merge {num}", age)
        elif prs:
            add("UNMERGED", f"{label}: PR {prs[0].get('url') or prs[0]['number']} {prs[0].get('state', '').lower()} without its commits in main",
                f'cd "{root}" && fieldkit ship push --auto', age)
        else:
            add("UNMERGED", f"{label}: pushed, never opened as a PR", f'cd "{root}" && fieldkit ship push --auto', age)
    return out


def scan(repos=None, session=None, now=None, gh=None, alive=None, parked=None, gh_open=None, *, keeper=False, blocking_only=False):
    """-> every finding. session = a transcript path (scope to what it touched), repos = extra repository roots."""
    from ..core import sync
    if parked is None:
        try:
            from ..method import strikes
            parked = strikes.parked_for
        except Exception:  # noqa: BLE001
            parked = None
    now_val = time.time() if now is None else now
    roots_scope, edited = None, set()
    if session:
        roots_scope, edited = session_scope(session)
    repo_list = list(sync.repos(extra=repos or ()))
    open_branches = None
    if keeper and session is None and repo_list:
        open_branches = (gh_open or _gh_open_prs)(repo_list[0])
    gh_fn = gh
    if gh_fn is None and session is None and open_branches is not None:
        gh_fn = lambda r, b: ([{"number": 0, "state": "OPEN", "url": ""}] if b in open_branches else [])
    found, seen = [], set()
    checked, skipped, known = 0, 0, {}
    trees = list(_candidates(repo_list, roots_scope))
    for wt in trees if keeper and session is None else ():
        known.setdefault(_common(wt), []).append(wt)
    known = {shared: {**_branches(at[0]), **_commits(at[0], sorted({h for h in map(_head, at) if _COMMIT.fullmatch(h)}))}
             for shared, at in known.items()}
    for wt in trees:
        key = str(wt.resolve())
        if key in seen:
            continue
        seen.add(key)
        if roots_scope is not None and wt.resolve() not in roots_scope:
            continue
        if keeper and session is None and _should_skip_keeper(wt, now_val, open_branches, known[_common(wt)]):
            skipped += 1
            continue
        checked += 1
        only = roots_scope is not None and not _linked(wt)
        try:
            found += scan_worktree(wt, edited, only, now_val, gh_fn, alive, parked, blocking_only)
        except Exception:  # noqa: BLE001 - one broken worktree never hides the others
            continue
    if keeper:
        print(f"keeper: checked {checked}, skipped {skipped} worktrees")
    return found


def line(f):
    return f"{f['kind']:<11} {f['root']} [{f['branch'] or '(detached)'}]: {f['detail']} NEXT: {f['next']}"


def _scan_blocking(**kw):
    return scan(blocking_only=True, **kw)


def blocking(found):
    return [f for f in found if f["blocking"]]


def stop_reasons(transcript, scan_fn=None):
    """-> the end-of-turn reasons for the Stop hook ([] = the turn may end). Never raises."""
    try:
        fs = blocking((scan_fn or _scan_blocking)(session=transcript))
        return [f"PERMANENCE: {line(f)}" for f in fs]
    except Exception:  # noqa: BLE001
        return []


def archive_refusal(call, scan_fn=None, records=None):
    """-> the refusal for an archive_session call whose session has UNCOMMITTED or UNPUSHED work, else None."""
    try:
        if not str(call.get("tool_name") or "").endswith("archive_session"):
            return None
        target = str((call.get("tool_input") or {}).get("session_id") or "self")
        tp = call.get("transcript_path")
        if target != "self":
            from . import nested
            recs = nested.load_records() if records is None else records
            cli = (recs.get(target) or {}).get("cliSessionId")
            tp = transcript_for(cli) if cli else None
        if not tp:
            return None
        fs = blocking((scan_fn or _scan_blocking)(session=tp))
        if not fs:
            return None
        from .archive_override import tail
        return tail("ARCHIVE REFUSED (fieldkit permanence): work that would be lost with this session: "
                    + " | ".join(line(f) for f in fs[:4]) + ". Make it permanent, then archive")
    except Exception:  # noqa: BLE001
        return None


def stale(found, hours=STALE_HOURS):
    """-> the UNPUSHED and UNMERGED findings older than `hours` (the keeper says them in the room)."""
    return [f for f in found if f["kind"] in ("UNPUSHED", "UNMERGED") and f["age_h"] >= hours]


def tidy_status_quiet(repo=None):
    """Run `fieldkit tidy status --quiet` and return its headline line, or '' on error (fail open)."""
    import io
    import contextlib
    try:
        from ..tidy import cli as tidy_cli
        argv = ["status", "--quiet"]
        if repo:
            argv += ["--repo", str(repo)]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            tidy_cli.main(argv)
        lines = [ln.strip() for ln in buf.getvalue().splitlines() if ln.strip()]
        return lines[0] if lines else ""
    except Exception:  # noqa: BLE001 - fail open: never break permanence check
        return ""


def unshipped_list(found):
    """G18.3: -> one row per work folder that holds work not on GitHub: {folder, job, branch, kind, detail}. `job` is the
    job id when the folder is a job's (wt-job-T-...). UNCOMMITTED / UNPUSHED / UNMERGED only; nothing is changed."""
    rows = []
    for f in found:
        if f["kind"] not in ("UNCOMMITTED", "UNPUSHED", "UNMERGED"):
            continue
        m = re.search(r"(T-\d{8}-\d{6}-[0-9a-f]{6})", str(f["root"]))
        rows.append({"folder": f["root"], "job": m.group(1) if m else "", "branch": f.get("branch") or "(detached)",
                     "kind": f["kind"], "detail": f["detail"]})
    return rows


def _live_inside(root):
    """-> pids of live processes whose working folder is inside root (psutil; [] when it cannot tell on this system)."""
    try:
        import psutil
    except ImportError:
        return []
    base = os.path.normcase(os.path.abspath(str(root)))
    out = []
    for p in psutil.process_iter(["pid"]):
        try:
            cwd = os.path.normcase(os.path.abspath(p.cwd()))
        except Exception:
            continue
        if cwd == base or cwd.startswith(base + os.sep):
            out.append(p.pid)
    return out


def may_remove(root, found=None, live=None):
    """G18.3 rule: a session folder may be removed only on proof. -> (ok, why). Proof: it holds no unshipped work (no
    UNCOMMITTED / UNPUSHED / UNMERGED / WAITING / PARKED finding: the work is on origin and the tree is clean) and no
    live process runs inside. Anything uncertain says no. This only answers; the caller recycles (fieldkit size recycle)."""
    root = str(root)
    if not Path(root).is_dir():
        return False, "no such folder"
    if found is None:
        found = scan_worktree(root)
    mine = [f for f in found if str(f["root"]) == root]
    if mine:
        return False, f"{mine[0]['kind']}: {mine[0]['detail']}"
    pids = (live or _live_inside)(root)
    if pids:
        return False, f"live process inside: {', '.join(map(str, pids[:5]))}"
    return True, "work on origin, clean, no live process inside"


def leftovers(repo, porcelain=None):
    """G18.3 stage 3: -> what no worktree listing covers. ORPHAN: a wt-* folder beside the linked worktrees that git
    no longer lists (its work may never have reached GitHub: shown, never deleted). RECORD: a worktree record git calls
    prunable, its folder gone (`git worktree prune` clears it). Reads only."""
    text = _git(repo, "worktree", "list", "--porcelain") if porcelain is None else porcelain
    listed, rows, cur = set(), [], None
    for ln in (text or "").splitlines():
        if ln.startswith("worktree "):
            cur = Path(ln[9:])
            listed.add(os.path.normcase(str(cur)))
        elif ln.startswith("prunable") and cur is not None:
            rows.append({"folder": str(cur), "kind": "RECORD", "detail": "record with no folder",
                         "next": f"git -C {repo} worktree prune"})
    parents = {Path(x).parent for x in listed} - {Path(repo).parent}
    for par in sorted(parents):
        for d in sorted(par.glob("wt-*")) if par.is_dir() else ():
            if d.is_dir() and os.path.normcase(str(d)) not in listed:
                rows.append({"folder": str(d), "kind": "ORPHAN", "detail": "folder git no longer lists",
                             "next": f"fieldkit permanence may-remove {d}"})
    return rows


def write_unshipped(found, path=None, extra=()):
    """Write the list for Zero (state/coordination/unshipped-folders.json); -> the path. Deletes nothing.
    extra = leftovers() rows (folders git no longer lists, records with no folder)."""
    from ..tokens.rotate import coordination_dir
    path = Path(path) if path else coordination_dir() / "unshipped-folders.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "folders": unshipped_list(found),
                                "leftovers": list(extra)}, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit permanence", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["check", "may-remove"])
    ap.add_argument("folder", nargs="?", help="may-remove: the session folder to judge")
    ap.add_argument("--session", help="a session id or a transcript path: only the worktrees it touched")
    ap.add_argument("--repo", action="append", default=[], help="one more repository (repeatable)")
    ap.add_argument("--stale-hours", type=float, default=None, help="list only UNPUSHED/UNMERGED work older than this")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-list", action="store_true",
                    help="write the folders with unshipped work (job, branch, what is not on GitHub) for Zero to "
                         "state/coordination/unshipped-folders.json; nothing is deleted")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    if a.action == "may-remove":
        if not a.folder:
            print("permanence: may-remove needs a folder\nNEXT: fieldkit permanence may-remove FOLDER")
            return 2
        ok, why = may_remove(a.folder)
        print(("YES " if ok else "NO ") + why + ("\nNEXT: fieldkit size recycle " + a.folder if ok else "\nNEXT: leave it"))
        return 0 if ok else 3
    tp = None
    if a.session:
        tp = transcript_for(a.session)
        if tp is None:
            from fieldkit.readable import err as _err
            _err(f"permanence: no transcript for session {a.session}\nNEXT: fieldkit permanence check")
            return 2
    found = scan(a.repo, tp)
    if a.stale_hours is not None:
        found = stale(found, a.stale_hours)
    bad = [f for f in found if f["kind"] in ("UNCOMMITTED", "UNPUSHED", "UNMERGED")]
    if a.write_list:
        from ..core import sync
        extra = [r for repo in sync.repos(extra=a.repo or ()) for r in leftovers(repo)]
        out = write_unshipped(found, extra=extra)
        print(f"unshipped list: {len(unshipped_list(found))} folder(s), {len(extra)} leftover(s) in {out}")
    tidy_line = tidy_status_quiet(a.repo[0] if a.repo else None)
    if a.json:
        print(json.dumps({"findings": found, "ok": not bad, "tidy": tidy_line}, indent=1, ensure_ascii=False))
    else:
        print("\n".join(line(f) for f in found) or "permanence: nothing lost, nothing waiting")
        if tidy_line:
            print(tidy_line)
        print("PERMANENCE: " + (f"{len(bad)} finding(s)" if bad else "OK") + "\nNEXT: " +
              (bad[0]["next"] if bad else "nothing"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
