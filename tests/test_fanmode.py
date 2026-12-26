"""A heavy job asks the fan for Compile mode first, and slows the CPU second (fieldkit/thermal/fanmode.py). Fake status
files and fake requests only: the real fan control is never touched."""
import time

from fieldkit.thermal import brake, buildguard, fanmode, keeper

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


class Fan:
    """A fake engine: a request changes the mode in the status file (as the engine does at its next cycle)."""

    def __init__(self, tmp_path, mode=2, extra="fault=0;sample_ok=1"):
        self.path, self.asked, self.extra = tmp_path / "status.txt", [], extra
        self.write(mode)

    def write(self, mode, extra=None):
        self.path.write_text(f"ts=1;mode={mode};cpu=71;rpm=4983;{extra or self.extra}\r\n", encoding="ascii")

    def request(self, mode):
        self.asked.append(mode)
        self.write(mode)
        return True

    def mode(self):
        return buildguard.read_status(self.path)["mode"]


def job(fan, tmp_path, said, **kw):
    return fanmode.job("t", said.append, folder=tmp_path / "fm", status=fan.path, request=fan.request,
                       alive=lambda p: True, sleep=lambda s: None, platform="win32", **kw)


def test_a_guarded_job_asks_for_compile_and_puts_smart_back(tmp_path):
    fan, said = Fan(tmp_path, 2), []
    with job(fan, tmp_path, said):
        assert fan.mode() == 5
    assert fan.asked == [5, 2] and fan.mode() == 2
    assert any("Smart -> Compile" in s for s in said) and any("Compile -> Smart" in s for s in said)


def test_two_jobs_share_one_switch_the_last_out_restores(tmp_path):
    fan, said = Fan(tmp_path, 2), []
    with job(fan, tmp_path, said, pid=101):
        with job(fan, tmp_path, said, pid=102):
            assert fan.asked == [5]
        assert fan.mode() == 5                       # one still runs
    assert fan.asked == [5, 2]


def test_a_fault_changes_nothing_and_says_one_plain_line(tmp_path):
    fan, said = Fan(tmp_path, 2, extra="fault=1;sample_ok=1;fault_reason=no rotation"), []
    with job(fan, tmp_path, said):
        pass
    assert fan.asked == [] and fan.mode() == 2
    assert len(said) == 1 and "unchanged" in said[0] and "fault" in said[0]


def test_not_running_changes_nothing(tmp_path):
    fan, said = Fan(tmp_path, 2), []
    fan.path.unlink()
    with job(fan, tmp_path, said):
        pass
    assert fan.asked == [] and len(said) == 1 and "not running" in said[0]


def test_already_compile_is_left_alone(tmp_path):
    fan, said = Fan(tmp_path, 5), []
    with job(fan, tmp_path, said):
        pass
    assert fan.asked == [] and fan.mode() == 5


def test_a_mode_changed_by_somebody_during_the_job_is_not_overwritten(tmp_path):
    fan, said = Fan(tmp_path, 2), []
    with job(fan, tmp_path, said):
        fan.write(4)
    assert fan.asked == [5] and fan.mode() == 4


def test_not_windows_does_nothing(tmp_path):
    fan, said = Fan(tmp_path, 2), []
    with fanmode.job("t", said.append, folder=tmp_path / "fm", status=fan.path, request=fan.request, platform="linux"):
        pass
    assert fan.asked == [] and said == []


class P:
    def __init__(self, pid):
        self.pid, self.state = pid, "run"

    def suspend(self):
        self.state = "paused"

    def resume(self):
        self.state = "run"


def brake_for(compile_on, tmp_path):
    kids = [P(11), P(12)]
    b = keeper.Brake(folder=tmp_path, holds=lambda: [{"pid": 10}], children=lambda pid: kids, say=lambda *_: None,
                     compile_on=lambda: compile_on)
    return b, kids


def test_in_compile_mode_85_c_lowers_the_cap_but_does_not_pause(tmp_path):
    b, kids = brake_for(True, tmp_path)
    b.temp = 85.0
    b(50)
    b(30)                                           # the governor's cap fell to the floor
    assert all(p.state == "run" for p in kids)
    b.tick(85.0, 80.0)
    assert all(p.state == "run" for p in kids)


def test_in_compile_mode_90_c_pauses_and_under_target_resumes(tmp_path):
    b, kids = brake_for(True, tmp_path)
    b.tick(91.0, 80.0)
    assert all(p.state == "paused" for p in kids)
    b.tick(85.0, 80.0)
    assert all(p.state == "paused" for p in kids)   # still above the target
    b.tick(79.0, 80.0)
    assert all(p.state == "run" for p in kids)      # never past the moment it is back under the target


def test_without_compile_mode_the_old_rule_pauses_at_the_floor(tmp_path):
    b, kids = brake_for(False, tmp_path)
    b(30)
    assert all(p.state == "paused" for p in kids)


def test_a_pause_does_not_fail_a_timed_step(tmp_path):
    said, calls = [], []
    t0 = time.time()
    brake.pause_log(t0 + 1, t0 + 61, tmp_path)

    def step():
        calls.append(1)
        return 1 if len(calls) == 1 else 0           # the timeout fires during the pause; the re-run passes
    rc = buildguard.rerun_if_paused(step, lambda r: r == 0, said.append, folder=tmp_path, clock=lambda: t0)
    assert rc == 0 and len(calls) == 2 and "paused by the governor" in said[0]


def test_a_failure_without_a_pause_is_a_failure(tmp_path):
    calls = []
    rc = buildguard.rerun_if_paused(lambda: calls.append(1) or 1, lambda r: r == 0, lambda *_: None, folder=tmp_path)
    assert rc == 1 and len(calls) == 1
