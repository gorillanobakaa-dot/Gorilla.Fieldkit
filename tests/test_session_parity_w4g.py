"""G17.29 wave 4, group 6: rotate taken-over-ids and archived-ids in gorilla-audit answer the same as _taken_over_ids and
archived_ids of the old Python in fieldkit/tokens/rotate.py, on the same fixtures. No owner data."""
import importlib.util
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4g", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "taken-over-ids" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-6 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402

def ga(verb, folder, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    e.update(env)
    r = subprocess.run([str(EXE), "rotate", verb, str(folder)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, set(r.stdout.split("\n")) - {""}

def _state(tmp_path):
    rd = tmp_path / "rotate"
    (rd / "rotated").mkdir(parents=True)
    with closing(sqlite3.connect(rd / "takeovers.sqlite3")) as db:
        db.execute("CREATE TABLE takeover (note TEXT, at TEXT)")
        db.executemany("INSERT INTO takeover VALUES (?, ?)", [("n1", "x"), ("n3", "y")])
        db.commit()
    lines = [json.dumps({"note": "n1", "session": "sess-1"}), json.dumps({"note": "n2", "session": "sess-2"}), "not json",
             json.dumps({"note": "n3", "session": ""}), json.dumps({"note": "n3", "session": "sess-3"}), json.dumps([1]),
             json.dumps({"note": "n1"}), json.dumps({"note": "n1", "session": 77})]
    (rd / "handovers.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rd

def test_taken_over_ids_are_the_same(tmp_path, monkeypatch):
    rd = _state(tmp_path)
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(rd))
    assert ga("taken-over-ids", rd, {}) == (0, rotate._taken_over_ids())
    assert rotate._taken_over_ids() == {"sess-1", "sess-3", "77"}
    (rd / "takeovers.sqlite3").unlink()
    assert rotate._taken_over_ids() == set()
    assert ga("taken-over-ids", rd, {}) == (0, set())
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(empty))
    assert ga("taken-over-ids", empty, {}) == (0, set())

def test_archived_ids_are_the_same(tmp_path, monkeypatch):
    rd = _state(tmp_path)
    (rd / "rotated" / "old-a.json").write_text(json.dumps({"successor": "new-a", "old_session": " old-b "}), encoding="utf-8")
    (rd / "rotated" / "old-c.json").write_text(json.dumps({"successor": "", "old_session": "old-d"}), encoding="utf-8")
    (rd / "rotated" / "old-e.json").write_text("{bad", encoding="utf-8")
    (rd / "rotated" / "old-f.json").write_text(json.dumps([1]), encoding="utf-8")
    app = tmp_path / "app"
    folder = app / "claude-code-sessions" / "acct" / "org"
    folder.mkdir(parents=True)
    (folder / "local_1.json").write_text(json.dumps({"sessionId": "local_1", "cliSessionId": "cli-1", "isArchived": True}), encoding="utf-8")
    (folder / "local_2.json").write_text(json.dumps({"sessionId": "local_2", "cliSessionId": "cli-2"}), encoding="utf-8")
    (folder / "local_3.json").write_text(json.dumps({"cliSessionId": "cli-3"}), encoding="utf-8")
    (folder / "local_4.json").write_text(json.dumps({"sessionId": "local_4", "cliSessionId": "", "isArchived": True}), encoding="utf-8")
    (folder / "local_5.json").write_text("{nope", encoding="utf-8")
    (folder / "archived-sessions.idx").write_text(json.dumps({"archived": ["local_2", "local_3"]}), encoding="utf-8")
    other = tmp_path / "app2"
    (other / "claude-code-sessions" / "a" / "b").mkdir(parents=True)
    env = {"FIELDKIT_ROTATE_DIR": str(rd), "FIELDKIT_CLAUDE_APP_DIRS": os.pathsep.join([str(app), str(other), str(tmp_path / "nowhere")])}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    want = rotate.archived_ids()
    assert {"cli-1", "cli-2", "cli-3", "old-a", "old-b", "sess-1", "sess-3"} <= want and "cli-4" not in want and "old-d" not in want
    assert ga("archived-ids", rd, env) == (0, want)
