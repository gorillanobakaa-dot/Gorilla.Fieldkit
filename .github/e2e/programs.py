"""End to end: `fieldkit programs` finds the programs of a folder, writes their cards, and the cards load as tools."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    name = "e2eprog.exe" if os.name == "nt" else "e2eprog"
    (bin_dir / name).write_text("x")
    (bin_dir / name).chmod(0o755)
    env = dict(os.environ, PATH=str(bin_dir), FIELDKIT_LOCAL=str(tmp / "local"))
    run = lambda *a: subprocess.run([sys.executable, "-m", "fieldkit", "programs", *a], env=env, capture_output=True,
                                    text=True, encoding="utf-8", timeout=120)
    found = run("find")
    assert found.returncode == 0 and "e2eprog" in found.stdout, (found.stdout, found.stderr)
    shown = run("cards")
    assert shown.returncode == 0 and not (tmp / "local" / "tools.yaml").exists(), shown.stdout
    done = run("cards", "--apply")
    assert done.returncode == 0, (done.stdout, done.stderr)
    tools = yaml.safe_load((tmp / "local" / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    card = [t for t in tools if t["id"] == "prog-e2eprog"][0]
    assert card["safety"] == "irreversible" and card["platforms_why"] and card["entry"], card
print("PASS: programs found, carded, written only with --apply")
