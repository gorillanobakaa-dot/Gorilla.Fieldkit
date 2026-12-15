"""I-56 points 2 and 3 (owner, 2026-12-10): a signed standing model policy, a per-job ladder inside a budget, and
refusals that degrade to Sonnet instead of halting. A model can neither sign nor widen the policy."""
import json
import os
import subprocess
import sys
import time
from datetime import date, timedelta

import pytest

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import modelpolicy as mp

ed = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
from cryptography.hazmat.primitives import serialization  # noqa: E402

START = "mcp__ccd_session__start_session"


@pytest.fixture
def owner(tmp_path, monkeypatch):
    """A signing key pinned as the owner's, a strikes store of the test's own, and a prove() that signs like
    ownerproof.prove (the passphrase step is ownerproof's own tests)."""
    monkeypatch.setenv("FIELDKIT_MODEL_POLICY_DIR", str(tmp_path / "policy"))
    monkeypatch.setenv("FIELDKIT_PARKED_FILE", str(tmp_path / "parked.json"))
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lifecycle"))
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    k = ed.Ed25519PrivateKey.generate()
    raw = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    fp = mp.fingerprint(raw)
    monkeypatch.setattr(mp, "trusted_keys", lambda: {fp: raw})
    monkeypatch.setattr(mp, "pr_states", lambda branch: ["OPEN"])        # the job's PR is open (GitHub not asked)

    def prove(action):
        at = time.strftime("%Y-%m-%d %H:%M:%S")
        return {"ok": True, "key": fp, "at": at, "sig": k.sign(f"{mp.DOMAIN}\n{at}\n{action}".encode()).hex()}
    return prove


def _sign(prove, **kw):
    return mp.sign(confirm=True, prove=prove, say=lambda *_: None, **kw)


def _strikes(tmp_path, branch, models):
    (tmp_path / "parked.json").write_text(json.dumps(
        {"strikes": {branch: {"rounds": [{"model": m} for m in models]}}, "parked": {}, "log": []}), encoding="utf-8")


def _start(model, prompt="do G9.3 on branch g/job-1", title="G9.3", tool=START, **more):
    return {"tool_name": tool, "tool_input": dict({"model": model, "prompt": prompt, "title": title}, **more)}


def _reason(call):
    out = toolrouter.verdict(call)
    return (out or {}).get("hookSpecificOutput", {}).get("permissionDecisionReason", "") if out else ""


def test_without_a_policy_the_refusal_degrades_to_the_exact_sonnet_call_and_queues_the_wish(owner):
    why = _reason(_start("claude-opus-5-5"))
    assert "DEGRADE" in why and 'model="claude-sonnet-5-5"' in why and "start_session(" in why
    assert "morning review" in why
    wishes = mp.wishes()
    assert [w["model"] for w in wishes] == ["claude-opus-5-5"] and wishes[0]["started_on"] == "claude-sonnet-5-5"
    _reason(_start("claude-opus-5-5"))                                   # the same wish the same day is one row
    assert len(mp.wishes()) == 1
    assert any("claude-opus-5-5" in line for line in mp.wish_lines())
    helper = _reason(_start("claude-opus-5-5", tool="Agent"))            # a helper degrades to Haiku, no wish
    assert 'model="claude-haiku-5-5"' in helper and len(mp.wishes()) == 1


