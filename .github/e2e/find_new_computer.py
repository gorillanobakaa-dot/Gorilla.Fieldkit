"""A new computer: the zip a person downloads, the real installer, no Rust. Then a sentence typed at a real terminal gets
an answer from the ready program that came in the zip. On Linux the same program also runs on a bare Debian."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import at_terminal  # noqa: E402

with tempfile.TemporaryDirectory(prefix="new computer ", ignore_cleanup_errors=True) as folder:
    top = Path(folder).resolve()
    archive, home, target, alone = top / "fieldkit.zip", top / "home", top / "Fieldkit", top / "alone"
    (home / "Desktop").mkdir(parents=True)
    alone.mkdir()
    subprocess.run(["git", "archive", "--format=zip", "--prefix=Gorilla.Fieldkit-main/", "-o", archive, "HEAD"], cwd=ROOT, check=True)
    # A person's computer has no Rust, and nothing of this runner's checkout on its path.
    os.environ["PATH"] = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep)
                                         if not shutil.which("cargo", path=p))
    assert shutil.which("cargo") is None, shutil.which("cargo")
    for name in ("PYTHONPATH", "FIELDKIT_SKIP_PIP", "CARGO_HOME"):
        os.environ.pop(name, None)
    os.environ.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "AppData" / "Roaming"),
                      LOCALAPPDATA=str(home / "AppData" / "Local"), FIELDKIT_ZIP_URL=archive.as_uri(), FIELDKIT_LANG="en")
    if sys.platform == "win32":
        install = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1"),
                   "-Target", str(target), "-Yes", "-Wheel"]    # the wheel mode: what E10 test 1 crashed in
        python = target / ".venv" / "Scripts" / "python.exe"
    else:
        shutil.copy(ROOT / "install.sh", alone / "install.sh")          # downloaded on its own, as the page says
        install = ["sh", str(alone / "install.sh"), "--yes", "--wheel", str(target)]
        python = target / ".venv" / "bin" / "python"
    done = subprocess.run(install, cwd=alone, capture_output=True, text=True, errors="replace", timeout=900)
    assert done.returncode == 0, (done.stdout[-4000:], done.stderr[-4000:])
    assert 'double-click "Find with Fieldkit"' in done.stdout, done.stdout[-3000:]

    # E10 (2026-12-11): the install is judged the way a new person sees it: no traceback, a plain "ready", the command to type
    shown = done.stdout + done.stderr
    assert "Traceback" not in shown, shown[-3000:]
    assert "Fieldkit is ready." in shown, shown[-3000:]
    fk_exe = python.parent / ("fk.exe" if sys.platform == "win32" else "fk")
    assert fk_exe.is_file() and str(fk_exe) in shown, ("no 'type this' line naming", str(fk_exe), shown[-3000:])
    where = subprocess.run([python, "-c", "import fieldkit; print(fieldkit.__file__)"], cwd=alone, capture_output=True, text=True,
                           check=True, timeout=120).stdout.strip()
    assert "site-packages" in where, ("not a wheel install", where)
    assert (Path(where).parent / "core" / "cmdtree.json").is_file(), "the wheel lacks fieldkit/core/cmdtree.json"
    for args in (["--version"], ["sitrep", "--help"], ["next", "--help"]):
        r = subprocess.run([fk_exe, *args], cwd=alone, capture_output=True, text=True, errors="replace", timeout=300)
        assert "Traceback" not in r.stdout + r.stderr, (args, (r.stdout + r.stderr)[-3000:])
        assert r.returncode in (0, 3), (args, r.returncode, (r.stdout + r.stderr)[-2000:])

    used = subprocess.run([python, "-c", "from fieldkit.desk import finder; print(finder.find_binary())"], cwd=alone,
                          capture_output=True, text=True, check=True, timeout=120).stdout.strip()
    assert "find_bin" in used and Path(used).is_relative_to(target), used
    os.chdir(alone)                                                      # outside Fieldkit's folder
    for command in ("fieldkit", "fieldkit.aliases"):                     # fieldkit and fk
        seen = at_terminal.screen([str(python), "-m", command], "my computer is slow\n0\n")
        assert at_terminal.has_row(seen, 1, "My computer is slow"), (command, seen)
    os.chdir(ROOT)

    if sys.platform.startswith("linux"):
        bare = top / "bare"
        bare.mkdir()
        shutil.copy2(used, bare / "fieldkit-find")
        subprocess.run([python, "-c", "import sys; from pathlib import Path; from fieldkit.desk import findlist; "
                        "findlist.fresh(Path(sys.argv[1]))", str(bare / "fieldkit-find.tsv")], cwd=alone, check=True, timeout=300)
        said = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "-v", f"{bare}:/find:ro",
                               "debian:stable-slim", "/find/fieldkit-find"], input="my computer is slow\n0\n",
                              capture_output=True, text=True, timeout=600)
        assert said.returncode == 0 and at_terminal.has_row(said.stdout, 1, "My computer is slow"), (said.stdout, said.stderr)
        print("bare Debian: PASS")
print("E2E find on a new computer: PASS")
