"""G17.29 wave 4, group 11: rotate agy-session and rotate first-record (with --wait) in gorilla-audit answer the same as
agy_session, first_record and wait_for of the old Python in fieldkit/tokens/rotate_window.py, on the same folders.
No owner data."""
import importlib.util
import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4l", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "agy-session" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-11 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate_window as rw  # noqa: E402

def ga(*args):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")

def test_window_readers_are_the_same(tmp_path):
    home = tmp_path / "home"
    brain = home / ".gemini" / "antigravity-cli" / "brain"
    for name, fname, text in [("conv-a", "transcript.jsonl", "nothing here"), ("conv-b", "transcript_full.jsonl", "x LAUNCH-123 y"),
                              ("conv-c", "transcript.jsonl", "LAUNCH-OLD")]:
        d = brain / name / ".system_generated" / "logs"
        d.mkdir(parents=True)
        (d / fname).write_text(text, encoding="utf-8")
    old = brain / "conv-c" / ".system_generated" / "logs" / "transcript.jsonl"
    os.utime(old, (1000, 1000))
    for lid in ["LAUNCH-123", "LAUNCH-OLD", "LAUNCH-NONE"]:
        for since in [0, time.time() - 100]:
            want = rw.agy_session(home, lid, since)
            code, out = ga("agy-session", home, lid, since)
            assert (code, out) == ((0, want) if want else (3, "none")), (lid, since)
    root = tmp_path / "projects"
    (root / "p1").mkdir(parents=True)
    (root / "p2").mkdir()
    (root / "p1" / "new1.jsonl").write_text("", encoding="utf-8")
    (root / "p2" / "new2.jsonl").write_text("{}\n", encoding="utf-8")
    for new in ["new1", "new2", "new3"]:
        want = rw.wait_for(lambda: next((f for f in root.glob(f"*/{new}.jsonl") if f.stat().st_size), None), 0)
        code, out = ga("first-record", root, new)
        assert (code, out) == ((0, str(want)) if want else (3, "none")), new
        code2, out2 = ga("first-record", root, new, "--wait", 0)
        assert (code2, out2) == (code, out), new
