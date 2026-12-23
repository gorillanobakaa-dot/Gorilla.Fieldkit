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


def test_delete_with_backup_exports_before_deleting_and_fails_closed(tmp_path):
    order = []

    def fake_export(cid, out_path):
        order.append(("export", cid, str(out_path)))
        out_path.write_text("# exported\n", encoding="utf-8")
        return 0

    def fake_post(url, body, csrf, timeout=15.0):
        order.append(("post", url, body))
        return {}

    res = harness.delete_conversations(
        ["conv-1"],
        confirm=True,
        backup=True,
        backup_dir=tmp_path / "backups",
        env=_env(),
        http_post=fake_post,
        exporter=fake_export,
        now=1700000000.0,
    )
    assert res["ok"] is True
    assert order[0][0] == "export"
    assert order[0][1] == "conv-1"
    assert order[1][0] == "post"
    assert order[1][1].endswith("/DeleteConversation")
    assert Path(res["backups"]["conv-1"]).is_file()

    # Fail-closed: export failure aborts DeleteConversation
    deleted_calls = []

    def bad_export(cid, out_path):
        return 1

    def track_post(url, body, csrf, timeout=15.0):
        deleted_calls.append((url, body))
        return {}

    with pytest.raises(RuntimeError, match="backup export failed"):
        harness.delete_conversations(
            ["conv-2"],
            confirm=True,
            backup=True,
            backup_dir=tmp_path / "backups",
            env=_env(),
            http_post=track_post,
            exporter=bad_export,
        )
    assert deleted_calls == []


def test_dispatch_validates_quota_and_delegates_to_task_and_peer(tmp_path, monkeypatch):
    brief = tmp_path / "brief.md"
    brief.write_text("# Dispatch this test job\nPLAN ITEM: G12.6\n", encoding="utf-8")

    from fieldkit.autopilot import hardlines

    monkeypatch.setattr(hardlines, "STOP_FILE", tmp_path / "NO_STOP")

    class FakeModelsOK:
        @staticmethod
        def agent_availability(agent, probe=True):
            return True, "available"

        @staticmethod
        def validate_agent_choice(**kw):
            return {
                "ok": True,
                "agent": kw["agent"],
                "model": kw["model"],
                "thinking": kw["thinking"],
                "why": "allowed",
            }

    seen = []

    def fake_task_start(bp, **kw):
        seen.append((bp, kw))
        return {"id": "T-20261202-001", "status": "started", "on": kw.get("on") or "here", "how": "autopilot runbook"}

    dry = harness.dispatch_task(
        str(brief),
        agent="codex",
        model="gpt-5.6-luna",
        thinking="medium",
        dry_run=True,
        models_mod=FakeModelsOK,
        task_starter=fake_task_start,
    )
    assert dry["ok"] is True and dry["dry_run"] is True and seen == []

    res = harness.dispatch_task(
        str(brief),
        agent="codex",
        model="gpt-5.6-luna",
        thinking="medium",
        on="vaio",
        models_mod=FakeModelsOK,
        task_starter=fake_task_start,
    )
    assert res["ok"] is True and res["id"] == "T-20261202-001"
    assert seen[0][1]["agent"] == "codex" and seen[0][1]["on"] == "vaio"

    # Fail-closed when quota-blocked
    class FakeModelsBlocked:
        @staticmethod
        def agent_availability(agent, probe=True):
            return False, "agent claude is blocked until 2026-12-03 00:00 (quota limit)"

    with pytest.raises(ValueError, match="REFUSED: agent claude is blocked"):
        harness.dispatch_task(
            str(brief),
            agent="claude",
            model="sonnet",
            thinking="medium",
            models_mod=FakeModelsBlocked,
            task_starter=fake_task_start,
        )

    # Unsupported agent is refused
    with pytest.raises(ValueError, match="unsupported dispatch agent"):
        harness.dispatch_task(str(brief), agent="unknown-bot", models_mod=FakeModelsOK)

    # Dispatching to agy on CLI surface forwards effort, cwd, and /goal via open_side_sessions
    side_calls = []

    def fake_side_opener(titles, **kw):
        side_calls.append((titles, kw))
        return {
            "ok": True,
            "surface": kw.get("surface", "cli"),
            "mode": "side",
            "model": kw.get("model"),
            "effort": kw.get("effort"),
            "sessions": [{"id": "agy-cli-55", "title": titles[0]}],
            "retired": [],
        }

    agy_res = harness.dispatch_task(
        str(brief),
        agent="agy",
        model="gemini-4-neon-medium",
        thinking="high",
        surface="cli",
        cwd=str(tmp_path),
        models_mod=FakeModelsOK,
        side_opener=fake_side_opener,
    )
    assert agy_res["ok"] is True and agy_res["how"] == "antigravity cli side-session"
    assert side_calls[0][1]["effort"] == "high"
    assert side_calls[0][1]["surface"] == "cli"
    assert side_calls[0][1]["cwd"] == str(tmp_path)


