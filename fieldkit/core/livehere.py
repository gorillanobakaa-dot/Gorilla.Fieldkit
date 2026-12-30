"""A repair is live on this computer at once (G19.475).

A repair that passed its checks here used to wait for GitHub's tests and the merge train before the Fieldkit that RUNS
on this computer had it. 2026-12-27: the repair for 34 frozen plan rows was ready at 21:19 and the keeper ran the old
code until the owner asked at 21:50 why nobody had put it into the local copy. Job places stood at 52 % for two hours.

`go_live` takes the product files a work folder changed against main and applies them to the installed tree as an
uncommitted change. Nothing is committed, nothing is pushed, main is not moved; `fieldkit installed sync` already
carries such a change across an update and puts it aside when the update brings the same lines. A patch that does not
fit, or that leaves a file Python cannot read, is taken off again and said plainly. Owner files, rules, tests and the
merged lists are never taken: they reach this computer only through main.

A change to the keeper's own files (fieldkit/lifecycle, fieldkit/github) must leave the keeper able to read GitHub:
the installed keeper reads the open pull requests once before the change and once after it, each in a new program.
What read before and no longer reads is taken off again (G19.493).

Door statement: reads two git folders, writes files of the installed tree and state/live/ in it. Network: only that
read of GitHub's open pull requests, through gh, by the tree's own keeper."""
import contextlib
import json
import os
import py_compile
import re
import sys
import time
from pathlib import Path

from . import heldfile, installed

NEVER = re.compile(r"fieldkit/autopilot/(hardlines|claude_hook|budget|breaker)\.py$|fieldkit/method/(mutate\.py|codegate_proven\.yaml|"
                   r"dont\.yaml)$|fieldkit/desk/(tools\.yaml|platform_index\.json)$|(^|/)rules/")
LIVE = "LIVE HERE"
NOT = "NOT LIVE HERE"


def takes(path):
    """Product code only: a file under fieldkit/ that is no owner file, no rules file and no list a merge driver joins."""
    return path.startswith("fieldkit/") and not NEVER.search(path)


def folder(tree):
    d = Path(tree) / "state" / "live"
    d.mkdir(parents=True, exist_ok=True)
    return d


def entries(tree):
    f = folder(tree) / "live.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []


