"""The two 5-minute watchers (hog watch, keeper tick) stay cheap: each has a fixture that fails when a run goes over
its budget (owner 2026-12-17: 175 and 214 CPU-seconds, 602 MB). Run: python -m pytest -q tests/test_watcher_budget.py"""
import json
import os
import time

import pytest

from fieldkit import hog
from fieldkit.hog import probe, registry, rules
from fieldkit.lifecycle import keeper
from fieldkit.zero import net


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOG_DIR", str(tmp_path / "hog"))
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "coord").mkdir()


def _log(n, now):
    """n one-day-old-or-older notes, then 50 fresh ones, oldest first (the log only grows)."""
    lines = [json.dumps({"id": f"o{i}", "ts": now - 30 * 86400 + i, "kind": "msg", "to": "x"}) for i in range(n)]
    lines += [json.dumps({"id": f"n{i}", "ts": now - 60 + i, "kind": "msg", "to": "x"}) for i in range(50)]
    net.log_path().write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_ear_scan_skips_the_history_by_offset(monkeypatch):
    now = time.time()
    _log(60000, now)
    off = net.offset_since(now - 86400)
    assert 0 < off < net.log_size()
    parsed = sum(1 for _ in net.iter_entries(off))
    assert parsed < 2500, f"read {parsed} entries; the budget reads only the last day"   # fails if the whole log is read
    fresh = [e["id"] for _, e in net.iter_entries(off) if float(e["ts"]) >= now - 86400]
    assert len(fresh) == 50                                # nothing newer than the window was skipped


def test_offset_since_is_zero_for_a_small_or_missing_log():
    assert net.offset_since(time.time()) == 0
    net.log_path().write_text('{"ts": 1}\n', encoding="utf-8")
    assert net.offset_since(time.time()) == 0


def test_one_process_scan_serves_the_whole_watch_pass(monkeypatch):
    calls = []
    real = probe.psutil.process_iter
    monkeypatch.setattr(probe.psutil, "process_iter", lambda attrs=None, *a, **k: calls.append(1) or real(attrs, *a, **k))
    probe.share(True)
    try:
        for _ in range(7):
            assert probe.table_iter(["pid", "name"])
    finally:
        probe.share(False)
    assert len(calls) == 1, "the watch pass scans the process table once, not once per check"
    probe.table_iter(["pid"]), probe.table_iter(["pid"])
    assert len(calls) == 3, "outside the watch every ask is a fresh scan"


def _loop_facts(cpu, mb, n=6):
    return {"loops": [{"t": i, "name": "hog watch", "cpu_s": cpu, "mb": mb} for i in range(n)]}


def test_hog_check_counts_the_loops_like_any_process():
    cfg = hog.config()
    assert [f["check"] for f in rules.loop_cost(_loop_facts(175, 602), cfg)] == ["loop_cost"]
    assert rules.loop_cost(_loop_facts(3, 50), cfg) == []
    assert rules.loop_cost(_loop_facts(175, 602, n=2), cfg) == []        # too few runs to judge


def test_note_loop_records_this_run():
    registry.note_loop("hog watch")
    rows = registry.loops()
    assert rows and rows[-1]["name"] == "hog watch" and rows[-1]["cpu_s"] >= 0


def test_scratch_finding_is_cached(monkeypatch):
    from fieldkit import scratch
    n = []
    monkeypatch.setattr(scratch, "preflight_check", lambda *a, **k: n.append(1) or ("ok", ""))
    scratch.hog_findings()
    assert scratch.kept_check({"label": "a guarded command"}) == ("ok", "")       # the run guard asks the same answer
    assert len(n) == 1
    monkeypatch.setattr(scratch, "root", lambda: "another root")                  # an answer about another folder
    scratch.kept_check()
    assert len(n) == 2
    monkeypatch.setattr(scratch.time, "time", lambda t=time.time(): t + scratch.KEPT_S + 60)
    scratch.kept_check()
    assert len(n) == 3


def test_second_keeper_tick_exits_at_once_while_the_first_lives(capsys):
    lock = keeper.state_dir() / "keeper.lock"
    lock.write_text(str(os.getpid()), encoding="utf-8")                  # a live owner: this very process
    t0 = time.time()
    rc = keeper.main(["tick", "--scheduled"])
    out = capsys.readouterr().out
    assert rc == 0 and "still running" in out
    assert time.time() - t0 < 5
    assert lock.read_text(encoding="utf-8") == str(os.getpid())          # never taken over, never removed


def test_progress_rule_does_not_read_the_plan_inside_its_hour():
    class P:
        def progress(self):
            raise AssertionError("read the plan again inside every_h")
    st = {"progress": {"line": "x", "at": 1000.0}}
    assert keeper.rule_progress(P(), {"every_h": 1}, st, {"now": 1000.0 + 60}) == []
