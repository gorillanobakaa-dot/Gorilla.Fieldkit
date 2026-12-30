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
import functools
import hashlib
import json
import os
import re
import subprocess
import time
from fieldkit import proc as fkproc
from pathlib import Path

PREFIX = "wt-job-"
REPO = Path(__file__).resolve().parents[2]


class Refused(ValueError):
    """A git repository, but no worktree of its own for the job: the job is not started."""
SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _git(repo, *a, env=None, run=fkproc.run, timeout=None):
    """No time limit on local git (rules/CORE.md LONG HORIZON): on a busy disk `worktree add` takes minutes, and a job
    that stopped at 120 s was lost (2026-12-13 01:09). Only the network fetch may give up; its failure is harmless."""
    try:
        r = run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=timeout, **({"env": env} if env else {}))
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
        # -2: a file written this instant can carry a time a tick AHEAD of the clock (Windows), 2 s on a FAT stick
        return bool(f and f.is_file() and -2 <= (now or time.time()) - f.stat().st_mtime < FETCH_FRESH_S)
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


#: the two lines in which the harness itself names the open pull request a job works on: the title of a repair brief
#: (keeper.fix_brief, keeper.conflict_brief) and the section about earlier work (slotfill.continue_text)
PR_BRANCH = re.compile(r"^# (?:Fix the red CI of|Repair) PR \d+ \(([^\s()]+)\)|\(branch ([^\s()]+)\) is open: work on THAT branch", re.M)


def pr_branch(brief):
    """-> the branch of the one pull request a brief is about; "" when it names none, or several."""
    found = {a or b for a, b in PR_BRANCH.findall(brief or "")}
    return found.pop() if len(found) == 1 else ""