def test_sweep_classifies_archives_and_revives_idle_sessions():
    calls = []
    now_ts = 1764691200.0  # 2025-12-02T16:00:00Z

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/ListConversations"):
            return {
                "conversations": [
                    {
                        "id": "caller-1",
                        "annotations": {"title": "Active Caller", "pinned": True, "archived": False},
                        "state": {"runState": "RUN_STATE_RUNNING", "updateTime": "2025-12-02T15:59:00Z"},
                        "metadata": {"projectId": "proj-1"},
                    },
                    {
                        "id": "conv-rot",
                        "annotations": {"title": "Heavy Monster", "pinned": False, "archived": False},
                        "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:50:00Z"},
                        "metadata": {"projectId": "proj-1"},
                    },
                    {
                        "id": "conv-stale",
                        "annotations": {"title": "Old Idle", "pinned": False, "archived": False},
                        "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-01T10:00:00Z"},
                        "metadata": {"projectId": "proj-1"},
                    },
                ]
            }
        if url.endswith("/CreateConversation"):
            return {"conversation": {"id": "conv-fresh"}}
        return {}

    def fake_rotate(hours=168.0):
        return [{"session": "conv-rot", "level": "ROTATE", "context_last": 310000}]

    res = harness.sweep_sessions(
        archive_done=True,
        revive_id="conv-rot",
        env=_env("caller-1"),
        http_post=fake_post,
        rotate_checker=fake_rotate,
        now=now_ts,
    )
    by_id = {r["id"]: r for r in res["sessions"]}
    assert by_id["caller-1"]["sweep_status"] == "caller"
    assert by_id["conv-rot"]["sweep_status"] == "rotate-idle"
    assert by_id["conv-stale"]["sweep_status"] == "stale-idle"
    # G14.47: the 24 h clock alone no longer archives conv-stale (it was in the archived set before); only the proof does
    assert res["candidates"] == 1
    assert {a["id"] for a in res["archived"]} == {"conv-rot"}
    assert res["revived"]["sessions"][0]["id"] == "conv-fresh"
    assert not any(u.endswith("/UpdateConversation") and b.get("conversationId") == "conv-stale" for u, b in calls)


