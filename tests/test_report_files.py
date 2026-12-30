"""G17.52: a job's full report has its own file; the ledger keeps a short line; a month has its own ledger file."""
import json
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


def test_a_new_month_keeps_what_just_ended_and_what_was_sent_back(life):
    """2026-12-30, two days before the change: a job that ended an hour ago was unknown in the new month, so its row
    started again for money, and a change that was sent back became free to merge."""
    import time
    def at(days):
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - days * 86400))
    url = "https://github.com/o/r/pull/"
    rows = [{"id": "NEW", "status": "done", "reported": at(0.1), "pr": url + "1"},
            {"id": "OLD", "status": "done", "reported": at(9), "pr": url + "2", "verdict": "pass"},
            {"id": "HELD", "status": "done", "reported": at(9), "pr": url + "3", "verdict": "send_back"},
            {"id": "WAS-HELD", "status": "done", "reported": at(9), "pr": url + "4", "verdict": "send_back"},
            {"id": "REPAIRED", "status": "done", "reported": at(8), "pr": url + "4", "verdict": "pass"},
            {"id": "RUNS", "status": "started", "at": at(9)}]
    (life / "tasks-202001.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert set(tasks.ledger()) == {"NEW", "HELD", "RUNS"}
    assert tasks.find("OLD")["verdict"] == "pass", "the rest is still read in its own file"


def test_forty_months_carry_no_more_than_ten(life):
    """The next month takes only what still counts from the last one, so the start of a month does not grow."""
    import time
    old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 9 * 86400))
    sizes = []
    for n in range(40):
        f = life / f"tasks-{2000 + n // 12}{n % 12 + 1:02d}.jsonl"
        tasks._carry_over(f)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write("".join(json.dumps({"id": f"T-{n}-{i}", "status": "done", "reported": old}) + "\n" for i in range(50)))
        sizes.append(f.stat().st_size)
    assert max(sizes[10:]) <= max(sizes[:10]) + 200


def test_read_with_100000_old_jobs_touches_only_the_current_file(life):
    old = life / tasks.LEGACY
    with open(old, "w", encoding="utf-8") as f:
        for i in range(100_000):
            f.write(json.dumps({"id": f"T-{i}", "status": "done", "note": "n" * 60}) + "\n")
        f.write(json.dumps({"id": "LIVE", "status": "started"}) + "\n")
    import builtins
    from memhelp import peak as _peak
    opened = []
    real_open = builtins.open

    def counting_open(file, *a, **k):
        opened.append(str(file))
        return real_open(file, *a, **k)

    def both():
        tasks._CACHE.clear()
        first = tasks.ledger()                                          # the one read that carries over
        tasks._CACHE.clear()
        builtins.open = counting_open
        try:
            again = tasks.ledger()                                      # an ordinary call afterwards
        finally:
            builtins.open = real_open
        return first, again

    out = []
    peak = _peak(lambda: out.append(both()), 250e6) / 1e6
    first, again = out[-1]
    assert set(first) == set(again) == {"LIVE"}
    assert opened, "the case: the ordinary read opened the current file"      # the count is only proof if it saw reads
    assert not [f for f in opened if f.endswith(tasks.LEGACY)]                  # the 100,000 old lines are never opened
    assert peak < 250


def test_a_refused_done_keeps_the_workers_own_sentence_in_the_short_note(life):
    f = tasks.stored("T9", "NOT DONE: acceptance `x` failed: exit 1\nline two\nline three | worker said: all green\nmore")
    assert f["note"] == "NOT DONE: acceptance `x` failed: exit 1 | worker said: all green"
    assert "line two" in Path(f["note_file"]).read_text(encoding="utf-8")


def _late(life, *recs):
    with open(life / tasks.LEGACY, "a", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r) + "\n" for r in recs)


def test_a_job_of_an_older_copy_that_reports_to_the_old_file_is_not_lost(life):
    _late(life, {"id": "A", "status": "started", "title": "run"}, {"id": "OLD", "status": "done"})
    assert set(tasks.ledger()) == {"A"}                                 # the update happened here, the job still runs
    _late(life, {"id": "A", "status": "done", "note": "fin", "pr": "u/1"}, {"id": "N", "status": "started", "title": "new"})
    cur = tasks.ledger()
    assert cur["A"]["status"] == "done" and cur["A"]["pr"] == "u/1" and cur["A"]["title"] == "run"
    assert cur["N"]["status"] == "started" and "OLD" not in cur
    size = tasks.ledger_path().stat().st_size
    tasks._CACHE.clear()
    assert tasks.ledger() == cur and tasks.ledger_path().stat().st_size == size      # taken over once


def test_a_late_line_never_reopens_a_job_that_ended_here(life):
    _late(life, {"id": "A", "status": "started"})
    tasks.ledger()
    tasks._append({"id": "A", "status": "done", "note": "here"})
    _late(life, {"id": "A", "status": "started", "pid": 5})
    assert tasks.ledger()["A"]["status"] == "done"


def test_an_install_that_split_before_this_repair_gets_its_late_reports_too(life):
    _late(life, {"id": "OLD", "status": "done"}, {"id": "A", "status": "started"})
    tasks.ledger()
    (life / "tasks-legacy.seen").unlink()                               # split by the version that had no mark
    _late(life, {"id": "A", "status": "failed", "note": "x"})
    cur = tasks.ledger()
    assert cur["A"]["status"] == "failed" and "OLD" not in cur


def test_a_half_written_late_line_waits_for_its_end(life):
    _late(life, {"id": "A", "status": "started"})
    tasks.ledger()
    with open(life / tasks.LEGACY, "a", encoding="utf-8", newline="\n") as f:
        f.write('{"id": "A", "status": "do')
    assert tasks.ledger()["A"]["status"] == "started"
    with open(life / tasks.LEGACY, "a", encoding="utf-8", newline="\n") as f:
        f.write('ne"}\n')
    assert tasks.ledger()["A"]["status"] == "done"


def test_the_roadmap_finds_a_job_that_ended_in_an_older_month(tmp_path, monkeypatch):
    """2026-12-30: the old file was handed over as text, not as lines: the look failed for every job of last month."""
    from fieldkit.roadmap import core
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(tasks, "_CACHE", {})
    (tmp_path / "tasks-202001.jsonl").write_text('{"id": "T-old", "status": "started"}\n{"id": "T-old", "status": "done"}\n'
                                                 '{"id": "T-new", "status": "failed"}\n', encoding="utf-8")
    tasks.ledger_path().write_text('{"id": "T-new", "status": "done"}\n', encoding="utf-8")
    assert core.job_read(["T-old", "T-new", "T-none"]) == ({"T-old": "done", "T-new": "done"}, ["T-none"])
