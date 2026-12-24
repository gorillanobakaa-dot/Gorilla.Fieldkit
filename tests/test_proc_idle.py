"""fieldkit.proc.run_idle: a child is stopped only when it makes no progress, never on a wall clock (owner 2026-12-21)."""
import subprocess
import sys

import pytest

from fieldkit import proc

SLOW = [sys.executable, "-c", "import time; time.sleep(3); print('done')"]


class Clock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def test_a_slow_child_that_still_makes_progress_is_never_stopped():
    moving = iter(range(10 ** 6))
    r = proc.run_idle(SLOW, idle=1, clock=Clock(100), sample=lambda pid: next(moving), tick=0.2)
    assert r.returncode == 0 and r.stdout.strip() == "done"


def test_a_child_with_no_progress_is_stopped_after_the_idle_window():
    with pytest.raises(subprocess.TimeoutExpired) as e:
        proc.run_idle(SLOW, idle=5, clock=Clock(10), sample=lambda pid: 1.0, tick=0.2)
    assert e.value.output == "no progress"


def test_output_and_exit_code_come_back_as_text():
    r = proc.run_idle([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(4)"])
    assert (r.returncode, r.stdout.strip(), r.stderr.strip()) == (4, "out", "err")


LIVE = [sys.executable, "-c", "import time\nprint('ready on port 1', flush=True)\nfor _ in range(300): time.sleep(0.05)"]


def test_a_program_that_stays_open_is_read_and_closed():
    moving = iter(range(0, 10 ** 8, 100))                 # it uses CPU for ever: never "no progress"
    r = proc.run_idle(LIVE, idle=300, clock=Clock(100), sample=lambda pid: next(moving), tick=0.5, screen=True)
    assert r.returncode is proc.STAYS_OPEN and r.stdout.strip() == "ready on port 1"


def test_a_watch_that_rewrites_its_status_line_is_closed():
    """2026-12-22: `fk build-harness-watch` rewrote its clock every 5 s and held a CI shard for 88 minutes, twice."""
    moving = iter(range(0, 10 ** 8, 100))
    code = ("import time\nprint('watching (Ctrl+C to stop)', flush=True)\n"
            "for i in range(600): print(f'\\r{i} steps ', end='', flush=True); time.sleep(0.1)")
    r = proc.run_idle([sys.executable, "-c", code], idle=300, clock=Clock(30), sample=lambda pid: next(moving), tick=0.3,
                      screen=True)
    assert r.returncode is proc.STAYS_OPEN and "watching" in r.stdout and "599 steps" not in r.stdout


def test_a_program_that_prints_on_and_on_is_closed_too():
    moving = iter(range(10 ** 6))
    r = proc.run_idle([sys.executable, "-c", "for _ in range(300000): print('x' * 1000, flush=True)"], idle=10 ** 9,
                      sample=lambda pid: next(moving), tick=0.2, screen=True)
    assert r.returncode is proc.STAYS_OPEN and len(r.stdout) >= proc.SCREEN_BYTES


def test_a_silent_worker_is_left_alone_and_named():
    moving, named = iter(range(0, 10 ** 8, 100)), []       # one CPU second for each second: it works
    r = proc.run_idle(SLOW, idle=300, clock=Clock(100), sample=lambda pid: next(moving), tick=0.2, screen=True,
                      quiet=named.append)
    assert r.returncode == 0 and r.stdout.strip() == "done" and named and named[0] == SLOW


@pytest.mark.parametrize("shows", ["", "print(i, flush=True); "])
def test_a_program_that_only_waits_is_closed_even_when_it_moves_a_little(shows):
    """2026-12-22: a command of the sweep that never ended held two CI shards for 88 minutes; which one, no log said."""
    a_little = iter(range(10 ** 6))
    code = f"import time\nfor i in range(200): {shows}time.sleep(0.1)"
    r = proc.run_idle([sys.executable, "-c", code], idle=300, clock=Clock(30), sample=lambda pid: next(a_little) / 1000,
                      tick=0.2, screen=True)
    assert r.returncode is proc.STAYS_OPEN and "199" not in r.stdout


def test_the_sweep_leaves_the_name_of_a_running_command_in_the_log_ci_keeps(tmp_path, monkeypatch):
    from fieldkit.method import tester_path
    monkeypatch.setenv("CI", "1")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    seen = []
    log = lambda: next(tmp_path.glob("fieldkit-pytest-*.log")).read_text(encoding="utf-8")   # noqa: E731

    def run(args, **kw):
        seen.append(log())
        return subprocess.CompletedProcess(args, 0, "ok", "")
    monkeypatch.setattr(tester_path.fkproc, "run_idle", run)
    assert tester_path.run_fresh("fk next") == (0, "ok")
    assert "start fk next" in seen[0] and "end" not in seen[0] and "end fk next" in log()

def test_a_slow_git_command_that_still_moves_is_never_stopped():
    """2026-12-22: `git checkout` of the update was killed at 60 seconds on a busy disk, at every round."""
    moving = iter(range(10 ** 6))
    r = proc._run_while_moving(SLOW, sample=lambda pid: next(moving), look=0.2, timeout=0.5, capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "done"


def test_a_git_command_that_does_nothing_is_stopped_and_says_so():
    looks = []
    with pytest.raises(subprocess.TimeoutExpired) as e:
        proc._run_while_moving([sys.executable, "-c", "import time; time.sleep(60)"], look=0.2, timeout=0.5,   # hang-only: the clock is injected
                               sample=lambda pid: looks.append(pid) or 1.0, capture_output=True)
    assert e.value.timeout == 0.5 and len(looks) == 2


def test_input_check_and_output_work_as_in_subprocess_run():
    echo = [sys.executable, "-c", "import sys, time; t = sys.stdin.read(); time.sleep(1); print(t.upper()); sys.exit(len(t))"]
    moving = iter(range(10 ** 6))
    r = proc._run_while_moving(echo, sample=lambda pid: next(moving), look=0.2, timeout=0.3, input="abc",
                               capture_output=True, text=True)
    assert r.returncode == 3 and r.stdout.strip() == "ABC"
    with pytest.raises(subprocess.CalledProcessError):
        proc._run_while_moving(echo, timeout=30, input="abc", capture_output=True, text=True, check=True)


@pytest.mark.parametrize("argv,limit,moves", [
    (["git", "checkout", "x"], 60, True), (["C:/Git/cmd/git.exe", "fetch"], 120, True), (("git", "status"), 30, True),
    (["git", "status"], 10, False), (["git", "status"], None, False), (["cargo", "build"], 600, False), ("git status", 60, False)])
def test_which_commands_are_judged_by_progress(argv, limit, moves):
    assert proc._slow_git((argv,), {"timeout": limit}) is moves


def test_run_sends_git_through_it(monkeypatch):
    seen = []
    monkeypatch.setattr(proc, "_run_while_moving", lambda args, **kw: seen.append((args, kw["timeout"])))
    proc.run(["git", "--version"], timeout=60, capture_output=True, text=True)
    assert seen == [(["git", "--version"], 60)]


def test_the_checks_of_a_slow_computer_are_stopped_for_no_progress_only(monkeypatch, tmp_path):
    """2026-12-24: `node --check` over 60 s and the sound check over 300 s, both still working, closed a merge train."""
    import shutil
    import subprocess

    from fieldkit import proc
    from fieldkit.buildh import firefox
    from fieldkit.laptop import winps
    asked = []

    def patient(args, idle=None, **kw):
        asked.append((args[0], idle, kw.get("timeout")))
        return subprocess.CompletedProcess(args, 0, '{"ok": true}', "")
    monkeypatch.setattr(proc, "run_idle", patient)
    assert winps.ps_json.__defaults__[1].__name__ == "run_idle"       # the default the sound check runs with
    monkeypatch.setattr(proc, "run", lambda *a, **k: pytest.fail("a fixed clock on the whole run"))
    monkeypatch.setattr(shutil, "which", lambda name: name)
    assert firefox.node_check(tmp_path / "a.mjs") is None
    assert winps.ps_json("x", run=patient) == {"ok": True}
    assert asked == [("node", None, None), ("powershell", 300, None)]
