"""Tests that Gorilla OpenCode commands match `gorilla-opencode --help` (0.1.184) — plan row P142."""

from pathlib import Path

import yaml


def test_agent_run_gorilla_opencode_uses_prompt_flag(tmp_path: Path, monkeypatch):
    from fieldkit.autopilot import run as ap_run
    from fieldkit.core import contain
    from fieldkit.lifecycle import models

    captured = {}
    monkeypatch.setattr(
        models,
        "validate_agent_choice",
        lambda **kw: {"ok": True, "agent": "gorilla-opencode", "model": "qwen-local", "thinking": "low"},
    )
    monkeypatch.setattr(ap_run, "agent_exe", lambda a: "gorilla-opencode")
    out = type("O", (), {"rc": 0, "timed_out": False, "out": "", "err": ""})()

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["env"] = kwargs.get("env", {})
        captured["stdin_text"] = kwargs.get("stdin_text")
        return out

    monkeypatch.setattr(contain, "run", fake_run)

    prompt = "Fix the broken test"
    res = ap_run.agent_run(
        "gorilla-opencode",
        prompt,
        cwd=str(tmp_path),
        model="qwen-local",
        thinking="low",
    )

    assert res["ok"] is True
    args = captured["args"]
    assert args[0] == "gorilla-opencode"
    assert "run" not in args
    assert "--model" not in args
    assert "--thinking" not in args
    assert "-p" in args
    assert args[args.index("-p") + 1] == prompt
    assert "-q" in args
    assert "-f" in args and args[args.index("-f") + 1] == "json"
    assert "-c" in args and args[args.index("-c") + 1] == str(tmp_path)
    assert captured["stdin_text"] == ""
    assert captured["env"]["OPENCODE_MODEL"] == "qwen-local"
    assert captured["env"]["OPENCODE_THINKING"] == "low"


def test_sessioncontrol_gorilla_opencode_fresh_uses_prompt_flag():
    adapters_path = Path(__file__).resolve().parents[1] / "fieldkit" / "sessioncontrol" / "adapters.yaml"
    data = yaml.safe_load(adapters_path.read_text(encoding="utf-8"))
    fresh = data["agents"]["gorilla-opencode"]["fresh"]

    assert fresh[0] == "gorilla-opencode"
    assert "run" not in fresh
    assert "--model" not in fresh
    assert "-p" in fresh
    assert fresh[fresh.index("-p") + 1] == "{prompt}"
    assert "-q" in fresh
