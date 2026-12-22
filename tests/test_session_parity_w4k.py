"""G17.29 wave 4, group 10: rotate cumulative-done, earlier-learned and latest-work in gorilla-audit answer the same as
_cumulative_done, _earlier_learned and _latest_work of the old Python in fieldkit/tokens/rotate.py, on the same journal.
No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4k", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "cumulative-done" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-10 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402

def ga(verb, job, folder, *extra):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    r = subprocess.run([str(EXE), "rotate", verb, job, "--dir", str(folder), *map(str, extra)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")

def _journal(tmp_path, n_done=6):
    rd = tmp_path / "rotate"
    rd.mkdir()
    rows = [{"job_id": "J1", "session": f"sess{i}-abcdefghij", "done": f"did   thing\n number {i} " + "x" * (i * 70), "learned": f"found {i}"} for i in range(n_done)]
    rows += [{"job_id": "J2", "session": "other", "done": "other job", "learned": "other"}, {"job_id": "J1", "session": None, "done": "no session", "learned": ""},
             {"job_id": "J1", "done": ""}, {"job_id": "J1", "session": "last-session", "done": "the last", "learned": ["a", "b"], "extra": 1}]
    lines = [json.dumps(r) for r in rows[:3]] + ["not json", "[1]"] + [json.dumps(r) for r in rows[3:]]
    (rd / "handovers.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rd

def test_cumulative_done_is_the_same(tmp_path, monkeypatch):
    rd = _journal(tmp_path)
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(rd))
    for job in ["J1", "J2", "J3"]:
        for items, chars in [(None, None), (2, 120), (10, 40), (1, 300)]:
            kw = {}
            extra = []
            if items:
                kw = {"max_items": items, "max_chars": chars}
                extra = ["--max-items", items, "--max-chars", chars]
            want = rotate._cumulative_done(job, **kw)
            assert ga("cumulative-done", job, rd, *extra) == (0, "\n".join(want)), (job, items, chars)
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(empty))
    assert ga("cumulative-done", "J1", empty) == (0, "")

def test_earlier_learned_and_latest_work_are_the_same(tmp_path, monkeypatch):
    rd = _journal(tmp_path)
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(rd))
    for job in ["J1", "J2", "J3"]:
        code, out = ga("earlier-learned", job, rd)
        assert code == 0 and json.loads(out) == json.loads(json.dumps(rotate._earlier_learned(job))), job
        want = rotate._latest_work(job)
        code, out = ga("latest-work", job, rd)
        assert (code == 3 and out == "none") if want is None else (code == 0 and json.loads(out) == want), job
