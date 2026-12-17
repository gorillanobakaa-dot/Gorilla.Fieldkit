"""P39: coding agent -> provider -> model -> reasoning, measured live, a menu for the person, never a hidden fallback."""
from __future__ import annotations

import json
import time

import pytest

from fieldkit.lifecycle import choice, models


def _found(*names):
    return lambda wanted: [{"agent": n, "installed": n in names, "path": f"/x/{n}" if n in names else "",
                            "version": "1.0" if n in names else ""} for n in wanted]


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    monkeypatch.setattr(choice, "codex_cache_models", lambda home=None: {})


def test_shipped_data_has_no_finding():
    assert choice.check() == []


def test_check_finds_a_stale_name_and_a_remote_private_endpoint():
    d = choice.load()
    d["providers"]["openai"]["models"].append("o4-mini")
    d["providers"]["lmstudio"]["endpoint"] = "http://10.0.0.5:1234/v1/models"
    bad = choice.check(d)
    assert any("stale model o4-mini" in b for b in bad)
    assert any("lmstudio is marked private" in b for b in bad)


def test_menu_marks_not_installed_blocked_and_local_server_down():
    now = time.time()
    models.mark_agent_unavailable("claude", "weekly limit", until=now + 3600, now=now)
    rows = choice.menu(finder=_found("claude", "codex"), http=lambda url: None, now=now, run=lambda *a, **k: None)
    by = {r["agent"]: r for r in rows}
    assert by["kiro"]["installed"] is False and "not installed" in by["kiro"]["why"]
    assert by["claude"]["usable"] is False and by["claude"]["until"] == pytest.approx(now + 3600)
    assert "back at" in choice.render(rows)
    lm = [p for p in by["codex"]["providers"] if p["provider"] == "lmstudio"][0]
    assert lm["private"] and not lm["usable"] and "not running" in lm["why"]
    assert all(o["agent"] != "claude" for o in choice.options(rows))


def test_local_llm_is_measured_and_shown_private():
    served = {"http://127.0.0.1:11434/api/tags": {"models": [{"name": "qwen3-coder:30b"}]}}
    rows = choice.menu(finder=_found("codex"), http=served.get, run=lambda *a, **k: None)
    codex = [r for r in rows if r["agent"] == "codex"][0]
    ol = [p for p in codex["providers"] if p["provider"] == "ollama"][0]
    assert ol["usable"] and ol["models"] == ["qwen3-coder:30b"]
    assert "PRIVATE: stays on this computer" in choice.render(rows)
    opt = [o for o in choice.options(rows) if o["provider"] == "ollama"][0]
    assert (opt["agent"], opt["model"], opt["private"]) == ("codex", "qwen3-coder:30b", True)


def test_a_local_endpoint_off_this_computer_is_never_asked():
    asked = []
    assert choice.local_models("lmstudio", {"endpoint": "http://10.0.0.5:1234/v1/models"},
                               http=lambda u: asked.append(u)) == (False, [])
    assert asked == []


def test_codex_models_come_from_its_own_cache(tmp_path, monkeypatch):
    monkeypatch.undo()
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": "gpt-9", "visibility": "list", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "max"}]},
        {"slug": "hidden", "visibility": "hide"}]}), encoding="utf-8")
    assert choice.codex_cache_models(tmp_path) == {"gpt-9": ["low", "max"]}


def test_agy_list_is_read_from_its_command():
    class R:
        stdout = "Fetching available models...\ngemini-4-argon-medium\tGemini 4 Argon\nclaude-opus-5-5-high\tOpus\n"
    assert choice.command_models("/x/agy", ["models"], run=lambda *a, **k: R()) == [
        "gemini-4-argon-medium", "claude-opus-5-5-high"]


def test_quota_error_blocks_the_agent_until_the_reset_and_not_otherwise():
    now = time.time()
    assert choice.note_failure("codex", "all tests passed", now=now) is None
    rec = choice.note_failure("codex", "You've hit your usage limit. Try again later.", now=now)
    assert rec and rec["until"] > now
    assert models.is_agent_available("codex", now=now + 60) is False


def test_a_died_task_with_a_quota_log_blocks_its_agent():
    from fieldkit.lifecycle import tasks
    t = {"agent": "agy", "log": "x.log"}
    assert tasks._agent_quota(t, read=lambda p: "...\nError: quota exceeded for this account\n")
    assert models.is_agent_available("agy") is False
    assert tasks._agent_quota({"agent": "codex", "log": "y.log"}, read=lambda p: "done, PR opened") is None


# The real log tail that blocked Claude for two hours on 2026-11-17 with credit left: a FINISHED runbook whose own
# preflight lines say "budget" and "dollars". Neither the word nor the run is a quota error.
FINISHED_RUNBOOK = """  preflight: rotate: ROTATE claude-code c67eb841 - session dollars $73.81 >= WARN $40.00 (model budget 60 %)
    exit 0, 1191 s; done: PR 500 is open with auto-merge on.
{
 "ok": true,
 "done": [
  "work"
 ],
 "failed": [],
 "blocked": [],
 "paused": [],
 "stopped": false
}
exit 0
"""


