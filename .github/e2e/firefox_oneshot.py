"""e2e: the real `fieldkit firefox oneshot` entry point on this OS: a one-shot patch script captured as data (never
run), then previewed, applied, verified and undone on a throwaway tree. No network, no Firefox source."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

d = Path(tempfile.mkdtemp())
root = d / "Gorilla.firefox"
(root / "harness").mkdir(parents=True)
target = root / "harness" / "a.py"
target.write_text("def f():\n    return 1\n", encoding="utf-8")
scripts = d / "scripts" / "one-shot-patches-2026-09-09"
scripts.mkdir(parents=True)
(scripts / "fix_a.py").write_text(
    "import io\n"
    f"P = r\"{target}\"\n"
    "s = io.open(P, encoding='utf-8', newline='').read()\n"
    "s = s.replace('return 1', 'return 2', 1)\n"
    "io.open(P, 'w', encoding='utf-8', newline='').write(s)\n", encoding="utf-8")
data = d / "oneshot.yaml"


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "firefox", "oneshot", *a, "--data", str(data),
                        "--root", str(root)], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


fk("capture", str(d / "scripts"))
assert target.read_text(encoding="utf-8") == "def f():\n    return 1\n"     # capture never runs a script
fk("fix_a", "--verify", expect=3)
fk("fix_a", "--preview")
fk("fix_a", "--apply")
assert "return 2" in target.read_text(encoding="utf-8")
fk("fix_a", "--verify")
fk("fix_a", "--undo")
assert target.read_text(encoding="utf-8") == "def f():\n    return 1\n"
print("firefox oneshot e2e: PASS")
