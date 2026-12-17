"""G13.11: the roles table (fieldkit/lifecycle/profiles.yaml) decides the executor and helper of every agent, through the
real start path of each adapter (autopilot.run.agent_run: the choice check, the spend guard and the argv are real; only the
program and its process are faked). A failed try climbs the routing ladder. A seat on Opus still starts Sonnet workers."""
import pytest

from fieldkit.autopilot import run as ap_run
from fieldkit.core import contain
from fieldkit.lifecycle import models, profiles, roles, session_choice, slotfill

D = profiles.load()
AGENTS = ["claude", "antigravity", "codex", "gorilla-opencode"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "ap"))
    monkeypatch.setenv("FIELDKIT_MODEL_PROFILE", str(tmp_path / "active.json"))
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    for v in ("FIELDKIT_AUTOPILOT", "FIELDKIT_JOB_DIR"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(models, "agent_availability", lambda *a, **k: (True, "test"))
    monkeypatch.setattr(models, "availability", lambda *a, **k: (True, "test"))
    return tmp_path


def start(monkeypatch, agent, model, tmp_path):
    """Run the adapter's real start path; -> (result, the argv it built, or ['claude', model] for the claude path)."""
    seen = []

    class Out:
        rc, timed_out, out, err = 0, False, "{}", ""

    monkeypatch.setattr(contain, "run", lambda args, **kw: seen.append(args) or Out())
    monkeypatch.setattr(ap_run, "agent_exe", lambda ag: f"/bin/{ag}")
    monkeypatch.setattr(ap_run, "claude", lambda prompt, **kw: seen.append(["claude", kw["model"]]) or {"ok": True})
    res = ap_run.agent_run(agent, "do work", cwd=str(tmp_path), model=model, thinking="medium")
    return res, (seen[-1] if seen else [])


@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("role", ["executor", "helper"])
def test_each_agent_starts_the_model_the_table_names(env, monkeypatch, agent, role):
    want = profiles.roles_of(agent, D)[role]
    res, argv = start(monkeypatch, agent, want, env)
    assert res.get("ok") is True, res
    assert profiles.start_name(agent, want, D) in argv, (agent, role, want, argv)


def test_opencode_row_has_local_and_cloud_models_and_a_free_helper():
    r = profiles.roles_of("gorilla-opencode", D)
    assert D["agents"]["gorilla-opencode"]["ceiling"] == "claude-opus-5-5"
    assert D["models"][r["helper"]]["local"] is True
    assert profiles.model_price(r["helper"], D) == {"in": 0.0, "out": 0.0, "cache": None, "fast": None}
    assert profiles.model_price(r["executor"], D)["in"] > 0
    assert set(D["agents"]["gorilla-opencode"]["keys"]) >= {"orchestrator", "executor", "helper"}
    assert profiles.check_prices(D, "2026-12-16") == []


def test_the_climb_ladder_goes_up_on_a_failed_try_and_never_above_the_ceiling():
    text = "fix a typo in one docs file"
    ladder = [slotfill.triage("row", text, tries, opus_ok=True)[:2] for tries in range(4)]
    rank = {"sonnet": 0, "opus": 1}
    assert ladder[0][0] == "sonnet"
    assert ladder[1] != ladder[0], ladder                                    # a failed try moves at once, no day per rung
    assert rank[ladder[2][0]] >= rank[ladder[1][0]] >= rank[ladder[0][0]]    # never down
    assert ladder[2][0] == "opus"                                            # the second failure reaches Opus
    assert all(m in rank for m, _ in ladder)                                 # Fable stays the owner's command
    assert slotfill.triage("row", text, 3, opus_ok=False)[0] == "sonnet"     # no Opus allowed: Sonnet, never parked


def cmd(model):
    return f"fieldkit task start BRIEF.md --agent claude --model {model} --thinking high"


def seat(model):
    p = session_choice._path("seat")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"agent":"claude","model":"%s","thinking":"high"}' % model, encoding="utf-8")


def test_a_seat_on_opus_still_starts_a_sonnet_worker_and_a_helper(env):
    seat("claude-opus-5-5")
    for m in ("claude-sonnet-5-5", "claude-haiku-5-5"):
        assert session_choice.command_refusal(cmd(m), "seat") is None, m


def test_the_spend_guard_on_opus_and_fable_is_as_strict_as_before(env):
    seat("claude-sonnet-5-5")
    for m in ("claude-opus-5-5", "claude-fable-5-2"):                       # not the table's executor/helper: refused
        assert "MISMATCH" in (session_choice.command_refusal(cmd(m), "seat") or ""), m
    assert session_choice._table_allows("claude", "claude-fable-5-2") is False
    assert session_choice._table_allows("claude", "claude-opus-5-5") is False   # the orchestrator is not a worker
    assert session_choice._table_allows("codex", "claude-sonnet-5-5") is False
    with pytest.raises(ValueError):
        roles.worker_model("claude-opus-5-5")                                # the worker guard itself
    res = models.validate_agent_choice(agent="claude", model="claude-fable-5-2", thinking="high", role="worker")
    assert res["ok"] is False                                               # the spend guard refuses Fable
