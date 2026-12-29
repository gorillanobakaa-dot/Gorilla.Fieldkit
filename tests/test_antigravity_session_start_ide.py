"""Regression tests for Antigravity IDE sidebar successor launch (session_start.py)."""
from pathlib import Path

import pytest

from fieldkit.antigravity import session_start as ss
from fieldkit.tokens import rotate


def test_ide_create_omits_empty_project_id_and_maps_model_alias(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    calls = []

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/CreateConversation"):
            return {"conversation": {"id": "conv-new-1"}}
        if url.endswith("/GetConversation"):
            return {"conversation": {"id": "conv-new-1", "state": {"runState": "RUN_STATE_RUNNING"}}}
        return {}

    res = ss.start_session(
        "[L15-WIN] Test sidebar",
        done="part 1",
        next_="part 2",
        model="hydrogen",
        surface="ide",
        env={"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210", "ANTIGRAVITY_CSRF_TOKEN": "tok"},
        http_post=fake_post,
    )
    assert res["ok"] and res["surface"] == "ide" and res["successor"] == "conv-new-1"
    create = next(body for url, body in calls if url.endswith("/CreateConversation"))
    assert "projectId" not in create
    assert create["model"] == "flash"


def test_ide_model_maps_canonical_medium_names():
    assert ss._ide_model("gemini-4-hydrogen") == "flash"
    assert ss._ide_model("gemini-4-carbon-medium") == "flash_lite"
    assert ss._ide_model("gemini-4-neon-medium") == "pro"
    assert ss._ide_model("flash_lite") == "flash_lite"
    assert ss._ide_model("pro") == "pro"
    assert ss._ide_model("") == "flash"


def test_failed_ide_create_releases_launch_reservation_so_retry_succeeds(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    note = tmp_path / "coord" / "note.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("# handoff\n", encoding="utf-8")
    rotate._register_work({"job_id": "job-retry", "note": str(note), "session": "old-1"})
    brief = tmp_path / "brief.md"
    brief.write_text(f"Work ID: job-retry\nHandoff note: {note}\nContinue.\n", encoding="utf-8")

    attempts = {"n": 0}

    def flaky_post(url, body, csrf, timeout=15.0):
        if url.endswith("/CreateConversation"):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("HTTP 400 Bad Request")
            return {"conversation": {"id": "conv-retry-ok"}}
        if url.endswith("/GetConversation"):
            return {"conversation": {"id": "conv-retry-ok", "state": {"runState": "RUN_STATE_RUNNING"}}}
        return {}

    env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210", "ANTIGRAVITY_CSRF_TOKEN": "tok"}
    with pytest.raises(RuntimeError, match="HTTP 400"):
        ss.start_session("Retry job", brief_path=str(brief), surface="ide", env=env, http_post=flaky_post)

    res = ss.start_session("Retry job", brief_path=str(brief), surface="ide", env=env, http_post=flaky_post)
    assert res["ok"] and not res.get("already_launched") and res["successor"] == "conv-retry-ok"

    # Third call is idempotently blocked, and CLI reports ALREADY LAUNCHED rather than STARTED (None)
    res3 = ss.start_session("Retry job", brief_path=str(brief), surface="ide", env=env, http_post=flaky_post)
    assert res3["already_launched"] is True


def test_side_sessions_open_multiple_idle_without_rotating_caller(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    calls = []
    seq = {"n": 0}

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/GetConversation"):
            return {"conversation": {"id": "caller-1", "metadata": {"projectId": "proj-9"}}}
        if url.endswith("/CreateConversation"):
            seq["n"] += 1
            return {"conversation": {"id": f"side-{seq['n']}"}}
        return {}

    env = {
        "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210",
        "ANTIGRAVITY_CSRF_TOKEN": "tok",
        "ANTIGRAVITY_CONVERSATION_ID": "caller-1",
    }
    res = ss.open_side_sessions(
        ["Test1", "Test2", "Test3", "Test4"],
        exact_title=True,
        env=env,
        http_post=fake_post,
    )
    assert res["ok"] and res["mode"] == "side"
    assert [s["title"] for s in res["sessions"]] == ["Test1", "Test2", "Test3", "Test4"]
    assert all(s["idle"] and s["pinned"] and s["project_id"] == "proj-9" for s in res["sessions"])
    creates = [body for url, body in calls if url.endswith("/CreateConversation")]
    assert len(creates) == 4
    assert all("prompt" not in c and c["model"] == "flash" and c["projectId"] == "proj-9" for c in creates)
    # Caller must NOT be marked rotated!
    assert ss.is_rotated("caller-1") is None


def test_side_sessions_replace_archives_or_deletes_old_and_refuses_caller(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    calls = []

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/GetConversation"):
            return {"conversation": {"id": "old-full", "metadata": {"projectId": "proj-7"}}}
        if url.endswith("/CreateConversation"):
            return {"conversation": {"id": "fresh-0ctx"}}
        return {}

    env = {
        "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210",
        "ANTIGRAVITY_CSRF_TOKEN": "tok",
        "ANTIGRAVITY_CONVERSATION_ID": "caller-active",
    }
    # Default replace archives + unpins the old full-context session
    res = ss.open_side_sessions(
        ["Fresh Slot"],
        exact_title=True,
        replace_ids=["old-full"],
        env=env,
        http_post=fake_post,
    )
    assert res["retired"] == [{"id": "old-full", "action": "archived"}]
    arch = [b for u, b in calls if u.endswith("/UpdateConversation") and b.get("conversationId") == "old-full"]
    assert arch and arch[0]["annotations"] == {"archived": True, "pinned": False}

    # --delete-old permanently deletes via DeleteConversation
    calls.clear()
    res2 = ss.open_side_sessions(
        ["Fresh Slot 2"],
        exact_title=True,
        replace_ids=["old-full"],
        delete_old=True,
        env=env,
        http_post=fake_post,
    )
    assert res2["retired"] == [{"id": "old-full", "action": "deleted"}]
    assert any(u.endswith("/DeleteConversation") and b == {"conversationId": "old-full"} for u, b in calls)

    # Replacing the active caller is refused fail-closed
    with pytest.raises(ValueError, match="refusing to replace the active caller"):
        ss.open_side_sessions(["Bad"], replace_ids=["caller-active"], env=env, http_post=fake_post)


def test_ide_start_propagates_environment_id_unarchives_and_verifies_sidebar_listing(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    calls = []

    def fake_post(url, body, csrf, timeout=15.0):
        calls.append((url, body))
        if url.endswith("/GetConversation") and body.get("conversationId") == "old-conv":
            return {"conversation": {"id": "old-conv", "metadata": {"projectId": "proj-1", "environmentId": "env-win"}}}
        if url.endswith("/CreateConversation"):
            return {"conversation": {"id": "new-conv"}}
        if url.endswith("/GetConversation") and body.get("conversationId") == "new-conv":
            return {"conversation": {"id": "new-conv", "metadata": {"projectId": "proj-1", "environmentId": "env-win"}, "state": {"runState": "RUN_STATE_RUNNING"}}}
        if url.endswith("/ListConversations"):
            return {"conversations": [{"id": "new-conv", "metadata": {"projectId": "proj-1"}}]}
        return {}

    res = ss.start_session(
        "[L15-WIN] Sidebar visibility test",
        session_id="old-conv",
        done="step 1",
        next_="step 2",
        surface="ide",
        env={"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210", "ANTIGRAVITY_CSRF_TOKEN": "tok", "ANTIGRAVITY_CONVERSATION_ID": "old-conv"},
        http_post=fake_post,
    )
    create = next(body for url, body in calls if url.endswith("/CreateConversation"))
    assert create["projectId"] == "proj-1"
    assert create["environmentId"] == "env-win"
    upd_new = next(body for url, body in calls if url.endswith("/UpdateConversation") and body.get("conversationId") == "new-conv")
    assert upd_new["annotations"]["archived"] is False
    assert upd_new["annotations"]["pinned"] is True
    assert res["project_id"] == "proj-1"
    assert res["environment_id"] == "env-win"
    assert res["visible_in_sidebar"] is True


def test_cli_argv_caller_effort_and_one_command_new_agy_job_without_replacing(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))

    # Caller chooses effort in cli_argv; invalid effort fails closed
    for lvl in ("low", "medium", "high", "xhigh", "max"):
        argv = ss.cli_argv("/goal Do work", "gemini-4-neon-medium", agy="agy", effort=lvl)
        assert argv[argv.index("--effort") + 1] == lvl
    with pytest.raises(ValueError, match="unsupported effort"):
        ss.cli_argv("/goal Do work", "gemini-4-neon-medium", agy="agy", effort="turbo")

    launched = []

    class FakeProc:
        pid = 2_000_000_001
        returncode = None

        def poll(self):
            return None

    def fake_popen(argv, **kw):
        launched.append((list(argv), dict(kw)))
        return FakeProc()

    # Starting a new agy CLI job via --side/--prompt does NOT mark caller as rotated/replaced
    env = {
        "ANTIGRAVITY_CONVERSATION_ID": "caller-active-99",
        "ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:43210",
        "ANTIGRAVITY_CSRF_TOKEN": "tok",
    }
    res = ss.open_side_sessions(
        ["New AGY Job"],
        prompt="Run Part 3 checks",
        model="gemini-4-neon-high",
        effort="high",
        surface="cli",
        cwd=str(tmp_path),
        env=env,
        popen=fake_popen,
        grace=0.0,
    )
    assert res["ok"] is True and res["surface"] == "cli" and res["effort"] == "high"
    assert res["model"] == "gemini-4-neon-high"
    assert res["retired"] == []
    assert ss.is_rotated("caller-active-99") is None

    argv = launched[0][0]
    assert "--mode" in argv and argv[argv.index("--mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" in argv
    assert "--model" in argv and argv[argv.index("--model") + 1] == "gemini-4-neon-high"
    assert "--effort" in argv and argv[argv.index("--effort") + 1] == "high"
    assert "--project" in argv and argv[argv.index("--project") + 1] == str(tmp_path)
    assert "-i" in argv and argv[argv.index("-i") + 1].startswith("/goal\n\n")
    assert "Run Part 3 checks" in argv[argv.index("-i") + 1]

    # One-command CLI entrypoint with --prompt and --effort (even without --side)
    monkeypatch.setattr(ss.fkproc, "Popen", lambda launch_argv, **kw: fake_popen(launch_argv, **kw))
    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", "caller-active-99")
    rc = ss.main([
        "--title", "CLI One-Cmd",
        "--surface", "cli",
        "--model", "gemini-4-carbon-medium",
        "--effort", "xhigh",
        "--prompt", "Finish task",
        "--cwd", str(tmp_path),
    ])
    assert rc == 0
    assert ss.is_rotated("caller-active-99") is None


def test_g19_308_a_launch_returns_as_soon_as_the_process_is_alive():
    from fieldkit.antigravity import session_start as ss

    class Alive:
        returncode = None

        def poll(self):
            return None

    t = [0.0]
    naps = []

    def sleep(s):
        naps.append(s)
        t[0] += s

    ss._spawn_cli_process(["x"], "t", ".", popen=lambda argv: Alive(), grace=ss.START_GRACE,
                          sleep=sleep, clock=lambda: t[0])
    assert naps, "the wait was polled"
    assert t[0] < ss.START_GRACE, "it did not sleep the whole grace window"
    assert t[0] <= ss.LIVE_ENOUGH + 0.06
