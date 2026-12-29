"""e2e for `fieldkit portable` (G11.32): the stranger test and the update test, with an EMPTY home folder.

    python .github/e2e/portable.py stranger   a new computer: agents present, nothing set up; apply, then every hook, skill,
                                              rules file and subagent setting is there, and the guards fire once
    python .github/e2e/portable.py update     the newest release is put in place as it was (its own installers), then the
                                              steps `fieldkit sync --apply` runs after an update (rules, portable apply);
                                              the same list must be complete and the guards must fire

Both fail when one item is missing. The real home is never touched: HOME and USERPROFILE point at a temp folder."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path.cwd()


def sh(args, home, cwd=ROOT, ok=(0,)):
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "FIELDKIT_KEEPER_NO_SCHEDULE": "1",
           "FIELDKIT_AUTO_UPDATE": "off", "FIELDKIT_CLAUDE_HOME": str(Path(home) / ".claude")}
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(cwd))
    print("$", " ".join(map(str, args)), "->", r.returncode)
    print((r.stdout + r.stderr)[-1500:])
    assert r.returncode in ok, f"exit {r.returncode}: {' '.join(map(str, args))}"
    return r


def agents_home(tmp):
    home = Path(tmp) / "home"
    for d in (".claude", ".gemini", ".codex"):               # the agents the stranger has installed; nothing else exists
        (home / d).mkdir(parents=True)
    return home


def finish(home):
    sh([sys.executable, "-m", "fieldkit", "portable", "check", "--home", str(home)], home)
    sh([sys.executable, "-m", "fieldkit", "portable", "prove", "--home", str(home)], home)
    sh([sys.executable, "-m", "fieldkit", "gaps", "scan", "--home", str(home), "--home-only"], home)   # G11.45: no gap in a fresh home
    assert (home / ".claude" / "settings.json").is_file() and (home / ".claude" / "skills" / "fieldkit-ship").is_dir()
    assert_installed(home)


def assert_installed(home):
    """G11.32d: what a stranger must have after the install, read back from disk and from a NEW shell."""
    r = subprocess.run("fk --version", shell=True, capture_output=True, text=True, env={**os.environ, "HOME": str(home)})
    print("$ fk --version (new shell) ->", r.returncode, (r.stdout + r.stderr)[-200:])
    assert r.returncode == 0, "fk does not resolve in a new shell"
    rules = [home / ".claude" / "CLAUDE.md", home / ".codex" / "AGENTS.md", home / ".gemini" / "GEMINI.md"]
    assert all(p.is_file() and p.stat().st_size > 200 for p in rules), [str(p) for p in rules if not p.is_file()]
    hooks = (home / ".claude" / "settings.json").read_text(encoding="utf-8")
    for mod in ("toolrouter", "autopilot.room", "zero.anchor", "autopilot.ownercmd", "tokens.trim"):
        assert mod in hooks, f"hook {mod} missing from settings.json"
    assert (home / ".codex" / "hooks.json").is_file(), "Codex native hook missing"
    code = ("from fieldkit.lifecycle import keeper; s = keeper._plan(); print(len(s)); "
            "raise SystemExit(0 if s else 3)")
    k = sh([sys.executable, "-c", code], home, ok=(0, 3))
    assert k.returncode == 0 or sys.platform not in ("win32", "linux", "darwin"), "the keeper timer is not offered on this system"

def stranger():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:   # a job worktree under the test home may still be written as it is removed
        home = agents_home(tmp)
        sh([sys.executable, "-m", "fieldkit", "portable", "check", "--home", str(home)], home, ok=(3,))   # nothing yet: it says so
        sh([sys.executable, "-m", "fieldkit", "portable", "apply", "--home", str(home), "--profile", "public"], home)
        finish(home)


def update():
    tags = subprocess.run(["git", "tag", "--list", "v*", "--sort=-v:refname"], capture_output=True, text=True, cwd=str(ROOT)).stdout.split()
    assert tags, "no release tag in this checkout (fetch-depth: 0, fetch-tags: true)"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:   # a job worktree under the test home may still be written as it is removed
        prev = Path(tmp) / "prev"
        subprocess.run(["git", "worktree", "add", "--detach", str(prev), tags[0]], check=True, cwd=str(ROOT))
        home = agents_home(tmp)
        try:                                                   # the previous release's own installers, as a user ran them
            sh([sys.executable, "-m", "fieldkit", "rules", "install", "--home", str(home), "--profile", "public"], home, cwd=prev)
        except AssertionError:
            sh([sys.executable, "-m", "fieldkit", "rules", "install", "--home", str(home)], home, cwd=prev)
        sh([sys.executable, str(prev / "install_skills.py")], home, cwd=prev)
        print(f"previous release {tags[0]} is in place; now the update steps of this checkout")
        sh([sys.executable, "-m", "fieldkit", "rules", "install", "--home", str(home)], home)          # rules row of sync --apply
        sh([sys.executable, "-m", "fieldkit", "portable", "apply", "--home", str(home)], home)         # portable row of sync --apply
        finish(home)
        subprocess.run(["git", "worktree", "remove", "--force", str(prev)], cwd=str(ROOT))


if __name__ == "__main__":
    {"stranger": stranger, "update": update}[sys.argv[1]]()
    print("PORTABLE E2E: OK", sys.argv[1], sys.platform)
