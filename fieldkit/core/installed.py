# Version: 1.1.0 · updated 26-11-22-21-00
"""fieldkit installed: the copy of Fieldkit the `fieldkit` command runs follows origin/main, deterministically.

Measured 2026-11-22: the `fieldkit` on PATH imported from Fieldkit-installed, a git worktree left on a detached HEAD
30 commits behind main. `pip install -e` was run once; nothing moved the folder afterwards, so every fix merged to
main stayed dead on this machine (`fieldkit agent-models audit` answered "invalid choice" although main has it).
`fieldkit sync` does not cover it: it follows the branch a checkout tracks, and a detached worktree tracks none.

    fieldkit installed check [--json]    PASS / FAIL: installed HEAD against origin/main (last fetched ref; says so when
                                         it could not fetch). Exit 0 level, 3 behind / dirty / diverged / not found.
                                         also FAIL (STALE-RUN) when what Python imports is not the installed tree,
                                         a plain fieldkit copy sits in site-packages, or the main checkout runs behind main.
    fieldkit installed sync [--json]    fetch origin main, move the installed tree to it, verify, print ONE line.
    fieldkit installed where             the installed tree this command found.

Door statement (every channel is a door). The channel is GitHub through `git fetch`, as for fieldkit sync. Let
through: only on command (the SessionStart hook only REPORTS, never moves), only a FAST-FORWARD to origin/main (main
moves only by a PR merged on green CI), never a dirty tree, never `reset --hard`, never a delete: the move is
`git checkout --detach SHA` after `merge-base --is-ancestor HEAD SHA`, which refuses when files would be overwritten.
`pip install --no-deps -e` is re-run only when pyproject.toml changed between the two commits. Afterwards HEAD must
equal origin/main and the installed `fieldkit --version` must load, else FAIL.

Finding the installed tree: FIELDKIT_INSTALLED_DIR, else where a fresh `python -I` imports `fieldkit` from (the
editable install), else the `Fieldkit-installed` worktree beside the checkout or under ~/Documents/Scripts (no env variable
needed), else nothing: NOT-FOUND (a machine that runs from a checkout has no separate installed copy).

The SessionStart line starts no process when nothing moved (measured 2026-11-22 with `fieldkit hog churn hooks`:
6 git + 1 python children, 2.27 s, on every session start). The tree found is cached for a day; HEAD and
origin/main are read straight from the .git files (HEAD, refs, packed-refs); the last full verdict is reused while
HEAD, origin/main and the index are unchanged and it is under 6 hours old. Anything else runs the full check.
"""
import argparse
import json
import contextlib
import os
import re
import subprocess
from fieldkit import proc as fkproc
from fieldkit.core import nowindow
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = "main"
_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_FULL_REF = re.compile(r"refs/(?:heads|remotes)/(?!.*\.\.)[\w./+@-]+")     # a plain branch name; anything else (^{tree}, ~1) is git's


# a fetch ends itself when nothing at all arrives for two minutes; a slow line that still moves is never cut off
STALL = ("-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=120")      # for every git command here that uses the network
FETCH = (*STALL, "fetch", "--quiet", "origin", BRANCH)


def _git(repo, *a):
    """No time limit: at a fixed 60 seconds the update was killed in the middle of a checkout on a busy disk
    (2026-12-22 19:00), and an old hard disk needs longer than that every time. Git on local files always ends; a
    command that uses the network carries STALL."""
    r = fkproc.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def updated_folder(default=None, env=None):
    """The folder a Fieldkit that starts by itself stands in (a timer, a watcher, a check beside the keeper's round).
    `python -m fieldkit` takes the code of that folder. The timers stood in the working folder, which moves only to a
    green main, so on 2026-12-22 the keeper and the watchers ran code from 15:03 all day, a repair merged at 17:10 did not
    reach them, and one finished job got seven reviewer sessions. The `Fieldkit-installed` tree follows every merge.
    `python -P` is no answer: it takes the copy in site-packages, which was built from the same old working folder.
    No such tree (one plain copy): `default`, as before."""
    env = os.environ if env is None else env
    named = env.get("FIELDKIT_INSTALLED_DIR")
    if named and (Path(named) / "fieldkit").is_dir():      # a folder that is gone would stop the program from starting
        return Path(named)
    return _sibling_installed(env) or default


