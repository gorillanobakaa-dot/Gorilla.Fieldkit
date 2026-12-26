"""End to end (Linux): a fresh install has no gorilla-audit; the first command fetches the ready program of the newest
published release, compared with the release's own SHA256SUMS, and the program starts once (G17.29).
Nothing is built here and no Rust is needed: the folder is empty, as on a new computer."""
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fieldkit.desk import auditbin  # noqa: E402

assert sys.platform.startswith("linux"), "this proof is for Linux; macOS is not proven by any job"
with tempfile.TemporaryDirectory() as d:
    folder = pathlib.Path(d) / "ready"
    assert not folder.exists(), "a fresh install holds no ready program"
    said = []
    exe, why = auditbin.bring(folder, say=said.append)
    assert exe, f"the fetch failed: {why}"
    assert said and "Fetching" in said[0], said
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
    assert exe.relative_to(folder).as_posix() == "linux-x64/gorilla-audit", exe
    assert auditbin.sha256(exe) == listed["linux-x64/gorilla-audit"], "the sum of the program is not the one of the release"
    assert auditbin.kept(folder) == exe
    r = subprocess.run([str(exe), "relapse", "cost", "--help"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode in (0, 2) and (r.stdout + r.stderr).strip(), f"the program did not start: {r.returncode} {r.stderr}"
    again = []
    assert auditbin.bring(folder, say=again.append)[0] == exe and not again, "the second command must fetch nothing"
    print(f"FETCH OK: {exe.name} {auditbin.sha256(exe)[:12]} version {auditbin.manifest(folder).get('version')}; started, exit {r.returncode}")
