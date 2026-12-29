"""e2e (named fk_queue.py, not queue.py: a script folder on sys.path must not shadow the standard library): the real `fieldkit queue` entry point on this OS: add puts a brief in line, list shows it, remove takes it out."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "queue", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", env=dict(os.environ))
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


BRIEF = "e2e-queue-brief.md"
try:
    rc, out = fk("add", BRIEF)
    assert rc == 0 and "queue:" in out, out
    rc, out = fk("list")
    assert rc == 0 and BRIEF in out and "NEXT:" in out, out
    rc, out = fk("add")
    assert rc == 2, rc
finally:
    rc, out = fk("remove", BRIEF)
rc, out = fk("list")
assert rc == 0 and BRIEF not in out, out
print("queue e2e: PASS")