def locate(env=None, run=fkproc.run):
    """-> the installed Fieldkit tree (the git top level `fieldkit` imports from), or None."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_INSTALLED_DIR"):
        return Path(env["FIELDKIT_INSTALLED_DIR"])
    try:
        r = run([sys.executable, "-I", "-c", "import importlib.util as u;s=u.find_spec('fieldkit');print(s.origin if s else '')"],
                capture_output=True, text=True, cwd=str(Path.home()), timeout=30)
        origin = (r.stdout or "").strip().splitlines()[-1] if r.returncode == 0 and (r.stdout or "").strip() else ""
    except (OSError, subprocess.SubprocessError):
        return None
    if not origin:
        return _sibling_installed(env)
    root = Path(origin).resolve().parents[1]
    if (root / ".git").exists():
        return root
    return _sibling_installed(env)


def _sibling_installed(env):
    """No env variable, no editable install (a plain copy in site-packages has no .git): the conventional
    `Fieldkit-installed` worktree next to the main checkout, or under ~/Documents/Scripts. A git tree only."""
    cands = []
    home = Path(env.get("HOME") or env.get("USERPROFILE") or Path.home())
    for base in (home / "Documents" / "Scripts", Path(__file__).resolve().parents[2].parent):
        cands.append(base / "Fieldkit-installed")
    for c in cands:
        if (c / ".git").exists() and (c / "fieldkit").is_dir():
            return c
    return None


LOCATE_TTL = 24 * 3600
VERDICT_TTL = 6 * 3600


def _cache_path(env=None):
    env = os.environ if env is None else env
    if env.get("FIELDKIT_INSTALLED_CACHE"):
        return Path(env["FIELDKIT_INSTALLED_CACHE"])
    from . import settings
    return settings.state_root() / "state" / "installed-cache.json"


def _cache_read(env=None):
    try:
        return json.loads(_cache_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _cache_write(data, env=None):
    try:
        p = _cache_path(env)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def locate_cached(env=None, now=None, run=fkproc.run):
    """locate(), remembered for a day per Python: the editable install moves only when a person re-runs pip."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_INSTALLED_DIR"):
        return locate(env, run)
    now = time.time() if now is None else now
    c = _cache_read(env)
    hit = c.get("locate") or {}
    if hit.get("exe") == sys.executable and now - hit.get("ts", 0) < LOCATE_TTL:
        tree = hit.get("tree")
        if not tree:
            return None
        if (Path(tree) / ".git").exists():
            return Path(tree)
    tree = locate(env, run)
    c["locate"] = {"exe": sys.executable, "ts": now, "tree": str(tree) if tree else ""}
    _cache_write(c, env)
    return tree


def _gitdirs(tree):
    """-> (gitdir, commondir) read from the files, or (None, None). A worktree's .git is a file naming its gitdir."""
    dot = Path(tree) / ".git"
    try:
        if dot.is_dir():
            gd = dot
        else:
            txt = dot.read_text(encoding="utf-8").strip()
            if not txt.startswith("gitdir:"):
                return None, None
            gd = Path(txt[7:].strip())
            gd = gd if gd.is_absolute() else (Path(tree) / gd)
        cd = gd
        if (gd / "commondir").exists():
            c = Path((gd / "commondir").read_text(encoding="utf-8").strip())
            cd = c if c.is_absolute() else gd / c
        return gd, cd
    except OSError:
        return None, None


