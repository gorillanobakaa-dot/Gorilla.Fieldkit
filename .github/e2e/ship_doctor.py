"""e2e (plan G11.45): a fresh install on this OS. No GitHub login and no GitHub call:
the installer's `ship doctor --install` in a folder with no origin (a zip install), the same in a clone with no login,
the dispatcher off by default, and the settings file read by the real entry point."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def fk(*args, env, cwd=ROOT):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", cwd=cwd, env=env)
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout + r.stderr


with tempfile.TemporaryDirectory() as d:
    home = Path(d) / "home"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), GH_CONFIG_DIR=str(home / "gh"), GH_TOKEN="",
               GITHUB_TOKEN="", FIELDKIT_DISPATCH_DIR=str(home / "dispatch"), PYTHONPATH=str(ROOT))
    zip_folder = Path(d) / "unzipped"
    zip_folder.mkdir()
    rc, out = fk("ship", "doctor", "--install", "--repo", str(zip_folder), env=env)
    assert rc == 0 and "no GitHub origin" in out, (rc, out)
    rc, out = fk("ship", "doctor", "--install", "--slug", "gorillanobakaa-dot/e2e-no-such-repo", env=env)
    assert rc == 0 and "not checked" in out, (rc, out)
    rc, out = fk("ship", "doctor", "--help", env=env)
    assert rc == 0 and "--loosen" in out
    rc, out = fk("dispatch", "status", env=env)
    assert rc == 2 and "fk train" in out, (rc, out)
    r = subprocess.run([sys.executable, "-m", "fieldkit.aliases", "gh-doctor", "--show"], capture_output=True, text=True,
                       timeout=300, encoding="utf-8", errors="replace", cwd=ROOT, env=env)
    assert r.returncode == 0 and "fieldkit ship doctor" in r.stdout, (r.stdout, r.stderr)
print("E2E OK: ship doctor on", sys.platform)