def test_two_red_rounds_of_the_jobs_own_branch_let_one_worker_climb_to_opus_never_a_helper(owner, tmp_path):
    assert _sign(owner) == 0
    _strikes(tmp_path, "g/job-1", ["sonnet"])
    assert not mp.decide(_start("claude-opus-5-5")["tool_input"])["grant"]
    _strikes(tmp_path, "g/job-1", ["sonnet", "sonnet"])
    assert toolrouter._model_guard(_start("claude-opus-5-5")) is None
    assert toolrouter._model_guard(_start("claude-opus-5-5", tool="Agent")) == toolrouter.MODEL_WHY
    assert not mp.decide(_start("claude-opus-5-5", prompt="another job, branch g/other")["tool_input"])["grant"]
    rows = [json.loads(x) for x in mp.escalations_path().read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["rung"] == "mid" and rows[0]["branch"] == "g/job-1"


def test_a_security_tag_climbs_to_opus_but_fable_needs_two_red_rounds_on_opus(owner, tmp_path):
    assert _sign(owner) == 0
    tagged = "fix the guard\ntags: security\nbranch g/job-2"
    assert mp.decide(_start("claude-opus-5-5", prompt=tagged)["tool_input"])["grant"]
    assert not mp.decide(_start("claude-fable-5-2", prompt=tagged)["tool_input"])["grant"]
    _strikes(tmp_path, "g/job-2", ["sonnet", "sonnet", "opus"])
    assert not mp.decide(_start("claude-fable-5-2", prompt=tagged)["tool_input"])["grant"]
    _strikes(tmp_path, "g/job-2", ["sonnet", "sonnet", "opus", "claude-opus-5-5"])
    assert mp.decide(_start("claude-fable-5-2", prompt=tagged)["tool_input"])["grant"]


def test_the_budget_is_checked_against_the_spend_ledger(owner, tmp_path):
    assert _sign(owner) == 0
    _strikes(tmp_path, "g/job-1", ["sonnet", "sonnet"])
    got = [mp.decide(_start("claude-opus-5-5")["tool_input"])["grant"] for _ in range(6)]
    assert got == [True] * 4 + [False] * 2                               # per_day 4 in the packaged policy
    assert "budget is spent" in mp.decide(_start("claude-opus-5-5")["tool_input"])["why"]
    spend = [json.loads(x) for x in (tmp_path / "lifecycle" / mp.SPEND_LEDGER).read_text(encoding="utf-8").splitlines()]
    assert len(spend) == 4 and {r["verdict"] for r in spend} == {"policy-ladder"}
    assert {(r["job"], r["cost"], r["provider"]) for r in spend} == {("g/job-1", 15.0, "anthropic")}
    assert any("cost 15" in line for line in mp.wish_lines())          # the morning digest names job, reason, cost
    mp.escalations_path().unlink()                                       # a log removed does not reset the budget
    assert not mp.decide(_start("claude-opus-5-5")["tool_input"])["grant"]
    later = time.time() + 2 * 86400
    assert mp.decide(_start("claude-opus-5-5")["tool_input"], now=later)["grant"]


def test_an_edited_unsigned_untrusted_or_expired_policy_grants_nothing(owner, tmp_path, monkeypatch):
    _strikes(tmp_path, "g/job-1", ["sonnet", "sonnet"])
    ti = _start("claude-opus-5-5")["tool_input"]
    assert not mp.decide(ti)["grant"]                                    # nothing signed
    assert _sign(owner) == 0
    assert mp.verify()[0]
    pol = json.loads(mp.policy_path().read_text(encoding="utf-8"))
    pol["budget"]["mid"]["per_day"] = 999                           # a model widens it
    mp.policy_path().write_text(json.dumps(pol, indent=1) + "\n", encoding="utf-8")
    pol_, why = mp.verify()
    assert pol_ is None and "changed" in why and not mp.decide(ti)["grant"]
    assert _sign(owner) == 0                                             # the owner re-signs the wider one
    assert mp.verify()[0]
    assert mp.verify(today=date.today() + timedelta(days=181))[0] is None   # valid_days 180 in the packaged policy
    monkeypatch.setattr(mp, "trusted_keys", lambda: {})
    assert mp.verify()[0] is None and not mp.decide(ti)["grant"]


def test_only_the_owner_at_a_terminal_signs_for_the_duration_the_owner_chooses(owner, monkeypatch, tmp_path):
    assert mp.sign(isatty=False, prove=owner, say=lambda *_: None) == 3
    assert not mp.policy_path().exists()
    assert mp.sign(confirm=True, prove=lambda a: {"ok": False, "why": "wrong passphrase"}, say=lambda *_: None) == 3
    assert not mp.policy_path().exists()
    monkeypatch.setenv("FIELDKIT_AUTOPILOT", "1")
    assert _sign(owner) == 3
    monkeypatch.delenv("FIELDKIT_AUTOPILOT")
    assert _sign(owner, days=0) == 2
    assert _sign(owner, days=3650) == 0                                  # owner decision 2026-12-10: no cap on the owner
    assert mp.verify(today=date.today() + timedelta(days=3000))[0]
    assert _sign(owner, days=mp.UNTIL_REVOKED) == 0
    assert mp.verify(today=date.today() + timedelta(days=99999))[0]
    assert mp.revoke(say=lambda *_: None) == 0 and mp.verify()[0] is None


def test_a_model_cannot_write_the_policy_folder():
    for call in ({"tool_name": "Write", "tool_input": {"file_path": "D:\\data\\.fieldkit\\model-policy\\policy.json"}},
                 {"tool_name": "Edit", "tool_input": {"file_path": "/srv/fk/.fieldkit/model-policy/policy.seal.json"}},
                 {"tool_name": "Bash", "tool_input": {"command": "cp p.json ~/.fieldkit/model-policy/policy.json"}}):
        assert toolrouter._exception_tamper(call), call
    assert toolrouter._exception_tamper({"tool_name": "Bash", "tool_input": {"command": "fieldkit models policy show"}}) is None


def test_the_one_day_exception_still_works_beside_the_policy(owner, monkeypatch, tmp_path):
    from fieldkit.lifecycle import modelexception as mx
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    assert toolrouter._model_guard(_start("claude-opus-5-5")) == toolrouter.MODEL_WHY
    assert mx.allow("opus-5-5", "serious", hours=1, confirm=True, say=lambda *_: None) == 0
    assert toolrouter._model_guard(_start("claude-opus-5-5")) is None


def test_the_tiers_hold_for_every_agent_not_one_vendor():
    pol = json.loads(mp.TEMPLATE.read_text(encoding="utf-8"))
    for provider in ("anthropic", "openai", "google", "amazon", "ibm-bob", "aggie"):
        assert any(provider in (pol["tiers"][t] or {}) for t in ("top", "mid", "worker")), provider
    assert set(pol["tiers"]["free"]) >= {"lmstudio", "ollama"}
    assert mp.tier_of("claude-opus-5-5") == ("mid", "anthropic") and mp.tier_of("claude-fable-5-2")[0] == "top"
    assert mp.tier_of("gpt-5.6-terra") == ("mid", "openai") and mp.tier_of("gemini-4-carbon-high") == ("mid", "google")
    assert mp.tier_of("gemini-4-hydrogen-low") == ("worker", "google") and mp.tier_of("gemini-4-neon-low")[0] == "worker"  # 1.5/3 vs 4/20 per 1M, web check 2026-12-14
    assert mp.tier_of("claude-sonnet-5-5")[0] == "worker" and mp.tier_of("gpt-5.5")[0] == "top"  # $5/$30 per 1M, same as gpt-5.6-sol (OpenAI price page 2026-12-14)


def test_over_budget_the_job_drops_to_sonnet_and_continues(owner, tmp_path):
    assert _sign(owner) == 0
    _strikes(tmp_path, "g/job-1", ["sonnet", "sonnet"])
    for _ in range(4):                                                   # per_day 4 in the packaged policy
        assert toolrouter._model_guard(_start("claude-opus-5-5")) is None
    why = _reason(_start("claude-opus-5-5"))
    assert "DEGRADE" in why and 'model="claude-sonnet-5-5"' in why


def test_the_grant_ends_when_the_jobs_pr_merges_or_closes(owner, tmp_path, monkeypatch):
    assert _sign(owner) == 0
    _strikes(tmp_path, "g/job-1", ["sonnet", "sonnet"])
    ti = _start("claude-opus-5-5")["tool_input"]
    assert mp.decide(ti)["grant"]
    monkeypatch.setattr(mp, "pr_states", lambda branch: [])               # no PR yet: the job is open
    assert mp.decide(ti)["grant"]
    for states in (["MERGED"], ["CLOSED"], ["CLOSED", "MERGED"]):
        monkeypatch.setattr(mp, "pr_states", lambda branch, s=states: s)
        r = mp.decide(ti)
        assert not r["grant"] and "grant ended" in r["why"], states
    monkeypatch.setattr(mp, "pr_states", lambda branch: None)             # GitHub cannot be asked: fail closed
    assert not mp.decide(ti)["grant"]
    assert "DEGRADE" in _reason(_start("claude-opus-5-5"))


def test_an_empty_tier_is_unsupported_never_skipped_or_another_tier(owner, tmp_path):
    assert set(mp.unsupported_providers()) >= {"ibm-bob", "aggie"}
    assert mp.tier_of("ibm-bob-large") == (mp.UNSUPPORTED, "ibm-bob") and mp.tier_of("aggie-pro")[0] == mp.UNSUPPORTED
    assert any("aggie" in line and "unsupported: no model names known" in line for line in mp.tier_lines())
    assert _sign(owner) == 0
    r = mp.decide(_start("aggie-pro")["tool_input"])
    assert not r["grant"] and "unsupported: no model names known" in r["why"]
    spend = [json.loads(x) for x in (tmp_path / "lifecycle" / mp.SPEND_LEDGER).read_text(encoding="utf-8").splitlines()]
    assert spend[-1]["verdict"] == mp.UNSUPPORTED and spend[-1]["provider"] == "aggie"


def test_the_copies_stay_equal_to_their_sources():
    from fieldkit.lifecycle import models
    from fieldkit.mandate import mandate
    assert mp.fingerprint(b"\x01" * 32) == mandate.fingerprint(b"\x01" * 32)
    assert mp.SPEND_LEDGER == models.load()["ledger"]
    pol = json.loads(mp.TEMPLATE.read_text(encoding="utf-8"))
    assert [r["tier"] for r in pol["rungs"]] == ["mid", "top"] and pol["default_worker"].endswith("sonnet-5-5")
    import inspect
    from pathlib import Path
    from fieldkit.autopilot import hardlines, inbox
    assert mp.agent_ledger_path().name == inbox.ledger_file().name       # tests isolate inbox's own path
    assert 'Path.home() / ".fieldkit" / "autopilot"' in inspect.getsource(hardlines)
    assert "FIELDKIT_AUTOPILOT_STATE" in inspect.getsource(hardlines)


def test_a_refused_premium_start_in_the_hook_process_loads_no_yaml(tmp_path):
    c = json.dumps(_start("claude-opus-5-5"))
    code = ("import sys,json;from fieldkit.autopilot import toolrouter;toolrouter.verdict(json.loads(sys.argv[1]));"
            "print(json.dumps({'yaml': 'yaml' in sys.modules}))")
    env = dict(os.environ, FIELDKIT_MODEL_POLICY_DIR=str(tmp_path / "p"), FIELDKIT_LIFECYCLE_DIR=str(tmp_path / "l"),
               FIELDKIT_PARKED_FILE=str(tmp_path / "parked.json"),
               FIELDKIT_MODEL_EXCEPTIONS=str(tmp_path / "none.json"))  # no live `models allow` on the runner
    r = subprocess.run([sys.executable, "-c", code, c], capture_output=True, text=True, env=env, timeout=120)
    assert json.loads(r.stdout.strip().splitlines()[-1]) == {"yaml": False}, r.stderr


def test_every_spelling_of_a_model_lands_on_the_same_rung_through_the_one_name_list(owner, tmp_path):
    """G10.5: the ladder resolves names through fieldkit/lifecycle/modelnames.yaml, so a policy naming only the
    canonical id still grants `opus`, `opus-5.5` or `claude-opus`, and the log carries the canonical id."""
    pol = json.loads(mp.TEMPLATE.read_text(encoding="utf-8"))
    pol["tiers"]["mid"]["anthropic"] = ["claude-opus-5-5"]
    src = tmp_path / "canonical-only.json"
    src.write_text(json.dumps(pol), encoding="utf-8")
    assert mp.tier_of("opus", pol) == (None, None)
    assert mp.tier_of("opus", pol, resolve=True) == ("mid", "anthropic")
    assert _sign(owner, src=str(src)) == 0
    tagged = "fix the guard\ntags: security\nbranch g/job-9"
    for name in ("opus", "opus-5.5", "claude-opus"):
        assert mp.decide(_start(name, prompt=tagged)["tool_input"])["grant"], name
    rows = [json.loads(x) for x in mp.escalations_path().read_text(encoding="utf-8").splitlines()]
    assert {r["model"] for r in rows} == {"claude-opus-5-5"}


def test_a_refusal_degrades_to_the_owners_standing_choice_built_on_models_allow(owner):
    """The standing worker choice is modelexception.standing() (G10.5) when the owner's `models allow` is live, else
    the policy's default worker; `policy show` reports which."""
    from fieldkit.lifecycle import modelexception
    assert mp.worker_choice() == {"model": "claude-sonnet-5-5", "helper": "claude-haiku-5-5", "source": "policy default"}
    assert mp.cheap_call(START, {})[0] == "claude-sonnet-5-5"
    assert modelexception.allow("opus", "a long security run", days=1, confirm=True, isatty=True,
                                say=lambda *_: None) == 0
    st = mp.worker_choice()
    assert st["model"] == "claude-opus-5-5" and st["source"].startswith("models allow")
    assert mp.cheap_call(START, {})[0] == "claude-opus-5-5"
    assert mp.cheap_call("Agent", {})[0] == "claude-haiku-5-5"
    assert mp.status()["standing"]["model"] == "claude-opus-5-5"


@pytest.mark.parametrize("verb", ["sign", "show", "revoke", "wishes", ""])
def test_help_on_every_policy_verb_prints_usage_and_acts_on_nothing(verb, tmp_path):
    """`fieldkit models policy sign --help` prints the usage and exits 0; it never starts the signing dialogue, never
    revokes and writes nothing (Zero, 2026-12-10)."""
    env = dict(os.environ, FIELDKIT_MODEL_POLICY_DIR=str(tmp_path / "p"), FIELDKIT_LIFECYCLE_DIR=str(tmp_path / "l"))
    argv = [sys.executable, "-m", "fieldkit", "models", "policy"] + ([verb] if verb else []) + ["--help"]
    r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=120, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "models policy sign" in r.stdout and "REFUSED" not in r.stdout + r.stderr
    assert not (tmp_path / "p").exists() or not any((tmp_path / "p").iterdir())