def _stand_on(main, path, branch, run, env):
    """Put the new folder on `branch` of GitHub. -> the plain words for it. Commits that stand only on the branch here
    are kept as they are; a branch another folder holds is never taken from it."""
    ref = f"refs/remotes/origin/{branch}"
    if _git(main, "rev-parse", "--verify", "-q", ref, run=run)[0]:
        return f"detached: GitHub has no branch {branch}"
    rc, said = _git(main, "worktree", "list", "--porcelain", run=run)
    for block in said.split("\n\n") if rc == 0 else []:
        if f"branch refs/heads/{branch}" in block.splitlines():
            return f"detached: {block.splitlines()[0].removeprefix('worktree ')} holds the branch {branch}"
    here = _git(main, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", run=run)[0] == 0
    ahead = here and _git(main, "merge-base", "--is-ancestor", f"refs/heads/{branch}", ref, run=run)[0] != 0
    rc, out = _git(path, "switch", "--quiet", *((branch,) if ahead else ("-C", branch, f"origin/{branch}")), run=run, env=env)
    if rc:
        return f"detached: git did not switch to {branch}: {out[:160]}"
    return f"on its pull request's branch {branch}" + (", with commits GitHub does not have" if ahead else "")


def make(repo, name, run=fkproc.run, root=None, fetch=True, branch=""):
    """`branch`: the pull request's branch the folder stands on from the start (G19.155: two jobs committed on no branch
    and their push was refused).
    -> (path or None, why). None: `repo` is not in git, the job runs there and why says so. Raises Refused."""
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
    # G18.107: the checkout hook compiled the whole tree while the keeper waited (3 s a job, 25 s on a busy disk), then
    # warm_background compiled it again. The hook now leaves the compile to that one detached process.
    later = dict(os.environ, FIELDKIT_COMPILE_LATER="1", FIELDKIT_GENERATE_LATER="1")
    from . import spares
    if not spares.take(main, path, base, root, run=run, env=later):       # one made ahead: 2 s; else all files are written
        rc, out = _git(main, "worktree", "add", "--detach", str(path), base, run=run, env=later)
        if rc != 0:
            raise Refused(f"git worktree add {path} failed: {out[:200]}")
    stands = _stand_on(main, path, branch, run, later) if branch else "detached: the job makes its branch"
    from ..pycache.core import warm_background
    warm_background(path)                    # P9: a job worktree has no bytecode; compile it in the background
    return path, f"own worktree {path} at {base} ({stands})"


def maker(brief, made_by=None):
    """-> what makes the folder of the job with this brief (`made_by`, else make): a job for an open pull request stands
    on that branch."""
    onto, fn = pr_branch(brief), made_by or make
    return functools.partial(fn, branch=onto) if onto else fn


def own(path, pid, task=""):
    if path:
        Path(str(path) + ".json").write_text(json.dumps({"pid": pid, "task": task}), encoding="utf-8")


def _owner(path):
    try:
        return json.loads(Path(str(path) + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_LISTS = {}                # repository -> (signature, answer): the last few answers of `git worktree list`


def _list_sign(main):
    """-> what the answer of `git worktree list` rests on: each linked worktree's name and its HEAD and gitdir files (time,
    size), plus the main HEAD; None when that cannot be read (then git is asked). A folder added or removed, or a branch
    taken in another folder, changes it, so a remembered answer is never older than a change (G19.132)."""
    try:
        git = Path(main) / ".git"
        base = git / "worktrees"
        parts = [(".", *_time_size(git / "HEAD"))]
        if base.is_dir():
            parts += [(d.name, *_time_size(d / "HEAD"), *_time_size(d / "gitdir")) for d in sorted(base.iterdir())]
        return tuple(parts)
    except OSError:
        return None


def _time_size(p):
    st = p.stat()
    return st.st_mtime_ns, st.st_size


def worktree_list(main, run=fkproc.run):
    """-> (returncode, text) of `git worktree list --porcelain`, asked once per state of the folders: a round that
    reads it 18 times starts one program (G19.132). A caller that hands its own `run` always asks."""
    sig = _list_sign(main) if run is fkproc.run else None
    hit = _LISTS.get(str(main))
    if sig is not None and hit and hit[0] == sig:
        return hit[1]
    answer = _git(main, "worktree", "list", "--porcelain", run=run)
    if sig is not None and answer[0] == 0:
        while len(_LISTS) >= 4:
            _LISTS.pop(next(iter(_LISTS)))
        _LISTS[str(main)] = (sig, answer)
    return answer


def listed(main, run=fkproc.run):
    """-> [(path, head sha)] of the worktrees git has for this repository."""
    rc, out = worktree_list(main, run=run)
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


REAP_PER_ROUND = 8        # folders deleted in one pass: each holds about 5,000 files, so a 5400 rpm disk stays usable;
                          # 8 every ten minutes is over a thousand a day (2026-12-22: 181 job folders stood)
LOOK_PER_ROUND = 16       # folders git is asked about in one pass (0.3 s each, measured on 181): a status read waits
                          # for this; the next pass goes on where this one stopped
REAP_BG = 32              # folders ONE background pass of the keeper deletes, over every project together: nobody waits
                          # for it, and 32 every ten minutes is 4,600 a day, above the 2,000 jobs a day the harness aims at
LOOK_BG = 48              # folders it asks git about, per project; the next pass goes on from there. One look is 0.8 s
                          # here (measured on 12 folders, 2026-12-22), several seconds on a 5400 rpm disk: 48 is 40 s
                          # here and a few minutes there. With 16, a pass looked mostly at folders that must stay (131
                          # ended jobs, about 80 of them kept for a reason; 0 folders deleted in 90 minutes)
DONE = ("done", "merged", "cancelled")


class Jobs:
    """The job ledger for one pass. The current month is asked first; the older files (4.8 MB on 2026-12-22) are read
    once, only when a folder's job is not in the current one, and only the jobs asked about are kept."""

    def __init__(self, wanted=()):
        self.wanted, self.now, self.old = set(wanted), None, None

    def get(self, tid):
        from . import tasks
        if self.now is None:
            self.now = tasks.ledger()
        if tid in self.now:
            return self.now[tid]
        if self.old is None:
            old = {}
            for path in tasks.ledger_files():
                if path == tasks.ledger_path():
                    continue
                with open(path, encoding="utf-8", errors="replace") as fh:      # an unreadable file raises: unknown
                    for line in fh:
                        try:
                            r = json.loads(line)
                        except ValueError:
                            continue
                        if r.get("id") in self.wanted or r.get("id") == tid:
                            old.setdefault(r["id"], {}).update({k: v for k, v in r.items() if v not in (None, "")})
            self.old = old
        return self.old.get(tid)


def job_state(task_id, alive, jobs=None, path=None):
    """What the lease and the job ledger say about the job a folder is named for -> "live", "done", "stopped" or
    None (no such job: nothing is known). A job whose result is not judged yet is live: its check runs in the
    folder. A job that waited for the model login is relaunched with no record beside
    its folder (38 of 91 such folders on 2026-12-22, kept forever); the ledger knows every start, relaunch and end.
    Any error answers "live": a doubt never deletes."""
    try:
        from . import joblease, tasks
        held = joblease.read(task_id)
        if (held and joblease.live(held, alive=alive)[0]) or (path and joblease.holder(str(path), alive=alive)):
            return "live"                                  # its own runner, or another job (a repair, a check) in it
        t = (jobs or Jobs()).get(task_id)
        if not t:
            return None
        if tasks.is_live(t, time.time(), alive) or t.get("checking") or tasks.being_checked(task_id):
            return "live"
        if t.get("status") in ("started", "done") and t.get("accept") and not t.get("verdict"):
            return "live"                                  # 2026-12-22: two merged jobs read as failed, because
                                                           # their acceptance command had no folder left to start in
        return "done" if t.get("status") in DONE else "stopped"
    except Exception:  # noqa: BLE001
        return "live"


def _state_file(name):
    from .tasks import state_dir
    return state_dir() / name


def _note_removed(facts, sha, task, log=None, kept_at=None):
    """One line per deleted folder, so it can be made again: where, which job, which commit, the command (for a folder
    whose work was kept: its RESTORE.txt, since the commit alone is not all of it). Never raises."""
    try:
        row = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "path": facts["path"], "task": task, "head": sha,
               "ref": facts["ref"], "bytes": facts["bytes"],
               "restore": f'git -C "{facts["main"]}" worktree add "{facts["path"]}" {sha}'}
        if kept_at:
            row["restore_txt"] = str(Path(kept_at) / "RESTORE.txt")
            row["restore"] = "run the lines in " + row["restore_txt"]
        with open(log or _state_file("reaped.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001
        pass


CACHE_PARTS = ("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", "target")
IGNORED_MAX = 200 * 1024 * 1024
KEPT_STAYS = ("its work is kept (RESTORE.txt beside it); the folder stays until the owner allows removing folders "
              "whose work is not on GitHub")


def remove_kept_work_allowed():
    """The setting `lifecycle.remove_kept_work` (fieldkit.local.json), default false: the owner's yes for deleting a
    folder whose work is only in the kept files and not on GitHub."""
    try:
        from ..core import settings
        s = settings.local_settings()
        v = s.get("lifecycle.remove_kept_work")
        if v is None and isinstance(s.get("lifecycle"), dict):
            v = s["lifecycle"].get("remove_kept_work")
        return v is True
    except Exception:  # noqa: BLE001 - no settings file: the default is off
        return False


def _gitb(p, *a, run, env=None):
    """-> (returncode, stdout bytes, stderr text); a call that cannot start is returncode 1."""
    try:
        r = run(["git", "-C", str(p), *a], capture_output=True, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, b"", str(e)
    err = r.stderr if isinstance(r.stderr, str) else (r.stderr or b"").decode("utf-8", "replace")
    return r.returncode, r.stdout or b"", err.strip()


def _all_there(out, files):
    """Every file the proof names is still in the kept folder, at its size. A missing file raises OSError."""
    return bool(files) and all((out / name).stat().st_size == size for name, size in files.items())


def keep_work(path, main, task, run=fkproc.run, dest=None, base=None):
    """Keep AND PROVE the work of a job folder (G17.71): its commits not on origin in a bundle, its changes and new
    files in a patch, its ignored files copied, RESTORE.txt, KEPT.json last. -> (folder, "") when kept and proved,
    else (None, one plain sentence) and no KEPT.json. Nothing is pushed; the folder's own index is never touched."""
    import hashlib
    import shutil
    import tempfile
    try:
        p = Path(path)
        out = Path(dest or _state_file("kept-work")) / SAFE.sub("_", task)
        rc, head, err = _gitb(p, "rev-parse", "HEAD", run=run)
        head = head.decode("utf-8", "replace").strip()
        if rc != 0 or not head:
            return None, f"could not read HEAD: {err}"
        rc, dirty, err = _gitb(p, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", run=run)
        if rc != 0:
            return None, f"could not read the status: {err}"
        rc, ign, err = _gitb(p, "ls-files", "--others", "--ignored", "--exclude-standard", "-z", run=run)
        if rc != 0:
            return None, f"could not list the ignored files: {err}"
        keep = []
        for name in ign.decode("utf-8", "surrogateescape").split("\0"):
            if name and not (set(name.replace("\\", "/").split("/")) & set(CACHE_PARTS)) and not name.endswith(".pyc"):
                keep.append(name)
        notin = [base] if base else ["--remotes=origin"]
        rc, commits, err = _gitb(p, "rev-list", "HEAD", "--not", *notin, run=run)
        if rc != 0:
            return None, f"could not count the commits: {err}"
        ahead = len(commits.split())
        # the key: which commits origin lacks (a branch deleted there changes it), and the state of every file. The
        # status alone reads the same after a second edit of the same file.
        h = hashlib.sha256(head.encode() + b"\0" + dirty + b"\0" + commits)
        changed = [(e[3:], e[:2]) for e in dirty.decode("utf-8", "surrogateescape").split("\0") if e]
        for name, xy in sorted(changed):
            try:
                st = (p / name).lstat()
                now = f"{st.st_mode}\0{st.st_size}\0{st.st_mtime_ns}"
            except OSError as e:
                if "D" not in xy:                          # git sees it, Python cannot: a later edit would go unseen
                    return None, f"could not read the changed file {name}: {e}"
                now = "missing"
            h.update(f"\0{name}\0{now}".encode("utf-8", "surrogateescape"))
        for name in sorted(keep):
            try:
                st = (p / name).stat()
            except OSError as e:
                return None, f"could not read the ignored file {name}: {e}"
            h.update(f"\0{name}\0{st.st_size}\0{st.st_mtime_ns}".encode("utf-8", "surrogateescape"))
        key = h.hexdigest()
        kj = out / "KEPT.json"
        try:
            old = json.loads(kj.read_text(encoding="utf-8"))
            if old.get("key") == key and old.get("proved") is True and _all_there(out, old.get("files")):
                return out, ""
        except (OSError, ValueError, AttributeError):
            pass
        out.mkdir(parents=True, exist_ok=True)
        if kj.exists():
            kj.unlink()                                    # first: a half-written set is never taken for a proved one
        for name in ("work.bundle", "work.patch", "RESTORE.txt"):
            if (out / name).exists():
                (out / name).unlink()
        shutil.rmtree(out / "ignored", ignore_errors=True)
        tid = SAFE.sub("_", task)
        bundle = out / "work.bundle"
        if ahead > 0:
            rc, _, err = _gitb(p, "bundle", "create", str(bundle), "HEAD", "--not", *notin, run=run)
            if rc != 0:
                return None, f"git bundle failed: {err}"
            rc, _, err = _gitb(p, "bundle", "verify", str(bundle), run=run)
            if rc != 0:
                return None, f"the bundle does not verify: {err}"
            rc, heads, err = _gitb(p, "bundle", "list-heads", str(bundle), run=run)
            if rc != 0 or head not in heads.decode("utf-8", "replace"):
                return None, "the bundle does not hold the commit the folder is at"
        rc, gd, err = _gitb(p, "rev-parse", "--path-format=absolute", "--git-dir", run=run)
        gd = gd.decode("utf-8", "replace").strip()
        if rc != 0 or not gd:
            return None, f"could not find its git folder: {err}"
        patch = out / "work.patch"
        with tempfile.TemporaryDirectory(prefix="fk-keep-") as tmp:
            idx1, idx2 = str(Path(tmp) / "index1"), str(Path(tmp) / "index2")
            if (Path(gd) / "index").is_file():
                shutil.copyfile(Path(gd) / "index", idx1)
            e1 = dict(os.environ, GIT_INDEX_FILE=idx1)
            rc, _, err = _gitb(p, "add", "-A", run=run, env=e1)
            if rc != 0:
                return None, f"git add failed: {err}"
            rc, tree1, err = _gitb(p, "write-tree", run=run, env=e1)
            if rc != 0:
                return None, f"git write-tree failed: {err}"
            tree1 = tree1.decode().strip()
            rc, staged, err = _gitb(p, "ls-files", "-s", run=run, env=e1)
            if rc != 0:
                return None, f"git ls-files failed: {err}"
            if any(ln.startswith(b"160000") for ln in staged.splitlines()):
                return None, "another git repository is inside it"
            rc, diff, err = _gitb(p, "diff", "--cached", "--binary", "--full-index", head, run=run, env=e1)
            if rc != 0:
                return None, f"git diff failed: {err}"
            e2 = dict(os.environ, GIT_INDEX_FILE=idx2)
            rc, _, err = _gitb(p, "read-tree", head, run=run, env=e2)
            if rc != 0:
                return None, f"git read-tree failed: {err}"
            if diff:
                patch.write_bytes(diff)
                rc, _, err = _gitb(p, "apply", "--cached", str(patch), run=run, env=e2)
                if rc != 0:
                    return None, f"the patch does not apply: {err}"
            rc, tree2, err = _gitb(p, "write-tree", run=run, env=e2)
            if rc != 0 or tree2.decode().strip() != tree1:
                return None, "the patch does not rebuild the same files"
        total = 0
        for name in keep:
            total += (p / name).stat().st_size
        if total > IGNORED_MAX:
            return None, "its ignored files are over 200 MB"
        for name in keep:
            to = out / "ignored" / name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p / name, to)
            if to.stat().st_size != (p / name).stat().st_size:
                return None, f"the copy of {name} is not the same size"
        old_dir, here = p.as_posix(), out.as_posix()
        n, steps = 0, []
        def add(cmd):
            nonlocal n
            n += 1
            steps.append(f"{n}. {cmd}")
        target = head
        if ahead > 0:
            add(f'git -C "{Path(main).as_posix()}" fetch "{here}/work.bundle" HEAD:refs/heads/kept-{tid}')
            target = f"kept-{tid}"
        add(f'git -c core.autocrlf=false -C "{Path(main).as_posix()}" worktree add "{old_dir}" {target}')
        if diff:
            add(f'git -c core.autocrlf=false -C "{old_dir}" apply --index "{here}/work.patch"')
        if keep:
            add(f"python -c \"import shutil; shutil.copytree(r'{here}/ignored', r'{old_dir}', dirs_exist_ok=True)\"")
        (out / "RESTORE.txt").write_text(
            f"Work kept from {old_dir} (job {task}, HEAD {head}). Run these lines in order:\n\n" + "\n".join(steps)
            + "\n\nLimit: where Git itself turned Windows line endings (CRLF) into LF when it stored a changed or new "
              "file, that file comes back with LF. The proof compares what Git stores, so it cannot see that.\n",
            encoding="utf-8")
        names = (["RESTORE.txt"] + (["work.bundle"] if ahead > 0 else []) + (["work.patch"] if diff else [])
                 + [f"ignored/{name}" for name in keep])
        kj.write_text(json.dumps({"key": key, "head": head, "tree": tree1, "ahead": ahead, "proved": True,
                                  "files": {name: (out / name).stat().st_size for name in names}}), encoding="utf-8")
        return out, ""
    except Exception as e:  # noqa: BLE001
        return None, f"could not keep the work: {e}"


def _from_mark(rows, mark):
    """`rows` turned so the pass begins after the folder the last pass stopped at (its name is in the file `mark`)."""
    try:
        last = Path(mark).read_text(encoding="utf-8").strip()
    except OSError:
        return rows
    at = next((i for i, r in enumerate(rows) if r[0].name == last), -1)
    return rows[at + 1:] + rows[:at + 1]


def repos_of(root=None):
    """-> the main checkout of every project that has a job folder in the scratch root, sorted. Read from the `.git`
    file of each folder (no git call). 2026-12-22: 43 of 229 job folders belonged to other projects than the one the
    keeper runs for, so nothing ever removed them."""
    root, found = Path(root or scratch_root()), set()
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    for name in names:
        if not name.startswith(PREFIX) or name.endswith(".json"):
            continue
        try:
            line = (root / name / ".git").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue                                       # no folder, or a clone of its own: not a job worktree
        gitdir = Path(line[len("gitdir:"):].strip()) if line.startswith("gitdir:") else None
        if gitdir and not gitdir.is_absolute():
            gitdir = root / name / gitdir                  # git can write the path relative to the folder
        if gitdir and gitdir.parent.name == "worktrees" and gitdir.parent.parent.parent.is_dir():
            found.add(gitdir.parent.parent.parent.resolve())
    return sorted(found)


def _why(text):
    """A kept folder's reason with its own details taken out, so equal reasons count together."""
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)|\b[0-9a-f]{7,40}\b|\d+", "", text)).strip()[:90]


def _default_ref(main, run=fkproc.run):
    """-> the remote-tracking ref of the project's default branch, or None when it cannot be told. Not every project has
    an origin/main: Gorilla.firefox has none, so each stopped job there read as "commits that are not in main", which
    was untrue, and its folder stayed for good (2026-12-22)."""
    rc, out = _git(main, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", run=run)
    for ref in ([out] if rc == 0 and out.startswith("refs/remotes/origin/") else []) + ["refs/remotes/origin/main"]:
        if _git(main, "rev-parse", "--verify", "--quiet", ref, run=run)[0] == 0:   # origin/HEAD can name a branch that is gone
            return ref
    return None


def reap_everywhere(repo, root=None, limit=REAP_BG, look=LOOK_BG, last=None, lock=None, **kw):
    """The keeper's background pass: reap() for the project of `repo` and for every other project with a job folder in
    the scratch root. -> reap()'s result, with "repos" and, when another pass still runs, "busy": True.

    One pass at a time on this computer: the system holds the lock while the pass's process lives and drops it when the
    process ends, so it is never stale and never judged by a clock; a second pass leaves at once (on a slow disk 32
    deletions can take longer than the ten minutes between two passes). The 32 are for all projects together, and each
    pass begins at another project, so one project with many folders never starves the others. A project that cannot
    be read is said and the pass goes on. What the pass did is always written to reap-last.json, kept folders counted
    by reason, so anyone can see that it runs and why folders stay.

    New for the other projects: reap() asks their origin too (`git fetch --prune origin` in their main checkout, which
    updates the remote-tracking refs there), once a pass, as it always did for this one."""
    from ..desk import saferemove
    out = {"removed": [], "kept": [], "told": [], "kept_work": [], "repos": []}
    lock, last, turn = Path(lock or _state_file("reap.lock")), Path(last or _state_file("reap-last.json")), 0
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock, "a+b")
    except OSError as e:                                   # not "another pass runs": nothing can run until this is repaired
        out["kept"].append((str(lock), f"the lock file of the pass cannot be opened: {type(e).__name__}: {str(e)[:120]}"))
        return out
    with fh:
        if not saferemove._try_lock(fh):
            return {**out, "busy": True}
        try:
            try:
                turn = int(json.loads(last.read_text(encoding="utf-8")).get("turn", -1)) + 1
            except (OSError, ValueError, AttributeError, TypeError):
                pass
            first = top(repo, run=kw.get("run", fkproc.run))
            first = first.resolve() if first else None
            mains = ([first] if first else []) + [m for m in repos_of(root) if m != first]
            mains = mains[turn % len(mains):] + mains[:turn % len(mains)] if mains else []
            for main in mains:
                left = limit - len(out["removed"])
                if left <= 0:
                    break
                mark = kw.get("mark") if main == first else _state_file(f"reap-next-{SAFE.sub('-', main.name)}.txt")
                try:
                    r = reap(main, root=root, limit=left, look=look, **{**kw, "mark": mark})
                except TimeoutError as e:                  # another removal ran for the whole wait: the next pass tries
                    out["kept"].append((str(main), str(e)))
                    break
                except Exception as e:  # noqa: BLE001 - a project that cannot be read never stops the others
                    out["kept"].append((str(main), f"the pass failed for this project: {type(e).__name__}: {str(e)[:120]}"))
                    continue
                out["repos"].append(str(main))
                for k in ("removed", "kept", "told", "kept_work"):
                    out[k] += r[k]
        finally:
            try:
                why = {}
                for _p, w in out["kept"]:
                    why[_why(w)] = why.get(_why(w), 0) + 1
                last.write_text(json.dumps(
                    {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "turn": turn, "repos": out["repos"],
                     "removed": len(out["removed"]), "kept": len(out["kept"]),
                     "kept_work": dict(out["kept_work"]),
                     "kept_why": dict(sorted(why.items(), key=lambda kv: -kv[1]))}, indent=1), encoding="utf-8")
            except OSError:
                pass
    return out


LOOP = "job folders"      # the name of the keeper's background pass in state/hog/loops.jsonl


def reap_pass(repo):
    """The keeper's background pass as a loop that pays for itself: below-normal priority, then reap_everywhere(), and
    what the pass AND its git children cost is recorded; the next pass rests that long (hog/registry.rest_left).
    2026-12-25: the pass started 766 git processes in 100 seconds after a logon and about 240 at every later round,
    and nothing counted them, because the round that starts it ends before it does. -> reap_everywhere()'s result, or
    None while it rests."""
    from ..core import lowprio
    from ..hog import registry
    lowprio.lower()
    if registry.rest_left(LOOP):
        return None
    registry.count_children()
    try:
        return reap_everywhere(repo)
    finally:
        registry.note_loop(LOOP)


# Reasons a folder is kept that only this computer's files can change, never origin. A folder kept for one of them is
# not asked about again until one of those files changes. 2026-12-25: 42 such folders (24 with a stash, 18 with an
# unfinished rebase) were asked about in every pass, 9 git calls each, for an answer that could not have changed.
LOCAL_WHY = ("a stash belongs to it", "a rebase, merge, cherry-pick or bisect is not finished")


def _stat(p):
    try:
        st = os.stat(p)
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return None


def _stash_log(file, first=None):
    """-> [entries, hash] of the `first` oldest entries of the project's stash log (None: of all), or None without one.
    Its words, not its time: every job's `git stash` and `pop` writes this one shared file again. 2026-12-30: a file
    with the same 19 entries got a new time at 12:20 and all 60 kept folders were asked about again, 183 CPU-seconds."""
    try:
        lines = Path(file).read_bytes().splitlines()[:first]
    except OSError:
        return None
    return [len(lines), hashlib.sha256(b"\n".join(lines)).hexdigest()[:16]] if lines else None


def _sign(path, first=None):
    """-> what a local reason about the job folder `path` rests on, read from files with no git call: its HEAD, its
    index, the marks of an unfinished operation, the stash log of its project. None when its git files cannot be read."""
    from ..desk import saferemove
    try:
        line = (Path(path) / ".git").read_text(encoding="utf-8", errors="replace").strip()
        if not line.startswith("gitdir:"):
            return None
        gitdir = Path(path) / line[len("gitdir:"):].strip()          # an absolute path stays itself
        head = (gitdir / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    return [head, _stat(gitdir / "index"), [n for n in saferemove.HALF_DONE if (gitdir / n).exists()],
            _stash_log(gitdir.parent.parent / "logs" / "refs" / "stash", first)]


def _known(memo, path, out):
    """Is the folder kept for a local reason, and are the files that reason rests on as they were? Then it is kept
    again and git is not asked. The remembered answer is only ever a reason to KEEP: a removal always asks git.
    A stash reason holds while the entries it was read from are there: a newer one takes none of them away. An
    unfinished operation does not rest on the stash log at all."""
    old = memo.get(path.name)
    if isinstance(old, dict) and old.get("why") in LOCAL_WHY and len(old.get("sig") or ()) == 4:
        was = old["sig"]
        sig = _sign(path, first=was[3][0] if was[3] else None)
        if sig is not None and (sig == was if old["why"] == LOCAL_WHY[0] else sig[:3] == was[:3]):
            out["kept"].append((str(path), old["why"]))
            return True
    memo.pop(path.name, None)
    return False


def _remember(memo, path, why):
    sig = _sign(path)                                      # read after the look: git status may write the index again
    if why in LOCAL_WHY and sig is not None and (sig[3] is not None or why != LOCAL_WHY[0]):
        memo[path.name] = {"why": why, "sig": sig}         # a stash reason needs a stash log to watch


def _memo_read(file):
    try:
        got = json.loads(Path(file).read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _pass_ends(mark, last, seen, memo, before, root):
    """Write down where the next pass goes on, and the kept folders it need not ask git about again."""
    try:
        if last:
            mark.write_text(last, encoding="utf-8")
        memo = {name: v for name, v in memo.items() if (root / name).is_dir()}      # a folder that is gone leaves
        if memo != before:
            Path(seen).write_text(json.dumps(memo), encoding="utf-8")
    except OSError:
        pass


def reap(repo, run=fkproc.run, root=None, alive=None, state=None, limit=REAP_PER_ROUND, look=LOOK_PER_ROUND,
         log=None, mark=None, keep_dest=None, remove_kept=None, seen=None):
    """-> {"removed": [paths], "kept": [(path, why)], "told": [one plain line per removed tree]}.
    A folder goes only when its job is over (the process recorded beside it is gone, or the ledger says the job
    ended), no lease or ledger row calls it live, and desk/saferemove.py approves it. Never on age."""
    if alive is None:
        from ..peers.peers import pid_alive as alive
    from ..desk import saferemove
    out = {"removed": [], "kept": [], "told": [], "kept_work": []}
    main = top(repo, run=run)
    if main is None:
        return out
    root = Path(root or scratch_root()).resolve()
    mine = [(p, sha) for p, sha in listed(main, run=run) if p.parent.resolve() == root and p.name.startswith(PREFIX)]
    jobs = Jobs(p.name[len(PREFIX):] for p, _ in mine)
    over = []                                              # the folders whose job is over: only these cost a git call
    for path, sha in mine:
        task = path.name[len(PREFIX):]
        said = state(task, alive, path) if state else job_state(task, alive, jobs, path)
        pid = _owner(path).get("pid")
        if said == "live":
            out["kept"].append((str(path), "its job is live (ledger or lease)"))
        elif not pid and said is None:
            out["kept"].append((str(path), "no process recorded for it and the ledger has no such job: a person looks"))
        else:
            over.append((path, sha, task, said, pid))
    if not over:
        return out
    mark, seen = Path(mark or _state_file("reap-next.txt")), Path(seen or _state_file("reap-seen.json"))
    before = _memo_read(seen)
    memo = dict(before)
    asked, looked, last, ref = None, 0, None, False
    for path, sha, task, said, pid in _from_mark(over, mark):
        if pid:
            try:
                running = alive(int(pid))
            except (OSError, ValueError):
                running = True
            if running:                                    # a number another program may hold now: the next pass asks again
                out["kept"].append((str(path), f"its job (PID {pid}) is running"))
                continue
        if _known(memo, path, out):
            continue
        if looked >= look or len(out["removed"]) >= limit:
            out["kept"].append((str(path), "not looked at in this pass: the next one goes on from here"))
            continue
        if asked is None:                                  # origin is asked once per pass, not once per folder
            asked = _git(main, "fetch", "--quiet", "--prune", "origin", run=run,
                         timeout=120)[0] == 0              # waiter: this pass gives up; nothing is deleted
        if not asked:
            out["kept"].append((str(path), "origin (GitHub) could not be asked, so nothing proves the work is there"))
            continue
        looked, last = looked + 1, path.name
        if said == "stopped" and ref is False:
            ref = _default_ref(main, run=run)              # asked once a pass, and only when a stopped job is looked at
        if said == "stopped" and ref is None:
            out["kept"].append((str(path), "its job stopped and the default branch of the project cannot be told (no "
                                           "origin/HEAD, no origin/main), so nothing says its commits are merged"))
            continue
        unmerged = said == "stopped" and _git(main, "merge-base", "--is-ancestor", sha, ref, run=run)[0] != 0
        facts, why = None, None
        if not unmerged:
            facts, why = saferemove.assess(path, run=run, fetch=False)     # the one set of conditions for a direct delete
        kept_at = None
        if unmerged or (facts is None and why and (why.startswith("it has uncommitted")
                                                   or " is not on origin yet" in why)):
            # G17.71: keep the WORK (bundle of the commits, patch of the changes), then the folder may go
            kept_at, kwhy = keep_work(path, main, task, run=run, dest=keep_dest, base=ref or None)
            if kept_at is None:
                out["kept"].append((str(path), kwhy or "its work could not be kept: a repair may need it"))
                continue
            if not (remove_kept_work_allowed() if remove_kept is None else remove_kept):
                out["kept"].append((str(path), KEPT_STAYS))      # the same words for every such folder
                out["kept_work"].append((str(path), str(kept_at)))
                continue
            facts, why = saferemove.assess(path, run=run, fetch=False, unsaved_ok=True)
        if facts is None:
            out["kept"].append((str(path), why or "not a git worktree"))
            _remember(memo, path, why)
            continue
        with saferemove.one_at_a_time(str(path)):
            ok, line = saferemove.delete(facts, run=run, force=kept_at is not None, kept_at=kept_at)
        if ok:
            out["removed"].append(str(path))
            out["told"].append(line)
            _note_removed(facts, sha, task, log, kept_at)
        else:
            out["kept"].append((str(path), line))
    _pass_ends(mark, last, seen, memo, before, root)
    return out
