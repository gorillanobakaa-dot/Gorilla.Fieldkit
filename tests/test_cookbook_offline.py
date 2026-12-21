"""G8.8: a release step that needs one device is skipped ONLY when that device does not answer; never silently,
never on any other failure; the keeper finishes it when the device is back."""
import copy
import json

import pytest

from fieldkit.cookbook import pending, schema, steps
from fieldkit.lifecycle import keeper

OFF = {"device": "air", "probe": "probe-air", "note": "The Mac package follows when the build Mac is back on.",
       "brief": "Build the Mac package for {v}."}


def doc():
    return {"schema": 1, "project": "demo", "params": {"v": "a version"}, "programs": {"git": "Git"},
            "procedures": [{"id": "p", "title": "T", "steps": [
                {"id": "A", "does": "Build on the Air.", "run": "git fetch", "check": "git status", "systems": ["linux"],
                 "next": "B", "offline": dict(OFF), "enforced_by": ["gap:G15.4"]},
                {"id": "B", "does": "Publish.", "run": "git tag -l v{v}", "check": "git status", "systems": ["linux"], "next": None,
                 "enforced_by": ["gap:G15.4"]}]}]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path / "s"))
    monkeypatch.setenv("FIELDKIT_PENDING_DEVICES", str(tmp_path / "pend"))
    root = tmp_path / "projects"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "cookbook.yaml").write_text(json.dumps(doc()), encoding="utf-8")
    return root


def test_schema_accepts_offline_and_refuses_a_partial_one():
    assert schema.problems(doc(), "demo") == []
    bad = copy.deepcopy(doc())
    del bad["procedures"][0]["steps"][0]["offline"]["probe"]
    assert any("offline" in p for p in schema.problems(bad, "demo"))


def test_device_off_skips_with_a_pending_item(env):
    r = steps.done("demo", "p", given={"v": "1.2"}, root=env, runner=lambda *a, **k: (1, "boom"), probe_runner=lambda c: 1)
    assert r["ok"] and r["skipped"] == "device-offline" and r["step"] == "B"
    item = pending.get(r["pending"])
    assert item["status"] == "waiting" and "Mac package follows" in pending.skip_line(item)
    assert "1.2" in item["brief"]


def test_a_build_error_with_the_device_on_still_stops(env):
    r = steps.done("demo", "p", given={"v": "1"}, root=env, runner=lambda *a, **k: (1, "build error"), probe_runner=lambda c: 0)
    assert not r["ok"] and r["after"] is None and pending.open_items() == []


def test_keeper_starts_the_job_once_when_the_device_answers(env, monkeypatch):
    pending.add("x", "air", "probe-air", "Build it.", "note")
    monkeypatch.setattr(pending, "probe", lambda item, **k: False)
    assert keeper.rule_device_pending(None, {}, {}, {}) == []
    calls = []

    class R:
        returncode = 0
    monkeypatch.setattr(pending, "probe", lambda item, **k: True)
    monkeypatch.setattr(keeper.fkproc, "run", lambda argv, **k: calls.append(argv) or R())
    acts = keeper.rule_device_pending(None, {}, {}, {})
    assert len(acts) == 1 and acts[0]["ok"] and pending.get("x")["status"] == "started"
    assert keeper.rule_device_pending(None, {}, {}, {}) == [] and len(calls) == 1
