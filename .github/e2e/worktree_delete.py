"""Plan W3, end to end: make a worktree, push it to a local bare remote, remove it through the REAL entry point
(`fieldkit size recycle --whole-folder`), check the disk is freed. On Windows also: the Explorer setting, check,
apply and undo, through `fieldkit win11 run` (the runner is thrown away afterwards)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BIG = 50 * 1024 * 1024


def run(*argv, cwd=None):
    r = subprocess.run([str(a) for a in argv], cwd=cwd, capture_output=True, text=True)
    print(f"$ {' '.join(map(str, argv))}\n{r.stdout}{r.stderr}[exit {r.returncode}]")
    return r


def git(cwd, *a):
    r = run("git", "-C", cwd, "-c", "user.name=e2e", "-c", "user.email=e2e", *a)
    assert r.returncode == 0
    return r.stdout


def main():
    here = Path(__file__).resolve().parents[2]
    tmp = Path(tempfile.mkdtemp(prefix="fk-e2e-"))
    bare, co, wt = tmp / "origin.git", tmp / "main", tmp / "wt"
    assert run("git", "init", "--bare", "-b", "main", bare).returncode == 0
    assert run("git", "clone", bare, co).returncode == 0
    git(co, "checkout", "-b", "main")
    (co / ".gitignore").write_text("build/\n", encoding="utf-8")
    git(co, "add", "-A")
    git(co, "commit", "-m", "base")
    git(co, "push", "origin", "main")
    git(co, "worktree", "add", "-b", "job", wt)
    (wt / "work.txt").write_text("done", encoding="utf-8")
    git(wt, "add", "-A")
    git(wt, "commit", "-m", "work")
    (wt / "build").mkdir()
    (wt / "build" / "big.bin").write_bytes(b"\0" * BIG)

    free_before = shutil.disk_usage(tmp).free
    git(wt, "push", "origin", "job")
    r = run(sys.executable, "-m", "fieldkit", "size", "recycle", "--whole-folder", wt, cwd=here)
    assert r.returncode == 0, "the safe worktree was not removed"
    assert not wt.exists(), "the folder is still there"
    assert "freed" in r.stdout and "origin/job" in r.stdout
    freed = shutil.disk_usage(tmp).free - free_before
    assert freed > BIG // 2, f"the disk was not freed ({freed} bytes)"
    assert (tmp / "origin.git").is_dir() and "work" in git(co, "log", "-1", "--format=%s", "origin/job")

    if sys.platform == "win32":
        fk = (sys.executable, "-m", "fieldkit", "win11", "run", "explorer-separate")
        for action, want in (("apply", None), ("check", "ON"), ("undo", None)):
            r = run(*fk, action, cwd=here)
            assert r.returncode == 0 and (want is None or want in r.stdout), action
        tools = tmp / "sysinternals"               # no Microsoft download: a stand-in, and --print starts nothing
        tools.mkdir()
        (tools / "procdump64.exe").write_bytes(b"")
        local = here / "fieldkit.local.json"
        assert not local.exists(), "this job runs on a fresh checkout only"
        local.write_text(json.dumps({"sysinternals_dir": str(tools)}), encoding="utf-8")
        r = run(sys.executable, "-m", "fieldkit", "win11", "explorer-dump", "--print", cwd=here)
        assert r.returncode == 0 and "-e -ma -w explorer.exe" in r.stdout
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK worktree_delete")


if __name__ == "__main__":
    main()
