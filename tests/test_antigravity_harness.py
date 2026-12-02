"""Unit tests for the consolidated Antigravity Harness (fieldkit/antigravity/harness.py)."""
from pathlib import Path

import pytest

from fieldkit.lifecycle import antigravity_harness as harness


def _env(caller="caller-1"):
    return {
        "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210",
        "ANTIGRAVITY_CSRF_TOKEN": "tok",
        "ANTIGRAVITY_CONVERSATION_ID": caller,
    }


def test_list_archive_delete_pin_and_caller_guard():
    calls = []

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/ListConversations"):
            return {
                "conversations": [
                    {
                        "id": "conv-a",
                        "annotations": {"title": "Test1", "pinned": True, "archived": False},
                        "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2026-12-02T16:00:00Z"},
                        "metadata": {"projectId": "proj-1"},
                    }
                ]
            }
        return {}

    listed = harness.list_conversations(env=_env(), http_post=fake_post)
    assert listed["count"] == 1
    assert listed["conversations"][0]["title"] == "Test1"

    arch = harness.archive_conversations(["conv-a"], env=_env(), http_post=fake_post)
    assert arch["results"] == [{"id": "conv-a", "action": "archived"}]
    assert any(
        u.endswith("/UpdateConversation") and b["annotations"] == {"archived": True, "pinned": False}
        for u, b in calls
    )

    with pytest.raises(ValueError, match="requires --confirm"):
        harness.delete_conversations(["conv-a"], confirm=False, env=_env(), http_post=fake_post)

    deleted = harness.delete_conversations(["conv-a"], confirm=True, env=_env(), http_post=fake_post)
    assert deleted["results"] == [{"id": "conv-a", "action": "deleted"}]
    assert any(u.endswith("/DeleteConversation") and b == {"conversationId": "conv-a"} for u, b in calls)

    pinned = harness.pin_conversations(["conv-a"], unpin=True, env=_env(), http_post=fake_post)
    assert pinned["results"] == [{"id": "conv-a", "pinned": False}]

    with pytest.raises(ValueError, match="refusing to modify the active caller"):
        harness.archive_conversations(["caller-1"], env=_env("caller-1"), http_post=fake_post)
    with pytest.raises(ValueError, match="refusing to modify the active caller"):
        harness.delete_conversations(["caller-1"], confirm=True, env=_env("caller-1"), http_post=fake_post)


def test_audit_bloat_and_user_skills_park_unpark(tmp_path):
    home = tmp_path / "home"
    sdir = home / ".gemini" / "skills" / "my-extra-skill"
    sdir.mkdir(parents=True)
    (sdir / "SKILL.md").write_text("# skill\n", encoding="utf-8")
    cfg = home / ".gemini" / "config"
    cfg.mkdir(parents=True)
    (cfg / "mcp_config.json").write_text('{"mcpServers": {"demo": {}}}', encoding="utf-8")

    def fake_ls(url, body, csrf):
        return {
            "plugins": [
                {"name": "swarm", "path": "/cfg/plugins/swarm", "disabled": False, "isGlobal": True, "skills": [{}], "mcpServers": [{}]},
                {"name": "genomics", "path": "/cfg/plugins/genomics", "disabled": True, "isGlobal": True, "skills": [{}]},
            ]
        }

    res = harness.audit_bloat(economy=True, env=_env(), home_dir=home, ls_post=fake_ls)
    assert res["ls_checked"] is True
    assert len(res["plugins_enabled"]) == 1
    assert res["plugins_enabled"][0]["toggle_link"] == "[swarm](customization://swarm)"
    assert res["plugins_disabled_count"] == 1
    assert res["mcp_servers"] == ["demo"]
    assert len(res["findings"]) == 2

    parked = harness.manage_user_skills("park", names=["my-extra-skill"], home_dir=home)
    assert len(parked["moved"]) == 1
    assert not sdir.exists()
    assert (home / ".gemini" / ".parked-skills" / "my-extra-skill" / "SKILL.md").is_file()

    listed = harness.manage_user_skills("list", home_dir=home)
    assert listed["active"] == [] and listed["parked"] == ["my-extra-skill"]

    unparked = harness.manage_user_skills("unpark", names=["my-extra-skill"], home_dir=home)
    assert len(unparked["moved"]) == 1
    assert (sdir / "SKILL.md").is_file()


def test_export_delegates_to_session_review_with_default_antigravity_source(monkeypatch):
    seen = {}

    def fake_sr_main(argv):
        seen["argv"] = list(argv)
        return 0

    from fieldkit import session_review
    monkeypatch.setattr(session_review, "main", fake_sr_main)

    assert harness.run_export(["find", "tidy"]) == 0
    assert seen["argv"] == ["find", "tidy", "--source", "antigravity"]

    assert harness.run_export(["abc123", "--out", "out.md"]) == 0
    assert seen["argv"] == ["export", "abc123", "--out", "out.md", "--source", "antigravity"]
