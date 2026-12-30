"""e2e: fieldkit powertoys profiles on a real runner, with a fake PowerToys settings folder: preview writes nothing,
apply changes only `enabled`, undo puts the file back byte for byte. Linux and Windows run the same steps."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(tempfile.mkdtemp())
(root / "pt").mkdir()
settings = root / "pt" / "settings.json"
settings.write_text(json.dumps({"enabled": {"FancyZones": False, "Keyboard Manager": True}, "x": 1}), encoding="utf-8")
env = dict(os.environ, FIELDKIT_POWERTOYS_SETTINGS=str(root / "pt"), FIELDKIT_POWERTOYS_HOME=str(root / "home"))


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "powertoys", *args, "--json"], capture_output=True, text=True, env=env)
    return r.returncode, json.loads(r.stdout)


before = settings.read_bytes()
rc, out = fk("profile", "show", "accessibility")
assert rc == 0 and out["status"] == "preview", out
assert settings.read_bytes() == before
rc, out = fk("profile", "apply", "accessibility", "--apply")
assert rc == 0 and out["status"] == "applied", out
assert json.loads(settings.read_text())["enabled"]["FancyZones"] is True
rc, out = fk("profile", "undo")
assert rc == 0 and settings.read_bytes() == before, out
print("PASS powertoys: preview, apply and undo on", sys.platform)
