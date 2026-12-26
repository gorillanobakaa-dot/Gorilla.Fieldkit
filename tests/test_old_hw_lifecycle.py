"""G17.59: lifecycle steps an old 2-core 2-4 GB laptop cannot carry. A growing log is never read whole into memory:
the guard below makes `Path.read_text` / `read_bytes` on a named log fail, so the old code fails."""
import hashlib
import json
import pathlib
import re
import struct
import time

import pytest

from fieldkit.core import filecache
from memhelp import peak as _peak

BIG = {"ledger.jsonl", "ROOM.log", "model-spend.jsonl", "escalations.jsonl", "onestart.jsonl", "onestart-gaps.jsonl",
       "journal.jsonl", "routing.jsonl", "reuse-saved.jsonl", "t.jsonl", "transcript.jsonl", "bin.exe"}


@pytest.fixture()
def nowhole(monkeypatch):
    """Any whole-file read of a growing log fails; line-by-line and block reads still work."""
    orig_text, orig_bytes = pathlib.Path.read_text, pathlib.Path.read_bytes

    def deny_t(self, *a, **k):
        if self.name in BIG:
            raise AssertionError(f"{self.name} was read whole")
        return orig_text(self, *a, **k)

    def deny_b(self, *a, **k):
        if self.name in BIG:
            raise AssertionError(f"{self.name} was read whole")
        return orig_bytes(self, *a, **k)
    monkeypatch.setattr(pathlib.Path, "read_text", deny_t)
    monkeypatch.setattr(pathlib.Path, "read_bytes", deny_b)


def _rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n", encoding="utf-8")


def test_helpers(tmp_path):
    p = tmp_path / "a.log"
    p.write_text("".join(f"line{i}\n" for i in range(5000)), encoding="utf-8")
    big = tmp_path / "big.log"
    big.write_text("".join(f"line{i}\n" for i in range(200000)), encoding="utf-8")
    assert filecache.tail_lines(p, 3, block=64) == ["line4997", "line4998", "line4999"]
    assert filecache.tail_lines(p, 9000, block=64)[0] == "line0"
    assert list(filecache.iter_lines(p))[-1] == "line4999"
    assert filecache.tail_text(p, 12).strip().endswith("line4999")
    assert filecache.sha256_file(p) == hashlib.sha256(p.read_bytes()).hexdigest()
    assert _peak(lambda: filecache.tail_lines(big, 10), big.stat().st_size // 4) < big.stat().st_size // 4


def test_costguard_ledger(tmp_path, monkeypatch, nowhole):
    from fieldkit.lifecycle import costguard
    monkeypatch.setenv("FIELDKIT_COSTGUARD_HOME", str(tmp_path))
    _rows(tmp_path / "ledger.jsonl", [{"kind": "x", "n": i} for i in range(50)])
    assert len(costguard.ledger()) == 50


def test_idle_room(tmp_path, monkeypatch, nowhole):
    from fieldkit.autopilot import room
    from fieldkit.lifecycle import idle
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path)
    (tmp_path / "ROOM.log").write_text("a\tb\tc\td\n" * 10, encoding="utf-8")
    assert len(list(idle._room_lines())) == 10


def test_modelpolicy_rows(tmp_path, nowhole):
    from fieldkit.lifecycle import modelpolicy
    _rows(tmp_path / "model-spend.jsonl", [{"verdict": "policy-ladder", "rung": "k"}] * 4)
    assert len(list(modelpolicy._log_rows(tmp_path / "model-spend.jsonl"))) == 4
    assert list(modelpolicy._log_rows(tmp_path / "missing.jsonl")) == []


def test_onestart_rows(tmp_path, monkeypatch, nowhole):
    from fieldkit.lifecycle import onestart
    monkeypatch.setattr(onestart, "_dir", lambda: tmp_path)
    _rows(tmp_path / "onestart-gaps.jsonl", [{"id": "a", "open": True}, {"id": "b", "open": True}, {"id": "b", "open": False}])
    assert onestart.open_gaps() == {"a"}
    at = time.strftime("%Y-%m-%d %H:%M:%S")
    _rows(tmp_path / "onestart.jsonl", [{"event": "asked", "ids": ["a"], "at": at}])
    assert onestart._asked_recently(["a"], 1) is True
    assert onestart._asked_recently(["z"], 1) is False


def test_nested_children(tmp_path, nowhole):
    from fieldkit.lifecycle import nested
    p = tmp_path / "transcript.jsonl"
    _rows(p, [{"message": {"content": [{"type": "tool_use", "id": "1", "name": "x__start_session", "input": {}}]}}])
    assert nested.children(p) == ([], set())
    assert nested.children(tmp_path / "gone.jsonl") == ([], set())


