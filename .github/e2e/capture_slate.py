"""End-to-end check for `fieldkit capture slate`: the real entry point, read-only, on a planted scratch folder."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as home:
    os.makedirs(os.path.join(home, ".cache", "fieldkit-scratch", "job1"))
    with open(os.path.join(home, ".cache", "fieldkit-scratch", "job1", "x.py"), "w") as f:
        f.write("print(1)\n")
    env = {**os.environ, "HOME": home, "USERPROFILE": home}
    done = subprocess.run([sys.executable, "-m", "fieldkit", "capture", "slate", "--json"], env=env,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    rows = json.loads(done.stdout)
    assert any(r["scripts"] >= 1 and r["path"].endswith("fieldkit-scratch") for r in rows), rows
    text = subprocess.run([sys.executable, "-m", "fieldkit", "capture", "slate"], env=env,
                          capture_output=True, text=True, timeout=300)
    assert "NEXT:" in text.stdout and "fieldkit-scratch" in text.stdout, text.stdout
    wipe = subprocess.run([sys.executable, "-m", "fieldkit", "capture", "slate", "--wipe", "--apply"], env=env,
                          capture_output=True, text=True, timeout=300)
    assert wipe.returncode == 3 and "REFUSED" in wipe.stdout, wipe.stdout
print("capture slate e2e: ok")
