"""Crash 2026-10-27 ~17:10: the surface ceiling was printed and never applied, turbo stayed on, nothing braked outside
the guard. fieldkit/thermal/brake.py, watch.py, the Governor's ceiling/persistent mode and the guard. Fake sensors,
fake caps, fake boost and a tmp state folder only: the real power plan is never touched."""
import os
import time
import types

import pytest

from fieldkit.buildh import buildrun
from fieldkit.thermal import brake, buildguard, governor, sensors, watch

pytestmark = pytest.mark.real_build_guard


class Boost:
    def __init__(self, mode=2):
        self.mode, self.writes = mode, []

    def read(self):
        return self.mode

    def write(self, m):
        self.mode = m
        self.writes.append(m)
        return True


@pytest.fixture
def fake(tmp_path, monkeypatch):
    b, caps = Boost(), []
    monkeypatch.setattr(brake, "_dir", lambda: tmp_path)
    (tmp_path / "fan").mkdir()
    monkeypatch.setattr(brake, "fan_flag_path", lambda: tmp_path / "fan" / "guard-hold.txt")
    monkeypatch.setattr(brake, "boost_read", b.read)
    monkeypatch.setattr(brake, "boost_set", b.write)
    monkeypatch.setattr(governor, "set_cap", caps.append)
    monkeypatch.setattr(governor, "read_cap", lambda: 100)
    monkeypatch.setattr(sensors, "perf_percent", lambda: 90.0)
    return types.SimpleNamespace(boost=b, caps=caps, dir=tmp_path)


def _sync(gov, temps):
    """Drive a governor inline through `temps` on a fake clock; it stops after the last reading."""
    it, clock, out = iter(temps), [0.0], [False]

    def sensor():
        v = next(it, None)
        out[0] = v is None
        return v
    gov.sensor, gov._clock = sensor, lambda: clock[0]
    gov._sleep = lambda s: clock.__setitem__(0, clock[0] + s)
    gov._halt = type("H", (), {"is_set": lambda self: out[0], "wait": lambda self, s: None})()
    gov.run()


def test_a_live_ceiling_lowers_the_cap_and_lets_it_climb_back(fake):
    gov = governor.Governor(None, target_c=67, set_cap=fake.caps.append, read_cap=lambda: 100,
                            on_event=lambda e: None, perf=lambda: 10.0)
    gov.ceiling = lambda: 80 if gov.samples <= 1 else 100        # a job holds, then ends
    _sync(gov, [50.0] * 40)
    assert fake.caps[0] == 80                                     # held at once, before any heat
    assert max(fake.caps) > 80 and fake.caps[-1] == 100           # climbed back, restored on stop


def test_the_machine_governor_never_exits_past_the_kill_line(fake):
    killed, events = [], []
    gov = governor.Governor(None, target_c=67, kill=killed.append, persistent=True, set_cap=fake.caps.append,
                            read_cap=lambda: 100, on_event=events.append, perf=lambda: 90.0, dead_check=False)
    _sync(gov, [96.0, 96.0, 50.0, 50.0])
    assert not killed and governor.FLOOR in fake.caps
    assert sum("HOLD" in e for e in events) == 1                  # said once, not every 3 s
    assert gov.samples == 5 and gov.verdict is None               # kept watching; cleared once cool


def test_a_hold_never_touches_turbo_or_the_fan_flag(fake):
    """2026-10-28: the guard's power-plan and fan levers are out (439/408 powercfg resets a day, three cutoffs)."""
    alive = {111, 222}
    with brake.hold("a", say=lambda m: None, pid=111, alive=lambda p: p in alive):
        with brake.hold("b", say=lambda m: None, pid=222, alive=lambda p: p in alive):
            assert len(list((fake.dir / "holds").glob("*.json"))) == 2
        assert not (fake.dir / "fan" / "guard-hold.txt").exists()
    assert fake.boost.writes == [] and not (fake.dir / "boost-original.json").exists()