def _place(tree):
    """-> (gitdir, common dir) of the work tree whose top folder is `tree`, or (None, None) when only git can say: no
    `.git` here, a caller that points git elsewhere by environment, or refs kept in a table and not in files."""
    if any(os.environ.get(k) for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        return None, None
    gd, cd = _gitdirs(tree)
    return (gd, cd) if gd and not (cd / "reftable").exists() else (None, None)


def common_of(tree):
    """-> the git folder every work folder of this repository shares, read from files; None: ask git (G19.132)."""
    cd = _place(tree)[1]
    return cd.resolve() if cd else None


def branch_of(tree):
    """-> the branch `tree` stands on, "" when detached, None when git must be asked. Read from HEAD each time, so it is
    never an old answer and starts no program (G19.132: `git rev-parse` was the most started program of a round)."""
    gd = _place(tree)[0]
    try:
        top = (gd / "HEAD").read_text(encoding="utf-8").strip() if gd else ""
    except OSError:
        return None
    if top.startswith("ref: refs/heads/"):
        return top.removeprefix("ref: refs/heads/")
    return "" if _SHA.fullmatch(top) else None


def commit_of(tree, ref="HEAD"):
    """-> the commit HEAD or a full `refs/...` name stands on now, read from git's files; None: git must be asked."""
    gd, cd = _place(tree)
    if not gd or not (ref == "HEAD" or _FULL_REF.fullmatch(ref)):
        return None
    sha = _ref(gd, cd, ref)
    return sha if sha and _SHA.fullmatch(sha) else None


def origin_of(tree):
    """-> the GitHub address of `origin` as git's own settings file has it, None: ask git (another host or a short name,
    more than one address, a file that includes others or rewrites addresses)."""
    cd = _place(tree)[1]
    try:
        text = (cd / "config").read_text(encoding="utf-8") if cd else ""
    except (OSError, UnicodeDecodeError):
        return None
    if re.search(r"(?im)^\s*\[include|insteadof", text):
        return None
    part = re.findall(r'(?m)^\[remote "origin"\]\s*$([^\[]*)', text)
    urls = re.findall(r"(?m)^\s*url\s*=\s*(\S+)\s*$", part[0]) if len(part) == 1 else []
    return urls[0] if len(urls) == 1 and "github.com" in urls[0] and not set(urls[0]) & set('"\\;#') else None


def level_at(tree, ref):
    """True when HEAD and the full name `ref` stand on one commit, read from files: nothing to count between them."""
    here = commit_of(tree)
    return bool(here) and here == commit_of(tree, ref)


def sha_of(tree, ref="HEAD"):
    """-> the commit `ref` stands on now: from git's files, else git is asked."""
    return commit_of(tree, ref) or _git(tree, "rev-parse", ref)[1]


def _ref(gitdir, commondir, ref):
    """-> the sha a ref names (loose file in the gitdir or common dir, else packed-refs), or None."""
    for d in (gitdir, commondir):
        try:
            v = (d / ref).read_text(encoding="utf-8").strip()
            if v.startswith("ref:"):
                return _ref(gitdir, commondir, v[4:].strip())
            return v or None
        except OSError:
            continue
    try:
        for row in (commondir / "packed-refs").read_text(encoding="utf-8").splitlines():
            parts = row.split()
            if len(parts) == 2 and parts[1] == ref and not row.startswith(("#", "^")):
                return parts[0]
    except OSError:
        pass
    return None


def read_heads(tree):
    """In-process, no git: -> (head, origin/main, index mtime_ns) or None when the files cannot be read."""
    gd, cd = _gitdirs(tree)
    if not gd:
        return None
    try:
        h = (gd / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    head = _ref(gd, cd, h[4:].strip()) if h.startswith("ref:") else h
    main = _ref(gd, cd, f"refs/remotes/origin/{BRANCH}")
    try:
        idx = (gd / "index").stat().st_mtime_ns
    except OSError:
        idx = 0
    return (head, main, idx) if head and main else None


def running_behind(root=None):
    """One line when the Fieldkit code RUNNING NOW sits in a git tree behind origin/main, else "". No fetch; the
    common level case reads two files and starts no process. Never raises."""
    try:
        root = Path(root) if root else Path(__file__).resolve().parents[2]
        heads = read_heads(root)
        if not heads or heads[0] == heads[1]:
            return ""
        _, cnt, _ = _git(root, "rev-list", "--left-right", "--count", f"HEAD...origin/{BRANCH}")
        behind = int(cnt.split()[1])
        if not behind:
            return ""
        return (f"WARNING: this fieldkit runs OLD code: {root} is {behind} commit(s) behind {BRANCH}. "
                "Fix: fieldkit installed sync")
    except Exception as e:  # noqa: BLE001 - a broken git call is "cannot tell", never "level"
        return f"cannot tell whether this fieldkit runs old code: {type(e).__name__}: {str(e)[:100]}"


def inspect_cached(tree, env=None, now=None):
    """inspect(tree) without a process while HEAD, origin/main and the index are unchanged (and under 6 h)."""
    if not tree or not (Path(tree) / ".git").exists():
        return inspect(tree)
    now = time.time() if now is None else now
    key = read_heads(tree)
    c = _cache_read(env)
    hit = (c.get("verdict") or {})
    if key and hit.get("tree") == str(tree) and hit.get("key") == list(key) and now - hit.get("ts", 0) < VERDICT_TTL:
        return dict(hit["row"], cached=True)
    row = inspect(tree)
    after = read_heads(tree)                # git status may refresh the index: key on the state it left
    if after and row["verdict"] not in ("ERROR",):
        c["verdict"] = {"tree": str(tree), "key": list(after), "ts": now, "row": row}
        _cache_write(c, env)
    return row


def level_with_remote(tree):
    """G19.132: -> True only on proof that nothing arrived: this tree stands on main, its HEAD equals its last fetched
    origin/main (read from the files, no program), and GitHub's main is that same sha (ONE `git ls-remote` for all
    trees of one repository in one keeper round, kept in the round only). False on any doubt: the caller then fetches
    as before. A failed read is not kept, so the next ask tries again."""
    heads = read_heads(tree)
    if not heads or heads[0] != heads[1] or branch_of(tree) not in (BRANCH, ""):
        return False
    remote = remote_main(tree, _gitdirs(tree)[1])
    return remote == heads[1]


def remote_main(tree, cd):
    """-> the commit GitHub's main is on, "" when it did not say. Asked once per keeper round for all folders of one
    GitHub address (two clones of it asked twice until 2026-12-30), or of one shared .git (`cd`) when no address is read."""
    from fieldkit.lifecycle import slotfill
    key = ("remote_main", (origin_of(tree) or os.path.normcase(str(cd))).lower())
    remote = slotfill.round_kept(key)
    if not remote:
        remote = slotfill.round_keep(key, _main_by_web(key[1]) or _main_by_git(tree))
    return remote


def _main_by_web(address):
    """-> GitHub's main asked by this program itself (a round only), "" = ask git. 2026-12-31: `git ls-remote` is two
    programs, 0.6 CPU-seconds on a laptop of 2010."""
    from fieldkit.github import inproc
    slug = re.fullmatch(r"https://(?:[^@/]+@)?github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?", address)
    return inproc.main_sha(slug[1]) if slug else ""


def _main_by_git(tree):
    code, out, _ = _git(tree, *STALL, "ls-remote", "origin", f"refs/heads/{BRANCH}")
    return out.split()[0] if code == 0 and out.split() else ""


def nothing_new_on_main(tree):
    """True only on proof that a fetch would bring nothing: the last fetched origin/main is GitHub's main. Whatever this
    tree itself stands on. The question costs a quarter of a fetch that finds nothing (2026-12-30: 0.12 and 0.45 s)."""
    heads = read_heads(tree)
    return bool(heads) and remote_main(tree, _gitdirs(tree)[1]) == heads[1]


def needs_fetch(tree):
    """False only on proof that a fetch is no use to `tree`: it stands on main or on no branch, and the main it fetched
    last is GitHub's main. 2026-12-31: a folder that waited for main's tests was fetched for again in every round."""
    return branch_of(tree) not in (BRANCH, "") or not nothing_new_on_main(tree)


def _apart(tree, same):
    """-> (commits HEAD has and main lacks, commits it misses); both on the `same` commit: nothing to count."""
    cnt = "0 0" if same else _git(tree, "rev-list", "--left-right", "--count", f"HEAD...origin/{BRANCH}")[1]
    ahead, behind = cnt.split()
    return int(ahead), int(behind)


def inspect(tree, fetch=False):
    """-> a dict: tree, head, main (origin/main sha), behind, ahead, dirty, ff, fetched (True / False / None when not
    asked), age_h (hours since the last fetch), verdict OK / BEHIND / DIVERGED / DIRTY / NOT-FOUND / ERROR."""
    row = {"tree": str(tree) if tree else "", "verdict": "NOT-FOUND", "fetched": None}
    if not tree or not (Path(tree) / ".git").exists():
        row["why"] = "no separate installed Fieldkit tree (the command runs from a checkout, or FIELDKIT_INSTALLED_DIR is wrong)"
        return row
    if fetch:
        code, _, err = _git(tree, *FETCH)
        row["fetched"] = code == 0
        if code:
            row["fetch_error"] = err[:160]
    heads = read_heads(tree)                # the .git files first: no process
    if heads:
        (head, main, _), code, code2, err = heads, 0, 0, ""
    else:
        code, head, err = _git(tree, "rev-parse", "HEAD")
        code2, main, _ = _git(tree, "rev-parse", f"refs/remotes/origin/{BRANCH}")
    if code or code2:
        row.update(verdict="ERROR", why=f"cannot read HEAD or origin/{BRANCH}: {err or 'no origin/' + BRANCH}"[:200])
        return row
    row.update(head=head, main=main)
    ahead, behind = _apart(tree, head == main)
    row.update(ahead=ahead, behind=behind, ff=ahead == 0,
               dirty=bool(_git(tree, "status", "--porcelain", "--untracked-files=no")[1]))
    fh = _gitdirs(tree)[1]
    if fh is None:
        fh = Path(fkproc.run(["git", "-C", str(tree), "rev-parse", "--git-common-dir"], capture_output=True,
                                 text=True).stdout.strip() or ".")
        fh = fh if fh.is_absolute() else Path(tree) / fh
    try:
        row["age_h"] = round((time.time() - (fh / "FETCH_HEAD").stat().st_mtime) / 3600, 1)
    except OSError:
        row["age_h"] = None
    if ahead and behind:
        row.update(verdict="DIVERGED", why=f"installed HEAD has {ahead} commit(s) origin/{BRANCH} lacks and misses {behind}: a person looks")
    elif ahead:
        row.update(verdict="DIVERGED", why=f"installed HEAD is {ahead} commit(s) AHEAD of origin/{BRANCH}: not main's history")
    elif behind:
        row.update(verdict="BEHIND", why=f"installed HEAD {head[:10]} is {behind} commit(s) behind origin/{BRANCH} {main[:10]}")
    elif row["dirty"]:
        row.update(verdict="DIRTY", why=f"level with origin/{BRANCH} but the tree has uncommitted changes")
    else:
        row.update(verdict="OK", why=f"installed HEAD {head[:10]} = origin/{BRANCH}")
    if row["fetched"] is False:
        row["why"] += f"; OFFLINE: could not fetch ({row['fetch_error']}), using the last fetched ref"
    elif fetch is False and row.get("age_h") is not None:
        row["why"] += f" (last fetched ref, {row['age_h']} h old)"
    return row


def _resolve_import(cwd, run=fkproc.run, isolated=True):
    """Where `import fieldkit` resolves from `cwd` -> a Path or None. isolated=False lets the folder win, as
    `python -m fieldkit` does when started inside a checkout."""
    cmd = [sys.executable] + (["-I"] if isolated else []) + ["-c", "import fieldkit;print(fieldkit.__file__)"]
    try:
        r = run(cmd, capture_output=True, text=True, cwd=str(cwd), timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (r.stdout or "").strip().splitlines()
    return Path(out[-1]).resolve() if r.returncode == 0 and out else None


def _inside(path, tree):
    try:
        Path(path).resolve().relative_to(Path(tree).resolve())
        return True
    except (ValueError, OSError):
        return False


def _site_copies():
    """Plain (non-editable) fieldkit copies or a leftover fieldkit/ folder in site-packages -> [Path]."""
    import sysconfig
    found = []
    paths = sysconfig.get_paths()
    for sp in sorted({Path(paths[k]) for k in ("purelib", "platlib") if paths.get(k)}):   # often one folder: once
        if (sp / "fieldkit").is_dir():
            found.append(sp / "fieldkit")
        for d in sp.glob("fieldkit-*.dist-info"):
            try:
                editable = '"editable":true' in (d / "direct_url.json").read_text(encoding="utf8").replace(" ", "").lower()
            except OSError:
                editable = False
            if not editable:
                found.append(d)
    return found


def _own_wheel():
    """The commit of the wheel Fieldkit itself installed, or "". A sandboxed agent (Antigravity) may not read the
    checkout folder, so that copy in site-packages is wanted (editable.py, G10.2), never a leftover. 2026-12-20: the
    runtime repair took it for one and made it editable, which cuts the sandboxed agent off again."""
    from . import editable
    if not _site_copies() or editable.install_mode()[0] != "wheel":
        return ""
    return editable.read_stamp().get("commit") or ""


def _main_checkout(tree):
    """The main checkout the installed worktree belongs to: the parent of the shared .git folder."""
    code, common, _ = _git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common).parent if not code and common else None


def runtime_check(tree, run=fkproc.run):
    """What Python really imports (2026-12-18: 'PASS' while a 260-commit-old checkout and a site-packages copy ran).
    -> a list of problems, empty when the code that RUNS is the installed tree."""
    if os.environ.get("FIELDKIT_NO_RUNTIME_CHECK") == "1":   # only the e2e: its throwaway tree is no Fieldkit checkout
        return []
    bad = []
    got = _resolve_import(Path.home(), run)
    wheel = _own_wheel() if got is not None and not _inside(got, tree) else ""   # wanted only when it is what runs
    if wheel:
        head = _git(tree, "rev-parse", "HEAD")[1]
        if wheel != head:
            bad.append(f"the installed wheel runs {wheel[:10]}, the installed tree is at {head[:10]}")
    elif got is None:
        bad.append("fieldkit does not import from a neutral folder")
    elif not _inside(got, tree):
        bad.append(f"fieldkit imports from {got.parent.parent}, not the installed tree {tree}")
    for c in [] if wheel else _site_copies():
        bad.append(f"a plain fieldkit copy sits in site-packages ({c})")
    co = _main_checkout(tree)
    if co and (co / "fieldkit").is_dir() and not _inside(co, tree):
        there = _resolve_import(co, run, isolated=False)
        row = inspect(co, fetch=False)
        if there is not None and _inside(there, co) and row.get("behind"):
            bad.append(f"the main checkout {co} is {row['behind']} commit(s) behind {BRANCH} and runs from there")
    return bad


def runtime_repair(tree, run=fkproc.run):
    """Reinstall the installed tree as editable and recycle a stale site-packages copy. -> one line."""
    if _own_wheel():                                   # a wheel stays a wheel: the sandboxed agent needs it
        from . import editable
        return "wheel rebuilt" + (" FAILED" if editable.wheel(tree, run=run) else "")
    from . import launcher_guard as lg
    out = []
    with lg.repair_lock():
        for c in _site_copies():
            r = run([sys.executable, "-m", "fieldkit", "size", "recycle", str(c)], capture_output=True, text=True)
            out.append(f"recycled {c.name}" if r.returncode == 0 else f"could not recycle {c}")
        with (lg.keep_launchers() if run is fkproc.run else contextlib.nullcontext()):
            r = run(nowindow.pip("install", "--no-deps", "-q", "-e", str(tree)), capture_output=True, text=True)
    out.append("editable install ok" if r.returncode == 0 else f"editable install FAILED: {(r.stderr or '').strip()[-100:]}")
    return "; ".join(out)


def line(row):
    ok =row["verdict"] == "OK"
    return f"installed copy: {'PASS' if ok else 'FAIL'} {row['verdict']}: {row['why']}"


def plain_line(row):
    """One plain sentence for `fieldkit sync` and `fieldkit doctor`: 'installed copy N commits behind main' when it is."""
    if row.get("verdict") == "BEHIND":
        n = row.get("behind", 0)
        return f"installed copy {n} commit{'' if n == 1 else 's'} behind {BRANCH}: BEHIND. Fix: fieldkit installed sync (the keeper does it by itself)"
    return line(row)


def _smoke(tree, run=fkproc.run):
    """The installed `fieldkit --version` loads from a neutral folder; -> (ok, text)."""
    try:
        r = run([sys.executable, "-I", "-m", "fieldkit", "--version"], capture_output=True, text=True,
                cwd=str(Path.home()), timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:160]
    out = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    return r.returncode == 0, (out[-1] if out else "no output")[:160]


def _precompile(root):
    """Pre-compile .pyc bytecode ahead-of-time when `root` holds a fieldkit/ package."""
    p = Path(root)
    if not (p / "fieldkit").is_dir():
        return ""
    try:
        from .. import compileonce
        res = compileonce.build(p)
        if res.get("ok"):
            return f"; pyc {res['fresh']}/{res['total']} fresh"
        return f"; pyc stale={res.get('stale_count', '?')}"
    except Exception as exc:  # noqa: BLE001
        return f"; pyc error: {str(exc)[:80]}"


@contextlib.contextmanager
def _compile_after():
    """Git's checkout hook leaves the bytecode to `_precompile`, which runs right after the move in this process. Without
    it the hook started a second Python that compiled the same files (G19.132; `sync.apply` already said so)."""
    had = os.environ.get("FIELDKIT_COMPILE_LATER")
    os.environ["FIELDKIT_COMPILE_LATER"] = "1"
    try:
        yield
    finally:
        if had is None:
            os.environ.pop("FIELDKIT_COMPILE_LATER", None)
        else:
            os.environ["FIELDKIT_COMPILE_LATER"] = had


def _checkout(tree, new):
    """Move `tree` to the commit `new`. -> (git's exit code, its error text)."""
    with _compile_after():
        code, _, err = _git(tree, "checkout", "--detach", "--quiet", new)
    return code, err


def _same_common_dir(a, b):
    here, there = common_of(a), common_of(b)
    if here and there:
        return os.path.normcase(str(here)) == os.path.normcase(str(there))
    ca, cb = _git(a, "rev-parse", "--git-common-dir")[1], _git(b, "rev-parse", "--git-common-dir")[1]
    if not ca or not cb:
        return False
    norm = lambda p, d: os.path.normcase(str((Path(d) if Path(d).is_absolute() else Path(p) / d).resolve()))  # noqa: E731
    return norm(a, ca) == norm(b, cb)


def _sync_sibling_installed(tree, target_sha):
    """Keep a sibling `Fieldkit-installed` worktree in step with `tree` so hooks (guard.py) never run stale code."""
    base = Path(tree).resolve()
    sib = base.parent / "Fieldkit-installed"
    if sib == base or not (sib / ".git").exists() or not _same_common_dir(base, sib):
        return ""
    srow = inspect(sib, fetch=False)
    if srow.get("dirty") or srow["verdict"] in ("DIRTY", "DIVERGED", "ERROR", "NOT-FOUND"):
        return f"; Fieldkit-installed skipped ({srow['verdict']})"
    if srow.get("head") == target_sha:
        return ""
    _new_files_aside(sib, target_sha)
    with _compile_after():
        code, _, err = _git(sib, "checkout", "--detach", "--quiet", target_sha)
    if code:
        return f"; Fieldkit-installed checkout failed ({err[:80]})"
    pyc = _precompile(sib)
    _join_hook_server(sib)
    return f"; Fieldkit-installed moved {srow['head'][:10]} -> {target_sha[:10]}{pyc}"


def _stamp_verdict(editable, tree):
    """-> None when the stamp's folder is not `tree` (that folder does not move this wheel); the dead folder's name when
    the stamp names a folder that is gone (rebuild and say so, G19.256); "" when the stamp is this tree's."""
    if tree is None:
        return ""
    stamp = editable.read_stamp()
    gone = editable.stamp_gone(stamp)
    src = stamp.get("source")
    try:
        if gone or (src and Path(src).resolve() == Path(tree).resolve()):
            return gone or ""
    except OSError:
        pass
    return None


def _wheel_level(run=fkproc.run, check=None, fix=None, tree=None):
    """A WHEEL install is a copy: it runs the commit it was built from, whatever the folders say. 2026-12-15: the wheel
    stayed at 11:49 code until 22:50 while every fix merged in between (full suite in batches, fk hung, ...) sat in the
    folders unused, because a rebuild happened only when pyproject.toml changed. Rebuild whenever the stamp's commit is
    not the main checkout's (editable.stale says so). -> "" when level, else the one-line result."""
    from . import editable
    if check is None and editable.install_mode()[0] != "wheel":
        return ""                                      # editable: the folder IS the code; nothing to rebuild
    gone = _stamp_verdict(editable, tree)
    if gone is None:
        return ""
    row = (check or editable.stale)(run=run)
    if not row or row.get("mode") != "wheel":
        return ""
    code = (fix or editable.repair)(row, run=run)
    said = f"; install stamp named {gone}, which is gone" if gone else ""
    return said + "; wheel rebuilt (it ran " + row["detail"].split("built from ")[-1].split(",")[0] + ")" + (" FAILED" if code else "")


def _dirty_in_the_way(tree, row):
    """The uncommitted files that the commits HEAD..origin/main also change; None when that cannot be read (fail closed)."""
    code, porc, _ = _git(tree, "status", "--porcelain", "--untracked-files=no")
    code2, touched, _ = _git(tree, "diff", "--name-only", f"HEAD..origin/{BRANCH}")
    if code or code2:
        return None
    dirty = [ln.split(None, 1)[1].strip().strip('"') for ln in porc.splitlines() if len(ln.split(None, 1)) == 2]
    touched = {t.replace("\\", "/") for t in touched.splitlines() if t}
    return [f for f in dirty if f.replace("\\", "/") in touched]


def _load_the_rest():
    """Every module the steps after the move use, loaded while the tree is still whole. 2026-12-24: a sync moved the
    files, then loaded the NEW core/sync.py beside the OLD core/settings.py it held in memory: ImportError, and the
    precompile, the hook server and the search programs waited for a second sync."""
    from ..hookd import hookprogram, switch  # noqa: F401
    from . import checkout_hold, editable, launcher_guard  # noqa: F401
    from . import sync as loaded             # noqa: F401


def _one_writer(fn):
    """G19.496: one writer of the installed copy at a time; a live change in progress is waited for, never raced."""
    def wrapped(tree=None, *a, **k):
        tree = tree if tree is not None else locate()
        if not tree or not Path(tree).is_dir():          # nothing to lock: inspect says NOT-FOUND
            return fn(tree, *a, **k)
        from . import livehere
        with livehere.alone(tree):
            return fn(tree, *a, **k)
    wrapped.__name__, wrapped.__doc__ = fn.__name__, fn.__doc__
    return wrapped


@_one_writer
def sync(tree=None, fetch=True, run=fkproc.run):
    """Fetch, fast-forward the installed tree to origin/main, verify. Never resets, never deletes."""
    tree = tree if tree is not None else locate()
    row = inspect(tree, fetch=fetch)
    row["action"] = "none"
    parked = row["verdict"] == "DIVERGED" and not row["dirty"] and _git(tree, "symbolic-ref", "--quiet", "--short", "HEAD")[1]
    if parked:                                # its commits are safe on that branch; the live copy belongs on main
        row["parked"] = parked
    elif row["verdict"] in ("NOT-FOUND", "ERROR", "DIVERGED"):
        return _fail(row, "refused: " + row["why"])
    carried, aside = [], ""
    if row["verdict"] == "DIRTY" or row.get("dirty"):
        # An uncommitted file stops the update only when the update also changes it; git carries the others across
        # (the main checkout has the same rule, G18.23). 2026-12-23: one line the keeper wrote into a plan row held
        # the installed copy on old code, and the repairs merged that night did not run.
        dirty = _dirty_files(tree)
        from . import sync as _sync
        hit = _sync.dirty_in_the_way(str(tree), row.get("main") or "", dirty) if row["verdict"] == "BEHIND" else dirty
        # G18.116: a change in a file the update also changes held this copy on old code until a person looked. Nobody
        # works here: the change is kept as a patch beside the tree, proven whole, and only then the file is put back.
        aside = _put_aside(tree, hit, row["head"]) if hit and row["verdict"] == "BEHIND" else ""
        if (hit and not aside) or not dirty:
            return _fail(row, "refused: uncommitted changes in the installed tree (left alone)"
                         + (": " + ", ".join(hit[:5]) + (f" and {len(hit) - 5} more" if len(hit) > 5 else "") if hit else ""))
        carried = [f for f in dirty if f not in hit]
    if row.get("fetched") is False:
        return _fail(row, f"refused: could not fetch origin ({row.get('fetch_error', '')})")
    fixed = ""
    # a main checkout that is behind is told, not repaired here: a reinstall does not move it
    if row["verdict"] == "OK" and any(not b.startswith("the main checkout") for b in runtime_check(tree, run)):
        fixed = "; runtime repaired: " + runtime_repair(tree, run)
    if row["verdict"] == "OK":
        sib = fixed + _sync_sibling_installed(tree, row["head"])
        sib += _wheel_level(run, tree=tree)
        ok, ver = _smoke(tree, run)
        if ok:
            _join_hook_server(tree)
            sib += _hook_program(tree)
        return _done(row, ok, f"already level at {row['head'][:10]}{sib}; {ver}" if ok else f"level but fieldkit does not load: {ver}")
    from . import checkout_hold               # a running build reads this tree
    held = checkout_hold.busy(str(tree))
    if held:
        return _fail(row, f"refused: {held}; the build reads it, sync again when it ends")
    old, new = row["head"], row["main"]
    _load_the_rest()
    moved = _new_files_aside(tree, new)
    code, err = _checkout(tree, new)
    if code:
        return _fail(row, f"refused: checkout of {new[:10]} failed: {err[:160]}")
    row["action"] = "moved"
    pyc = _precompile(tree)                    # before anything below can end this early
    from . import livehere                     # G19.490: a repair that runs here and is not merged goes on again
    sib_again = livehere.again_line(tree)
    from . import sync as _sync
    row["why"] = row.get("why", "") + _sync._journal_take(str(tree), old, new)
    _, changed, _ = _git(tree, "diff", "--name-only", old, new, "--", "pyproject.toml")
    pip = ""
    if changed:
        from . import editable
        if editable.install_mode()[0] == "wheel":      # a wheel stays a wheel: the sandboxed agent needs it
            failed = editable.wheel(tree, run=run)
            pip = "; wheel rebuilt (pyproject changed)" + (" FAILED" if failed else "")
        else:
            r = run(nowindow.pip("install", "--no-deps", "-q", "-e", str(tree)), capture_output=True,
                    text=True)
            failed = r.returncode
            pip = "; pip install -e re-run (pyproject changed)" + (
                f" FAILED: {(r.stderr or '').strip()[-120:]}" if failed else "")
        if failed:
            return _fail(row, f"moved {old[:10]} -> {new[:10]}{pip}")
    if not changed:
        pip = _wheel_level(run, tree=tree)             # any moved commit: a wheel copy is rebuilt, not only on pyproject
    head = sha_of(tree)
    sib = _sync_sibling_installed(tree, head) + moved + sib_again
    ok, ver = _smoke(tree, run)
    if head != new:
        return _fail(row, f"HEAD {head[:10]} != origin/{BRANCH} {new[:10]} after the move")
    if ok:
        _join_hook_server(tree)
        sib += _hook_program(tree)
    row["head"], row["behind"], row["verdict"] = head, 0, "OK"
    if aside:
        row["aside"] = aside
        sib += f"; {len(hit)} changed file(s) the update also changes were put aside, nothing thrown away: {aside} (put back: git apply FILE)"
    if carried:
        row["carried"] = carried
        sib += (f"; {len(carried)} uncommitted file(s) the update does not change were kept as they are: "
                + ", ".join(carried[:5]) + (f" and {len(carried) - 5} more" if len(carried) > 5 else ""))
    return _done(row, ok, f"moved {old[:10]} -> {new[:10]} ({row.pop('moved_n', '')}HEAD = origin/{BRANCH}){pip}{pyc}{sib}; {ver}"
                 if ok else f"moved to {new[:10]} but fieldkit does not load: {ver}")


def _join_hook_server(tree):
    """G15.18: the hooks an update added join the resident server, after the installed copy was brought level."""
    from ..hookd import switch
    if Path(tree).name == switch.INSTALLED:
        switch.upgrade()


def _hook_program(tree):
    """The compiled hook program of this copy and of its `Fieldkit-installed` sibling follows its source: a moved folder
    alone leaves the old program running (2026-12-20). Never fails a sync."""
    from ..hookd import hookprogram
    base = Path(tree).resolve()
    sib = base.parent / "Fieldkit-installed"
    trees = [base] + ([sib] if sib != base and (sib / ".git").exists() and _same_common_dir(base, sib) else [])
    try:
        return "".join(dict.fromkeys(hookprogram.follow(t) if r == hookprogram.RECIPE else hookprogram.follow(t, recipe=r)
                                     for r in hookprogram.PROGRAMS for t in trees))
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return f"; hook program not checked ({str(e)[:80]})"


def _put_aside(tree, files, head):
    """The uncommitted change of `files` written as a patch beside the tree, proven to be that whole change (it comes off
    again cleanly), and only then the files put back to HEAD. -> the patch's path; '' when a step failed: nothing lost,
    the caller refuses as before."""
    patch = Path(str(tree) + ".stray") / f"{time.strftime('%Y%m%d-%H%M%S')}-{head[:10]}.patch"
    with contextlib.suppress(OSError):
        patch.parent.mkdir(parents=True, exist_ok=True)
    kept = not _git(tree, "diff", "--binary", f"--output={patch}", "HEAD", "--", *files)[0] and patch.is_file() and patch.stat().st_size
    if not kept or _git(tree, "apply", "--check", "--reverse", str(patch))[0]:
        return ""
    return "" if _git(tree, "checkout", "HEAD", "--", *files)[0] else str(patch)


def _new_files_aside(tree, new):
    """Files git does not track here but `new` brings: moved whole into a folder beside the tree. -> the words that
    say where, '' for none. 2026-12-23: a plan row written into this copy an hour before the same row reached main refused every update,
    twice in one evening."""
    ours = set(_git(tree, "ls-files", "--others", "--exclude-standard", "-z")[1].split("\0")) - {""}
    ours &= set(_git(tree, "ls-tree", "-r", "-z", "--name-only", new)[1].split("\0")) if ours else set()
    folder = Path(str(tree) + ".stray") / f"{time.strftime('%Y%m%d-%H%M%S')}-new"
    for rel in sorted(ours):
        with contextlib.suppress(OSError):            # held open: the checkout then refuses and names it, as before
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(tree) / rel).rename(folder / rel)
    return f"; {len(ours)} file(s) the update brings itself were here already: the old ones are in {folder}" if ours else ""


def _dirty_files(tree):
    """-> the tracked files with uncommitted changes, as git names them (a rename: its new name)."""
    out = []
    for ln in _git(tree, "status", "--porcelain", "--untracked-files=no")[1].splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) == 2:
            out.append(parts[1].split(" -> ")[-1].strip().strip('"'))
    return out


