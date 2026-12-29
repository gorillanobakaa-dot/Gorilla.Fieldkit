"""E2E for fieldkit flow: a stranger-shaped toy project (plain python, no Fieldkit recipe) runs compile -> fail ->
signature fix -> retry -> release dry run through the one runner; a second run resumes (skips) every finished step;
the scaling curve is linear with a flat RAM peak. Windows and Linux."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def fk(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                          stdin=subprocess.DEVNULL, cwd=cwd)


d = Path(tempfile.mkdtemp(prefix="toy-"))
(d / "build.py").write_text("import os,sys\nif not os.path.exists('gen.txt'):\n    print('error: missing generated file gen.txt'); sys.exit(2)\n")
(d / "make_generated.py").write_text("open('gen.txt','w').write('ok')\n")
(d / "toy.yaml").write_text(
    "name: toy\nfixes:\n  - {id: toy-gen, pattern: 'missing generated file', run: 'python make_generated.py'}\n"
    "steps:\n  - {id: compile, run: 'python build.py'}\n  - {id: release-dry-run, run: 'fieldkit ship push --help'}\n")
r = fk("flow", "run", str(d / "toy.yaml"), "--out", str(d / "out"), "--project", str(d))
assert r.returncode == 0 and "NEXT:" in r.stdout, r.stdout + r.stderr
ev = [json.loads(x)["event"] for x in (d / "out" / "events.jsonl").read_text().splitlines()]
assert "fixed" in ev and "needs-model" not in ev, ev
r = fk("flow", "run", str(d / "toy.yaml"), "--out", str(d / "out"), "--project", str(d))
assert r.returncode == 0 and "skipped" in (d / "out" / "events.jsonl").read_text()
r = fk("flow", "bench", "--mb", "5,10,20", "--dir", str(d))
assert r.returncode == 0 and "linear and flat RAM: True" in r.stdout, r.stdout + r.stderr
print("flow e2e ok")