def test_prwake_and_routing_tail(tmp_path, monkeypatch, nowhole):
    from fieldkit.lifecycle import prwake, routing
    monkeypatch.setattr(prwake, "_ledger_dir", lambda: tmp_path)
    _rows(tmp_path / "s" / "journal.jsonl", [{"kind": "merged", "at": "2026-01-01T00:00:00Z"}])
    assert prwake.Ports()._last_merge("s") > 0
    monkeypatch.setattr(routing, "state_dir", lambda: tmp_path)
    d = {"ladder": ["haiku", "sonnet", "opus"], "cascade": {"min_samples": 2}}
    _rows(tmp_path / "routing.jsonl", [{"action": "outcome", "model": "claude-sonnet", "ok": False}] * 3)
    assert routing.failure_rate("sonnet", d) == (1.0, 3)


def test_scorecard_lines(tmp_path, nowhole):
    from fieldkit.lifecycle import scorecard
    p = tmp_path / "t.jsonl"
    _rows(p, [{"m": "opus", "t": "hi"}])
    out = scorecard.read_jsonl_agent("a", {"model": "m", "title": "t"}, [p])
    assert out and out[0]["title"] == "hi"


def test_watchguard_background(tmp_path, nowhole):
    from fieldkit.lifecycle import watchguard
    p = tmp_path / "transcript.jsonl"
    out = tmp_path / "o.txt"
    out.write_text("x", encoding="utf-8")
    use = {"message": {"content": [{"type": "tool_use", "id": "u1", "input": {"run_in_background": True, "command": "sleep 9"}}]}}
    res = {"message": {"content": [{"type": "tool_result", "tool_use_id": "u1", "content": f"ID: abc123 written to: {out}"}]}}
    _rows(p, [use, res])
    assert [c for c, _ in watchguard.background_commands(p)] == ["sleep 9"]
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps({"x": "<task-id>abc123</task-id> <status>completed"}) + "\n")
    assert watchguard.background_commands(p) == []
    assert watchguard.background_commands(tmp_path / "gone.jsonl") == []


def test_cireuse(tmp_path, monkeypatch, nowhole):
    from fieldkit.method import cireuse
    assert cireuse.record_saved("7", 120, now=time.time(), home=tmp_path) is True
    assert cireuse.record_saved("7", 120, home=tmp_path) is False
    assert cireuse.saved_minutes(home=tmp_path) == 2


def test_bandwidth_halves_ram():
    from fieldkit.lifecycle import gguf
    assert gguf.measure_bandwidth(mib=8, rounds=1) > 0
    assert _peak(lambda: gguf.measure_bandwidth(mib=8, rounds=1), 12 << 20) < 12 << 20                      # was two 8 MiB buffers = 16 MiB


class _Src:
    def __init__(self, data):
        self.data, self.pos, self.got = data, 0, 0

    def read(self, n):
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        self.got += n
        return b

    def skip(self, n):
        self.pos += n


def test_gguf_long_string_array_is_skipped():
    from fieldkit.lifecycle import gguf
    body = b"".join(struct.pack("<Q", 5) + b"abcde" for _ in range(500))
    s = _Src(struct.pack("<IQ", 8, 500) + body)
    assert gguf._value(s, 9) == {"array_len": 500}
    assert s.pos == len(s.data) and s.got < 500 * 8 + 20      # the 5 text bytes of each string were never read


def test_load_has_no_fixed_kill_limit(monkeypatch):
    from fieldkit import proc as fkproc
    from fieldkit.lifecycle import tune
    seen = []
    monkeypatch.setattr(tune.shutil, "which", lambda n: "node")

    class R:
        stdout, returncode = "", 0
    monkeypatch.setattr(fkproc, "run", lambda *a, **k: seen.append(k.get("timeout", "absent")) or R())
    tune.sdk_load("i", "m", [], host="ws://x")
    assert seen == [None]
    assert "timeout=1800" not in pathlib.Path(tune.__file__).read_text(encoding="utf-8")


def test_a_memory_peak_over_its_limit_is_measured_again_and_the_least_counts():
    seen = []

    def big_once():                                   # the first measure meets a megabyte that is not the reader's
        seen.append(1)
        return bytearray(1 << 20) if len(seen) == 1 else None

    assert _peak(big_once, 1 << 16) < 1 << 16 and len(seen) == 2          # under the limit: no third measure
    seen.clear()
    assert _peak(lambda: seen.append(bytearray(1 << 20)), 1 << 16) >= 1 << 20 and len(seen) == 3   # over every time
    seen.clear()
    assert _peak(lambda: seen.append(1), 1 << 16) < 1 << 16 and len(seen) == 1   # the usual case costs one measure


def test_tail_lines_block_boundary_cuts_a_line(tmp_path):
    """Every block size: the tail equals the last n lines of the whole file, so a block that cuts a line never leaks it."""
    p = tmp_path / "t.log"
    full = [f"row-{i}-" + "z" * (i % 7) for i in range(60)]
    p.write_bytes(("\n".join(full) + "\n").encode())
    for block in range(1, 40):
        for n in (1, 2, 5, 17, 59, 60, 80):
            assert filecache.tail_lines(p, n, block=block) == full[-n:], (block, n)


