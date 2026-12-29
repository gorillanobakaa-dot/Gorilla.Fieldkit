"""End to end (P79): `fieldkit software` runs every wave-1 verb with a harmless program on Windows and Linux."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    name = "e2esoft.exe" if os.name == "nt" else "e2esoft"
    (bin_dir / name).write_text("x")
    (bin_dir / name).chmod(0o755)
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
    run = lambda *a: subprocess.run([sys.executable, "-m", "fieldkit", *a], env=env, capture_output=True, text=True,
                                    encoding="utf-8", timeout=300)
    r = run("software", "find", "e2esoft")
    assert r.returncode == 0 and "installed: yes" in r.stdout and "found by: path" in r.stdout, (r.stdout, r.stderr)
    r = run("software", "where", "e2esoft")
    assert r.returncode == 0 and "e2esoft" in r.stdout, (r.stdout, r.stderr)
    assert run("software", "version", "e2esoft").returncode in (0, 3)
    r = run("software", "find", "e2e-no-such-program-xyz")
    assert r.returncode == 3 and "installed: no" in r.stdout, (r.stdout, r.stderr)
    r = run("programs", "find", "e2esoft", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["installed"] is True, (r.stdout, r.stderr)
    r = run("software", "list", "--json")
    assert r.returncode == 0 and isinstance(json.loads(r.stdout), list), (r.stdout, r.stderr)
    r = run("software", "audit")
    assert r.returncode == 0 and "PASS" in r.stdout, (r.stdout, r.stderr)
    r = run("software", "audit")
    assert r.returncode == 0 and "since" in r.stdout, (r.stdout, r.stderr)
print("PASS: software find, where, version, list, audit on", sys.platform)
