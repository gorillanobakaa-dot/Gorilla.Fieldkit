"""Heat emergency 2026-12-11: a new job waits while the computer is hot or busy; nothing is dropped; the line is plain.
Fake sensors, so the same tests run on Windows and Linux."""
import json
import time

import pytest

from fieldkit.lifecycle import routing, tasks
from fieldkit.thermal import budget

CFG = {"enabled": True, "defer_above_c": 80, "resume_below_c": 72, "defer_above_load_pct": 70,
       "resume_below_load_pct": 55, "window_s": 60, "sensor_max_age_s": 30}


@pytest.fixture(autouse=True)
def _real_gate(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)       # the gate skips itself inside pytest; these tests drive it
    monkeypatch.delenv("FIELDKIT_HEAT_BUDGET", raising=False)


def _check(tmp_path, temp, load, now=None, **kw):
    return budget.check(CFG, now=now or time.time(), folder=tmp_path, tpfan=lambda: temp, sample=lambda: load, **kw)


def test_cool_and_idle_is_go(tmp_path):
    assert _check(tmp_path, 60, 20)["verdict"] == "GO"


def test_hot_waits_and_says_the_temperature(tmp_path):
    r = _check(tmp_path, 82, 10)
    assert r["verdict"] == "WAIT" and "hot (82 °C)" in r["why"]


def test_a_cool_laptop_at_full_load_is_go(tmp_path):
    assert _check(tmp_path, 58, 95)["verdict"] == "GO"


def test_it_resumes_only_below_the_lower_line(tmp_path):
    now = time.time()
    assert _check(tmp_path, 85, 10, now)["verdict"] == "WAIT"
    assert _check(tmp_path, 76, 10, now + 100)["verdict"] == "WAIT"        # under 80 but over 72: still waiting
    assert _check(tmp_path, 70, 10, now + 200)["verdict"] == "GO"


def test_load_is_the_average_of_the_last_minute_not_one_instant(tmp_path):
    now = time.time()
    for i, v in enumerate((100, 100, 100)):
        _check(tmp_path, None, v, now + i)
    r = _check(tmp_path, None, 0, now + 3)                                    # one idle sample inside a busy minute
    assert r["load_pct"] == 75.0 and r["verdict"] == "WAIT"
    assert _check(tmp_path, None, 0, now + 200)["verdict"] == "GO"         # the old samples aged out


def test_no_sensor_means_load_alone_and_it_says_so(tmp_path):
    r = _check(tmp_path, None, 90)
    assert r["verdict"] == "WAIT" and "load alone decides" in r["note"] and r["temp_c"] is None
    assert _check(tmp_path, None, 10)["verdict"] == "GO"


def test_linux_reader_and_windows_reader_both_feed_the_budget(tmp_path):
    t, src = budget.temperature(30, folder=tmp_path, linux=lambda: 77.0)
    assert (t, src) == (77.0, "the kernel sensor")
    t, src = budget.temperature(30, folder=tmp_path, tpfan=lambda: 66.0)
    assert (t, src) == (66.0, "TPFanControl")


def test_a_fresh_governor_lease_is_the_first_source_and_a_stale_one_is_not(tmp_path):
    (tmp_path / "machine-governor.json").write_text(json.dumps({"pid": 1, "t": time.time(), "temp_c": 74.5}), encoding="utf-8")
    assert budget.temperature(30, folder=tmp_path, tpfan=lambda: 50.0) == (74.5, "the governor")
    (tmp_path / "machine-governor.json").write_text(json.dumps({"pid": 1, "t": time.time() - 600, "temp_c": 99}), encoding="utf-8")
    assert budget.temperature(30, folder=tmp_path, tpfan=lambda: 50.0) == (50.0, "TPFanControl")


def test_the_gate_line_is_one_plain_sentence(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)      # pytest sets it again for the call phase
    monkeypatch.setattr(budget, "config", lambda *a, **k: CFG)
    monkeypatch.setattr(budget, "_folder", lambda: tmp_path)
    line = budget.gate("fix-ci", tpfan=lambda: 82.0, sample=lambda: 10)
    assert line == "Job fix-ci waits: the computer is hot (82 °C). It starts when it cools."
    assert budget.gate("fix-ci", tpfan=lambda: 50.0, sample=lambda: 10) == ""


def test_running_work_waits_for_a_measured_heat_never_for_a_busy_processor(tmp_path, monkeypatch):
    """2026-12-23: no sensor on a CI machine, so a commit's privacy scan waited for the other tests until it was killed."""
    from fieldkit.core import lowprio
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(budget, "config", lambda *a, **k: CFG)
    monkeypatch.setattr(budget, "_folder", lambda: tmp_path)
    gate = lowprio._budget_gate()
    assert budget.gate("a start", tpfan=lambda: None, sample=lambda: 99) != ""        # a START still waits for the load
    assert gate("privacy scan", tpfan=lambda: None, sample=lambda: 99) == ""
    assert "hot (82 °C)" in gate("privacy scan", tpfan=lambda: 82.0, sample=lambda: 5)


