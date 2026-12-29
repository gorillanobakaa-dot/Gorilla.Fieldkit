"""e2e (G11.44, the GitHub fast path): a FRESH clone has no generated file, builds them at the first command, takes a plan
row as one file that the progress reader counts, and has none of them tracked. No GitHub call, no model."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(args, cwd, ok=(0,)):
    r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    print("$", " ".join(args), "->", r.returncode)
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert r.returncode in ok, (args, r.returncode)
    return r.stdout


work = Path(tempfile.mkdtemp(prefix="fieldkit-fastpath-"))
clone = work / "fk"
run(["git", "clone", "--quiet", str(ROOT), str(clone)], work)
files = ["fieldkit/core/cmdtree.json", "fieldkit/desk/aliases_generated.yaml", "fieldkit/desk/platform_index.json"]
assert not any((clone / f).exists() for f in files), "a fresh clone must not carry a generated file"
fk = [sys.executable, "-m", "fieldkit"]               # run from the clone: the clone's package is the one imported
run([*fk, "--version"], clone)                        # the first command builds them
assert all((clone / f).is_file() for f in files), "the first command did not build the generated files"
run([*fk, "ci", "generated", "check"], clone)
run([*fk, "cmd", "stale"], clone)                     # a first build from nothing is already complete
run([*fk, "plan", "row", "QZ1.1", "--text", "fresh install proof", "--state", "DONE (e2e)"], clone)
assert "QZ1.1" in run([*fk, "plan", "rows"], clone)
run(["git", "add", "docs/plan"], clone)                # the row file, in the folder its state puts it (G19.166)
run(["git", "-c", "user.name=e2e", "-c", "user.email=e2e", "commit", "-q", "-m", "row"], clone)
run(["git", "update-ref", "-d", "refs/remotes/origin/main"], clone, ok=(0, 1))   # progress reads HEAD then
assert "\nQZ " in run([*fk, "plan", "progress", "--by", "stage", "--repo", str(clone)], clone)
print("E2E OK: a fresh clone builds the generated files and counts a plan-row file on", sys.platform)
