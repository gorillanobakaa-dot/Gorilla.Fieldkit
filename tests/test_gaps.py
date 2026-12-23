"""fieldkit gaps (G11.45): what this computer has that a fresh install would not. Fixture homes only."""
import json

from fieldkit import gaps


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
    h = _home(tmp_path, _hook('"C:/x/gorilla-hook.exe" --stop'))
    assert gaps.scan_hooks(h, gaps.by_design()) == []
    assert gaps.scan_hooks(h, {}) != []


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
    from fieldkit import portable
    assert "hog-timer" in {i["id"] for i in portable.items()}
    assert hasattr(portable, "hog_timer")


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
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None: [g])
    assert gaps.daily(tmp_path / "s", now=1000.0) == [g["id"]]
    assert (tmp_path / "s" / "rows" / f"{g['id']}.md").is_file()
    assert gaps.daily(tmp_path / "s", now=1000.0 + 3600) == []              # too soon
    assert gaps.daily(tmp_path / "s", now=1000.0 + 25 * 3600) == []         # a day later: the row exists, nothing new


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
