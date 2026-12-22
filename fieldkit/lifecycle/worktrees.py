# Version: 1.0.0 · updated 26-10-28-19-02
"""Every job in its own git worktree, made by itself and removed once its work is on origin (HARNESS-PLAN I8,
lesson 2026-10-28: Zero started 4 jobs in the cable listener's own checkout; only a line appended to each brief kept
them from switching branches under each other).

    make(repo, name)   a detached worktree at origin/main in the scratch root (wt-job-NAME); -> (path, why). Outside
                       git: (None, why), the job runs in place. In git but no tree: Refused (fail closed: running in
                       the shared checkout is the mistake this prevents)
    own(path, pid)     records the job's process next to it (wt-job-NAME.json), so reap never takes a live job's tree
    reap(repo)         removes each job worktree whose process is gone, whose tree is clean and whose HEAD origin has
                       (the branch was shipped, or nothing was committed); a tree with unshipped work stays, said

Only folders named wt-job-* directly in the scratch root that git lists as worktrees of `repo` are ever reaped, and
only when desk/saferemove.py approves (`git worktree remove`, no --force: a tree with changes is refused by git too).
"""
import json
import re
import subprocess
import time
from fieldkit import proc as fkproc
from pathlib import Path

PREFIX = "wt-job-"


class Refused(ValueError):
    """A git repository, but no worktree of its own for the job: the job is not started."""
SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _git(repo, *a, run=fkproc.run, timeout=None):
    """No time limit on local git (rules/CORE.md LONG HORIZON): on a busy disk `worktree add` takes minutes, and a job
    that stopped at 120 s was lost (2026-12-13 01:09). Only the network fetch may give up; its failure is harmless."""
    try:
        r = run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout)).strip()


def scratch_root():
    from ..scratch import root
    return Path(root())


def top(repo, run=fkproc.run):
    """-> the main checkout of the repository holding `repo`, or None when it is not in git."""
    rc, out = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir", run=run)
    return Path(out).parent if rc == 0 and out else None


FETCH_FRESH_S = 60       # a second job started within this time shares the first one's fetch


STAMP = "fieldkit-origin-fetched"      # written only after a full `git fetch origin`; FETCH_HEAD also moves for a side branch


def _stamp(main, run=fkproc.run):
    rc, out = _git(main, "rev-parse", "--git-common-dir", run=run)
    return (Path(main) / out / STAMP) if rc == 0 and out else None


def _fetched_lately(main, run=fkproc.run, now=None):
    """True when OUR full fetch of origin ended less than FETCH_FRESH_S ago; any doubt = fetch."""
    try:
        f = _stamp(main, run)
        return bool(f and f.is_file() and 0 <= (now or time.time()) - f.stat().st_mtime < FETCH_FRESH_S)
    except (OSError, ValueError, TypeError):
        return False


def _fetch_origin(main, run=fkproc.run):
    rc, _ = _git(main, "fetch", "--quiet", "origin", run=run, timeout=120)   # waiter: only the job start gives up; its failure is harmless
    if rc == 0:
        try:
            f = _stamp(main, run)
            if f:
                f.write_text("ok", encoding="utf-8")
        except OSError:
            pass


def make(repo, name, run=fkproc.run, root=None, fetch=True):
    """-> (path or None, why). None: `repo` is not in git, the job runs there and why says so. Raises Refused."""
    main = top(repo, run=run)
    if main is None:
        return None, f"{repo} is not in a git repository: the job runs there, in place"
    root = Path(root or scratch_root())
    path = root / (PREFIX + SAFE.sub("-", name)[:60])
    if path.exists():
        raise Refused(f"{path} already exists: a second job never shares a tree")
    if fetch and not _fetched_lately(main, run):
        _fetch_origin(main, run)
    base = "origin/main" if _git(main, "rev-parse", "--verify", "-q", "origin/main", run=run)[0] == 0 else "HEAD"
    root.mkdir(parents=True, exist_ok=True)
    rc, out = _git(main, "worktree", "add", "--detach", str(path), base, run=run)
    if rc != 0:
        raise Refused(f"git worktree add {path} failed: {out[:200]}")
    from ..pycache.core import warm_background
    warm_background(path)                    # P9: a job worktree has no bytecode; compile it in the background
    return path, f"own worktree {path} at {base} (detached: the job makes its branch)"


def own(path, pid, task=""):
    if path:
        Path(str(path) + ".json").write_text(json.dumps({"pid": pid, "task": task}), encoding="utf-8")


def _owner(path):
    try:
        return json.loads(Path(str(path) + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def listed(main, run=fkproc.run):
    """-> [(path, head sha)] of the worktrees git has for this repository."""
    rc, out = _git(main, "worktree", "list", "--porcelain", run=run)
    rows, path = [], None
    for line in out.splitlines() if rc == 0 else []:
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line.startswith("HEAD ") and path is not None:
            rows.append((path, line[5:].strip()))
    return rows


def _keep_captures(path):
    """A job whose checkout predates the shared capture store (2026-11-10) wrote its captures into its own
    state/capture: bring them into the shared store before the worktree is removed. Never stops the reap."""
    try:
        stray = Path(path) / "state" / "capture"
        if (stray / "journal.jsonl").is_file():
            from ..capture import store
            return store.Store().absorb(stray)
    except Exception:  # noqa: BLE001
        pass
    return None


def _keep_job_reports(path, main):
    """Job reports a job wrote into its own state/jobs (git-ignored, so `git worktree remove` deletes them) are
    copied into the main checkout's state/jobs before the tree goes (P76: job reports survive cleanup). A file
    already there with the same name is never overwritten. Never stops the reap. -> files copied, or None."""
    import shutil
    try:
        src = Path(path) / "state" / "jobs"
        if not src.is_dir():
            return None
        dst = Path(main) / "state" / "jobs"
        n = 0
        for f in src.rglob("*"):
            if not f.is_file():
                continue
            to = dst / f.relative_to(src)
            if to.exists():
                continue
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
            n += 1
        return n
    except Exception:  # noqa: BLE001
        return None


def reap(repo, run=fkproc.run, root=None, alive=None):
    """-> {"removed": [paths], "kept": [(path, why)], "told": [one plain line per removed tree]}."""
    if alive is None:
        from ..peers.peers import pid_alive as alive
    from ..desk import saferemove
    out = {"removed": [], "kept": [], "told": []}
    main = top(repo, run=run)
    if main is None:
        return out
    root = Path(root or scratch_root()).resolve()
    for path, _sha in listed(main, run=run):
        if path.parent.resolve() != root or not path.name.startswith(PREFIX):
            continue
        pid = _owner(path).get("pid")
        if not pid:
            out["kept"].append((str(path), "no process recorded for it"))
            continue
        try:
            running = alive(int(pid))
        except (OSError, ValueError):
            running = True
        if running:
            out["kept"].append((str(path), f"its job (PID {pid}) is running"))
            continue
        facts, why = saferemove.assess(path, run=run)     # the one set of conditions for a direct delete
        if facts is None:
            out["kept"].append((str(path), why or "not a git worktree"))
            continue
        with saferemove.one_at_a_time(str(path)):
            ok, line = saferemove.delete(facts, run=run)
        if ok:
            out["removed"].append(str(path))
            out["told"].append(line)
        else:
            out["kept"].append((str(path), line))
    return out
