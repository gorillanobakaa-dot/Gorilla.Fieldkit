"""e2e: the real `python -m fieldkit sitrep` entry point on this OS (comms and reports, owner 2026-12-10): a job
folder state file is written with a done item proven by a file, checks fresh, goes stale when the folder changes;
an order example passes and an unfilled order template fails."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "sitrep", *args], capture_output=True, text=True,
                       timeout=300)
    print(r.stdout, r.stderr)
    return r


job = Path(tempfile.mkdtemp(prefix="fk-job-"))
proof = job / "proof.txt"
proof.write_text("x", encoding="utf-8")
(job / "state.of.the.job.yaml").write_text(
    "job: e2e\nnext: Nothing.\nitems:\n"
    f"  - title: The proof file\n    claim: done\n    paths: ['{proof}']\n    evidence: [{{file: '{proof}'}}]\n"
    f"  - title: Unproven\n    claim: done\n    paths: ['{job}']\n", encoding="utf-8")
r = run("state", "write", str(job))
assert r.returncode == 0, r.returncode
text = (job / "README.state.of.the.job.md").read_text(encoding="utf-8")
assert "| done |" in text and "| not verified |" in text, text
assert run("state", "check", str(job)).returncode == 0
later = time.time() + 60
(job / "new.txt").write_text("y", encoding="utf-8")
os.utime(job / "new.txt", (later, later))
r = run("state", "check", str(job))
assert r.returncode == 3 and "changed after" in r.stdout, r.returncode
order = job / "order.md"
assert run("example", "--type", "order", "--out", str(order)).returncode == 0
assert run("check", str(order)).returncode == 0
assert run("template", "--type", "order", "--out", str(order)).returncode == 0
assert run("check", str(order)).returncode == 3
print("E2E OK: sitrep state and report checks on", sys.platform)
