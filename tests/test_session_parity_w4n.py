"""G17.29 wave 4, group 13: rotate table and rotate activity-mtime in gorilla-audit answer the same as _table and _activity_mtime of
the old Python in fieldkit/tokens/rotate.py, on the same rows and files. No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4n", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "activity-mtime" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-13 verbs is not here (fieldkit emerge run gorilla-audit)")

import io  # noqa: E402

import pytest  # noqa: E402

from fieldkit.tokens import rotate  # noqa: E402

def ga(*args, stdin=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin, env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n")

def test_table_is_the_same(monkeypatch):
    monkeypatch.setattr(rotate, "config", lambda: {})
    rows = []
    for i, (level, source, usd, ctx, comp) in enumerate([("OK", "claude-code", 1.234, 20000, False), ("WARN", "codex", 40.5, 110000, False),
                                                       ("ROTATE", "claude-code", 80.0, 160000, False), ("COMPACT", "claude-code", 10.0, 90000, True),
                                                       ("OK", "antigravity", 3.0, 70000, True), ("WARN", "kiro", 33.3, 140000, False)]):
        rows.append({"level": level, "source": source, "session": f"sess{i}-abcdefghij", "usd": usd, "context_last": ctx, "calls": 10 * i + 5,
                     "title": None if i == 2 else "a title " * 8, "why": ["first reason", "second"] if i % 2 else [], "compactable": comp,
                     "window": 200000 if i % 3 else None})
    want = io.StringIO()
    rotate._table(rows, want)
    assert ga("table", stdin=json.dumps(rows)) == (0, want.getvalue())

class _Adapter:
    name = "antigravity"
    def __init__(self, tx):
        self.tx = tx
    def _transcript_for(self, p):
        return self.tx

def test_activity_mtime_is_the_same(tmp_path):
    for name, with_tx in [("a", True), ("b", False)]:
        base = tmp_path / name
        db = base / "conversations" / "conv.db"
        db.parent.mkdir(parents=True)
        db.write_text("x", encoding="utf-8")
        wal = Path(str(db) + "-wal")
        wal.write_text("w", encoding="utf-8")
        os.utime(db, (1000, 1000))
        os.utime(wal, (2000, 2000))
        tx = base / "brain" / "conv" / ".system_generated" / "logs" / "transcript.jsonl"
        if with_tx:
            tx.parent.mkdir(parents=True)
            tx.write_text("t", encoding="utf-8")
            os.utime(tx, (3000, 3000))
        for adapter, source in [(_Adapter(tx if with_tx else None), "antigravity"), (type("A", (), {"name": "claude-code"})(), "claude-code")]:
            want = rotate._activity_mtime(adapter, db)
            code, out = ga("activity-mtime", db, "--source", source)
            assert code == 0 and float(out) == pytest.approx(want, abs=1e-3), (name, source)
    assert ga("activity-mtime", tmp_path / "missing")[0] == 3

def test_table_budget_of_an_unpriced_session_is_the_same(monkeypatch):
    monkeypatch.setattr(rotate, "config", lambda: {})
    rows = [{"level": "WARN", "source": "claude-code", "session": "sess-unpriced-abc", "usd": 0.0, "usd_at_most": 70.0, "context_last": 1000,
             "calls": 5, "title": "t", "why": [], "compactable": True, "window": None}]
    want = io.StringIO()
    rotate._table(rows, want)
    assert "93% budget" in want.getvalue()
    assert ga("table", stdin=json.dumps(rows)) == (0, want.getvalue())
