"""fieldkit gaps (G11.45): what this computer has that a fresh install would not. Fixture homes only."""
import json
import os
import re

import pytest

from fieldkit import gaps
from fieldkit.gaps import left


def _home(tmp_path, hooks=None, skills=()):
    h = tmp_path / "home"
    (h / ".claude" / "skills").mkdir(parents=True)
    for s in skills:
        (h / ".claude" / "skills" / s).mkdir()
    (h / ".claude" / "settings.json").write_text(json.dumps({"hooks": hooks or {}}), encoding="utf-8")
    return h


def _hook(cmd):
    return {"Stop": [{"hooks": [{"type": "command", "command": cmd}]}]}


def test_an_own_hook_is_a_gap_and_a_shipped_one_is_not(tmp_path):
    h = _home(tmp_path, _hook('"py" -m fieldkit.tokens.rotate --stop-hook'))
    assert gaps.scan_hooks(h, {}) == []
    h = _home(tmp_path / "b", _hook('"py" -m somebody.else --go'))
    g = gaps.scan_hooks(h, {})
    assert len(g) == 1 and g[0]["kind"] == "hook" and g[0]["id"].startswith("G11.45-hook-")


def test_by_design_entry_with_a_reason_silences_the_gap(tmp_path):
    h = _home(tmp_path, _hook('"py" -m somebody.else --stop'))
    assert gaps.scan_hooks(h, {"hook": {"somebody.else": "a program of this person alone"}}) == []
    assert gaps.scan_hooks(h, {}) != []
    fast = _home(tmp_path / "b", _hook('"C:/x/gorilla-hook.exe" --stop'))       # every new computer gets this one
    assert gaps.scan_hooks(fast, {}) == []


def test_every_by_design_entry_has_a_plain_reason():
    for kind, table in gaps.by_design().items():
        for k, why in table.items():
            assert isinstance(why, str) and len(why.split()) >= 4, f"{kind}/{k} needs a plain reason"


def test_a_skill_missing_from_the_repository_is_a_gap_and_a_repo_skill_is_not(tmp_path):
    h = _home(tmp_path, skills=["fieldkit-tools", "my-private-skill"])
    assert [x["key"] for x in gaps.scan_skills(h, {})] == ["my-private-skill"]


def test_the_two_skills_found_by_the_first_scan_ship_in_the_repository():
    assert {"fieldkit-admin-unattended", "fieldkit-fan-control-test"} <= gaps.repo_skill_names()


def test_the_hog_timer_is_a_portable_item_so_its_task_is_not_a_gap():
    from fieldkit.gaps import system
    from fieldkit.hog import install
    assert {install.TASK.lower(), install.UNIT} <= system.task_names()


def test_rows_are_written_once_and_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "rows")
    g = gaps._gap("hook", "claude-Stop-x", "a hook", "fix it")
    assert gaps.rows([g], write=True) == [g]
    f = tmp_path / "rows" / f"{g['id']}.md"
    f.write_text("edited", encoding="utf-8")
    assert gaps.rows([g], write=True) == [] and f.read_text(encoding="utf-8") == "edited"
    assert g["id"] == gaps._gap("hook", "claude-Stop-x", "other words", "x")["id"]          # the same fault is one row


def test_daily_runs_once_a_day_and_writes_untracked_row_files(tmp_path, monkeypatch):
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "none")
    g = gaps._gap("skill", "zzz", "a skill", "ship it")
    looks = []
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None: looks.append(1) or [g])
    assert gaps.daily(tmp_path / "s", now=1000.0) == [g["id"]]
    assert (tmp_path / "s" / "rows" / f"{g['id']}.md").is_file()
    assert gaps.daily(tmp_path / "s", now=1000.0 + 3600) == [] and len(looks) == 1   # too soon: nothing is read
    assert gaps.daily(tmp_path / "s", now=1000.0 + 25 * 3600) == []         # a day later: the row exists, nothing new


DAY = 24 * 3600
NOW = 2_000_000_000.0


def _put(root, name, text, age=2 * DAY):
    f = root / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    os.utime(f, (NOW - age, NOW - age))


