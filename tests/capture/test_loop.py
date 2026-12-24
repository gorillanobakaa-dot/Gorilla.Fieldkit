"""P18 build loop: emerge switches capture on/off by itself and the end distils into candidates or ledger lines."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from fieldkit.capture import admit, cli, loop, store as st, switch
from fieldkit.lifecycle import jobpid


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "store"))
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text("{}")
    return home


def _no_sched(argv):
    return 1, "absent"


def test_begin_end_switches_on_and_off_and_ledgers_an_empty_run(env):
    tok = loop.begin("emerge x", "emerge:x:1", home=env, py="py")
    assert tok["owner"] and switch.is_on()
    assert switch.read()["owner"] == "emerge:x:1"
    r = loop.end(tok, home=env, run=_no_sched, system="linux")
    assert r["off"] == "capture OFF" and not switch.is_on()
    assert r["distil"]["ledger"], "an empty run must leave a ledger line with a reason"
    line = json.loads((st.capture_dir() / loop.LEDGER).read_text().splitlines()[-1])
    assert "no episode" in line["reason"]


def test_a_switch_someone_else_turned_on_is_left_alone(env):
    switch.turn_on("by hand", 60, home=env, py="py")
    tok = loop.begin("emerge x", "emerge:x:2", home=env, py="py")
    assert not tok["owner"]
    r = loop.end(tok, home=env, run=_no_sched, system="linux")
    assert r["off"].startswith("left alone") and switch.is_on()
    assert switch.read()["lesson"] == "by hand"


def test_manual_lesson_keeps_the_one_week_cap(env):   # owner 2026-11-10 (was 24 h)
    with pytest.raises(ValueError):
        switch.turn_on("x", 7 * 24 * 60 + 1, home=env)


def test_candidate_written_for_an_accepted_recipe(env, tmp_path):
    rec = {"id": "recipe-build", "title": "Recipe: build", "episodes": {"in_group": 3, "replayed_ok": 3},
           "steps": [{"id": "a", "command": "cargo build", "sentence": "build", "check": "exit 0"},
                     {"id": "b", "command": "cargo test", "sentence": "test", "check": "exit 0"}]}
    d = loop.write_candidate(rec, tmp_path / "c")
    from pathlib import Path
    assert (Path(d) / "recipe-build.sh").read_text().count("cargo") == 2
    assert "test:" in (Path(d) / "card.yaml").read_text()
    ns = {"__file__": str(Path(d) / "test_recipe-build.py")}
    exec(compile((Path(d) / "test_recipe-build.py").read_text(), ns["__file__"], "exec"), ns)
    ns["test_script_has_every_step_in_order"]()
    # mutation proof: a script that lost a step fails its own test
    (Path(d) / "recipe-build.sh").write_text("set -euo pipefail\ncargo build\n")
    with pytest.raises(AssertionError):
        ns["test_script_has_every_step_in_order"]()


def test_emerge_runner_calls_the_loop(env, monkeypatch):
    import inspect
    from fieldkit.emerge import runner
    src = inspect.getsource(runner.Emerge.run)
    assert "_capture_begin" in src and "finally" in src and "_capture_end" in src


def test_end_does_not_switch_off_a_switch_taken_over_meanwhile(env):
    tok = loop.begin("emerge x", "emerge:x:3", home=env, py="py")
    switch.turn_on("someone else", 60, home=env, py="py", owner="other")
    r = loop.end(tok, home=env, run=_no_sched, system="linux")
    assert r["off"].startswith("left alone") and switch.is_on() and switch.read()["owner"] == "other"


@pytest.fixture
def left(env, monkeypatch):
    """Capture as a build that was killed leaves it: on, its hooks in, nobody to switch it off."""
    monkeypatch.setattr(switch, "schedule_off", lambda *a: "off")
    monkeypatch.setattr(loop, "_home", lambda home: home or env)
    tok = loop.begin("emerge x", "emerge:x:4242", home=env, py="py")
    assert tok["owner"]
    return lambda: "capture hook" in (env / ".claude" / "settings.json").read_text()


@pytest.mark.parametrize("alive,born_later,stays", [(True, False, True), (False, False, False), (True, True, False)])
def test_a_capture_whose_run_is_gone_is_switched_off(left, monkeypatch, alive, born_later, stays):
    """2026-12-24: a killed build left capture on for 17 hours; every command of every session paid about 10 s for it."""
    monkeypatch.setattr(jobpid, "_pid_alive", lambda pid: alive and pid == 4242)
    monkeypatch.setattr(jobpid, "reused", lambda t: born_later and t["pid"] == 4242 and len(t["at"]) == 19)
    assert left()
    assert loop.release_left() == ("" if stays else "emerge:x:4242")
    assert left() is stays and switch.is_on() is stays
    said = (st.capture_dir() / loop.LEDGER).read_text() if (st.capture_dir() / loop.LEDGER).is_file() else ""
    assert ("not distilled" in said) is not stays


@pytest.mark.parametrize("ask", [lambda: loop.begin("emerge y", "emerge:y:7", py="py"), admit.run_drain,
                                 lambda: cli.main(["scan", "--scheduled"])], ids=["next-run", "drain", "timer"])
def test_everyone_who_meets_a_left_capture_lets_it_go(left, monkeypatch, ask):
    monkeypatch.setattr(jobpid, "_pid_alive", lambda pid: False)
    ask()
    assert switch.read().get("owner") != "emerge:x:4242"


def test_a_capture_whose_time_is_over_takes_its_hooks_away(left):
    """The switch says off by the clock, but its hooks still started one program for every command."""
    later = datetime.now(timezone.utc) + timedelta(days=30)
    assert loop.release_left(now=later, gone=lambda who, since: False) == "emerge:x:4242" and not left()


@pytest.mark.parametrize("on,cleared", [(False, 1), (True, 0)])
def test_the_timer_goes_when_nothing_is_recorded(env, monkeypatch, on, cleared):
    off = []
    monkeypatch.setattr(switch, "schedule_off", lambda *a: off.append(1))
    switch._write({"on": False} if not on else {"on": True, "until": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()})
    cli.main(["scan", "--scheduled"])
    assert len(off) == cleared


def test_a_store_of_its_own_never_touches_the_timers_of_the_computer(env, monkeypatch):
    """2026-12-24: a self-test in a temporary folder switched the real scan timer on."""
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(env))
    monkeypatch.setattr(switch.fkproc, "run", lambda *a, **k: pytest.fail("the real scheduler was asked"))
    said = [switch.schedule_on(), *switch.schedule_off().values(), *switch.schedule_state().values()]
    assert said == ["skipped (FIELDKIT_CAPTURE_DIR)"] * 3


def test_a_capture_set_by_hand_names_no_run_and_stays(env, monkeypatch):
    monkeypatch.setattr(jobpid, "_pid_alive", lambda pid: False)
    switch.turn_on("by hand", 60, home=env, py="py")
    assert loop.release_left(env) == "" and switch.is_on()