def test_a_crashed_guard_leaves_turbo_off_and_the_next_run_restores_it(fake):
    (fake.dir / "holds").mkdir()
    (fake.dir / "holds" / "999.json").write_text('{"pid": 999}', encoding="utf-8")
    (fake.dir / "boost-original.json").write_text('{"original": 2}', encoding="utf-8")
    fake.boost.mode = 0
    (fake.dir / "fan" / "guard-hold.txt").write_text("999 crashed", encoding="ascii")
    assert brake.restore_stale_boost(alive=lambda p: False, say=lambda m: None) == 2
    assert fake.boost.mode == 2 and not list((fake.dir / "holds").glob("*.json"))
    assert not (fake.dir / "fan" / "guard-hold.txt").exists()


def _guard(monkeypatch, surface=True):
    monkeypatch.setattr(buildguard, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(buildrun, "thermal_sensor", lambda say, **k: ("ec", lambda: 50.0, surface))
    said = []
    return said, buildguard._fan_and_governor(said.append, "t", None, False, None, None)


def test_the_guard_only_watches(fake, monkeypatch):
    said, cm = _guard(monkeypatch)
    with cm:
        time.sleep(0.2)
        assert list((fake.dir / "holds").glob("*.json"))
    assert fake.caps == [] and fake.boost.writes == [] and any("watch only" in s for s in said)


def test_watch_forever_writes_no_cap_and_is_one_per_computer(fake, monkeypatch):
    (fake.dir / "holds").mkdir()
    (fake.dir / "holds" / f"{os.getpid()}.json").write_text(f'{{"pid": {os.getpid()}}}', encoding="utf-8")
    said = []
    rc = watch.forever(target=67, say=said.append, sensor=(lambda: 50.0, True), ticks=20,
                       sleep=lambda s: time.sleep(0.02), folder=fake.dir)
    assert rc == 0 and fake.caps == []
    assert not (fake.dir / "machine-governor.json").exists()                 # lease cleared on stop
    brake.lease_write(fake.dir)
    assert watch.forever(target=67, say=said.append, sensor=(lambda: 50.0, True), ticks=1, folder=fake.dir) == 0
    assert "already runs" in said[-1]


def test_a_stale_cap_marker_at_the_current_cap_writes_nothing(tmp_path, monkeypatch):
    from fieldkit.thermal import governor
    m = tmp_path / "cap-original.json"
    monkeypatch.setattr(governor, "_marker", lambda: m)
    writes = []
    monkeypatch.setattr(governor, "set_cap", lambda pct: writes.append(pct))
    monkeypatch.setattr(governor, "read_cap", lambda: 100)
    m.write_text('{"original": 100}', encoding="utf-8")
    said = []
    assert governor.restore_stale_cap(said.append) is None and writes == [] and not m.exists()
    assert "nothing written" in said[0]
    monkeypatch.setattr(governor, "read_cap", lambda: 40)
    m.write_text('{"original": 100}', encoding="utf-8")
    assert governor.restore_stale_cap(said.append) == 100 and writes == [100] and not m.exists()


def test_a_powershell_reader_that_hangs_is_a_missing_reading_not_a_dead_governor(monkeypatch):
    """2026-11-02 13:2x: Get-Counter timed out after 60 s, TimeoutExpired killed the governor thread mid-job."""
    import subprocess
    from fieldkit.thermal import sensors
    monkeypatch.setattr(sensors.sys, "platform", "win32")

    def hang(cmd, timeout):
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(sensors, "_run_ps", hang)
    assert sensors.msacpi() is None


def test_the_counter_readers_never_start_a_process(monkeypatch):
    """2026-11-22: `thermal watch --forever` started two PowerShells (two console hosts) every ~6 s. The counters now
    come from pdh.dll in-process; a failed read is a missing reading, never a PowerShell fallback."""
    import subprocess
    from fieldkit.thermal import pdh, sensors
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("a counter read started a process"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("a counter read started a process"))
    monkeypatch.setattr(pdh, "values", lambda *a, **k: None)
    assert sensors.perf_percent() is None and sensors.thermalzone() is None
    assert sensors.thermalzone(read=lambda p: [326.0, 300.0]) == 52.85
    assert sensors.perf_percent(read=lambda p, rate: [99.5]) == 99.5


def test_pdh_is_absent_off_windows(monkeypatch):
    from fieldkit.thermal import pdh
    monkeypatch.setattr(pdh.sys, "platform", "linux")
    assert pdh.values("\\Processor(_Total)\\% Processor Time") is None


def test_the_sensor_proof_for_the_always_on_governor_never_runs_powercfg(tmp_path, monkeypatch):
    """Row 67 (2026-11-03): `thermal watch --forever` ran PROCTHROTTLEMAX 60 / 100 and /setactive through the sensor proof."""
    from pathlib import Path
    from fieldkit.thermal import governor, sensors
    monkeypatch.delenv("FIELDKIT_THERMAL_PROOF", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr(buildrun, "cool_down", lambda say, **k: 40.0)
    monkeypatch.setattr(buildrun, "wait_for_idle", lambda say: 0)
    monkeypatch.setattr(sensors, "PROVIDERS", [("die", lambda: 50.0)])
    monkeypatch.setattr(sensors, "best", lambda **k: ("die", lambda: 50.0, "under load [die sensor]"))
    calls = []
    monkeypatch.setattr(governor, "_powercfg", lambda *a: calls.append(a) or (0, "0x00000064"))
    monkeypatch.setattr(governor, "set_cap", lambda pct: calls.append(("set_cap", pct)))
    monkeypatch.setattr(governor, "restore_stale_cap", lambda say: calls.append(("restore",)))
    monkeypatch.setattr(governor, "read_cap", lambda: 100)
    buildrun.thermal_sensor(lambda m: None, plan_cap=False)
    assert calls == []
    (tmp_path / "home" / ".fieldkit" / "thermal-proof.json").unlink()
    buildrun.thermal_sensor(lambda m: None)                                   # the explicit proof may still cap
    assert calls


def test_every_caller_inside_the_governor_passes_plan_cap_false():
    import inspect
    for mod in (watch, buildguard):
        assert "thermal_sensor(say, plan_cap=False)" in inspect.getsource(mod)


def test_linux_boost_reads_intel_pstate_and_cpufreq(tmp_path):
    from fieldkit.thermal import brake
    assert brake._linux_boost(str(tmp_path)) is None
    (tmp_path / "cpufreq").mkdir()
    (tmp_path / "cpufreq" / "boost").write_text("1\n")
    assert brake._linux_boost(str(tmp_path)) == 1
    (tmp_path / "intel_pstate").mkdir()
    (tmp_path / "intel_pstate" / "no_turbo").write_text("1\n")
    assert brake._linux_boost(str(tmp_path)) == 0          # no_turbo=1 means turbo OFF, and it wins
    (tmp_path / "intel_pstate" / "no_turbo").write_text("0\n")
    assert brake._linux_boost(str(tmp_path)) == 1


def test_the_always_on_watch_path_has_no_powershell_counter_reader():
    """Static guard (2026-11-22): the counter readers and the watch loop never shell out to Get-Counter again."""
    import ast
    import inspect
    import textwrap
    from fieldkit.thermal import pdh, sensors

    def code(obj):                                              # the source without its docstrings
        tree = ast.parse(textwrap.dedent(inspect.getsource(obj)))
        for n in ast.walk(tree):
            body = getattr(n, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                    and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
                body[0] = ast.Pass()
        return ast.unparse(tree).lower()
    for fn in (sensors.thermalzone, sensors.perf_percent, pdh.values):
        assert not any(w in code(fn) for w in ("_run_ps", "subprocess", "powershell", "get-counter")), fn.__name__
    assert not any(w in code(watch) for w in ("_run_ps", "get-counter"))
