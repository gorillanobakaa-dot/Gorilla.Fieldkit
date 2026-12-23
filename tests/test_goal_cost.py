"""goal cost (G15.38): the warning before /goal exists for every agent, its numbers come from goal_cost.yaml and nowhere
else, it reaches the hooks, it never blocks, and `fk goal.cost SESSION` prices turns by what started them."""
import json
import re
import shutil

import pytest

from fieldkit.tokens import goal_cost as g

PROVEN = "A session-scoped Stop hook is now active with condition: \"keep going\". Briefly acknowledge the goal."


@pytest.fixture(autouse=True)
def stamps(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "_stamp", lambda session: tmp_path / "warned" / str(session))
    monkeypatch.setenv("FIELDKIT_LANG", "en")


def numbers(text):
    return {n.replace(",", "") for n in re.findall(r"\d(?:[\d,]*\d)?(?:\.\d+)?", text)}


def allowed(data):
    m = data["measured"]
    out = {str(m["turns"]), str(m["days"]), str(m["million_tokens"]), f"{m['usd']:.0f}"}
    for s in data["scenarios"]:
        out.add(g.dollars(s["usd"]).replace(",", ""))
        out.add(f"{s['context_tokens'] * s['calls'] / 1e6:.0f}")
    return out


def test_every_agent_has_a_command_an_off_switch_and_a_way_to_catch_it():
    data = g.load()
    assert {"claude", "codex", "gemini", "antigravity", "opencode"} <= set(data["agents"])
    for name, a in data["agents"].items():
        assert a["command"].startswith("/") and a["off"].startswith("/") and a["hook"] and a["fallback"], name
        assert a["match"], name
        assert g.matches(data, name, a["command"] + " do the work") == "command", name


def test_the_warning_is_firm_plain_and_names_the_exact_off_command():
    data = g.load()
    for agent, a in data["agents"].items():
        text = g.warning(data, agent)
        assert a["off"] in text and "Are you sure" in text and "never blocks" in text
        assert "WARNING" in text and "$" in text
        assert len(text.splitlines()) <= 7                      # readable in five seconds


def test_every_number_in_the_warning_comes_from_the_data_file():
    data = g.load()
    for lang in data["text"]:
        text = g.warning(data, "claude", lang)
        extra = numbers(text) - allowed(data)
        assert not extra, f"{lang}: numbers not in goal_cost.yaml: {extra}"
    data["measured"]["usd"] = 99.0
    data["scenarios"][1]["usd"] = 777.0
    changed = g.warning(data, "claude")
    assert "$99" in changed and "$777" in changed               # change the data, the warning follows


def test_the_scenarios_are_the_measured_ones_and_the_prices_are_not_kept_here():
    data = g.load()
    by = {s["id"]: s["usd"] for s in data["scenarios"]}
    assert by == {"ours": 60.28, "default": 122.01, "full": 215.37, "cold": 4200}
    assert data["measured"]["turns"] == 135 and data["measured"]["usd"] == 60.59
    assert "cache_read:" not in g.DATA.read_text(encoding="utf-8").split("scenarios:")[0]


def test_another_model_rescales_by_the_price_table_and_unknown_models_never_guess():
    data = g.load()
    cold = next(s for s in data["scenarios"] if s["id"] == "cold")
    assert g.scenario_usd(data, cold) == 4200
    sonnet = g.scenario_usd(data, cold, "claude-sonnet-5-5")
    assert 0 < sonnet < 4200                                    # cheaper model, from prices.json
    assert g.scenario_usd(data, cold, "no-such-model") is None   # no saved price: never a guess
    assert g.scenario_usd(data, cold, "gpt-6.2-sol") < 4200        # Codex / OpenAI, from prices.json
    assert g._price("gemini-4-neon") and g._price("gemini-4-hydrogen")  # Antigravity models are priced too
    assert g._codex_price("gpt-6.1-terra")["cache_read"] == 0.05     # the models.yaml table is the fallback
    unknown = g.warning(data, "codex", "en", "no-such-model")
    assert "price unknown, see `fk profile check`" in unknown and "million tokens" in unknown
    assert "$" not in unknown.split("\n")[2]                         # no dollar figure for a model with no price
    assert "claude-sonnet-5-5" in g.warning(data, "claude", "en", "claude-sonnet-5-5")


def test_romanian_and_unknown_languages():
    assert "ATENTIE" in g.warning(lang="ro")
    assert g.warning(lang="xx") == g.warning(lang="en")
    assert g.language({"FIELDKIT_LANG": "ro_RO.UTF-8"}) == "ro"
    assert g.language({"LANG": "ro_RO.UTF-8"}) in ("en", "es", "it", "pt", "ro")   # never from the computer's language


def test_claude_hook_warns_at_the_proven_prompt_and_stays_quiet_otherwise():
    call = {"session_id": "s1", "prompt": PROVEN}
    assert "/goal off" in g.hook_line(call, "UserPromptSubmit")
    assert g.hook_line({"session_id": "s1", "prompt": "fix the bug"}, "UserPromptSubmit") == ""
    assert g.hook_line({"session_id": "s1", "prompt": "/goal keep going"}, "PreToolUse") == ""
    assert g.hook_line({"session_id": "s1", "prompt": "/goal keep going"}, "UserPromptSubmit")  # said at every /goal
    assert g.hook_line({"session_id": "s1", "prompt": "/goal again"}, "UserPromptSubmit")


def test_the_fallback_warns_once_per_session_at_the_first_restart():
    call = {"session_id": "s2", "prompt": "Stop hook feedback:\n[keep going]"}
    assert "Are you sure" in g.hook_line(call, "UserPromptSubmit")
    assert g.hook_line(call, "UserPromptSubmit") == ""
    assert g.hook_line({"session_id": "s3", "prompt": "Goal check-in: keep going"}, "UserPromptSubmit")