def test_costguard_rows_stream(tmp_path, monkeypatch):
    """fresh_job, the status sum and start_pending keep a few rows, never the whole ledger (51560 KiB before, 9.5 MiB)."""
    from fieldkit.lifecycle import costguard
    monkeypatch.setenv("FIELDKIT_COSTGUARD_HOME", str(tmp_path))
    rows = [{"ts": 1.0, "kind": "wake", "n": i, "pad": "x" * 40} for i in range(60000)]
    rows += [{"ts": 1.0, "kind": "fresh", "hash": "h1", "started": True}, {"ts": 1.0, "kind": "refused", "saved_usd": 2}]
    _rows(tmp_path / "ledger.jsonl", rows)
    size = (tmp_path / "ledger.jsonl").stat().st_size
    pol = {"fresh": {"max_per_day": 5}}
    assert sum(r.get("saved_usd", 0) for r in costguard.rows("refused")) == 2
    assert _peak(lambda: sum(1 for _ in costguard.rows("fresh")), size // 8) < size // 8
    assert _peak(lambda: costguard.start_pending(now=2.0, pol=pol), size // 8) < size // 8
    assert costguard.start_pending(now=2.0, pol=pol) == []


def test_idle_streams_and_windows(tmp_path):
    from fieldkit.lifecycle import idle
    lines = [f"2026-12-01 10:{i % 60:02d}:00\tzero\tx\tnote\n" for i in range(60000)]
    lines.append("2026-12-22 10:00:00\tzero\tx\tnote\n")
    p = tmp_path / "r.log"
    p.write_text("".join(lines), encoding="utf-8")
    since = idle._t("2026-12-20 00:00:00")
    got = {}
    peak = _peak(lambda: got.update(t=idle.acting_times(filecache.iter_lines(p), since)), p.stat().st_size // 8)
    assert got["t"] == [idle._t("2026-12-22 10:00:00")]
    assert peak < p.stat().st_size // 8


def test_task_log_read_only_what_is_used(tmp_path, nowhole):
    """B024-17: honesty reads a job log line by line and keeps only the quotes; B024-16: the quota check reads the tail."""
    from fieldkit.lifecycle import tasks
    log = tmp_path / "t.jsonl"
    filler = "".join(f"noise line {i} " + "y" * 60 + "\n" for i in range(60000))
    log.write_text(filler + "tests ran\n17 passed in\n0.46s\nexit 0\n", encoding="utf-8")
    size = log.stat().st_size
    t = {"log": str(log)}
    res = {}
    peak = _peak(lambda: res.update(ok=tasks.honesty_of(t, "tests `17 passed in 0.46s`"),
                                    bad=tasks.honesty_of(t, "all tests passed `no such line anywhere`")), size // 8)
    assert res["ok"] == [] and res["bad"][0].startswith("UNBACKED")   # a quote that spans lines still counts
    assert peak < size // 8
    got = {}
    peak = _peak(lambda: got.update(q=tasks._agent_quota({"agent": "claude", "log": str(log)})), size // 8)
    assert peak < size // 8


def test_the_benchmark_never_reads_a_whole_file_to_hash_it(tmp_path, monkeypatch):
    from fieldkit.lifecycle.lmbench import benchmark
    f = tmp_path / "model.gguf"
    f.write_bytes(b"abc")

    def whole(self):
        raise AssertionError("the whole file was read into memory")
    monkeypatch.setattr(pathlib.Path, "read_bytes", whole)
    assert benchmark.digest(f) == hashlib.sha256(b"abc").hexdigest()


_BY_HAND = re.compile(r"tracemalloc\s*\.\s*" + "start" + r"\s*\(|from\s+tracemalloc\s+import[^\n]*\b" + "start" + r"\b")


def _starts_by_hand(text):
    return bool(_BY_HAND.search(text))


def test_no_test_file_starts_tracemalloc_outside_the_shared_helper():
    """G19.163 part 2: one measure of a memory peak is judged on another thread's bytes; peak() in memhelp.py measures again."""
    planted = "import tracemalloc\n" + "tracemalloc." + "start()\n"
    assert _starts_by_hand(planted) and _starts_by_hand("from tracemalloc import " + "start\n")
    assert not _starts_by_hand("import tracemalloc\ntracemalloc.get_traced_memory()\n")
    tests = pathlib.Path(__file__).parent
    offenders = sorted(str(p.relative_to(tests)) for p in tests.rglob("*.py")
                       if p.name != "memhelp.py" and _starts_by_hand(p.read_text(encoding="utf-8", errors="replace")))
    assert not offenders, f"start tracemalloc by hand, use memhelp.peak(): {offenders}"
