"""2026-12-11: the merge dispatcher merged nothing for two hours. Hung ticks piled up behind each other, one PR with
integration gaps refused every batch, and plan rows and generated files serialized almost every PR."""
import json
import os
import subprocess
import sys
import time

import pytest

from fieldkit import proc
from fieldkit.method import batch, dispatch as d, mergedriver as md


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path / "state"))
    for k in ("GIT_TERMINAL_PROMPT", "GCM_INTERACTIVE", "GH_PROMPT_DISABLED"):
        monkeypatch.setenv(k, "0")
    yield
    proc.set_deadline(None)


# -- A. a tick never hangs ----------------------------------------------------------------------------------------------
def _sleeper():
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])


def _lock_of(pid, at, born):
    p = d.home("o/r") / "tick.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"pid": pid, "at": at, "born": born}), encoding="utf-8")


def test_a_live_tick_inside_its_wall_clock_keeps_the_lock_and_no_second_one_starts():
    child = _sleeper()
    try:
        now = time.time()
        _lock_of(child.pid, now - 60, d._born(child.pid))
        assert d._lock("o/r", now, 480, kill=lambda pid: pytest.fail("killed a live tick")) is None
        r = d.start_detached(".", spawn=lambda argv: pytest.fail("started a second tick"), slug="o/r", now=now)
        assert r["skipped"] and r["pid"] == child.pid
    finally:
        child.kill()
        child.wait()


def test_a_live_tick_past_its_wall_clock_is_never_killed_only_reported_once():
    child = _sleeper()
    try:
        now = time.time()
        _lock_of(child.pid, now - 500, d._born(child.pid))
        for _ in range(3):                                    # slow is not stuck: the lock stays with its live holder
            assert d._lock("o/r", now, 480, kill=lambda pid: pytest.fail("killed a live tick")) is None
        text = (d.home("o/r") / "journal.jsonl").read_text(encoding="utf-8")
        assert text.count("lock-held-slow") == 1 and "lock-taken-over" not in text
    finally:
        child.kill()
        child.wait()


def test_a_dead_holder_is_taken_over_at_once_and_a_reused_pid_is_never_killed():
    now = time.time()
    child = _sleeper()
    born = d._born(child.pid)
    child.kill()
    child.wait()
    _lock_of(child.pid, now, born)
    assert d._lock("o/r", now, 480, kill=lambda pid: pytest.fail("killed a dead pid")) is not None
    other = _sleeper()
    try:
        _lock_of(other.pid, now, d._born(other.pid) - 999)          # the pid now belongs to somebody else
        assert d._lock("o/r", now, 480, kill=lambda pid: pytest.fail("killed a stranger")) is not None
    finally:
        other.kill()
        other.wait()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows lists an ended process while a handle to it is open")
def test_an_ended_process_that_windows_still_lists_is_dead(monkeypatch):
    """psutil's wait(0) says "still running" while the PID is listed; the exit code is the proof (red CI 2026-12-22)."""
    import psutil
    from fieldkit.core import proc as coreproc
    child = _sleeper()                                             # its Popen keeps a handle, so the PID stays valid
    pid = child.pid

    def still_listed(self, timeout=None):
        raise psutil.TimeoutExpired(timeout, self.pid)
    monkeypatch.setattr(psutil.Process, "wait", still_listed)
    try:
        assert d._born(pid) is not None and coreproc.exited(pid) is False
    finally:
        child.kill()
        child.wait()
    monkeypatch.setattr(psutil.Process, "__init__", lambda self, pid=None: setattr(self, "_pid", pid))
    monkeypatch.setattr(psutil.Process, "status", lambda self: "running")
    monkeypatch.setattr(psutil.Process, "create_time", lambda self: 1.0)
    assert coreproc.exited(pid) is True
    assert d._born(pid) is None and coreproc._ct_psutil(pid) is None