def _fail(row, why):
    row.update(ok=False, why=why)
    return row


def _done(row, ok, why):
    row.update(ok=ok, why=why)
    return row


def sync_line(row):
    return f"installed copy sync: {'PASS' if row.get('ok') else 'FAIL'}: {row['why']}"


def hook_line(call, event):
    """SessionStart only, report only (no fetch, no rewrite): one line when the installed copy is behind, dirty,
    diverged; silent when level or when this machine has no separate installed tree. Never raises."""
    try:
        if event != "SessionStart":
            return ""
        row = inspect_cached(locate_cached())
        if row["verdict"] == "NOT-FOUND":
            return ""   # normal on a machine that runs from a checkout (module docstring): never a line per session
        if row["verdict"] == "OK":
            from ..github import standing
            return standing.hook_line()
        return "FIELDKIT INSTALLED COPY " + line(row) + ". Fix: fieldkit installed sync"
    except Exception:  # noqa: BLE001 - a courtesy line must never break the session's hook
        return ""


def after_merge(repo, base=BRANCH):
    """After a merge into main landed (ship): sync the installed copy when it belongs to the same repository.
    -> the one PASS/FAIL line, or "" for another repository or no installed copy. Never raises."""
    try:
        tree = locate()
        if not tree or not (Path(tree) / ".git").exists():
            return ""
        a = _git(repo, "rev-parse", "--git-common-dir")[1]
        b = _git(tree, "rev-parse", "--git-common-dir")[1]
        same = lambda p, d: os.path.normcase(str((Path(d) if Path(d).is_absolute() else Path(p) / d).resolve()))  # noqa: E731
        if same(repo, a) != same(tree, b):
            return ""
        return sync_line(sync(tree))
    except Exception as e:  # noqa: BLE001
        return f"installed copy sync: FAIL: {str(e)[:120]}"


