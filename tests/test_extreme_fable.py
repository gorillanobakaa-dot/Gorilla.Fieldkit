"""The fourth model mode, extreme-fable (owner 2026-12-22): the top model is the brain and is never replaced. The
owner starts it at a terminal after a plain warning, types the most the brain may spend, and that ceiling is the
brain's money line. Below it the brain only compacts; at it the same lock holds, the owner is asked once, and nothing
takes the brain's place. Every other session keeps the usual line."""
import json

import pytest

from fieldkit.lifecycle import modelexception, profiles
from fieldkit.tokens import brain, budget, rotate, rotate_stop

D = profiles.load()
CFG = dict(rotate.DEFAULTS)
FACTS = {"source": "claude-code", "context_last": 300_000, "model": "claude-fable-5-2", "compactions": 2, "calls": 5}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODEL_PROFILE", str(tmp_path / "active.json"))
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rotate"))
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(tmp_path / "permanent_zero.json"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coordination"))
    monkeypatch.setenv("FIELDKIT_HOME", str(tmp_path / "home"))
    for k in ("FIELDKIT_AUTOPILOT", "FIELDKIT_JOB_DIR", "FIELDKIT_ROTATE", "FIELDKIT_LANG"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def start(ceiling="300", session=None, typed="extreme-fable"):
    said = []
    rc = profiles.use("extreme-fable", say=said.append, isatty=True, ceiling=ceiling, session=session,
                      ask=lambda prompt: typed)
    return rc, "\n".join(said)


def judged(session, usd, **more):
    return rotate.judged({**FACTS, "session": session, "usd": usd, **more}, CFG, compact=True)


def call(tp, command="", tool="Bash"):
    return {"transcript_path": str(tp), "tool_name": tool, "tool_input": {"command": command}}


def test_the_mode_names_the_top_model_as_the_brain_for_every_agent():
    m = D["modes"]["extreme-fable"]
    assert m["claude"] == {"orchestrator": "claude-fable-5-2", "executor": "claude-opus-5-6", "helper": "claude-haiku-5-5"}
    for agent in D["agents"]:
        assert set(m[agent]) == set(profiles.ROLES), agent
    assert m["antigravity"]["orchestrator"] == "gemini-4-carbon" and m["codex"]["orchestrator"] == "gpt-6.3-astra"
    assert m["ceiling"] == "required" and "extreme-fable" not in D["difficulty"]["levels"]


def test_a_model_cannot_start_it(env):
    said = []
    assert profiles.use("extreme-fable", say=said.append, isatty=False, ceiling="300", ask=lambda p: "extreme-fable") == 3
    assert "terminal" in "\n".join(said) and profiles.read_active() is None


def test_the_owner_is_warned_in_plain_words_before_anything_changes(env):
    rc, text = start()
    assert rc == 0
    assert "CAN DRAIN YOUR BANK ACCOUNT" in text and "an hour" in text and "$300" in text
    assert text.index("DRAIN") < text.index("ACTIVE MODE")


def test_no_ceiling_or_a_wrong_name_changes_nothing(env):
    assert start(ceiling="a lot")[0] == 2 and profiles.read_active() is None
    assert start(ceiling="0")[0] == 2 and profiles.read_active() is None
    rc, text = start(typed="yes")
    assert rc == 2 and "NOT STARTED" in text and profiles.read_active() is None
    assert modelexception.standing() is None                       # nothing was opened either


def test_dollars_or_hours_one_meter():
    rate = profiles.burn_rate("extreme-fable", D)
    assert rate == pytest.approx(17.0)
    assert profiles.parse_ceiling("300", rate) == 300 and profiles.parse_ceiling("$1,200.50", rate) == 1200.5
    assert profiles.parse_ceiling("6h", rate) == pytest.approx(6 * rate)
    assert profiles.parse_ceiling("2 hours", rate) == pytest.approx(2 * rate)
    for bad in ("", "abc", "-5", "0", "inf", "6h" if False else "h"):
        assert profiles.parse_ceiling(bad, rate) is None, bad


def test_started_it_records_the_ceiling_and_workers_run_on_opus(env):
    assert start(ceiling="6h")[0] == 0
    a = profiles.read_active()
    assert a["mode"] == "extreme-fable" and a["ceiling_usd"] == pytest.approx(102.0) and a["brain"] == ""
    assert a["brain_models"] == ["claude-fable-5-2", "gemini-4-carbon", "gpt-6.3-astra"]
    assert profiles.worker_default("claude") == "claude-opus-5-6"   # owner 2026-12-23 (inbox 650): profiles on Opus 5.6
    assert modelexception.standing()["model"] == "claude-opus-5-6"   # Fable is opened, the workers' choice is Opus


def test_only_one_session_is_the_brain_and_only_on_the_top_model(env):
    start()
    assert brain.claim("s-sonnet", "claude-sonnet-5-5") is False and brain.ceiling("s-sonnet") is None
    assert brain.claim("s-brain", "claude-fable-5-2") is True
    assert brain.claim("s-second", "claude-fable-5-2") is False
    assert brain.ceiling("s-brain") == 300 and brain.ceiling("s-second") is None


def test_the_owner_can_name_the_brain(env):
    start(session="s-named")
    assert brain.ceiling("s-named") == 300 and brain.claim("s-other", "claude-fable-5-2") is False


def test_no_mode_no_brain(env):
    assert brain.active() is None and brain.claim("s", "claude-fable-5-2") is False and brain.ceiling("s") is None
    profiles.use("budget", say=lambda *_: None)
    assert brain.active() is None and brain.claim("s", "claude-fable-5-2") is False


def test_below_the_ceiling_the_brain_only_compacts_over_the_usual_money_line(env):
    start(session="s-brain")
    row = judged("s-brain", 91.70)
    assert row["level"] == "COMPACT" and row["ceiling"] == 300
    assert "brain of extreme fable" in row["why"][-1] and not any(">= ROTATE" in w for w in row["why"])
    assert judged("s-brain", 10.0, context_last=10_000)["level"] == "OK"


def test_every_other_session_keeps_the_usual_money_line(env):
    start(session="s-brain")
    row = judged("s-worker", 91.70)
    assert row["level"] == "ROTATE" and row["ceiling"] is None and "$75.00" in " ".join(row["why"])


def test_at_the_ceiling_the_money_guard_holds_for_the_brain(env):
    start(session="s-brain")
    row = judged("s-brain", 300.0)
    assert row["level"] == "ROTATE" and "ceiling $300" in row["why"][0] and "no other model" in row["why"][0]
    assert judged("s-brain", 299.99)["level"] == "COMPACT"


def test_the_ceiling_holds_for_a_brain_that_sits_in_the_zero_seat(env):
    (env / "permanent_zero.json").write_text(json.dumps({"transcripts": ["s-brain"]}), encoding="utf-8")
    assert judged("s-brain", 500.0)["level"] == "COMPACT"           # the seat alone: never rotates, no line
    start(session="s-brain")
    assert judged("s-brain", 500.0)["level"] == "ROTATE"
    tp = env / "s-brain.jsonl"
    tp.write_text("", encoding="utf-8")
    rotate_stop.write_mark(env / "rotate" / "said" / "s-brain.json",
                           {"level": "ROTATE", "t": 0, "owner": False, "how": "sidebar", "ceiling": 300.0, "usd": 500.0})
    assert "EXTREME FABLE PAUSED" in rotate_stop.stop_refusal(call(tp, tool="Read"))


def _paused(env, usd=300.4):
    start(session="s-brain")
    tp = env / "s-brain.jsonl"
    tp.write_text("", encoding="utf-8")
    rotate_stop.write_mark(env / "rotate" / "said" / "s-brain.json",
                           {"level": "ROTATE", "t": 0, "owner": False, "how": "sidebar", "ceiling": 300.0, "usd": usd})
    return tp


def test_the_paused_brain_may_write_down_and_ask_but_nothing_takes_its_place(env):
    tp = _paused(env)
    text = rotate_stop.stop_refusal(call(tp, tool="Read"))
    assert "EXTREME FABLE PAUSED" in text and "$300.40" in text and "fk profile ceiling" in text
    assert "fieldkit override" not in text
    for ok in ("python -m fieldkit inbox list", "python -m fieldkit sitrep check F.md", "git commit -m x", "git status"):
        assert rotate_stop.stop_refusal(call(tp, ok)) is None, ok
    for no in ("python -m fieldkit rotate handover --title x", "python -m fieldkit task start B.md", "python -m pytest",
               "python -m fieldkit override rotate-stop --why x", "python -m fieldkit models profile ceiling 900"):
        assert "PAUSED" in (rotate_stop.stop_refusal(call(tp, no)) or ""), no
    assert "PAUSED" in rotate_stop.stop_refusal(call(tp, tool="mcp__ccd_session__start_session"))


def test_only_the_owner_raises_the_ceiling_and_the_brain_goes_on(env):
    tp = _paused(env)
    said = []
    assert profiles.set_ceiling("600", say=said.append, isatty=False) == 3 and brain.ceiling("s-brain") == 300
    assert rotate_stop.stop_refusal(call(tp, tool="Read")) is not None
    assert profiles.set_ceiling("600", say=said.append, isatty=True) == 0 and brain.ceiling("s-brain") == 600
    assert rotate_stop.stop_refusal(call(tp, tool="Read")) is None
    assert judged("s-brain", 300.4)["level"] == "COMPACT"
    assert profiles.set_ceiling("nonsense", say=said.append, isatty=True) == 2 and brain.ceiling("s-brain") == 600


def test_the_ceiling_command_needs_a_mode_with_a_ceiling(env):
    said = []
    assert profiles.set_ceiling("600", say=said.append, isatty=True) == 2 and "extreme-fable" in said[-1]


def test_the_owner_is_asked_once_per_ceiling_with_the_command_that_raises_it(env):
    asked = []
    row = {"ceiling": 300.0, "usd": 300.4, "session": "s-brain", "title": "The audit"}
    line = rotate.ask_ceiling(row, add=lambda *a, **k: asked.append((a, k)))
    (title, why, command), kw = asked[0]
    assert "asked" in line and title == "Extreme fable reached its ceiling of $300: raise it?"
    assert command == "fk profile ceiling 600" and kw == {"kind": "hardline"} and "no other model" in why
    title2 = []
    rotate.ask_ceiling({**row, "ceiling": 600.0}, add=lambda *a, **k: title2.append(a[0]))
    assert title2[0] != title                                       # a raised ceiling asks anew, the same one does not

    def broken(*a, **k):
        raise OSError("disk full")
    assert "could not be filed" in rotate.ask_ceiling(row, add=broken)


def test_the_budget_lines_follow_the_ceiling_and_write_no_handover_for_the_brain(env, monkeypatch):
    start(session="s-brain")
    row = judged("s-brain", 285.0)
    assert budget.fraction(row, CFG) == pytest.approx(0.95)
    monkeypatch.setattr(budget, "prepare_successor", lambda *a, **k: pytest.fail("a handover was prepared for the brain"))
    text = budget.lines(row, str(env / "s-brain.jsonl"), CFG)
    assert "brain of extreme fable" in text and "no handover" in text and "$300" in text
    assert budget.fraction(judged("s-worker", 67.5), CFG) == pytest.approx(0.9)


def test_the_stop_words_name_the_meter_that_tripped():
    money = {"session": "s", "source": "claude-code", "context_last": 186_000, "usd": 67.64, "compactable": True}
    assert budget.used_text(money, CFG) == "$67.64 of the $75 money line"
    tokens = {"session": "s", "source": "claude-code", "context_last": 140_000, "usd": 5.0}
    assert budget.used_text(tokens, CFG) == "140,000 tokens"
    assert "{used}" in budget.STOP_TEXT and "tokens" not in budget.STOP_TEXT


def test_the_money_lock_offers_no_override_it_refuses():
    from fieldkit.autopilot import override, toolrouter
    assert override.gate_class("rotate-stop") == "hardline"
    assert toolrouter._hint("rotate-stop", "REFUSED") == "REFUSED"
    assert rotate_stop.HANDOVER_CMD.search("python -m fieldkit override rotate-stop --why x") is None


def test_fable_is_judged_against_its_real_window():
    cfg = rotate.cfg_for_source("claude-code", CFG)
    assert rotate.window_of("claude-fable-5-2", cfg) == 400_000
    assert rotate.window_of("claude-opus-5-5", cfg) == 200_000
    assert rotate.ctx_lines(400_000, cfg)[1] == 300_000


def test_the_last_resort_successor_keeps_the_sessions_model(monkeypatch):
    seen = []

    class R:
        def __init__(self, rc):
            self.returncode, self.stdout, self.stderr = rc, "started T-1", "refused"

    from fieldkit import proc as fkproc
    monkeypatch.setattr(budget, "_caller_model", lambda: "claude-opus-5-5")
    monkeypatch.setattr(fkproc, "run", lambda argv, **k: seen.append(argv[-3:]) or R(0))
    budget._headless_sonnet("B.md")
    assert seen == [["--model", "claude-opus-5-5", "--pin"]]
    seen.clear()
    monkeypatch.setattr(fkproc, "run", lambda argv, **k: seen.append(argv[-3:]) or R(1 if "claude-opus-5-5" in argv else 0))
    budget._headless_sonnet("B.md")
    assert [s[1] for s in seen] == ["claude-opus-5-5", "sonnet"]    # refused on that model: Sonnet, as before
    seen.clear()
    monkeypatch.setattr(budget, "_caller_model", lambda: None)
    budget._headless_sonnet("B.md")
    assert seen == [["--model", "sonnet", "--pin"]]


def test_leaving_the_mode_drops_the_ceiling_and_closes_what_it_opened(env):
    start(session="s-brain")
    said = []
    assert profiles.use("economy", say=said.append) == 0
    assert brain.ceiling("s-brain") is None and modelexception.standing() is None
    assert judged("s-brain", 91.70)["level"] == "ROTATE"
    assert any("ceiling is gone" in s for s in said)


def test_show_says_the_ceiling_and_who_the_brain_is(env):
    start(session="s-named")
    text = profiles.show()
    assert "extreme-fable" in text and "$300" in text and "s-named" in text


def test_the_words_exist_in_the_five_languages(env, monkeypatch):
    import yaml
    d = yaml.safe_load(profiles.WORDS.read_text(encoding="utf-8"))
    assert set(d) == {"en", "es", "it", "pt", "ro"}
    for lang, words in d.items():
        assert set(words) == set(d["en"]), lang
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    from fieldkit.core import uilang
    if uilang.pick() == "ro":
        assert "CONTUL" in start()[1]


def test_the_command_line_takes_the_ceiling_and_refuses_without_a_terminal(env, capsys):
    assert profiles.main(["use", "extreme-fable", "--ceiling", "300"]) == 3      # pytest has no terminal on stdin
    assert "terminal" in capsys.readouterr().out and profiles.read_active() is None
    assert profiles.main(["ceiling"]) == 2 and profiles.main(["ceiling", "600"]) == 2


def test_a_broken_check_still_lets_the_handover_run(env, monkeypatch):
    tp = env / "s-x.jsonl"
    tp.write_text("", encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("the check broke")
    monkeypatch.setattr(rotate_stop, "permanent_zero", boom)
    assert rotate_stop.stop_refusal(call(tp, "python -m fieldkit rotate handover --title x")) is None
    assert "ROTATION STOP" in rotate_stop.stop_refusal(call(tp, "python -m pytest"))