def test_lock_retries_while_windows_still_shows_a_deleted_lock(monkeypatch):
    """A takeover whose unlink is seen only a few tries later still ends with the lock taken (main red 2026-12-14)."""
    now = time.time()
    child = _sleeper()
    born = d._born(child.pid)
    child.kill()
    child.wait()
    _lock_of(child.pid, now, born)
    real = os.open
    fails = {"n": 6}

    def flaky(path, flags, *a):
        if str(path).endswith("tick.lock") and fails["n"] > 0:
            fails["n"] -= 1
            raise FileExistsError(path)
        return real(path, flags, *a)
    monkeypatch.setattr(os, "open", flaky)
    assert d._lock("o/r", now, 480) is not None


def test_a_dead_lock_whose_file_cannot_be_deleted_is_still_taken_over(monkeypatch):
    """A scanner holding the dead lock open: delete fails, the rename frees the name (main red 2026-12-21)."""
    from pathlib import Path
    now = time.time()
    child = _sleeper()
    born = d._born(child.pid)
    child.kill()
    child.wait()
    _lock_of(child.pid, now, born)
    real = Path.unlink

    def held(self, *a, **k):
        if self.name == "tick.lock":
            raise PermissionError(str(self))
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", held)
    got = d._lock("o/r", now, 480)
    assert got is not None and json.loads(got.read_text(encoding="utf-8"))["pid"] == os.getpid()


def test_a_takeover_survives_a_long_lingering_deleted_lock(monkeypatch):
    now = time.time()
    child = _sleeper()
    born = d._born(child.pid)
    child.kill()
    child.wait()
    _lock_of(child.pid, now, born)
    real = os.open
    fails = {"n": 30}

    def flaky(path, flags, *a):
        if str(path).endswith("tick.lock") and fails["n"] > 0:
            fails["n"] -= 1
            raise (PermissionError if fails["n"] % 2 else FileExistsError)(path)
        return real(path, flags, *a)
    monkeypatch.setattr(os, "open", flaky)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    assert d._lock("o/r", now, 480) is not None


def test_the_watchdog_ends_a_hung_tick_and_frees_the_lock():
    died = []
    assert d._lock("o/r", time.time()) is not None
    child = _sleeper()
    dog = d.arm_watchdog("o/r", 0.2, die=died.append)
    try:
        child.wait(timeout=30)                                      # the watchdog killed the child
        for _ in range(300):
            if died:
                break
            time.sleep(0.1)
        assert died == [3] and not (d.home("o/r") / "tick.lock").exists()
        assert os.environ["GIT_TERMINAL_PROMPT"] == "0"
    finally:
        dog.cancel()                                                # the 15 s backstop timer must not outlive the test


def test_the_watchdog_spares_no_child_that_psutil_dates_a_second_early(monkeypatch):
    """psutil can date a Linux child up to a second before it was born: the tick's own child must still be killed."""
    import psutil
    child = _sleeper()
    real = psutil.Process.create_time
    # psutil's children() drops a child dated before its parent (a reused pid). A worker that started under 2.5 s before
    # the child would then lose it and the test would wait out its 30 s (red on two PRs, 2026-12-14): date the parent
    # early by the same amount, so only the watchdog's own age check is under test.
    early = {child.pid, os.getpid()}
    monkeypatch.setattr(psutil.Process, "create_time", lambda self: real(self) - 2.5 if self.pid in early else real(self))
    dog = d.arm_watchdog("o/r", 0.2, die=lambda code: None)
    try:
        child.wait(timeout=30)
    finally:
        dog.cancel()
        child.kill()


def test_every_child_of_a_tick_gets_the_time_left_as_its_timeout():
    proc.set_deadline(time.monotonic() + 1)
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([sys.executable, "-c", "import time; time.sleep(60)"], capture_output=True)
    with pytest.raises(subprocess.TimeoutExpired):
        proc.check_output([sys.executable, "-c", "import time; time.sleep(60)"], timeout=600)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
