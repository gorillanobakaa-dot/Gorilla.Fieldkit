"""A new computer gets every watcher, timer, menu, hook and ready program (owner, 2 January 2027): the switch for them,
the way out again, and the look that stops a release when this computer has something a new user would not get.
Nothing here writes a timer or the real home folder; one test makes a registry key of its own and takes it out again."""
import json
import os
import sys

import pytest

from fieldkit import gaps, portable
from fieldkit.gaps import system
from fieldkit.portable import machine, unhook

ITEMS = [{"id": n, "what": n, "scope": "machine", "systems": ["win32", "linux", "darwin"], "check": "fake",
          "turn_on": ["on", n], "turn_off": ["off", n]} for n in ("one", "two")]


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Two items on a computer of their own. -> the set of what is switched on"""
    on = set()

    def command(words, home):
        (on.add if words[0] == "on" else on.discard)(words[1])
        return 0, "done"
    monkeypatch.setattr(machine, "command", command)
    monkeypatch.setitem(machine.CHECK, "fake", lambda it, home: machine.row(it, it["id"] in on, ""))
    monkeypatch.setattr(machine, "mark_file", lambda: tmp_path / "portable.json")
    return on


def test_what_a_person_took_out_stays_out_and_an_update_brings_only_what_is_new(fake):
    assert machine.mark() == {}
    machine.apply(ITEMS[:1])
    assert fake == {"one"} and machine.mark() == {"offered": ["one"], "removed": []}
    fake.clear()                                                     # switched off by hand, in the system's own settings
    assert [d[0] for d in machine.apply(ITEMS, only_new=True)] == ["two"] and fake == {"two"}
    machine.remove(ITEMS, names=["two"])
    machine.apply(ITEMS)
    assert fake == {"one"}, "taken out by name: it does not come back by itself"
    machine.apply(ITEMS, names=["two"])
    assert fake == {"one", "two"} and machine.mark()["removed"] == []
    machine.remove(ITEMS)
    assert fake == set() and machine.mark() == {}, "after an uninstall a new install asks again"


def test_an_update_sets_up_nothing_on_a_computer_that_was_never_asked(fake, monkeypatch):
    monkeypatch.setattr(portable, "machine_items", lambda: ITEMS)
    done, hint = portable.news()
    assert done == [] and "portable apply --machine" in hint and fake == set()
    machine.remember(["one"])
    assert portable.news()[0] == ["two"] and fake == {"two"}


def test_an_item_for_another_system_or_program_is_neither_missed_nor_set_up(tmp_path):
    it = {"systems": ["win32"]}
    assert "not for this system" in machine.not_here(it, tmp_path, "linux") and machine.not_here(it, tmp_path, "win32") == ""
    it["needs"] = "claude"
    assert machine.not_here(it, tmp_path, "win32")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    assert machine.not_here(it, tmp_path, "win32") == ""


def test_the_programs_rest_before_the_folder_moves_and_the_timers_stay(monkeypatch):
    from fieldkit.zero import schedule
    ran = []
    monkeypatch.setattr(schedule, "scheduled", lambda job=None, **k: (job["unit"] == "fieldkit-hog", ""))
    monkeypatch.setattr(schedule, "apply", lambda *a, **k: pytest.fail("no timer is changed"))
    monkeypatch.setattr(machine.fkproc, "run", lambda argv, **k: ran.append(argv))
    monkeypatch.setattr(machine, "stop_ours", lambda: ["the heat guard"])
    ended = machine.rest([{"timer": "fieldkit.hog.install:JOB"}, {"timer": "fieldkit.watchdog.install:JOB"}])
    assert ended == [machine.job_of({"timer": "fieldkit.hog.install:JOB"})["task"], "the heat guard"]
    assert len(ran) == (0 if sys.platform == "darwin" else 1)


def test_a_program_that_is_not_ours_is_never_ended(monkeypatch):
    import psutil

    class Other:
        def __init__(self, pid):
            pass

        def cmdline(self):
            return ["notepad", "a letter.txt"]

        def terminate(self):
            pytest.fail("ended a program of the person")
    monkeypatch.setattr(psutil, "Process", Other)
    assert machine._end(4242) is False


def test_our_hooks_leave_and_the_persons_settings_stay_as_they_were():
    mine = {"model": "x", "empty": [], "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
    ours = [{"type": "command", "command": '"py" -m fieldkit.tokens.rotate --stop-hook'},
            {"type": "command", "command": "C:/x/gorilla-hook.exe", "args": ["--stop"]},
            {"type": "command", "command": "py", "args": ["C:/f/fieldkit/hookd/client.py", "room"]}]
    both = json.loads(json.dumps(mine))
    both["hooks"]["Stop"][0]["hooks"] += ours
    both["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": ours[:1]}]
    assert unhook.without(both) == mine and unhook.without(mine) == mine


def test_a_settings_file_that_cannot_be_read_is_named_and_left_alone(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    f.write_text("{ not json", encoding="utf-8")
    monkeypatch.setattr(unhook, "files", lambda home, env=None: [f])
    ((name, why),) = unhook.run(tmp_path)
    assert name == str(f) and "not read" in why and f.read_text(encoding="utf-8") == "{ not json"


# ---------------------------------------------------------------- what this computer has and a new one would not get
def test_the_name_of_the_persons_own_folder_does_not_make_a_program_ours(monkeypatch, tmp_path):
    monkeypatch.setattr(system.Path, "home", lambda: tmp_path / "gorilla-fan")
    assert not system.ours("Teams", str(tmp_path / "gorilla-fan" / "Teams.exe"))
    assert system.ours("Journal", str(tmp_path / "gorilla-fan" / "Fieldkit" / "journal.cmd"))


def test_a_starter_a_menu_and_a_program_that_only_this_computer_has_are_named(monkeypatch):
    monkeypatch.setattr(system, "starters", lambda: [("Gorilla Watchdog", "x"), ("Teams", "t.exe"), ("Gorilla Known", "x")])
    monkeypatch.setattr(system, "menu_entries", lambda: [("GorillaNew", "x"), ("Fieldkit.TakeOwnership", "x"), ("Other", "y")])
    monkeypatch.setattr(system, "own_programs", lambda: ["gorilla-new.exe", "gorilla-size.exe", "fieldkit.exe"])
    found = gaps._registered({"startup": {"Gorilla Known": "a program of its own, with its own download"}})
    assert [(g["kind"], g["key"]) for g in found] == [
        ("startup", "Gorilla Watchdog"), ("menu", "GorillaNew"), ("program", "gorilla-new.exe")]


def test_a_program_on_the_path_is_found_and_a_text_file_is_not(tmp_path):
    for name in ("gorilla-x.exe", "gorilla-x.txt", "other.exe"):
        (tmp_path / name).write_text("", encoding="utf-8")
        (tmp_path / name).chmod(0o644 if name.endswith("txt") else 0o755)
    assert system.own_programs(str(tmp_path)) == ["gorilla-x.exe"]


def test_a_release_stops_for_what_a_new_user_misses_and_not_for_a_fault_of_this_computer(monkeypatch):
    lost = {"kind": "program", "what": "the program `x` is here"}
    assert system.release_row([lost])[0] is False and "`x`" in system.release_row([lost])[1]
    assert system.release_row([{"kind": "left-hold", "what": "a lock"}])[0] is True
    from fieldkit.method import tagguard
    monkeypatch.setattr(system, "release_row", lambda found=None: (False, "asked"))
    monkeypatch.setattr(tagguard, "_show", lambda repo, commit, path: "items: []")
    assert tagguard.new_user_row("r", "c") == (False, "asked")
    monkeypatch.setattr(tagguard, "_show", lambda repo, commit, path: "")
    assert tagguard.new_user_row("r", "c") is None, "another project has no such list"


def test_a_timer_goes_also_when_its_system_does_not_answer(monkeypatch, tmp_path):
    """The removal of the Linux package asked systemd of the wrong person, heard "not installed" and left every timer."""
    from fieldkit.zero import schedule
    unit = tmp_path / "fieldkit-x.timer"
    unit.write_text("", encoding="utf-8")
    monkeypatch.setattr(machine, "job_of", lambda item: {})
    monkeypatch.setattr(machine, "_end_round", lambda job: None)
    monkeypatch.setattr(schedule, "scheduled", lambda job=None: (False, "no answer"))
    monkeypatch.setattr(schedule, "remove_plan", lambda job=None: [("rm", unit)])
    assert machine._timer_off({}) == (0, "timer removed") and not unit.exists()
    assert machine._timer_off({}) == (0, "was not there")


def test_an_update_keeps_what_a_tool_wrote_down_to_undo_a_change():
    from fieldkit.core import relupdate
    way_back = "toolbox/windows-11-tweaks/modules/10-text-input-guard/backups"
    assert relupdate._kept(way_back, ()) and relupdate._kept(f"{way_back}/state_1.json", ())
    assert not relupdate._kept("toolbox/windows-11-tweaks/modules/10-text-input-guard/Restore.ps1", ())
    assert not relupdate._kept("fieldkit/backups/x.py", ())


def test_every_kind_of_gap_a_new_user_would_feel_is_asked_before_a_release():
    assert set(system.NEW_USER) <= {k.replace("-", "_") for k in gaps.LOOKS} | {"plugin"}


@pytest.mark.skipif(sys.platform != "win32", reason="the right-click menu of Windows")
def test_a_menu_entry_whose_program_is_gone_is_missing(monkeypatch, tmp_path):
    cmd = tmp_path / "Fix-blurry-icons.cmd"
    monkeypatch.setattr(system, "entry_runs", lambda key: f'cmd /c "{cmd}"')
    it = {"id": "x", "scope": "machine"}
    assert machine.icons_menu(it, tmp_path)["ok"] is False
    cmd.write_text("", encoding="utf-8")
    assert machine.icons_menu(it, tmp_path)["ok"] is True


@pytest.mark.skipif(sys.platform != "win32", reason="the registry of Windows")
def test_an_entry_with_an_expandable_text_is_read():
    import winreg
    key = rf"Software\Fieldkit-test-{os.getpid()}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + r"\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_EXPAND_SZ, r"%SystemRoot%\x.cmd")
    try:
        assert system.entry_runs(key) == r"%SystemRoot%\x.cmd"
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + r"\command")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def test_the_voice_is_found_in_a_hook_stored_as_a_program_and_its_words(tmp_path):
    from fieldkit.voice import hook
    w = hook.data()["wiring"]["claude"]
    f = hook.agent_home(w, {}, tmp_path) / w["file"]
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "py", "args": ["-m", "fieldkit", "voice", "hook", "--event", "stop"]}]}]}}), encoding="utf-8")
    assert hook.hooked("claude", None, {}, tmp_path)
    f.write_text("{}", encoding="utf-8")
    assert not hook.hooked("claude", None, {}, tmp_path)


def test_the_ready_hook_program_is_taken_only_when_it_knows_every_hook(tmp_path, monkeypatch, capsys):
    from fieldkit.desk import readybin
    from fieldkit.hookd import switch
    took = []
    monkeypatch.setattr(switch, "apply", lambda *a: took.append(a) or 3)
    for program, knows, rc in ((None, True, 3), (tmp_path / "gorilla-hook", False, 3), (tmp_path / "gorilla-hook", True, 0)):
        monkeypatch.setattr(readybin, "program", lambda name, p=program: p)
        monkeypatch.setattr(switch, "knows", lambda b, k=knows: k)
        assert switch.ready(tmp_path / "settings.json") == rc
    assert len(took) == 1 and "nothing changed" in capsys.readouterr().out


def test_taking_the_two_programs_out_leaves_a_program_of_the_same_name_alone(tmp_path, monkeypatch):
    from fieldkit.desk import size_install
    bindir, payload = tmp_path / "bin", tmp_path / "ours"
    for d in (bindir, payload):
        d.mkdir()
    (payload / "gorilla-size").write_text("", encoding="utf-8")
    (bindir / "gorilla-size").write_text("somebody else's", encoding="utf-8")
    monkeypatch.setattr(size_install, "places", lambda: (bindir, payload, ""))
    monkeypatch.setattr(size_install, "_forget_windows", lambda d: None)
    assert size_install.remove() == [str(payload / "gorilla-size")] and (bindir / "gorilla-size").is_file()


@pytest.mark.parametrize("kit", ["linkcheck", "wintrace"])
def test_a_kit_finds_the_administrator_helper_that_ships(kit, tmp_path, monkeypatch):
    import importlib.util
    f = portable.ROOT / "kits" / kit / f"{kit}.py"
    spec = importlib.util.spec_from_file_location(f"kit_{kit}", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    last = mod.elevate_candidates()[-1] if kit == "wintrace" else None
    if kit == "linkcheck":
        monkeypatch.setattr(mod, "ROOT", tmp_path)                   # a new computer: nothing of the owner's own
        assert mod._paths()[0] == tmp_path / "fieldkit" / "kits" / "elevate.py"
    else:
        assert last == portable.ROOT / "fieldkit" / "kits" / "elevate.py" and last.is_file()
