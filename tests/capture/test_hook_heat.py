"""Heat emergency 2026-12-11: one capture hook call used 17 s of CPU. A 460 MB journal ended in a line over 4 KiB, so the
cache never looked trusted and every hook replayed the whole journal; the cache was also rewritten on every call."""
import io
import json
import os
import subprocess
import sys
import time
import types
from datetime import datetime, timezone

import pytest

from fieldkit.capture import admit, hook, hookguard, store as st


def _store(tmp_path, monkeypatch, rows=200, big=100_000):
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "capture"))
    s = st.Store()
    for i in range(rows):
        s.append("event", {"id": f"ev-{i}", "agent": "claude", "payload": {"n": i}})
    s.append("event", {"id": "ev-big", "agent": "claude", "payload": {"blob": "x" * big}})   # last line far over 4 KiB
    return s


def test_state_extends_cache_when_last_line_is_long(tmp_path, monkeypatch):
    s = _store(tmp_path, monkeypatch)
    monkeypatch.setattr(st, "SAVE_EVERY", 1)                  # else the cache stays at an early line and no long one is read
    s._save_cache(s.state())
    assert st._read_cache(s.cache)["offset"] == s.journal.stat().st_size
    calls = []
    real = st.Store.replay
    monkeypatch.setattr(st.Store, "replay", lambda self: calls.append(1) or real(self))
    s2 = st.Store()
    s2.append("event", {"id": "ev-next", "agent": "claude", "payload": {}})
    assert not calls, "a cache whose last line is long must be extended, not replayed"
    assert "ev-next" in s2.state()["events"] and "ev-big" in s2.state()["events"]


def test_state_still_replays_when_cache_is_wrong(tmp_path, monkeypatch):
    s = _store(tmp_path, monkeypatch)
    s._save_cache(s.state())
    c = st._read_cache(s.cache)
    c["last_hash"] = "0" * 64
    s.cache.write_text(json.dumps(c), encoding="utf-8")
    assert st.Store().state()["seq"] == s.state()["seq"]
    assert "ev-big" in st.Store().state()["events"]


def test_cache_is_not_rewritten_for_every_append(tmp_path, monkeypatch):
    s = _store(tmp_path, monkeypatch, rows=3, big=10)
    s._save_cache(s.state())
    before = s.cache.stat().st_mtime_ns, s.cache.stat().st_size
    for i in range(5):
        st.Store().append("event", {"id": f"ev-more-{i}", "agent": "claude", "payload": {}})
    assert (s.cache.stat().st_mtime_ns, s.cache.stat().st_size) == before
    monkeypatch.setattr(st, "SAVE_EVERY", 1)
    st.Store().append("event", {"id": "ev-last", "agent": "claude", "payload": {}})
    assert st._read_cache(s.cache)["seq"] == s.state()["seq"]


def test_heal_cuts_a_torn_line(tmp_path, monkeypatch):
    s = _store(tmp_path, monkeypatch, rows=3, big=200_000)
    size = s.journal.stat().st_size
    with open(s.journal, "ab") as f:
        f.write(b'{"seq": 99, "half')
    s._heal()
    assert s.journal.stat().st_size == size
    assert b"half" in s.torn.read_bytes()


def test_a_busy_computer_records_nothing_while_capture_is_off(monkeypatch):
    """The busy way puts the call in a waiting file before anything else looks at the switch."""
    from fieldkit.capture import cli, switch
    kept = []
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(b'{"x": 1}')))
    monkeypatch.setattr(switch, "is_on", lambda *a: False)
    monkeypatch.setattr(switch, "read", lambda: {})
    monkeypatch.setattr(admit, "must_defer", lambda: True)
    monkeypatch.setattr(admit, "defer", lambda *a: kept.append(a))
    assert cli.cmd_hook(types.SimpleNamespace(agent="claude")) == 0 and kept == []


def test_slow_hook_is_parked_not_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "capture"))
    t = time.monotonic()
    import threading
    release = threading.Event()                  # the slow hook waits on this, so the test can end its thread
    try:
        ok = hookguard.run_limited(lambda: release.wait(5), "claude", '{"x": 1}', datetime.now(timezone.utc), seconds=0.2)
        assert not ok and time.monotonic() - t < 2
    finally:
        release.set()
    assert '\\"x\\"' in hookguard.spool_path().read_text(encoding="utf-8")
    assert "over its" in hookguard.log_path().read_text(encoding="utf-8")


@pytest.fixture
def filed(tmp_path, monkeypatch):
    """The numbers of the events the drainer filed, in order."""
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "capture"))
    got = []
    monkeypatch.setattr(hook, "handle", lambda agent, text, **kw: got.append(json.loads(text)["i"]))
    return got


@pytest.mark.parametrize("chunk", [1, admit.CHUNK])
def test_spool_is_drained_and_remainder_kept(filed, chunk):
    for i in range(3):
        hookguard.park("claude", json.dumps({"i": i}), datetime.now(timezone.utc), "test")
    assert admit.drain_all(chunk=chunk, limit=2)["handled"] == 2 and filed == [0, 1]
    assert admit.drain_all(chunk=chunk, limit=2)["handled"] == 1 and filed == [0, 1, 2]
    assert not list(st.capture_dir().glob("hook-spool.jsonl*"))


@pytest.mark.parametrize("bad", ['{"agent": "cl', '{"agent": "claude"}'])
def test_a_bad_row_is_kept_aside_and_the_next_row_is_filed(filed, bad):
    st.capture_dir().mkdir(parents=True)
    hookguard.spool_path().write_text(bad + "\n", encoding="utf-8", newline="\n")
    hookguard.park("claude", '{"i": 7}', datetime.now(timezone.utc), "test")
    assert admit.drain_all(limit=1) == {"handled": 0, "bad": 1, "busy": False}
    assert admit.drain_all(limit=1)["handled"] == 1 and filed == [7]
    assert (st.capture_dir() / "spool.bad").read_text(encoding="utf-8") == bad + "\n"


def test_a_hook_cut_off_in_the_middle_never_files_a_row_twice(filed, monkeypatch):
    for i in range(3):
        hookguard.park("claude", json.dumps({"i": i}), datetime.now(timezone.utc), "test")
    take = hook.handle

    def cut_off(agent, text, **kw):
        if json.loads(text)["i"] == 1:
            raise SystemExit
        take(agent, text, **kw)
    with monkeypatch.context() as m:
        m.setattr(hook, "handle", cut_off)
        with pytest.raises(SystemExit):
            admit.drain_all(chunk=1, limit=3)
    assert admit.drain_all(chunk=1, limit=3)["handled"] == 2 and filed == [0, 1, 2]


@pytest.mark.parametrize("agent", ["claude", "gemini", "opencode", "agy"])
def test_hook_process_exits_zero_for_every_agent(tmp_path, agent):
    env = {**os.environ, "FIELDKIT_CAPTURE_DIR": str(tmp_path / "capture"), "FIELDKIT_HOOK_BUDGET_S": "1.5"}
    r = subprocess.run([sys.executable, "-m", "fieldkit", "capture", "hook", "--agent", agent], input=b"{}", env=env,
                       capture_output=True, timeout=60)
    assert r.returncode == 0
    if agent == "agy":
        assert r.stdout.strip() == b"{}"