@pytest.mark.parametrize("name,text,age,born,found", [
    ("a/x.lock", "4242", 2 * DAY, None, "gone"),
    ("a/x.lock", '{"pid": 4242, "action": "build"}', 2 * DAY, None, "gone"),
    ("a/x.lock", "4242", 2 * DAY, NOW - 9 * DAY, ""),                         # its program runs: however old, it stays
    ("a/x.lock", "4242", 2 * DAY, NOW - DAY, "started later"),                # the number was given to another program
    ("a/x.lock", "4242", DAY - 60, None, ""),                                 # the next taker may still free it by itself
    ("a/x.lock", "no number", 2 * DAY, None, ""),
    ("a/b/c/d/e/x.lock", "4242", 2 * DAY, None, ""),                          # too deep: work folders, not switches
    ("a/switch.json", '{"on": true, "owner": "emerge:x:4242"}', 2 * DAY, None, "gone"),
    ("a/switch.json", '{"on": false, "owner": "emerge:x:4242"}', 2 * DAY, None, ""),
    ("a/switch.json", '{"on": true, "until": "2001-01-01T00:00:00+00:00"}', 2 * DAY, None, "time is over"),
    ("a/switch.json", '{"on": true, "until": "2099-01-01T00:00:00+00:00"}', 2 * DAY, None, ""),
    ("a/b/switch.json", '{"on": true, "owner": "x:4242"}', 2 * DAY, None, ""),
])
def test_what_a_dead_program_left_taken_or_switched_on_is_found(tmp_path, name, text, age, born, found):
    """2026-12-24: a killed build left a recording on for 17 hours and nothing looked."""
    _put(tmp_path, name, text, age)
    got = left.look([tmp_path], NOW, lambda pid: born if pid == 4242 else pytest.fail(f"asked for {pid}"))
    assert [n for n, _ in got] == ([name] if found else []) and found in "".join(w for _, w in got)


def test_a_left_hold_is_a_gap_unless_named_by_design(monkeypatch):
    monkeypatch.setattr(left, "look", lambda: [("a/x.lock", "gone"), ("b/writer.lock", "gone")])
    assert [g["key"] for g in gaps.scan_left({"left_hold": {"writer.lock": "why"}})] == ["a/x.lock"]
    for name in ("scan_local", "scan_tasks", "scan_git_hooks", "_registered"):
        monkeypatch.setattr(gaps, name, lambda bd: [])
    assert "a/x.lock" in [g["key"] for g in gaps.scan(bd={})]


def test_a_fresh_empty_home_has_no_gap_from_hooks_or_skills(tmp_path):
    h = tmp_path / "empty"
    h.mkdir()
    bd = gaps.by_design()
    assert gaps.scan_hooks(h, bd) == [] and gaps.scan_skills(h, bd) == []


def test_main_exit_codes(tmp_path, monkeypatch):
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None, home_only=False: [])
    assert gaps.main(["scan", "--home", str(tmp_path)]) == 0
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None, home_only=False: [gaps._gap("hook", "k", "w", "f")])
    assert gaps.main(["scan", "--home", str(tmp_path)]) == 3


def test_a_bare_speech_hook_is_a_gap_for_every_agent_and_the_calm_hook_is_not(tmp_path):
    from fieldkit.voice import hook as vh
    speak = "powershell (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('done')"
    h = tmp_path / "home"
    for agent, w in vh.data()["wiring"].items():
        p = h / w["dir"] / w["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": speak}]}]}}),
                     encoding="utf-8")
    found = gaps.scan_voice(h)
    assert {g["key"].split("-")[0] for g in found} == set(vh.data()["wiring"])
    assert gaps.scan_hooks(h, gaps.by_design()) == []                       # said once, by scan_voice
    calm = _home(tmp_path / "after", _hook('"py" -P -m fieldkit voice hook --event stop'))
    assert gaps.scan_voice(calm) == [] and gaps.scan_hooks(calm, gaps.by_design()) == []