def test_watchdog_detects_silent_pinned_sessions_and_exits_3(monkeypatch, capsys):
    now_ts = 1764691200.0  # 2025-12-02T16:00:00Z

    def fake_post(url, body, csrf, timeout=15.0):
        return {
            "conversations": [
                {
                    "id": "caller-1",
                    "annotations": {"title": "Caller", "pinned": True, "archived": False},
                    "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:00:00Z"},
                },
                {
                    "id": "pinned-silent",
                    "annotations": {"title": "Stuck Worker", "pinned": True, "archived": False},
                    "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:30:00Z"},
                },
                {
                    "id": "pinned-recent",
                    "annotations": {"title": "Recent Pinned", "pinned": True, "archived": False},
                    "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:55:00Z"},
                },
                {
                    "id": "unpinned-idle",
                    "annotations": {"title": "Unpinned", "pinned": False, "archived": False},
                    "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:00:00Z"},
                },
            ]
        }

    res = harness.watchdog_sessions(minutes=15.0, env=_env("caller-1"), http_post=fake_post, now=now_ts)
    assert res["ok"] is False
    assert res["silent_count"] == 1
    assert res["silent"][0]["id"] == "pinned-silent"
    assert res["silent"][0]["idle_minutes"] == 30.0
    assert any("fieldkit antigravity sweep --revive pinned-silent" in c for c in res["silent"][0]["follow_up"])

    monkeypatch.setattr(harness, "watchdog_sessions", lambda **kw: res)
    assert harness.main("watchdog", ["--minutes", "15"]) == 3
    out = capsys.readouterr().out
    assert "SILENT PINNED: pinned-silent" in out

    monkeypatch.setattr(harness, "watchdog_sessions", lambda **kw: {"ok": True, "threshold_minutes": 15.0, "checked": 4, "silent_count": 0, "silent": []})
    assert harness.main("watchdog", ["--minutes", "15"]) == 0


def test_mark_superseded_renames_unpins_without_archiving_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    from fieldkit.antigravity import session_start

    session_start._mark_rotated(
        "old-rot-1",
        {"old_session": "old-rot-1", "successor": "new-succ-2", "title": "[L15-WIN] #22 17:08 Next Job"},
    )
    convs = [
        {
            "id": "old-rot-1",
            "annotations": {"title": "Fix Antigravity Start-Session Error", "pinned": True, "tags": []},
            "state": {"runState": "RUN_STATE_IDLE"},
        },
        {
            "id": "new-succ-2",
            "annotations": {"title": "[L15-WIN] #22 17:08 Next Job", "pinned": True, "tags": []},
            "state": {"runState": "RUN_STATE_RUNNING"},
        },
    ]
    updates = []

    def fake_post(url, body, csrf, timeout=15.0):
        if url.endswith("/ListConversations"):
            return {"conversations": convs}
        if url.endswith("/UpdateConversation"):
            updates.append(body)
            for c in convs:
                if c["id"] == body["conversationId"]:
                    c["annotations"].update(body["annotations"])
            return {"ok": True}
        return {}

    env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210", "ANTIGRAVITY_CSRF_TOKEN": "tok"}
    res = harness.mark_superseded_conversations(env=env, http_post=fake_post)
    assert res["ok"] and res["marked_count"] == 1
    assert updates[0]["conversationId"] == "old-rot-1"
    ann = updates[0]["annotations"]
    assert ann["title"] == "[SUPERSEDED -> #22 17:08] Fix Antigravity Start-Session Error"
    assert ann["pinned"] is False
    assert "archived" not in ann
    assert "superseded" in ann["tags"]

    # Second run is idempotent (0 updates)
    updates.clear()
    res2 = harness.mark_superseded_conversations(env=env, http_post=fake_post)
    assert res2["ok"] and res2["marked_count"] == 0 and len(res2["skipped"]) == 1
    assert not updates


