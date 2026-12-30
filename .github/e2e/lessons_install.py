"""e2e (G11.32): a FRESH install into an empty home, then a session in a linked git worktree writes a lesson and the
collector reads it.

1. clone this checkout into an empty folder (the main checkout) and add a linked worktree, as an agent app does;
2. a new virtual environment with an empty HOME / USERPROFILE: `pip install -e` the clone (what INSTALL.md says);
3. from the worktree, the installed `fieldkit lessons add` and the worktree's own `python -m fieldkit lessons add`
   both write into state/coordination/lessons of the MAIN checkout, never into the worktree;
4. a lesson left in a side-session notes folder (the fallback when a write was refused) is read by
   `fieldkit lessons collect` through the shipped globs in fieldkit/method/lessons.yaml (LOCALAPPDATA points there).
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(cmd, cwd=None, env=None, timeout=900):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=cwd, env=env, timeout=timeout)
    print(f"$ {' '.join(str(c) for c in cmd)} -> {r.returncode}\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    assert r.returncode == 0, r.returncode
    assert "Traceback" not in r.stderr, r.stderr
    return r.stdout


def git(*a, cwd):
    return run(["git", "-c", "user.name=e2e", "-c", "user.email=e2e", *a], cwd=cwd)


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    home, main, wt = d / "home", d / "Fieldkit", d / "Fieldkit-wt"
    home.mkdir()
    git("clone", "-q", "--no-hardlinks", str(ROOT), str(main), cwd=d)
    git("worktree", "add", "-q", "-b", "e2e-wt", str(wt), cwd=main)
    assert (wt / ".git").is_file(), "the worktree is a linked one (.git is a file)"

    env = {k: v for k, v in os.environ.items() if not k.startswith(("FIELDKIT_", "CLAUDE_", "CODEX_", "GEMINI_"))}
    notes_root = home / "AppData" / "Local"
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(notes_root), PYTHONIOENCODING="utf-8")
    run([sys.executable, "-m", "venv", str(d / "venv")], env=env)
    vbin = d / "venv" / ("Scripts" if os.name == "nt" else "bin")
    vpy = vbin / ("python.exe" if os.name == "nt" else "python")
    run([vpy, "-m", "pip", "install", "-q", "-e", str(main)], env=env)
    fieldkit = vbin / ("fieldkit.exe" if os.name == "nt" else "fieldkit")
    assert fieldkit.is_file(), f"the install made no fieldkit command: {fieldkit}"

    shared = main / "state" / "coordination" / "lessons"
    out = json.loads(run([fieldkit, "lessons", "add", "installed copy: cmdtree was stale, regenerated",
                          "--session", "e2e-installed", "--json"], cwd=wt, env=env))
    assert Path(out["file"]).resolve() == (shared / "e2e-installed.md").resolve(), out
    out = json.loads(run([vpy, "-m", "fieldkit", "lessons", "add", "worktree copy: wrote through the shell",
                          "--session", "e2e-worktree", "--json"], cwd=wt, env=env))
    assert Path(out["file"]).resolve() == (shared / "e2e-worktree.md").resolve(), out
    assert not (wt / "state" / "coordination" / "lessons").exists(), "a lesson landed in the worktree"

    group = notes_root / "Claude-Data" / "claude_e2e" / "side-session-notes" / "local_e2e"
    group.mkdir(parents=True)
    (group / "plan-progress-lessons.md").write_text("# Lessons\n\n1. a refused write\n2. its fix\n", encoding="utf-8")
    got = json.loads(run([fieldkit, "lessons", "collect", "--json"], cwd=wt, env=env))
    names = {Path(f["file"]).name: (f["source"], f["lessons"]) for f in got["files"]}
    assert names.get("e2e-installed.md") == ("shared", 1), names
    assert names.get("e2e-worktree.md") == ("shared", 1), names
    assert names.get("plan-progress-lessons.md") == ("notes", 2), names
    git("worktree", "remove", "--force", str(wt), cwd=main)
print("e2e lessons install: ok")