def _keep(tree, rows):
    (folder(tree) / "live.jsonl").write_bytes("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode())


def _unreadable(tree, files):
    """-> the first taken Python file that no longer compiles, with the reason; '' when all of them do."""
    for f in files:
        p = Path(tree) / f
        if f.endswith(".py") and p.exists():
            try:
                py_compile.compile(str(p), doraise=True, cfile=str(folder(tree) / "check.pyc"))
            except py_compile.PyCompileError as e:
                return f"{f}: {str(e.msg).strip().splitlines()[-1][:120]}"
            if name := _undefined(p):
                return f"{f}: the name {name} is not defined"
    return ""


def _undefined(path):
    """-> the first name a Python file uses and never defines (G19.493 step 4), or ''. Uses pyflakes when it is there."""
    try:
        from pyflakes import checker
        import ast
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        for m in checker.Checker(ast.parse(text), str(path)).messages:
            if type(m).__name__ == "UndefinedName":
                return m.message_args[0]
    except Exception:  # noqa: BLE001 - no pyflakes here: the compile check above still stands
        return ""
    return ""


def _fits(tree, patch, git):
    """-> 'yes', 'already' (the installed copy has these lines) or the reason it does not fit."""
    code, _, err = git(tree, "apply", "--check", str(patch))
    if not code:
        return "yes"
    back = git(tree, "apply", "--reverse", "--check", str(patch))[0]
    return "already" if not back else (err.splitlines() or ["the lines differ"])[0][:160]


def _taken(work, tree, base, git):
    """-> (branch name, the product files it changed against main, the patch file git wrote for them)."""
    name = git(work, "rev-parse", "--abbrev-ref", "HEAD")[1] or "work"
    files = [f for f in git(work, "diff", "--name-only", f"{base}...HEAD")[1].splitlines() if takes(f)]
    patch = folder(tree) / (re.sub(r"[^A-Za-z0-9._-]+", "-", name) + ".patch")
    if any(r["name"] == name for r in entries(tree)):  # sent a second time: the first comes out before its patch file is written over
        off(name, tree, git)
    if files:
        git(work, "diff", "--binary", f"--output={patch}", f"{base}...HEAD", "--", *files)   # git writes it: no byte is lost
    return name, files, patch


KEEPER_FILES = re.compile(r"fieldkit/(lifecycle|github)/")
READS = "from fieldkit.lifecycle import keeper; p = keeper.Ports(); p.row_requests(); p.prs()"


def _reads(tree):
    """-> (True, '') when the keeper of this tree reads GitHub's open pull requests now, else (False, the last line it
    wrote). A new program with the tree's own code: what is loaded here is the code from before the change."""
    from .. import proc
    r = proc.run([sys.executable, "-c", READS], cwd=str(tree), capture_output=True, text=True, encoding="utf-8",
                 errors="replace", env={**os.environ, "PYTHONPATH": str(tree)})
    return r.returncode == 0, ((r.stderr or "").strip().splitlines() or [""])[-1][:200]


def _read_before(tree, files, reads):
    """-> the read check to repeat after the change, or None: the change is not the keeper's, or GitHub did not answer
    before it either (then a failed read afterwards proves nothing against the change)."""
    return reads if any(KEEPER_FILES.match(f) for f in files) and reads(tree)[0] else None


def _stopped_reading(tree, reads):
    ok, why = reads(tree) if reads else (True, "")
    return "" if ok else f"the keeper read GitHub before this change and no longer does ({why})"


def _applied(tree, patch, files, smoke, git, reads=None):
    """Apply, then prove the copy still reads and starts. -> '' or why it was taken off again."""
    git(tree, "apply", str(patch))
    why = (_unreadable(tree, files) or ("" if smoke(tree)[0] else "fieldkit does not start")
           or _stopped_reading(tree, reads))
    if why:
        git(tree, "apply", "--reverse", str(patch))
    return why


def _apart(work, tree):
    """-> the installed tree, or None when there is none apart from the work folder itself."""
    tree = installed.locate() if tree is None else tree
    return tree if tree and Path(tree).resolve() != Path(work).resolve() else None


def _starts(tree):
    return True, ""


def _noted(tree, name, files, patch, now, fit):
    _keep(tree, [r for r in entries(tree) if r["name"] != name]
          + [{"name": name, "files": files, "patch": str(patch), "at": time.time() if now is None else now}])
    if fit == "already":
        return f"{LIVE}: already in the installed copy ({len(files)} file(s))"
    return f"{LIVE}: {len(files)} file(s) of {name} run on this computer now; undo: fieldkit installed live --off {name}"


_MINE = []


def _missing_back(tree, git):
    """Every file under fieldkit/ that the commit has and the folder lacks is written back. -> their names."""
    gone = [f for f in git(tree, "ls-files", "--deleted", "--", "fieldkit")[1].splitlines() if f.strip()]
    if gone:
        git(tree, "checkout", "HEAD", "--", *gone)
    return gone


def run_copy(tree, git=installed._git, stamp=None, purelib=None):
    """-> the folder that holds the copy the `fk` command runs (site-packages), when that copy was built from `tree`
    at the commit the tree stands on and is another folder than the tree; else None. 2026-12-28 10:43: a repair of
    `fk roadmap` was "LIVE HERE" in the installed tree and the owner's `fk`, a wheel in site-packages, still ran the
    old code until the next update. A copy built from an older commit is left alone: one newer file among older
    ones may not start; the update rebuilds it."""
    from . import editable
    st = editable.read_stamp() if stamp is None else stamp
    if not st.get("source") or Path(st["source"]).resolve() != Path(tree).resolve():
        return None
    if st.get("commit") != git(tree, "rev-parse", "HEAD")[1].strip():
        return None
    if purelib is None:
        import sysconfig
        purelib = sysconfig.get_paths()["purelib"]
    there = Path(purelib)
    apart = (there / "fieldkit").is_dir() and there.resolve() != Path(tree).resolve()
    return there if apart else None


def _same(src, dst):
    return dst.is_file() and dst.read_bytes() == src.read_bytes()


def to_run_copy(tree, files, there):
    """Make the copy the command runs equal to the tree, for these files only. -> how many it wrote or removed."""
    n = 0
    for f in sorted(files) if there else ():
        src, dst = Path(tree) / f, Path(there) / f
        if src.is_file() and not _same(src, dst):
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".live-tmp")
            tmp.write_bytes(src.read_bytes())
            heldfile.replace(tmp, dst, reopen=False)     # whole file or old file, never half of one
            n += 1
        elif not src.is_file() and dst.is_file():
            dst.unlink()                                 # a file a live change added and that was taken off again
            n += 1
    return n


def _live_files(tree):
    return {f for r in entries(tree) for f in r["files"]}