def test_the_calm_hook_is_a_gap_while_an_installer_does_not_wire_it(tmp_path, monkeypatch):
    calm = _home(tmp_path / "h", _hook('"py" -P -m fieldkit voice hook --event stop'))
    (tmp_path / "install.ps1").write_text("fieldkit voice wire --add", encoding="utf-8")
    (tmp_path / "install.sh").write_text("echo no voice here", encoding="utf-8")
    monkeypatch.setattr(gaps, "ROOT", tmp_path)
    assert len(gaps.scan_hooks(calm, {})) == 1


def test_a_published_row_names_no_home_folder(tmp_path):
    from fieldkit import gaps
    home = tmp_path / "someone"
    for line in [str(home / ".codex" / "AGENTS.md") + ": over",
                 str(home).replace("\\", "/") + "/.kiro/x.md: over"]:
        out = gaps.public_text(line, home=home)
        assert "someone" not in out and out.startswith("~")


def test_rows_write_puts_tilde_for_the_home_folder(tmp_path, monkeypatch):
    from fieldkit import gaps
    home = tmp_path / "someone"
    monkeypatch.setattr(gaps.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "rows")
    g = gaps._gap("rules", "k", str(home / ".gemini" / "GEMINI.md") + " differs", "f")
    gaps.rows([g], write=True)
    text = "".join(f.read_text(encoding="utf-8") for f in (tmp_path / "rows").glob("*.md"))
    assert text and "someone" not in text


def test_an_opencode_plugin_or_native_hook_is_a_gap_and_a_named_one_is_not(tmp_path):
    h = _home(tmp_path)
    d = h / ".gorilla-opencode" / "plugins"
    d.mkdir(parents=True)
    (d / "mine.js").write_text("x", encoding="utf-8")
    (h / ".kiro" / "hooks").mkdir(parents=True)
    (h / ".kiro" / "hooks" / "k.json").write_text("{}", encoding="utf-8")
    assert len(gaps.scan_opencode(h, {})) == 2
    assert gaps.scan_opencode(h, {"plugin": {"mine.js": "why", "k.json": "why"}}) == []
    assert len(gaps.scan(h, {}, home_only=True)) >= 2


def test_the_desktop_apps_trash_folder_is_not_a_skill_gap(tmp_path):
    h = _home(tmp_path, skills=[".trash"])
    assert [x["key"] for x in gaps.scan_skills(h, {})] == [".trash"]
    assert gaps.scan_skills(h, gaps.by_design()) == []


def test_a_by_design_key_matches_a_whole_name_not_a_part_of_one():
    bd = {"skill": {"synced": "why"}}
    assert gaps._ok("skill", "synced", bd)
    assert not gaps._ok("skill", "unsynced-tool", bd)
    assert not gaps._ok("skill", "synced2", bd)


def test_a_keeper_named_task_is_judged_but_the_keeper_timer_is_not_a_gap(monkeypatch):
    monkeypatch.setattr(gaps, "_tasks", lambda: ["Fieldkit keeper", "Fieldkit ZeroKeeper old"])
    out = gaps.scan_tasks({})
    assert len(out) == 1 and "ZeroKeeper" in str(out[0])


def test_a_lesson_only_in_the_agents_notes_is_a_gap(tmp_path, monkeypatch):
    """P76: the check for such notes was built and nothing ran it; three notes had no place in the source."""
    h, mine = _home(tmp_path), tmp_path / "my project"
    monkeypatch.setattr(gaps, "main_checkout", lambda: mine)
    notes = h / ".claude" / "projects" / re.sub("[^A-Za-z0-9]", "-", str(mine)) / "memory"
    assert gaps.scan_memory(h, {}) == []                                  # no notes, or another agent: nothing to say
    notes.mkdir(parents=True)
    (notes / "MEMORY.md").write_text("index", encoding="utf-8")
    (notes / "a.md").write_text("---\nname: brand-new-lesson\n---\n", encoding="utf-8")
    (notes / "b.md").write_text("---\nname: ask-add-to-git\n---\n", encoding="utf-8")        # it has its line
    found = [g for g in gaps.scan(h, {}, home_only=True) if g["kind"] == "memory"]
    assert len(found) == 1 and "brand-new-lesson" in found[0]["what"]
    assert gaps.scan_memory(h, {"memory": {"brand-new-lesson": "a reason"}}) == []


