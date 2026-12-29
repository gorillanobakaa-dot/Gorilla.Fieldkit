"""End to end (Linux): a fresh install has no gorilla-audit; the first command fetches the ready program of the newest
published release, compared with the release's own SHA256SUMS, and the program starts once (G17.29).
Nothing is built here and no Rust is needed: the folder is empty, as on a new computer."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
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
    if not exe and "rate limit" in why and os.environ.get("GH_TOKEN"):
        # G19.530 step 5 (owner, inbox 751): GitHub refuses a read without a pass from its shared test machines now
        # and then (main red 2026-12-28 21:20 on nothing else). The job's own pass reads the release list ONCE into
        # a file; the program's reader takes it as a file feed and still sends no pass. The download, the sums and
        # the start are proven as before.
        feed = pathlib.Path(d) / "newest-release.json"
        got = subprocess.run(["gh", "api", "repos/{owner}/{repo}/releases/latest"], capture_output=True, text=True,
                             encoding="utf-8", timeout=120, cwd=ROOT)
        assert got.returncode == 0 and got.stdout.strip(), f"GitHub refused the job's own pass too: {got.stderr[:300]}"
        feed.write_text(got.stdout, encoding="utf-8")
        os.environ["FIELDKIT_RELEASES_URL"] = feed.as_uri()
        (folder / "tried.txt").unlink(missing_ok=True)
        said.clear()
        print(f"NOTE: read without a pass refused ({why}); the release list was read with the job's pass")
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
