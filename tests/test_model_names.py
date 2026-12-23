"""G10.5 (owner, 2026-12-10): one list of model names (fieldkit/lifecycle/modelnames.yaml). Every command that takes a
model accepts every spelling (claude-opus-5-5, opus-5-5, opus, aliases) and prints the canonical id.

Incident: `route choose --session-model claude-opus-5-5` was refused ("not offered by claude"), `models allow opus`
was refused ("not one of opus-5-5, fable-5-2"): each command knew a different spelling of the same model."""
import pytest

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import modelexception as mx
from fieldkit.lifecycle import modelnames, models, roles, routing, session_choice

SID = "g105-test"


@pytest.fixture(autouse=True)
def _sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "exceptions.json"))
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lifecycle"))
    monkeypatch.setenv("FIELDKIT_MODE_DIR", str(tmp_path / "mode"))
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)


def _quiet(*_a, **_k):
    return None


def _launch(sp):
    return f"fieldkit task {'start'} B.md --agent claude --model {sp} --thinking high"


def refusals(entry, sp):
    """Feed one spelling of one known model to every command that takes a model. -> [(command, why)] refusals."""
    out = []

    def check(name, fn):
        try:
            why = fn()
        except Exception as e:  # noqa: BLE001 - a raise is a refusal
            why = f"{type(e).__name__}: {e}"
        if why:
            out.append((name, str(why)[:200]))

    want = entry["id"]
    check("modelnames.resolve", lambda: None if modelnames.canonical(sp) == want else f"{sp} -> {modelnames.canonical(sp)}")
    if entry["exception"]:
        check("models allow", lambda: None if mx.allow(sp, "G10.5 test", hours=1, confirm=True, say=_quiet) == 0
              else "refused")
        check("models allowed", lambda: None if any(r["canonical"] == want for r in mx.listing()) else "not listed")
        check("standing choice", lambda: None if (mx.standing() or {}).get("model") == want else "no standing choice")
        check("start_session hook", lambda: toolrouter._model_guard(
            {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"model": sp, "prompt": "G10.5"}}))
    check("spend guard", lambda: None if models.check_model(sp, role="worker", log=False)["ok"]
          else models.check_model(sp, role="worker", log=False)["why"])
    check("task start worker model", lambda: None if modelnames.same(roles.worker_model(sp), sp) else "changed")
    check("route choose --session-model", lambda: None if session_choice.write(SID, "claude", sp, "high")["model"] == want
          else "not canonical")
    check("route choose --model", lambda: None if routing.set_choice("solo", sp)["ceiling"] == entry["family"]
          else "wrong ceiling")
    check("task start session match", lambda: session_choice.command_refusal(_launch(sp), SID))
    if entry["exception"]:
        check("models revoke", lambda: None if mx.revoke(sp, say=_quiet) == 0 and mx.active(sp) is None
              else "still allowed")
    return out


# A family word ('opus') names the family's FIRST entry by design (G18.15: 5.6 sits after 5.5 until the owner's yes),
# so it is a spelling of that entry only, never of a newer id of the same family.
CASES = [(e["id"], sp) for e in modelnames.entries() if e["agent"] == "claude" for sp in modelnames.spellings(e)
         if sp != e["family"] or modelnames.resolve(sp)["id"] == e["id"]]


@pytest.mark.parametrize("mid,sp", CASES)
def test_every_command_accepts_every_spelling_of_a_known_model(mid, sp):
    entry = next(e for e in modelnames.entries() if e["id"] == mid)
    assert refusals(entry, sp) == []


def test_the_check_can_fail_an_unknown_name_and_the_old_exact_match_are_caught(monkeypatch):
    opus = modelnames.resolve("opus")
    bogus = dict(opus, id="claude-nosuch-9-9", short="nosuch-9-9", family="nosuch")
    assert refusals(bogus, "claude-nosuch-9-9")                        # an unknown model is refused somewhere
    real = modelnames.resolve
    monkeypatch.setattr(modelnames, "resolve",                         # the bug back: only the short id resolves
                        lambda n, data=None: real(n, data) if str(n).lower() == "opus-5-5" else None)
    assert refusals(opus, "claude-opus-5-5")


def test_every_spelling_resolves_to_one_entry_and_spellings_never_collide():
    seen = {}
    for e in modelnames.entries():
        for sp in modelnames.spellings(e):
            assert modelnames.resolve(sp)["id"] == e["id"] or sp == e["family"]
            assert seen.setdefault(sp, e["id"]) == e["id"] or sp == e["family"], sp
    assert modelnames.resolve("Claude-Opus-5-5[1m]")["id"] == "claude-opus-5-5"
    assert modelnames.resolve("nosuch") is None and modelnames.canonical("gpt-6.2-sol") == "gpt-6.2-sol"
    assert modelnames.same("opus", "claude-opus-5-5") and not modelnames.same("opus-5-5", "fable-5-2")


def test_without_the_owners_yes_the_spend_guard_still_refuses_opus_and_fable_workers():
    for sp in ("claude-opus-5-5", "opus-5-5", "opus", "fable"):
        assert not models.check_model(sp, role="worker", log=False)["ok"]
    assert mx.standing() is None
    assert session_choice.command_refusal(_launch("opus"), "no-record") is None   # P78: no question; the spend guard above refuses


def test_the_owners_allow_is_a_standing_choice_nobody_asks_again():
    assert mx.allow("opus", "workers on Opus 5.5, helpers on Haiku", hours=2, confirm=True, say=_quiet) == 0
    st = mx.standing()
    assert st["model"] == "claude-opus-5-5" and st["helper"] == "claude-haiku-5-5" and st["agent"] == "claude"
    assert session_choice.command_refusal(_launch("opus-5-5"), "no-record") is None   # no session record: no question
    assert mx.allow("opus", "x", hours=2, isatty=False, say=_quiet) == 3                # still owner-at-terminal only


def test_allow_prints_the_canonical_id_and_its_usage_lists_every_spelling(capsys):
    assert mx.allow("opus-5.5", "why", hours=1, confirm=True) == 0
    assert "claude-opus-5-5" in capsys.readouterr().out
    assert mx.main(["allow"]) == 2
    out = capsys.readouterr().out
    assert all(s in out for s in ("claude-opus-5-5", "opus-5-5", "opus", "fable-5-2"))
