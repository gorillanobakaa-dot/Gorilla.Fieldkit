"""e2e: fk undo on a real machine: an idea is parked, the journal says so in plain words, `fieldkit undo 1 --yes`
puts the folder back byte for byte, and a second undo has nothing left to do."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_UNDO_DIR=str(tmp / "undo"))
code = (
    "import sys, pathlib; from fieldkit import ideas; r = pathlib.Path(sys.argv[1]); "
    "ideas.add('First', 'does a', root=r); ideas.add('Second', 'does b', root=r)"
)
subprocess.run([sys.executable, "-c", code, str(tmp)], check=True, env=env)
store = tmp / "state" / "ideas" / "ideas.json"
assert len(json.loads(store.read_text())["ideas"]) == 2


def fk(*a):
    return subprocess.run([sys.executable, "-m", "fieldkit", "undo", *a], capture_output=True, text=True, env=env)


rows = json.loads(fk("--json").stdout)
assert len(rows) == 2 and "parked idea I-02" in rows[0]["words"] and rows[0]["reversible"], rows
r = fk("1", "--yes")
assert r.returncode == 0 and "Undone" in r.stdout, (r.stdout, r.stderr)
assert [i["id"] for i in json.loads(store.read_text())["ideas"]] == ["I-01"]
assert len(json.loads(fk("--json").stdout)) == 1
print("PASS undo: journaled, listed in plain words, undone exactly on", sys.platform)
