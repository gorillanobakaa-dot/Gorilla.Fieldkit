"""fieldkit portable (G11.32): an empty home becomes a home with every hook, skill, rules file and guard, and the
check says so; each missing item is named. Fixture homes only (the real home is never read or written)."""
import json
from pathlib import Path

import pytest

from fieldkit import portable

ROOT = Path(portable.__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    for d in (".claude", ".gemini", ".codex"):                 # the agents "installed" on the stranger's computer
        (h / d).mkdir(parents=True)
    return h


def by_id(rows):
    return {r["id"]: r for r in rows}


def test_every_manifest_item_has_a_check_and_the_source_it_names():
    for it in portable.items():
        assert callable(getattr(portable, it["check"])), it["id"]
        assert it["scope"] in ("home", "machine") and it["installed_by"] and it["updated_by"] and it["template"]
    assert {"claude-hooks", "skills", "agent-rules", "agent-models", "keeper-timer"} <= {i["id"] for i in portable.items()}


def test_an_empty_home_with_agents_fails_each_item_by_name(home):
    rows = by_id(portable.check(home))
    for k in ("claude-hooks", "antigravity-hooks", "agent-rules", "skills", "agent-models"):
        assert not rows[k]["ok"], rows[k]
    assert rows["keeper-timer"]["skipped"]                      # a machine item is never judged in a fixture home
    assert portable.main(["check", "--home", str(home)]) == 3


def test_apply_then_check_and_prove_pass_in_the_same_home(home, capsys):
    assert portable.main(["apply", "--home", str(home), "--profile", "public"]) == 0, capsys.readouterr().out
    rows = by_id(portable.check(home))
    assert all(r["ok"] for r in rows.values()), rows
    settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert {"PreToolUse", "UserPromptSubmit", "Stop", "SessionStart"} <= set(settings["hooks"])
    assert (home / ".claude" / "skills" / "fieldkit-ship" / "SKILL.md").is_file()
    assert portable.main(["prove", "--home", str(home)]) == 0, capsys.readouterr().out


def test_one_removed_hook_is_found_and_apply_puts_it_back_keeping_the_users_own(home):
    portable.apply(home, "public")
    p = home / ".claude" / "settings.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data["hooks"].pop("UserPromptSubmit")
    data["hooks"].setdefault("Notification", []).append({"hooks": [{"type": "command", "command": "echo mine"}]})
    p.write_text(json.dumps(data), encoding="utf-8")
    r = by_id(portable.check(home))["claude-hooks"]
    assert not r["ok"] and "UserPromptSubmit" in r["why"]
    portable.apply(home, "public")
    back = json.loads(p.read_text(encoding="utf-8"))
    assert by_id(portable.check(home))["claude-hooks"]["ok"] and "UserPromptSubmit" in back["hooks"]
    assert back["hooks"]["Notification"][0]["hooks"][0]["command"] == "echo mine"


def test_an_agent_folder_the_rules_make_gets_its_skills_in_the_same_run(home, monkeypatch):
    """An agent on this computer that was never opened has no folder yet: the rules make it after the skills step."""
    ran, makes = [], [".kiro"]

    def run(args, h, **k):
        ran.append(Path(args[0]).name if args[0] != "-m" else args[2])
        if ran[-1] == "rules" and makes:
            (h / makes.pop()).mkdir()
        return type("R", (), {"returncode": 0, "stdout": "ok", "stderr": ""})()
    monkeypatch.setattr(portable, "_run", run)
    portable.apply(home)
    assert ran == ["install_skills.py", "rules", "agent-models", "install_skills.py"]
    ran.clear()
    portable.apply(home)                                        # no new folder: nothing is installed twice
    assert ran == ["install_skills.py", "rules", "agent-models"]


def test_the_check_after_apply_waits_for_a_slow_service_manager(tmp_path, monkeypatch):
    answers, slept = [[{"ok": False}], [{"ok": False}], [{"ok": True}]], []
    monkeypatch.setattr(portable, "check", lambda home, machine=False: answers.pop(0))
    assert portable.settled(tmp_path, True, sleep=slept.append) == [{"ok": True}] and len(slept) == 2
    answers[:] = [[{"ok": False}]] * 3
    assert portable.settled(tmp_path, True, tries=2, sleep=slept.append) == [{"ok": False}] and len(slept) == 3
    answers[:] = [[{"ok": False}]]
    portable.settled(tmp_path, False, sleep=slept.append)
    assert len(slept) == 3, "a home folder answers at once"


def test_prove_is_silent_where_no_hook_is_wired(home):
    rows = by_id(portable.prove(home))
    assert not rows["hooks-run"]["ok"] and "no fieldkit hook" in rows["hooks-run"]["why"]


def test_the_push_guard_is_asked_about_a_clone_also_where_the_program_is_none(home, monkeypatch):
    asked = {}

    def fire(where, event, tool, payload, cmd=None):
        config = Path(payload["cwd"]) / ".git" / "config"
        asked.update(cwd=payload["cwd"], origin=config.read_text(encoding="utf-8"))
        return 0, "deny git-push-by-hand"
    monkeypatch.setattr(portable, "_fire", fire)
    assert portable._push_proof(home)[0]
    assert portable.CLONE_OF in asked["origin"] and not Path(asked["cwd"]).exists(), "the clone goes again"
    monkeypatch.setattr(portable, "_fire", lambda *a, **k: (0, ""))
    assert portable._push_proof(home) == (False, "the guard said nothing")


def test_the_table_names_every_item():
    text = "\n".join(portable.table())
    assert all(it["id"] in text for it in portable.items())


def test_an_update_puts_back_a_missing_skill_and_stays_silent_where_nothing_is_carried(home, monkeypatch):
    import shutil

    from fieldkit.core import sync
    assert sync.portable_row(home) is None                      # a computer that never took the rules is left alone
    portable.apply(home, "public")
    monkeypatch.setattr(sync, "_git", lambda *a, **k: "")       # this checkout is origin/main's
    assert sync.portable_row(home)["verdict"] == "OK"
    shutil.rmtree(home / ".claude" / "skills" / "fieldkit-ship")
    row = sync.portable_row(home)
    assert row["ok"] and row["verdict"] == "WRITTEN" and "skills" in row["why"], row
    assert (home / ".claude" / "skills" / "fieldkit-ship" / "SKILL.md").is_file()


def test_codex_and_opencode_native_hooks_are_checked_and_fitted(home):
    (home / ".config" / "gorilla-opencode").mkdir(parents=True)
    rows = by_id(portable.check(home))
    assert not rows["codex-hooks"]["ok"] and not rows["opencode-hooks"]["ok"]
    portable.apply(home, "public")
    rows = by_id(portable.check(home))
    assert rows["codex-hooks"]["ok"] and rows["opencode-hooks"]["ok"], rows
    assert (home / ".codex" / "hooks.json").is_file()


def test_g17_107_a_silent_hand_typed_guard_is_not_fine(home, monkeypatch):
    monkeypatch.setattr(portable, "_fire", lambda *a, **k: (0, ""))
    rows = by_id(portable.prove(home))
    assert not rows["guard-push-by-hand"]["ok"]
