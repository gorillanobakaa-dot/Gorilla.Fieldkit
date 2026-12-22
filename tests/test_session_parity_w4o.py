"""G17.29 wave 4, group 14: rotate rule-text and rotate inherit-work in gorilla-audit answer the same as rule_text and
_inherit_work_for_session of the old Python in fieldkit/tokens/rotate.py, on the same rules file and state folder. No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4o", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "inherit-work" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-14 verbs is not here (fieldkit emerge run gorilla-audit)")

import sqlite3  # noqa: E402
from contextlib import closing  # noqa: E402

from fieldkit.tokens import rotate  # noqa: E402

def ga(*args):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n")

def test_rule_text_is_the_same():
    assert ga("rule-text", "--root", ROOT) == (0, rotate.rule_text())
    assert ga("rule-text", "--root", ROOT / "nowhere")[0] == 3

def test_inherit_work_is_the_same(tmp_path, monkeypatch):
    d = tmp_path / "rotate"
    (d / "rotated").mkdir(parents=True)
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(d))
    plans = {}
    for k in ("a", "b", "c", "d"):
        plans[k] = tmp_path / f"plan-{k}.md"
        plans[k].write_text(k, encoding="utf-8")
    notes = {k: tmp_path / f"note-{k}.md" for k in ("a", "b", "c", "d")}
    rows = [{"note": str(notes["a"]), "job_id": "JA", "scope_plan": str(plans["a"])}, {"note": str(notes["b"]), "job_id": "JB", "scope_plan": str(plans["b"])},
            {"note": str(notes["c"]), "job_id": "JC", "scope_plan": str(tmp_path / "gone.md")}, {"note": str(notes["d"]), "job_id": "JD", "scope_plan": str(plans["d"])},
            {"note": "x", "job_id": "", "scope_plan": "y"}]
    (d / "handovers.jsonl").write_text("\n".join(json.dumps(r) for r in rows[:3]) + "\nnot json\n" + "\n".join(json.dumps(r) for r in rows[3:]) + "\n", encoding="utf-8")
    with closing(sqlite3.connect(d / "takeovers.sqlite3")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS takeover (note TEXT PRIMARY KEY, session TEXT NOT NULL, at REAL)")
        db.executemany("INSERT INTO takeover VALUES (?,?,?)", [(str(notes["a"]), "Sess-Claim", 100.0), (str(notes["b"]), "sess-claim", 200.0),
                                                              (str(notes["c"]), "sess-gone", 300.0)])
        db.commit()
    (d / "rotated" / "r1.json").write_text(json.dumps({"successor": " Sess-Rot ", "job_id": "JR", "scope_plan": str(plans["a"])}), encoding="utf-8")
    (d / "rotated" / "r2.json").write_text(json.dumps({"successor": "sess-note", "note": str(notes["d"])}), encoding="utf-8")
    (d / "rotated" / "r3.json").write_text("{bad", encoding="utf-8")
    for sid in ["sess-claim", "SESS-CLAIM", "sess-rot", "sess-note", "sess-gone", "nobody", "", "  "]:
        want = rotate._inherit_work_for_session(sid)
        code, out = ga("inherit-work", sid or "-", "--dir", d) if sid.strip() else (3, "none")
        if want is None:
            assert code == 3 and out.strip() == "none", sid
        else:
            assert code == 0 and json.loads(out) == want, sid