def _parsed(p, a):
    """`live --list`: argparse refuses an option that comes first in a rest list, so live's own words go past it."""
    args = p.parse_args(a[:1] if a[:1] == ["live"] else a)
    if a[:1] == ["live"]:
        args.rest = a[1:]
    return args


def _where_or_live(args):
    if args.cmd == "live":
        from . import livehere
        return livehere.main(args.rest)
    t = locate()
    print(t or "NOT-FOUND")
    return 0 if t else 3


def main(argv=None):
    p = argparse.ArgumentParser(prog="fieldkit installed", description="The installed Fieldkit follows origin/main.",
                                epilog=__doc__.split("Door statement")[0])
    sub = p.add_subparsers(dest="cmd")
    for name in ("check", "sync"):
        sub.add_parser(name,
            help={"check": "say whether the installed copy is behind main", "sync": "bring the installed copy up to main"}[name]).add_argument("--json", action="store_true")
    sub.add_parser("where", help="show which installed folder this command uses")
    sub.add_parser("live", help="run a repair on this computer now, ahead of main: live WORK-FOLDER, live --list, live --off NAME",
                   add_help=False).add_argument("rest", nargs=argparse.REMAINDER)
    args = _parsed(p, sys.argv[1:] if argv is None else list(argv))
    if args.cmd in ("where", "live"):
        return _where_or_live(args)
    if args.cmd == "sync":
        row = sync()
        print(json.dumps(row, indent=1) if args.json else sync_line(row))
        return 0 if row.get("ok") else 3
    if args.cmd == "check":
        tree = locate()
        row = inspect(tree, fetch=False)
        if row["verdict"] == "OK":
            bad = runtime_check(tree)
            if bad:
                row.update(verdict="STALE-RUN", runtime=bad, why="; ".join(bad) + ". Fix: fieldkit installed sync")
        print(json.dumps(row, indent=1) if args.json else line(row))
        return 0 if row["verdict"] == "OK" else 3
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
