"""Heat emergency 2026-12-11: 28 `zero anchor` processes hung on a lock, some for 30 hours."""
import json
import os
import subprocess
import sys
import time

import pytest

from fieldkit.zero import anchor


@pytest.fixture(autouse=True)
def _dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ZERO_DIR", str(tmp_path / "zero"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))


def _hold(pid, born):
    p = anchor.folder() / "ledger.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"pid": pid, "born": born, "at": time.time()}), encoding="utf-8")
    return p


def test_a_held_lock_gives_up_within_the_limit_and_names_the_holder():
    _hold(os.getpid(), anchor._born(os.getpid()))
    t = time.monotonic()
    with pytest.raises(anchor.LockBusy) as e:
        with anchor.Lock(wait=0.5):
            pass
    assert 0.4 < time.monotonic() - t < 5
    assert str(os.getpid()) in str(e.value) and "gave up after 0.5 s" in str(e.value)


def test_a_stale_lock_whose_process_is_gone_is_taken_over():
    _hold(2 ** 22 + 12345, 1.0)
    t = time.monotonic()
    with anchor.Lock(wait=5):
        assert json.loads((anchor.folder() / "ledger.lock").read_text(encoding="utf-8"))["pid"] == os.getpid()
    assert time.monotonic() - t < 2 and not (anchor.folder() / "ledger.lock").exists()


def test_a_reused_pid_is_not_a_live_holder():
    _hold(os.getpid(), anchor._born(os.getpid()) - 3600)          # same pid, another process lifetime
    with anchor.Lock(wait=0.5):
        pass


def test_the_verb_exits_1_with_a_plain_line_when_the_lock_is_held(monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_ANCHOR_LOCK_S", "0.3")
    _hold(os.getpid(), anchor._born(os.getpid()))
    assert anchor.main(["add", "plan", "x"]) == 1
    assert "ledger lock is held by" in capsys.readouterr().err


def test_the_verb_works_when_the_lock_is_free_and_leaves_none():
    assert anchor.main(["add", "plan", "keep this"]) == 0
    assert "keep this" in anchor.load()["plan"] and not (anchor.folder() / "ledger.lock").exists()


def test_a_lock_is_released_after_an_error_inside_it():
    with pytest.raises(RuntimeError):
        with anchor.Lock():
            raise RuntimeError("x")
    assert not (anchor.folder() / "ledger.lock").exists()


def test_a_lock_file_being_deleted_answers_permission_error_and_is_waited_for(monkeypatch):
    """2026-12-13 main red (Windows): creating the lock while another thread deleted it raised PermissionError, killed the
    start thread and lost its refusal."""
    real, calls = os.open, []

    def flaky(path, flags, *a, **k):
        if str(path).endswith("ledger.lock") and not calls:
            calls.append(1)
            raise PermissionError(13, "delete pending")
        return real(path, flags, *a, **k)
    monkeypatch.setattr(anchor.os, "open", flaky)
    with anchor.Lock(wait=5):
        pass
    assert calls


def test_the_whole_process_has_a_wall_clock(tmp_path):
    code = ("import sys, time\nfrom fieldkit.zero import anchor\n"
            "anchor.show = None\nanchor._main = lambda a, p: time.sleep(60)\nsys.exit(anchor.main(['show']))\n")
    env = {**os.environ, "FIELDKIT_ANCHOR_BUDGET_S": "1", "FIELDKIT_ZERO_DIR": str(tmp_path / "z")}
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "gave up after 1 s" in r.stderr and time.monotonic() - t < 30


def test_release_retries_a_delete_blocked_by_a_reader(monkeypatch):
    """Windows: unlink answers PermissionError while another thread reads the lock; the lock must still go away."""
    real, calls = anchor.Path.unlink, []

    def flaky(self, *a, **k):
        if self.name == "ledger.lock" and len(calls) < 3:
            calls.append(1)
            raise PermissionError(13, "in use")
        return real(self, *a, **k)
    monkeypatch.setattr(anchor.Path, "unlink", flaky)
    with anchor.Lock(wait=5):
        pass
    assert len(calls) == 3 and not (anchor.folder() / "ledger.lock").exists()


def test_release_when_the_holder_read_is_blocked_still_frees_the_lock(monkeypatch):
    """A release whose read of the lock file met a sharing violation left the lock behind (live PID) and starved starts."""
    lock = anchor.Lock(wait=5)
    with lock:
        monkeypatch.setattr(lock, "_holder", lambda: {})
    assert not lock.path.exists()