def test_the_console_holder_is_no_interactive_shell():
    src = (d.POLICY.parents[1] / "proc.py").read_text(encoding="utf-8")
    assert '"/k"' not in src and '"/c", "pause"' in src


# -- B and E. one PR with gaps never blocks the others ------------------------------------------------------------------
def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          check=True, capture_output=True, text=True).stdout


def test_the_member_that_brings_a_gap_is_left_out_with_its_gap_list(tmp_path):
    up = tmp_path / "up"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    (up / "a.txt").write_text("a\n", encoding="utf-8")
    _git(up, "add", "-A")
    _git(up, "commit", "-qm", "base")
    for name in ("good", "bad", "also"):
        _git(up, "checkout", "-q", "-b", name, "main")
        (up / f"{name}.txt").write_text(name, encoding="utf-8")
        _git(up, "add", "-A")
        _git(up, "commit", "-qm", name)
    _git(up, "checkout", "-q", "main")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(up), str(work)], check=True)
    members = [{"pr": i, "branch": n} for i, n in enumerate(("good", "bad", "also"), 1)]
    r = batch.build(work, members, pol={"generated": [], "after_merge": []}, name="night/x", work=work, publish=False,
                    gaps=lambda w, base: ["GAP tool:x [2-skill]"] if (work / "bad.txt").exists() else [])
    assert [m["pr"] for m in r["members"]] == [1, 3]
    assert r["left"][0]["pr"] == 2 and r["left"][0]["gaps"] == ["GAP tool:x [2-skill]"]
    assert not (work / "bad.txt").exists()


class GH:
    slug, budget = "o/r", None

    def __init__(self):
        self.comments, self.labels = [], []

    def comment(self, n, body):
        self.comments.append((n, body))

    def queue_label(self, n, add, name=None):
        self.labels.append((n, name))

    def create_pr(self, branch, title, body):
        return 99, ""


def test_the_dispatcher_sends_the_culprit_back_with_the_gaps_and_builds_the_rest():
    gh, told = GH(), []
    d.enqueue("o/r", [1, 2], None, now=1)
    prs = [{"number": n, "head": {"ref": f"b{n}", "sha": f"s{n}"}, "labels": []} for n in (1, 2)]
    st, rep = {"stack": [], "held": {}, "files": {}, "heads": {"2": "s2"}}, {"notes": [], "held": []}
    pred = lambda fs: {"wall_s": 100, "slots": {"windows": 1, "linux": 1}}

    class NoFiles(GH):
        def files(self, n):
            return [f"{n}.py"]
    gh = NoFiles()
    d._build(".", gh, d.policy(), 10**9, st, rep, prs, "fk-queue",
             lambda *a, **k: {"ok": True, "branch": "night/x", "head": "h", "members": [{"pr": 1}],
                              "left": [{"pr": 2, "why": "gaps", "gaps": ["GAP tool:x [2-skill]"], "alone": False}]},
             pred, lambda ms: {}, False, told.append)
    assert st["held"]["2"]["head"] == "s2" and st["stack"][0]["members"] == [1]
    assert "GAP tool:x" in gh.comments[0][1] and (2, d.CULPRIT_LABEL) in gh.labels and told


# -- C. plan rows and entry files never serialize -----------------------------------------------------------------------
def _merge(tmp_path, path, base, ours, theirs):
    files = [tmp_path / n for n in "oab"]
    for f, t in zip(files, (base, ours, theirs)):
        f.write_bytes(t.encode("utf-8"))
    return md.merge(*files, path), files[1].read_bytes().decode("utf-8")


PLAN = "# Plan\n\n| ID | What |\n|---|---|\n| G1.1 | one |\n| G1.2 | two |\n\ntext\n"