def test_the_standalone_hook_never_blocks(capsys):
    import io
    g.hook(io.StringIO(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s4", "prompt": PROVEN})))
    out = json.loads(capsys.readouterr().out)
    assert out["systemMessage"] == out["hookSpecificOutput"]["additionalContext"]       # the person and the model
    assert not ({"decision", "continue", "permissionDecision"} & set(out))
    assert g.hook(io.StringIO("not json")) == 0                                          # a bad call is silent


def test_the_claude_room_hook_carries_the_warning():
    from fieldkit.autopilot import room
    call = {"session_id": "s5", "prompt": PROVEN}
    assert "Are you sure" in room._goalcost(call, "UserPromptSubmit")
    assert call["_goal_warning"]                                # hook() prints it as the person's systemMessage
    assert room._goalcost({"session_id": "s5", "prompt": "hello"}, "UserPromptSubmit") == ""


@pytest.mark.parametrize("agent,event", [("codex", "UserPromptSubmit"), ("gemini", "BeforeAgent"),
                                         ("antigravity", "PreInvocation")])
def test_the_other_agents_hooks_carry_the_warning(agent, event):
    from fieldkit.zero import hooks
    raw = {"session_id": f"{agent}-session-1", "conversationId": f"{agent}-session-1", "prompt": "/goal finish everything", "hook_event_name": event}
    out = hooks.receive(agent, event, raw, receive_line=lambda call, ev: "")
    text = json.dumps(out)
    assert "Are you sure" in text and g.load()["agents"][agent]["off"] in text
    quiet = hooks.receive(agent, event, {**raw, "prompt": "hello"}, receive_line=lambda call, ev: "")
    assert "Are you sure" not in json.dumps(quiet)


def _line(kind, at, **kw):
    return json.dumps({"type": kind, "timestamp": at, "isSidechain": False, **kw})


def _assistant(at, mid, out_tokens):
    return _line("assistant", at, uuid=mid, message={"id": mid, "model": "claude-opus-5-5", "usage": {
        "input_tokens": 10, "output_tokens": out_tokens, "cache_read_input_tokens": 100_000,
        "cache_creation_input_tokens": 0}})


def _user(at, text):
    return _line("user", at, message={"role": "user", "content": text})


def test_goal_cost_prices_turns_by_what_started_them_with_the_one_price_table(tmp_path):
    from fieldkit.lifecycle import scorecard_cost as c
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join([
        _user("2026-12-10T10:00:00Z", "please build it"), _assistant("2026-12-10T10:00:05Z", "m1", 100),
        _user("2026-12-10T10:01:00Z", "Stop hook feedback:\n[keep going]"), _assistant("2026-12-10T10:01:05Z", "m2", 200),
        _user("2026-12-10T10:02:00Z", "Stop hook feedback:\n[keep going]"), _assistant("2026-12-10T10:02:05Z", "m3", 300),
        _user("2026-12-10T10:03:00Z", "<task-notification>\n<task-id>x</task-id>"), _assistant("2026-12-10T10:03:05Z", "m4", 50),
    ]) + "\n", encoding="utf-8")
    res = g.measure(f)
    assert (res["owner"]["turns"], res["goal"]["turns"], res["background"]["turns"]) == (1, 2, 1)
    assert res["goal"]["calls"] == 2
    price = c.price_of(c.prices(), "claude-opus-5-5", "2026-12-10")
    one = lambda out: c.dollars(c.tokens({"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 100_000}), price)
    assert res["goal"]["usd"] == pytest.approx(one(200) + one(300))
    assert "The /goal Stop hook" in g.table(res)
    row = json.loads(g.log("s", res, tmp_path / "goal-cost.jsonl").read_text(encoding="utf-8"))
    assert row["session"] == "s" and row["goal"]["turns"] == 2


def test_refresh_rewrites_only_the_measured_numbers(tmp_path):
    copy = tmp_path / "goal_cost.yaml"
    shutil.copy(g.DATA, copy)
    res = {o: {"turns": 0, "calls": 0, "tokens": 0, "usd": 0.0} for o in g.ORIGINS}
    res["goal"] = {"turns": 7, "calls": 70, "tokens": 12_300_000, "usd": 4.5}
    g.refresh(res, "abcdef123456", copy)
    data = g.load(copy)
    assert (data["measured"]["turns"], data["measured"]["calls"], data["measured"]["usd"]) == (7, 70, 4.5)
    assert data["measured"]["million_tokens"] == 12.3 and data["measured"]["session"] == "abcdef12"
    assert data["scenarios"] == g.load()["scenarios"] and data["text"] == g.load()["text"]


def test_the_prefilter_covers_every_pattern_of_the_yaml():
    """G19.21: a prompt the prefilter drops must be one no yaml pattern can match."""
    data = g.load()
    for agent, a in data["agents"].items():
        for pat in (a.get("match") or []) + (a.get("fallback_match") or []):
            words = re.findall(r"/goal|/loop|Stop hook|Goal check-in|\(goal\|loop\)|/\(goal\|loop\)|A session-scoped|command-name>/goal", pat)
            assert words, f"{agent}: {pat} is not covered by g.MAYBE"
    assert g.hook_line({"prompt": "fix the bug"}, "UserPromptSubmit") == ""


def test_an_ordinary_prompt_imports_no_yaml(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("load() called for an ordinary prompt")
    monkeypatch.setattr(g, "load", boom)
    assert g.hook_line({"prompt": "please fix the bug"}, "UserPromptSubmit") == ""