def test_a_broken_reader_never_blocks_a_job(tmp_path, monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)      # pytest sets it again for the call phase
    monkeypatch.setattr(budget, "config", lambda *a, **k: CFG)
    monkeypatch.setattr(budget, "_folder", lambda: tmp_path)

    def boom():
        raise RuntimeError("sensor gone")
    assert budget.gate("job", tpfan=boom, sample=boom) == ""


def test_the_owner_can_turn_it_off_and_tests_skip_it(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "config", lambda *a, **k: CFG)
    monkeypatch.setattr(budget, "_folder", lambda: tmp_path)
    monkeypatch.setenv("FIELDKIT_HEAT_BUDGET", "0")
    assert budget.gate("job", tpfan=lambda: 99.0, sample=lambda: 99) == ""
    monkeypatch.delenv("FIELDKIT_HEAT_BUDGET")
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x")
    assert budget.gate("job", tpfan=lambda: 99.0, sample=lambda: 99) == ""
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setattr(budget, "config", lambda *a, **k: {**CFG, "enabled": False})
    assert budget.gate("job", tpfan=lambda: 99.0, sample=lambda: 99) == ""


def test_defaults_are_for_a_normal_laptop_and_owner_overrides_win():
    cfg = budget.config()
    assert cfg["defer_above_c"] == 80 and cfg["defer_above_load_pct"] == 70 and cfg["resume_below_c"] < cfg["defer_above_c"]
    assert budget.config(local={"defer_above_c": 90, "bogus": 1})["defer_above_c"] == 90
    assert "bogus" not in budget.config(local={"bogus": 1})


def test_budget_yaml_is_parsed_once_until_the_file_changes(tmp_path, monkeypatch):
    # G19.43: every gate call used to parse budget.yaml again; five reads now make one parse (before the cache: five)
    import yaml
    parses = []
    real = yaml.safe_load
    monkeypatch.setattr(yaml, "safe_load", lambda s: parses.append(1) or real(s))
    budget._YAML.clear()
    p = tmp_path / "budget.yaml"
    p.write_text("defer_above_c: 80\n", encoding="utf-8")
    for _ in range(5):
        assert budget._read_yaml(p)["defer_above_c"] == 80
    assert len(parses) == 1
    p.write_text("defer_above_c: 900\n", encoding="utf-8")          # a new size: the file changed, so it is parsed again
    assert budget._read_yaml(p)["defer_above_c"] == 900
    assert len(parses) == 2

def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")


def _brief(tmp_path):
    p = tmp_path / "brief.md"
    p.write_text(chr(10).join(["# Alpha bravo Do the job.", "", "Do the job.", "More. Plan G15.4."]), encoding="utf-8")
    return p


def test_task_start_defers_a_job_while_hot_and_keeps_the_brief(tmp_path, monkeypatch):
    _iso(tmp_path, monkeypatch)
    brief = _brief(tmp_path)
    monkeypatch.setattr(budget, "gate", lambda label, **k: f"Job {label} waits: the computer is hot (82 °C). It starts when it cools.")
    with pytest.raises(routing.ModeRefused) as e:
        tasks.start(brief, cwd=tmp_path, launch=lambda a: pytest.fail("launched while hot"), now=1_790_000_000)
    assert "waits: the computer is hot (82 °C)" in str(e.value) and brief.is_file()


def test_task_start_launches_when_the_gate_says_go(tmp_path, monkeypatch):
    _iso(tmp_path, monkeypatch)
    monkeypatch.setattr(budget, "gate", lambda label, **k: "")
    rec = tasks.start(_brief(tmp_path), cwd=tmp_path, launch=lambda a: {"pid": 7, "log": "L"}, now=1_790_000_000,
                      worktree=lambda repo, tid: (None, "none"))
    assert rec["status"] == "started"


def test_the_keeper_says_the_waiting_line_not_no_free_slot():
    from fieldkit.lifecycle import keeper

    class P:
        def start(self, brief, **kw):
            raise routing.ModeRefused("Job x waits: the computer is hot (82 °C). It starts when it cools.")
    ctx = {"retry": [], "now": 0}
    act = keeper._start(P(), "queue_start", "k", "b.md", "queued brief", ctx)
    assert ctx["retry"] == ["k"] and "waits: the computer is hot" in str(act) and "no free slot" not in str(act)