def _follow(tree, before, git):
    """What a writer changed in the tree reaches the copy `fk` runs before the lock is let go. Never raises."""
    try:
        return to_run_copy(tree, before | _live_files(tree), run_copy(tree, git))
    except Exception:  # noqa: BLE001 - the tree is right; the update rebuilds the copy
        return 0


def _say_restored(tree, files):
    """G19.496 step 6: files a writer left missing were written back; say it once on stderr and in live/restored.txt
    (a person or the keeper reads it), never silently."""
    if not files:
        return
    line = f"installed copy: {len(files)} missing file(s) written back after a live change: {', '.join(files[:5])}"
    print(line, file=sys.stderr)
    try:
        with open(folder(tree) / "restored.txt", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
    except OSError as e:
        print(f"restored.txt not written ({e})", file=sys.stderr)


@contextlib.contextmanager
def alone(tree, git=installed._git, sleep=time.sleep, lock=None):
    """One writer of the installed copy at a time, and no file missing when it leaves. 2026-12-28 05:48: eight jobs sent
    repairs within minutes; two rebuilds ran at once (05:48:22 and 05:49:45), fieldkit/cli.py and fieldkit/review_view.py
    were gone and every Fieldkit command on this computer ended with "No module named fieldkit.cli" until Zero put them
    back by hand. The lock is the system's (it lets go when the holder ends, in any way): no time limit."""
    if _MINE:                                            # settle -> off: this process holds it already
        yield
        return
    from . import oslock
    lock = lock or oslock.FileLock(folder(tree) / "writer.lock")
    while not lock.take():
        sleep(1)
    _MINE.append(lock)
    before = _live_files(tree)
    try:
        yield
    finally:
        _say_restored(tree, _missing_back(tree, git))
        _follow(tree, before, git)
        _MINE.pop()
        lock.release()                                   # the next writer goes on


def go_live(work, tree=None, base="origin/main", git=installed._git, smoke=_starts, now=None, reads=_reads):
    """Apply what `work` changed in product files to the installed tree. -> one line, LIVE HERE ... or NOT LIVE HERE ...
    Never raises on a refusal; the installed tree is as before whenever the line says NOT."""
    tree = _apart(work, tree)
    if not tree:
        return f"{NOT}: no installed copy apart from this folder"
    with alone(tree, git):
        said = _go_live(work, tree, base, git, smoke, now, reads)
        return said + _run_copy_word(tree, said, git)


def _run_copy_word(tree, said, git):
    """G19.505 step 3: after a LIVE line, say how many files reached the copy `fk` runs, or that it waits for the update."""
    if not said.startswith(LIVE):
        return ""
    there = run_copy(tree, git)
    if not there:
        return "; the `fk` command's own copy is older and waits for the next update"
    return f"; {to_run_copy(tree, _live_files(tree), there)} file(s) reached the `fk` command's copy"


def _go_live(work, tree, base, git, smoke, now, reads):
    name, files, patch = _taken(work, tree, base, git)
    if not files:
        return f"{NOT}: this change holds no product file (owner files, rules, tests and merged lists wait for main)"
    fit = _fits(tree, patch, git)
    if fit not in ("yes", "already") and _appended(tree, patch):   # G19.490 step 4: lines added at the end go on
        return _noted(tree, name, files, patch, now, "yes")
    if fit not in ("yes", "already"):
        return f"{NOT}: the change does not fit the installed copy ({fit}); it arrives with the merge"
    bad = fit == "yes" and _applied(tree, patch, files, smoke, git, _read_before(tree, files, reads))
    if bad:
        return f"{NOT}: taken off again, {bad}"
    return _noted(tree, name, files, patch, now, fit)


def _in_commit(tree, files, git):
    """-> those of `files` the commit has: one `git ls-tree` for all of them, not one `git cat-file` each (G19.132). A
    list that cannot be read asks file by file: "not there" moves a file aside, so it is never guessed."""
    code, out, _ = git(tree, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", *files) if files else (0, "", "")
    if code:
        return [f for f in files if not git(tree, "cat-file", "-e", f"HEAD:{f}")[0]]
    there = set(out.split("\0"))
    return [f for f in files if f in there]


def _put_on(tree, patch, git):
    """Apply `patch`. -> 'yes', 'already' (the copy has these lines) or why it does not fit. `git apply` changes all files
    of a patch or none, so a check before it was a second program for the same answer (G19.132)."""
    code, _, err = git(tree, "apply", str(patch))
    if not code:
        return "yes"
    back = git(tree, "apply", "--reverse", "--check", str(patch))[0]
    return "already" if not back else (err.splitlines() or ["the lines differ"])[0][:160]


def _set_back(tree, files, git):
    """Every file a live change touched goes back to the commit the tree stands on. What was there is kept first: the
    changed lines as one patch beside the notes, a file main does not have as itself in a folder there."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    known = _in_commit(tree, files, git)
    if known:
        git(tree, "diff", "--binary", f"--output={folder(tree) / f'before-{stamp}.patch'}", "HEAD", "--", *known)
        git(tree, "checkout", "HEAD", "--", *known)
    for f in sorted(set(files) - set(known)):
        src, dst = Path(tree) / f, folder(tree) / f"before-{stamp}-new" / f
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.replace(dst)


def _tail_lines(patch):
    """-> {file: lines} when the patch only ADDS lines at the end of each file it names (one hunk, no deleted line, no
    context after the added lines), else None. G19.490 step 4: such lines are appended, not patched by place."""
    out, cur, hunks = {}, None, 0
    for ln in Path(patch).read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.startswith(("new file", "deleted file", "GIT binary", "rename ")):
            return None
        if ln.startswith("diff --git "):
            cur, hunks = ln.split(" b/", 1)[-1], 0
        elif ln.startswith("@@"):
            hunks += 1
            out[cur] = []
        elif cur in out and not _tail_line(ln, out[cur]):
            return None
    return out if out and hunks <= 1 and all(out.values()) else None


def _tail_line(ln, added):
    """Take one hunk line: True when it is an added line or a header; False for a deleted line or context after the added."""
    if ln[:1] == "+" and not ln.startswith("+++"):
        added.append(ln[1:])
    return not (ln[:1] == "-" and not ln.startswith("---")) and not (ln[:1] == " " and added)


def _appended(tree, patch):
    """Put the lines a tail-only patch adds at the end of the files as they are now. -> True when it did."""
    add = _tail_lines(patch)
    if not add:
        return False
    for f, lines in add.items():
        if not (Path(tree) / f).is_file():
            return False
    for f, lines in add.items():
        path = Path(tree) / f
        text = path.read_text(encoding="utf-8")
        path.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return True


def _rebuilt(tree, rows, git):
    """The installed copy = the commit it stands on + `rows`, put back in their order. No change is taken out by undoing
    its own lines: that fails once main or a later change moved them (2026-12-27 23:12: 'patch does not apply', the note
    was removed and the lines stayed). -> lines for the ones that no longer fit; they wait for main."""
    _set_back(tree, sorted({f for r in entries(tree) for f in r["files"]}), git)
    kept, said = [], []
    for r in rows:
        fit = _put_on(tree, r["patch"], git)
        if fit == "yes":
            kept.append(r)
        elif fit != "already" and _appended(tree, r["patch"]):
            kept.append(r)
        elif fit != "already":
            said.append(f"{r['name']} no longer fits without it and waits for main")
    _keep(tree, kept)
    return said


def off(name, tree=None, git=installed._git):
    """Take one live change off again. -> one line."""
    tree = installed.locate() if tree is None else tree
    with alone(tree, git):
        if not any(r["name"] == name for r in entries(tree)):
            return f"nothing live under the name {name}"
        said = _rebuilt(tree, [r for r in entries(tree) if r["name"] != name], git)
        return "; ".join([f"taken off: {name}"] + said)


def _pr_state(tree, name, run=None):
    """-> the state GitHub gives the branch's pull request (OPEN, MERGED, CLOSED), '' when it could not be read."""
    try:
        from fieldkit import proc as fkproc
        r = (run or fkproc.run)(["gh", "pr", "view", name, "--json", "state"], cwd=str(tree), capture_output=True, text=True)
        return str(json.loads(r.stdout or "{}").get("state", ""))
    except Exception:  # noqa: BLE001 - not read: never called merged
        return ""


def status(tree=None, git=installed._git, state=_pr_state):
    """-> lines. 'on main now' only when the pull request reads MERGED (G19.490); a change whose files equal the commit
    the tree stands on but whose pull request is not merged was taken off by an update: it stays listed, said so."""
    tree = installed.locate() if tree is None else tree
    rows, out = [], []
    for r in entries(tree):
        if git(tree, "diff", "--quiet", "HEAD", "--", *r["files"])[0]:
            out.append(f"{r['name']}: live here, not on main yet ({len(r['files'])} file(s))")
            rows.append(r)
        elif (s := state(tree, r["name"])) == "MERGED":
            out.append(f"{r['name']}: on main now")
        else:
            out.append(f"{r['name']}: NOT live here and not merged (pull request {s or 'not read'}): an update took it off; "
                       f"fieldkit installed live --again")
            rows.append(r)
    _keep(tree, rows)
    return out or ["nothing is live here ahead of main"]


def again(tree=None, git=installed._git):
    """G19.490 step 2: after `installed sync` moved the tree, every change of the ledger goes on again from its patch.
    One that arrived with main is forgotten; one that no longer fits is said by name. -> lines."""
    tree = installed.locate() if tree is None else tree
    held = alone(tree, git)                                  # G19.496 step 4: the sync is a writer too
    with held:
        rows = entries(tree)
        return _rebuilt(tree, rows, git) if rows else []


def again_line(tree):
    """`again` for the sync's result line; a fault is said once and never stops the sync."""
    try:
        return "".join("; " + x for x in again(tree))
    except Exception as e:  # noqa: BLE001
        return f"; live repairs not put on again ({str(e)[:80]})"


def _in_main(tree, head, git=installed._git):
    """True when the pull request's head commit is already in origin/main (closed by the merge train = merged); a head
    that is missing or cannot be asked counts as in main: nothing comes off without proof."""
    if not head:
        return True
    rc, _, _ = git(tree, "merge-base", "--is-ancestor", head, "origin/main")
    return rc != 1


def _closed(tree, pr):
    """"closed" for a pull request closed unmerged; the merge train closes merged ones too, so a head in main reads ""."""
    return "" if _in_main(tree, pr.get("headRefOid")) else "closed"


def _pr_look(tree, name, run=None):
    """-> "red" when GitHub's required tests failed on the open pull request of this branch, "closed" when it was
    closed and not merged; "" for everything else (green, running, merged, unreadable): nothing comes off without proof."""
    try:
        from fieldkit import proc as fkproc
        # `gh pr view`, never `gh pr list`: the list cuts the checks at 100 (2026-12-27: 280 checks, the two required
        # ones were past the cut and a red change read as not red)
        r = (run or fkproc.run)(["gh", "pr", "view", name, "--json", "state,headRefOid,statusCheckRollup"], cwd=str(tree),
                                capture_output=True, text=True)
        pr = json.loads(r.stdout or "{}")
        checks = pr.get("statusCheckRollup") or [] if pr.get("state") == "OPEN" else []
    except Exception:  # noqa: BLE001 - GitHub not read: the change stays
        return ""
    if pr.get("state") == "CLOSED":                    # MERGED is another word: `installed sync` settles that one
        return _closed(tree, pr)
    return "red" if any(str(c.get("name", "")).startswith("test (") and c.get("conclusion") == "FAILURE" for c in checks) else ""


WHY_OFF = {"red": ": its tests are red on GitHub; it runs here again when the repaired change is sent",
           "closed": " (its pull request is closed, not merged)"}


def settle(tree=None, look=_pr_look, git=installed._git):
    """G19.475 step 4: a live change whose tests went red on GitHub, or whose pull request was closed unmerged, comes off
    this computer. Any other answer (open, merged, not read) leaves it: never on time alone. -> one line each."""
    tree = installed.locate() if tree is None else tree
    out = []
    with alone(tree, git):
        for r in entries(tree):
            said = WHY_OFF.get(look(tree, r["name"]))
            if said:
                out.append(off(r["name"], tree, git) + said)
    return out


def _settled():
    try:
        return "".join(". " + x for x in settle())
    except Exception:  # noqa: BLE001 - the push and the pull request stand
        return ""


def after_push(work, branch, real):
    """The line `fieldkit ship push --auto` adds for a repair branch. Any fault here never fails the push."""
    if not real or not branch.startswith("fix/"):
        return _settled() if real else ""
    try:
        return _settled() + ". " + go_live(work, smoke=installed._smoke)
    except Exception as e:  # noqa: BLE001 - the push and the pull request stand
        return f". {NOT}: {type(e).__name__}: {str(e)[:120]}"


def main(argv=None):
    a = sys.argv[1:] if argv is None else list(argv)
    if a[:1] == ["--off"] and len(a) == 2:
        print(off(a[1]))
        return 0
    if a[:1] == ["--again"]:
        print("\n".join(again() or ["nothing to put on again"]))
        return 0
    if a[:1] == ["--list"] or not a:
        print("\n".join(settle() + status()))
        return 0
    said = go_live(a[0], smoke=installed._smoke)
    print(said)
    print("NEXT: fieldkit installed live --list")
    return 0 if said.startswith(LIVE) else 3


if __name__ == "__main__":
    sys.exit(main())
