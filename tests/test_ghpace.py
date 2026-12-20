import json
import multiprocessing as mp
import os
import time

from fieldkit import ghpace, proc


def test_kind():
    assert ghpace.kind(["pr", "create", "-t", "x"]) == "write"
    assert ghpace.kind(["api", "-X", "POST", "x"]) == "write"
    assert ghpace.kind(["api", "repos/a/b"]) == "read"
    assert ghpace.kind(["pr", "view", "1"]) == "read"
    assert ghpace.is_gh(["C:/x/gh.exe", "pr"]) and not ghpace.is_gh(["git"])


def _worker(d, n):
    os.environ["FIELDKIT_GH_PACE_DIR"] = d
    os.environ.pop("FIELDKIT_GH_PACE", None)
    for _ in range(n):
        ghpace.wait("read")


def test_parallel_callers_stay_under_pace(tmp_path):
    ps = [mp.Process(target=_worker, args=(str(tmp_path), 4)) for _ in range(4)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(60)
    ts = sorted(json.loads(x)["t"] for x in (tmp_path / "calls.jsonl").read_text().splitlines())
    assert len(ts) == 16
    gaps = [b - a for a, b in zip(ts, ts[1:])]
    assert min(gaps) >= ghpace.READ_GAP_S - 0.05, min(gaps)


def test_write_gap_and_stats(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    t = time.time()
    ghpace.wait("write")
    ghpace.wait("write")
    assert time.time() - t >= ghpace.WRITE_GAP_S - 0.05
    assert ghpace.per_minute()["writes"] == 2


def test_proc_paces_gh_only(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    proc._paced((["git", "status"],))
    assert not (tmp_path / "calls.jsonl").exists()
    proc._paced((["gh", "pr", "view"],))
    assert (tmp_path / "calls.jsonl").exists()


def test_stale_lock_taken_over(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    lock = tmp_path / "pace.lock"
    lock.write_text("")
    old = time.time() - 100
    os.utime(lock, (old, old))
    ghpace.wait("read")
    assert (tmp_path / "calls.jsonl").exists()
