"""e2e: the real `fieldkit lessons` entry point on this OS: a planted red log is counted once per commit against the
CI signatures; `lessons check` passes when every signature seen twice has a gate; `lessons rate` reports the repeat."""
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

LOG = "E   AssertionError: write a line in find_plain.txt for: ['command:x']\n"


with tempfile.TemporaryDirectory() as d:
    env = {"FIELDKIT_LESSONS_DIR": d}
    log = Path(d) / "red.log"
    log.write_text(LOG, encoding="utf-8")
    for sha in ("aaa", "aaa", "bbb"):
        rc, out = fk("lessons", "record", "--log", str(log), "--sha", sha, "--json", env=env)
        assert rc == 0, rc
    assert len((Path(d) / "lessons-sightings.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    rc, out = fk("lessons", "check", env=env)
    assert rc == 0 and "PASS" in out, out
    rc, out = fk("lessons", "rate", "--json", env=env)
    assert rc == 3 and json.loads(out.splitlines()[0])["repeats"] == 2, out
rc, out = fk("lessons", "learned", "--days", "2", "--json")
assert rc == 0 and set(json.loads(out)["kinds"]) == {"rules", "steps", "tests", "gates", "signatures"}, out
rc, out = fk("funcs", __file__, __file__)
assert rc == 0 and "0 not" in out, out
print("E2E OK: lessons on", sys.platform)
