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
