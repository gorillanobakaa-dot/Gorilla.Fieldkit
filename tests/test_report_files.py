"""G17.52: a job's full report has its own file; the ledger keeps a short line; a month has its own ledger file."""
import json
import time
import tracemalloc
from pathlib import Path

import pytest

from fieldkit.lifecycle import tasks


@pytest.fixture
def life(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path)
    tasks._CACHE.clear()
    yield tmp_path
    tasks._CACHE.clear()


def _long():
    return "built the thing\n" + "word " * 1500 + "\nROWS: G1.1=done G1.2=partly:77"


def test_full_report_in_a_file_ledger_line_short(life):
    rec = tasks.stored("T-1", _long())
    assert rec["note"].startswith("built the thing") and len(rec["note"]) < 200
    assert rec["rows"] == "ROWS: G1.1=done G1.2=partly:77" and "G1.1=done" in rec["note"]
    assert tasks.full_note(rec).endswith("G1.2=partly:77") and len(tasks.full_note(rec).split()) > 1000
    assert not list((life / "reports").glob("*.tmp"))


def test_old_line_without_a_file_and_short_note_still_work(life):
    assert tasks.full_note({"note": "old text"}) == "old text"
    assert tasks.full_note({"note": "x", "note_file": str(life / "gone.md")}) == "x"
    assert tasks.stored("T-2", "ok") == {"note": "ok"}


def test_month_file_carries_running_jobs_and_find_reaches_old_ones(life):
    old = life / tasks.LEGACY
    old.write_text("\n".join(json.dumps(r) for r in [
        {"id": "A", "status": "started", "title": "run"}, {"id": "B", "status": "started"},
        {"id": "B", "status": "done", "note": "fin"}]) + "\n", encoding="utf-8")
    cur = tasks.ledger()
    assert set(cur) == {"A"} and tasks.ledger_path().exists()          # the running job comes along, the ended one not
    assert tasks.find("B")["status"] == "done"                          # an old job is found in its own file
    assert "B" in old.read_text(encoding="utf-8")                       # nothing deleted
    tasks._append({"id": "A", "status": "done", "note": "x"})
    assert tasks.ledger()["A"]["status"] == "done"


def test_read_with_100000_old_jobs_touches_only_the_current_file(life):
    old = life / tasks.LEGACY
    with open(old, "w", encoding="utf-8") as f:
        for i in range(100_000):
            f.write(json.dumps({"id": f"T-{i}", "status": "done", "note": "n" * 60}) + "\n")
        f.write(json.dumps({"id": "LIVE", "status": "started"}) + "\n")
    tracemalloc.start()
    t0 = time.perf_counter()
    first = tasks.ledger()                                              # the one read that carries over
    tasks._CACHE.clear()
    t1 = time.perf_counter()
    again = tasks.ledger()                                              # an ordinary call afterwards
    t2 = time.perf_counter()
    peak = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    print(f"carry-over {t1 - t0:.2f}s, ordinary read {t2 - t1:.4f}s, peak {peak:.0f} MB")
    assert set(first) == set(again) == {"LIVE"}
    assert t2 - t1 < 0.5
    assert peak < 250


def test_a_refused_done_keeps_the_workers_own_sentence_in_the_short_note(life):
    f = tasks.stored("T9", "NOT DONE: acceptance `x` failed: exit 1\nline two\nline three | worker said: all green\nmore")
    assert f["note"] == "NOT DONE: acceptance `x` failed: exit 1 | worker said: all green"
    assert "line two" in Path(f["note_file"]).read_text(encoding="utf-8")
