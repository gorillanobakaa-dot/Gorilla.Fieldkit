"""e2e: the real `fieldkit ship preflight` entry point on this OS: a repository that declares no gates runs only the
one every repository gets (exit 0); a repository whose .github/preflight.yaml gate fails is refused with the gate's exact fix (exit 3)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def fk(*args, cwd=None, env=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", cwd=cwd, env=dict(os.environ, **(env or {})))
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=e2e", "-c", "user.email=e2e", *a],
                   check=True, capture_output=True)

with tempfile.TemporaryDirectory() as d:
    repo = Path(d) / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    rc, out = fk("ship", "preflight", "--repo", str(repo), "--all", "--json")
    # the gates every repository gets (shippreflight.EVERY_REPO), and nothing a repository did not declare
    assert rc == 0 and [g["id"] for g in json.loads(out)["ran"]] == ["workflow-files", "repair-lesson"], out
    (repo / ".github").mkdir()
    (repo / ".github" / "preflight.yaml").write_text(
        "gates:\n- id: planted\n  what: a gate that always fails\n  cmd: [python, -c, 'import sys; sys.exit(1)']\n"
        "  fix: the planted fix\n- id: fine\n  what: a gate that passes\n  cmd: [python, -V]\n  fix: none\n",
        encoding="utf-8")
    rc, out = fk("ship", "preflight", "--repo", str(repo), "--all")
    assert rc == 3 and "FAIL planted" in out and "FIX: the planted fix" in out and "ok   fine" in out, out
print("E2E OK: ship preflight on", sys.platform)