def test_a_finished_run_that_says_budget_blocks_no_agent():
    from fieldkit.lifecycle import tasks
    assert tasks._agent_quota({"agent": "claude", "log": "z.log"}, read=lambda p: FINISHED_RUNBOOK) is None
    assert models.is_agent_available("claude") is True
    # the bare word is no longer an error phrase, even without the exit 0 line
    assert models.classify_failure("model budget 60 % used; 3 tasks done", 1) is None
    # the real errors still block
    for err in ("Error: Exceeded USD budget (5.00)", "429 Too Many Requests", "Credit balance is too low",
                "RESOURCE_EXHAUSTED: Quota exceeded for quota metric", "insufficient credit on this account",
                "Claude AI usage limit reached|1794889202"):
        assert models.classify_failure(err, 1), err


def _rows():
    return [{"agent": "codex", "installed": True, "usable": True, "providers": [
        {"provider": "openai", "usable": True, "private": False, "model_rows": [
            {"model": "gpt-5.5", "usable": True, "reasoning": ["low", "high"]}]}]}]


def test_headless_uses_the_recorded_choice_else_inbox_never_a_fallback():
    asked = []
    r = choice.pick("code", rows=_rows(), interactive=False, inbox=lambda *a: asked.append(a))
    assert r["ok"] is False and asked and "no hidden fallback" in r["why"]
    choice.remember("code", "codex", "openai", "gpt-5.5", "high")
    r = choice.pick("code", rows=_rows(), interactive=False, inbox=lambda *a: asked.append(a))
    assert r["ok"] and r["agent"] == "codex" and "recorded" in r["how"]
    with pytest.raises(ValueError):
        choice.remember("code", "claude", "openai", "sonnet", "high")       # claude does not drive openai
    with pytest.raises(ValueError):
        choice.remember("code", "agy", "google", "argon", "high")           # stale


def test_a_recorded_choice_that_does_not_work_now_is_not_used():
    choice.remember("code", "claude", "anthropic", "sonnet", "high")
    asked = []
    r = choice.pick("code", rows=_rows(), interactive=False, inbox=lambda *a: asked.append(a))
    assert r["ok"] is False and "does not work now" in r["why"] and asked


def test_headless_choices_are_kept_per_job_type_and_must_match_the_menu():
    choice.remember("code", "codex", "openai", "gpt-5.5", "high")
    choice.remember("report", "codex", "openai", "gpt-5.5", "low")
    choice.remember("design", "codex", "openai", "gpt-5.6-terra", "high")
    rows = _rows()
    asked = []

    def inbox(*args):
        asked.append(args)

    assert choice.pick("code", rows=rows, interactive=False, inbox=inbox)["reasoning"] == "high"
    assert choice.pick("report", rows=rows, interactive=False, inbox=inbox)["reasoning"] == "low"
    assert not asked
    for kind in ("design", "gather"):
        result = choice.pick(kind, rows=rows, interactive=False, inbox=inbox)
        assert not result["ok"] and "no hidden fallback" in result["why"]
        assert f"fieldkit models remember {kind} " in asked[-1][2]
    rows[0]["providers"][0]["model_rows"][0]["reasoning"] = ["low"]
    assert not choice.pick("code", rows=rows, interactive=False, inbox=inbox)["ok"]
    assert "does not work now" in asked[-1][1] and "high" in asked[-1][1]


def test_a_person_picks_by_number_and_reasoning():
    rows = [{"agent": "agy", "installed": True, "usable": True, "providers": [
        {"provider": "google", "usable": True, "private": False, "model_rows": [
            {"model": "gemini-4-hydrogen-high", "usable": True, "reasoning": ["low", "high"]}]}]}]
    r = choice.pick("code", rows=rows, interactive=True, ask=lambda _: "1 high", out=lambda *_: None)
    assert r == {"ok": True, "agent": "agy", "provider": "google", "model": "gemini-4-hydrogen-high",
                 "reasoning": "high", "how": "picked"}


def test_menu_and_remember_answer_help_with_every_flag_their_cards_name(capsys):
    from fieldkit.lifecycle import choice
    assert choice.main(["--help"]) == 0
    out = capsys.readouterr().out
    for flag in ("--device", "--refresh", "--check", "--json"):
        assert flag in out
    assert choice.main(["remember", "--help"]) == 0
    assert "JOB_TYPE AGENT PROVIDER MODEL REASONING" in capsys.readouterr().out