def test_two_prs_editing_neighbouring_plan_rows_merge_by_row_id(tmp_path):
    ours = PLAN.replace("| one |", "| one DONE |").replace("| G1.2 | two |\n", "| G1.2 | two |\n| G1.3 | ours |\n")
    theirs = PLAN.replace("| two |", "| two DONE |").replace("| G1.2 | two DONE |\n", "| G1.2 | two DONE |\n| G1.4 | t |\n")
    rc, out = _merge(tmp_path, "docs/P53-ACTION-PLAN.md", PLAN, ours, theirs)
    assert rc == 0 and "<<<<" not in out
    for row in ("| G1.1 | one DONE |", "| G1.2 | two DONE |", "| G1.3 | ours |", "| G1.4 | t |"):
        assert out.count(row) == 1
    assert out.startswith("# Plan\n") and out.endswith("\ntext\n")


def test_one_row_edited_two_ways_is_still_a_conflict(tmp_path):
    rc, out = _merge(tmp_path, "docs/P53-ACTION-PLAN.md", PLAN, PLAN.replace("| one |", "| ours |"),
                     PLAN.replace("| one |", "| theirs |"))
    assert rc == 1 and "<<<<" in out


def test_two_new_short_names_in_the_same_place_both_stay(tmp_path):
    base = "# names\naliases:\n  push: {run: ship push}\n  rm: {run: size recycle}\n"
    ours = base.replace("  rm:", "  one: {run: one}\n  rm:")
    theirs = base.replace("  rm:", "  two: {run: two}\n  rm:")
    rc, out = _merge(tmp_path, "fieldkit/desk/aliases.yaml", base, ours, theirs)
    assert rc == 0 and "  one:" in out and "  two:" in out and "<<<<" not in out


def test_the_predictor_treats_the_plan_and_generated_files_as_mergeable():
    gen = {g["path"] for g in batch.policy()["generated"]}
    assert {"docs/P53-ACTION-PLAN.md", "fieldkit/desk/aliases.yaml", "fieldkit/desk/aliases_generated.yaml",
            "fieldkit/core/cmdtree.json", "fieldkit/desk/man.yaml"} <= gen


def test_a_shared_plan_file_does_not_tie_prs_into_one_unit():
    rows = [{"pr": n, "files": ["docs/P53-ACTION-PLAN.md"], "pred_s": 100, "at": n} for n in (1, 2, 3)]
    assert len(d.overlap_units(rows)) == 1
    assert len(d.overlap_units(rows, {"docs/P53-ACTION-PLAN.md"})) == 3


def test_a_takeover_survives_the_dead_lock_file_lingering_for_a_moment(monkeypatch):
    """Windows shows a deleted file for a moment: the first create after the takeover can still say 'exists'."""
    now = time.time()
    _lock_of(2 ** 22 + 12345, now, now)                              # a pid nobody has: provably dead
    real, calls = os.open, []

    def lingering(path, flags, *a):
        if str(path).endswith("tick.lock") and len(calls) in (1, 2):
            calls.append(1)
            raise FileExistsError(path)
        calls.append(0)
        return real(path, flags, *a)

    monkeypatch.setattr(os, "open", lingering)
    assert d._lock("o/r", now, 480, kill=lambda pid: pytest.fail("killed a dead pid")) is not None


def test_a_takeover_keeps_trying_for_wall_time_not_just_a_count(monkeypatch):
    """Red main 3adbb360: a slow runner used up the retry count before Windows let go of the deleted lock."""
    now = time.time()
    child = _sleeper()
    born = d._born(child.pid)
    child.kill()
    child.wait()
    _lock_of(child.pid, now, born)
    real, fails = os.open, {"n": 80}

    def flaky(path, flags, *a):
        if str(path).endswith("tick.lock") and fails["n"] > 0:
            fails["n"] -= 1
            raise PermissionError(path)
        return real(path, flags, *a)
    monkeypatch.setattr(os, "open", flaky)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    assert d._lock("o/r", now, 480) is not None


def test_no_child_starts_after_the_deadline_has_passed():
    proc.set_deadline(time.monotonic() - 5)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            proc.run([sys.executable, "-c", "print(1)"], capture_output=True)
    finally:
        proc.set_deadline(None)
