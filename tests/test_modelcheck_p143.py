"""P143: a run that answered with another model is refused, never a quiet switch. P146 stage 1: one line per run."""

import json
import types

from fieldkit.lifecycle import modelcheck


def _res(stdout, model="gemini-helium-low"):
    return {"ok": True, "rc": 0, "agent": "gorilla-opencode", "model": model, "thinking": "low",
            "seconds": 3, "timed_out": False, "stdout": stdout, "stderr": ""}


def test_other_model_is_refused():
    out = json.dumps({"model": "antigravity.gemini-4-hydrogen-sonar", "text": "done"})
    r = modelcheck.check(_res(out))
    assert r["ok"] is False and r["rc"] == 3 and r["refused"] is True
    assert "gemini-4-hydrogen-sonar" in r["why"] and r["model_verified"] is False


def test_same_model_with_provider_prefix_passes():
    out = "\n".join([json.dumps({"type": "step", "info": {"modelID": "antigravity/gemini-helium-low"}}),
                     json.dumps({"model": "antigravity.gemini-helium-low"})])
    r = modelcheck.check(_res(out))
    assert r["ok"] is True and r["model_verified"] is True and "refused" not in r


def test_no_model_named_is_unverified_not_refused():
    r = modelcheck.check(_res("plain text"))
    assert r["ok"] is True and r["model_verified"] is False and r["model_answered"] == []


def test_record_writes_one_line(tmp_path):
    log = tmp_path / "runs.jsonl"
    r = modelcheck.check(_res(json.dumps({"model": "other-model"})))
    modelcheck.record(r, cwd=str(tmp_path), timeout=60, path=log)
    line = json.loads(log.read_text(encoding="utf-8").strip())
    assert line["model_asked"] == "gemini-helium-low" and line["model_answered"] == ["other-model"]
    assert line["rc"] == 3 and line["deadline_s"] == 60 and line["folder"] == str(tmp_path) and line["os"]


def test_cli_refuses_quiet_switch(monkeypatch, tmp_path):
    from fieldkit import cli
    from fieldkit.autopilot import run
    monkeypatch.setattr(run, "agent_run", lambda *a, **k: _res(json.dumps({"model": "gemini-4-hydrogen-sonar"})))
    monkeypatch.setattr(modelcheck, "default_log", lambda: tmp_path / "runs.jsonl")
    seen = {}
    monkeypatch.setattr(cli, "_ap_modelcheck", lambda r, a, _f=cli._ap_modelcheck: seen.setdefault("r", _f(r, a)))
    a = types.SimpleNamespace(action="gorilla-opencode", rest=["hi"], cwd=str(tmp_path), max_turns=None,
                              wall_minutes=None, model="gemini-helium-low", thinking="low", json=True)
    try:
        cli.cmd_autopilot(a)
    except Exception:
        pass
    assert seen["r"]["refused"] is True and (tmp_path / "runs.jsonl").exists()