def test_sweep_include_finished_check_gh_and_dry_run(tmp_path):
    from datetime import datetime, timezone

    now_ts = datetime(2025, 12, 2, 16, 0, 0, tzinfo=timezone.utc).timestamp()
    convs = [
        {
            "id": "caller-1",
            "annotations": {"title": "Active", "pinned": True, "archived": False},
            "state": {"runState": "RUN_STATE_RUNNING", "updateTime": "2025-12-02T15:59:00Z"},
        },
        {
            "id": "finished-merged",
            "annotations": {"title": "Done PR", "pinned": True, "archived": False},
            "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:30:00Z"},
        },
        {
            "id": "has-open-pr",
            "annotations": {"title": "Open PR", "pinned": True, "archived": False},
            "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:20:00Z"},
        },
        {
            "id": "gh-failed-pr",
            "annotations": {"title": "Unverified PR", "pinned": False, "archived": False},
            "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:20:00Z"},
        },
        {
            "id": "too-fresh",
            "annotations": {"title": "Just Idle", "pinned": False, "archived": False},
            "state": {"runState": "RUN_STATE_IDLE", "updateTime": "2025-12-02T15:57:00Z"},
        },
    ]
    archived_ids = []

    def fake_post(url, body, csrf, timeout=15.0):
        if url.endswith("/ListConversations"):
            return {"conversations": convs}
        if url.endswith("/UpdateConversation") and (body.get("annotations") or {}).get("archived"):
            archived_ids.append(body["conversationId"])
            return {"ok": True}
        return {}

    pr_urls = {
        "finished-merged": ["https://github.com/o/r/pull/10"],
        "has-open-pr": ["https://github.com/o/r/pull/11"],
        "gh-failed-pr": ["https://github.com/o/r/pull/12"],
        "too-fresh": [],
    }
    pr_states = {
        "https://github.com/o/r/pull/10": "MERGED",
        "https://github.com/o/r/pull/11": "OPEN",
        "https://github.com/o/r/pull/12": None,
    }

    dry = harness.sweep_sessions(
        archive_done=True,
        include_finished=True,
        check_gh=True,
        dry_run=True,
        idle_minutes=10.0,
        env=_env("caller-1"),
        http_post=fake_post,
        rotate_checker=lambda hours=168.0: [],
        pr_urls_fn=lambda cid: pr_urls.get(cid, []),
        pr_state_fn=lambda url: pr_states.get(url),
        now=now_ts,
    )
    by_id = {r["id"]: r for r in dry["sessions"]}
    assert by_id["finished-merged"]["sweep_status"] == "finished-idle"
    assert by_id["has-open-pr"]["sweep_status"] == "open-pr"
    assert by_id["gh-failed-pr"]["sweep_status"] == "idle"
    assert by_id["too-fresh"]["sweep_status"] == "idle"
    assert [w["id"] for w in dry["would_archive"]] == ["finished-merged"]
    assert archived_ids == []

    real = harness.sweep_sessions(
        archive_done=True,
        include_finished=True,
        check_gh=True,
        dry_run=False,
        idle_minutes=10.0,
        env=_env("caller-1"),
        http_post=fake_post,
        rotate_checker=lambda hours=168.0: [],
        pr_urls_fn=lambda cid: pr_urls.get(cid, []),
        pr_state_fn=lambda url: pr_states.get(url),
        now=now_ts,
    )
    assert [a["id"] for a in real["archived"]] == ["finished-merged"]
    assert archived_ids == ["finished-merged"]


def test_export_without_id_takes_the_newest_session_to_the_desktop(tmp_path, monkeypatch):
    """G14.29: `fieldkit antigravity export` alone exports the newest session; the GUI has no export button."""
    import os
    seen = {}
    for cid, age in (("old-1", 1000), ("new-2", 2000)):
        d = tmp_path / ".gemini" / "antigravity" / "brain" / cid / ".system_generated" / "logs"
        d.mkdir(parents=True)
        f = d / "transcript_full.jsonl"
        f.write_text("{}", encoding="utf-8")
        os.utime(f, (age, age))
    assert harness.latest_conversation_id(tmp_path) == "new-2"
    from fieldkit import session_review

    def fake(argv):
        seen["argv"] = list(argv)
        return 0

    monkeypatch.setattr(session_review, "main", fake)
    monkeypatch.setattr(harness, "latest_conversation_id", lambda home=None: "new-2")
    assert harness.run_export([]) == 0
    assert seen["argv"][:2] == ["export", "new-2"]
    assert seen["argv"][-2:] == ["--source", "antigravity"]
    assert "exported.session.md" in " ".join(seen["argv"])
