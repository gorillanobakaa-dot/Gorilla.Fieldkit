"""E2E for fieldkit roadmap: the real entry point on a clean runner (Windows and Linux), a stranger-shaped folder.

No Fieldkit plan, no GitHub, no network: init guesses stages from the README, --write makes a ROADMAP.md.
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import pathlib
import subprocess
import sys
import tempfile


def fk(cwd, *args):
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL, cwd=cwd)


d = pathlib.Path(tempfile.mkdtemp())
(d / "README.md").write_text("# Toy\n- [x] design\n- [ ] build\n", encoding="utf-8")
r = fk(d, "roadmap", "init", str(d), "--json")
assert r.returncode == 0 and json.loads(r.stdout)["made"], r.stdout + r.stderr
r = fk(d, "roadmap", "--write", "--json")
assert r.returncode == 0 and json.loads(r.stdout)["ok"], r.stdout + r.stderr
text = (d / "ROADMAP.md").read_text(encoding="utf-8")
assert "design" in text and "1/2" in text and "NOT REFRESHED" not in text, text
print("roadmap e2e ok")