# 2026-11-23 (third time): a budget PAUSE ends in "exit 75" (autopilot EXIT_PAUSED); it is a decision to wait, not an
# agent error. Its log can quote the words rate_limit / 429 and blocked Claude for two hours on a working account.
PAUSED_RUN = """  note: the earlier attempt hit rate_limit (429 Too Many Requests) and was retried
{
 "ok": false,
 "done": [],
 "failed": [],
 "blocked": [],
 "paused": [
  "work"
 ],
 "stopped": false
}
exit 75
"""


def test_a_budget_pause_exit_75_blocks_no_agent():
    from fieldkit.lifecycle import tasks
    assert tasks._agent_quota({"agent": "claude", "log": "p.log"}, read=lambda p: PAUSED_RUN) is None
    assert models.is_agent_available("claude") is True


def test_bare_words_in_a_log_block_no_agent():
    # 2026-11-23: '429', 'overloaded', 'rate limit' and 'credit balance' matched as bare words (a PID, a count,
    # a test name) and would block an agent for two hours on a failed run that hit no limit at all.
    for line in ("started PID 429, exit 3", "tests/test_overloaded_queue.py FAILED", "test_rate_limit_backoff passed",
                 "credit balance shown in status bar", "429 files changed"):
        assert models.classify_failure(line, 1) is None, line
    for err in ('API Error: 529 {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}',
                "API Error: 429 rate_limit_error", "You have been rate limited", "HTTP 429",
                "The API is overloaded, try again"):
        assert models.classify_failure(err, 1), err


@pytest.mark.parametrize("device", ["vaio", "l15"])         # Linux -> Windows and Windows -> Linux
def test_menu_is_measured_on_the_other_computer_in_both_directions(device, monkeypatch, capsys):
    from fieldkit.peers import link
    seen = []

    def fake_call(msg, timeout=0, device=None):
        seen.append((msg, device))
        return {"ok": True, "host": device.upper(), "data": _rows()}
    monkeypatch.setattr(link, "call", fake_call)
    assert choice.main(["--device", device]) == 0
    assert seen == [({"verb": "probe", "name": "choice"}, device)]
    assert f"{device.upper()} (over the cable)" in capsys.readouterr().out
    r = choice.resolve("task", device=device, interactive=False, inbox=lambda *a: None)
    assert r["ok"] is False and r.get("needs_choice") and len(seen) == 2      # their menu, no hidden default


def test_an_unanswered_other_computer_is_an_error_not_a_local_guess(monkeypatch):
    from fieldkit.peers import link
    monkeypatch.setattr(link, "call", lambda *a, **k: {"ok": False, "error": "down"})
    assert choice.main(["--device", "vaio"]) == 1
    r = choice.resolve("task", device="vaio", interactive=False)
    assert r["ok"] is False and "did not send its menu" in r["why"]



def test_agent_sign_in_uses_only_the_numbered_installed_agent():
    from types import SimpleNamespace

    agents = [
        {"agent": "claude", "installed": True, "path": "/agent/claude"},
        {"agent": "kiro", "installed": False, "path": ""},
        {"agent": "codex", "installed": True, "path": "/agent/Codex CLI"},
        {"agent": "gorilla-opencode", "installed": True, "path": "/agent/gorilla-opencode"},
    ]
    calls = []
    prompts = []
    output = []
    answers = iter(("2", "2"))

    def ask(prompt):
        prompts.append(prompt)
        return next(answers)

    def run(argv):
        calls.append(argv)
        return SimpleNamespace(returncode=0)

    assert choice.sign_in(ask, output.append, lambda: agents, run) == 0
    assert "Alege" in prompts[-1]
    assert calls == [["/agent/Codex CLI", "login"]]
    assert all("kiro" not in line.lower() for line in output)

    answers = iter(("", "3"))
    calls.clear()
    assert choice.sign_in(ask, output.append, lambda: agents, run) == 0
    assert calls == [["/agent/gorilla-opencode", "login", "--chatgpt"]]

    for entries, expected in [(("", "1"), 3), (("0",), 0), (("", "99"), 2)]:
        answers = iter(entries)
        calls.clear()
        assert choice.sign_in(ask, output.append, lambda: agents, run) == expected
        assert calls == []


def test_agent_sign_in_requires_a_terminal(monkeypatch):
    monkeypatch.setattr(choice, "_tty", lambda: False)
    monkeypatch.setattr(choice, "sign_in", lambda: pytest.fail("must not sign in without a terminal"))
    assert choice.main(["--sign-in"]) == 2


def test_a_stale_name_a_provider_list_carries_never_reaches_the_menu():
    """P39: 0 stale model names in the menu, even when a list still carries one."""
    d = json.loads(json.dumps(choice.load()))
    stale = d["stale"][0]
    d["providers"]["anthropic"]["models"].append(stale)
    rows = choice.menu(data=d, finder=_found("claude"), http=lambda *a, **k: None)
    assert all(stale not in p["models"] for r in rows for p in r["providers"])