def test_the_rules_follow_when_the_keeper_takes_new_code(tmp_path, monkeypatch):
    from fieldkit.core import sync
    from fieldkit.lifecycle import keeper
    p, went = keeper.Ports(repo=str(tmp_path)), []
    monkeypatch.setattr(keeper, "detached", lambda argv, cwd, **kw: went.append(argv[-1]))
    monkeypatch.setattr(sync, "repos", lambda: [tmp_path])
    for verdict, n in (("OK", 0), ("TAKEN", 1)):
        monkeypatch.setattr(sync, "state", lambda r, fetch, v=verdict: {"repo": str(r), "verdict": v})
        p.checkout_rows()
        assert len(went) == n
    assert "rules_row" in went[0] and "portable_row" in went[0]


def test_a_row_is_written_in_the_checkout_the_caller_stands_in(tmp_path, monkeypatch, capsys):
    """The program on the PATH runs from the installed copy; a job stands in its own worktree."""
    inside = tmp_path / "wt" / "fieldkit" / "gaps"
    inside.mkdir(parents=True)
    (inside / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "installed")
    monkeypatch.setattr(gaps, "scan", lambda *a, **k: [{"id": "G11.45-x", "kind": "memory", "what": "w", "fix": "f"}])
    monkeypatch.chdir(inside)
    assert gaps.main(["rows", "--write"]) == 0
    row = tmp_path / "wt" / "docs" / "plan" / "rows" / "G11.45-x.md"
    assert row.is_file() and not (tmp_path / "installed").exists()
    assert str(row.parent) in capsys.readouterr().out
    monkeypatch.chdir(tmp_path)                               # in no checkout: the program's own
    assert gaps.rows_here() == tmp_path / "installed"


def test_only_the_looks_of_the_waiting_kinds_run_and_only_a_repaired_gap_is_closed(tmp_path):
    """Asked just before a job is paid (2026-12-24: six paid jobs for one repaired gap)."""
    ran = []
    there, gone = gaps._gap("memory", "still-there", "w", "f"), gaps._gap("memory", "repaired", "w", "f")
    other, odd = gaps._gap("rules", "not-asked", "w", "f"), "G11.45-unknownkind-x-123456"
    looks = {"memory": [lambda home, bd: ran.append("memory") or [there]], "rules": [lambda home, bd: ran.append("rules") or []]}
    (tmp_path / "rows").mkdir()
    for i in (there["id"], gone["id"], other["id"], odd):
        (tmp_path / "rows" / f"{i}.md").write_text("x", encoding="utf-8")
    assert gaps.close_repaired(tmp_path, [there["id"], gone["id"], odd], tmp_path, looks) == [gone["id"]]
    assert ran == ["memory"]
    assert {f.stem for f in (tmp_path / "rows").glob("*.md")} == {there["id"], other["id"], odd}
    assert (tmp_path / "closed" / f"{gone['id']}.md").is_file()


def test_every_kind_a_look_can_report_has_its_look():
    import inspect
    import re
    from fieldkit.gaps import system
    kinds = set(re.findall(r'_gap\("([a-z_]+)"', inspect.getsource(gaps) + inspect.getsource(system)))
    assert {k.replace("_", "-") for k in kinds} == set(gaps.LOOKS)


def test_g11_45_a_killed_relay_listener_holds_nothing(tmp_path, monkeypatch):
    from fieldkit.peers import link_relay
    pid = 2_000_000_001
    monkeypatch.setattr(link_relay, "pid_path", lambda: tmp_path / "relay-listen.pid")
    link_relay.pid_path().write_text(str(pid))
    written = link_relay.pid_path().stat().st_mtime
    alive = lambda p: True
    assert link_relay.other_listener(alive, born=lambda p: written + 3600) is None     # the number was given away
    assert link_relay.other_listener(alive, born=lambda p: written - 5) == pid         # the writer still runs
    assert link_relay.other_listener(alive, born=lambda p: None) == pid                # unreadable: not proven gone


def test_g11_45_the_relay_pid_file_is_named_by_design():
    assert gaps._ok("left_hold", "link/relay-listen.pid", gaps.by_design())
