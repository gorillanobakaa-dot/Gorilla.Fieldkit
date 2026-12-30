"""P78: jobmodel.decide is the one model decision. Each check below can fail (see the mutation notes)."""
import ast
import itertools
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.lifecycle import jobmodel, modelexception as me, profiles, session_choice

D = profiles.load()
AGENTS = list(D["agents"])
OPUS, SONNET, FABLE = "claude-opus-5-6", "claude-sonnet-5-6", "claude-fable-5-2"   # owner 2026-12-23 (inbox 650)


@pytest.fixture(autouse=True)
def _iso(monkeypatch, tmp_path):
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.setattr(profiles, "read_active", lambda: None)
    monkeypatch.setattr(me, "active", lambda m, now=None: None)
    monkeypatch.setattr(jobmodel, "_journal", lambda dec: None)
    from fieldkit.lifecycle import models
    monkeypatch.setattr(models, "check_model", lambda m, *x, **k: {"ok": True})   # tests of the table: all allowed


def grant_opus(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "2027-01-11"} if "opus" in m else None)
    monkeypatch.setattr(me, "standing", lambda now=None: {"agent": "claude", "model": OPUS})


def test_live_opus_grant_and_no_difficulty_starts_sonnet(monkeypatch):
    grant_opus(monkeypatch)
    assert jobmodel.decide({})["model"] == SONNET


def test_hard_starts_opus_and_extreme_without_allow_is_refused():
    assert jobmodel.decide({"difficulty": "hard"})["model"] == OPUS
    x = jobmodel.decide({"difficulty": "extreme"})
    assert x["refused"] and x["model"] != FABLE and "models allow" in x["reason"]


def test_extreme_with_allow_starts_fable(monkeypatch):
    monkeypatch.setattr(me, "active", lambda m, now=None: {"until": "x"})
    x = jobmodel.decide({"difficulty": "extreme"})
    assert x["model"] == FABLE and not x["refused"]


def test_model_sonnet_with_live_grant_is_not_refused(monkeypatch):
    grant_opus(monkeypatch)
    assert session_choice.command_refusal("fieldkit task start B.md --model sonnet", "s") is None


def test_escalation_raises_the_level_one_step():
    assert jobmodel.escalate("normal") == "hard" and jobmodel.escalate("hard") == "extreme"
    assert jobmodel.escalate("extreme") == "extreme"
    assert jobmodel.decide({"step": 1})["model"] == OPUS


def test_bad_input_never_raises_the_price():
    base = jobmodel.decide({})
    for bad in ({"difficulty": "ultra"}, {"difficulty": 7}, {"agent": "nonesuch"}, {"model": "no-such-model"},
                {"step": "x"}, {"step": -3}):
        assert jobmodel.decide(bad)["model"] == base["model"], bad


def test_broken_data_falls_to_the_cheapest():
    dec = jobmodel.decide({"difficulty": "extreme"}, data={})
    assert dec["model"] == SONNET and not dec["refused"]


def test_matrix_properties(monkeypatch):
    for agent, level, flag, step in itertools.product(AGENTS, jobmodel.LEVELS + (None,), (None, SONNET, FABLE, OPUS),
                                                      (0, 1)):
        dec = jobmodel.decide({"agent": agent, "difficulty": level, "model": flag, "step": step})
        m = dec["model"]
        if not dec["refused"] and profiles.above_ceiling(m, D):
            raise AssertionError(f"above the ceiling without a grant: {agent} {level} {flag} -> {m}")
        if flag is None and level in (None, "normal") and not step:
            assert m == D["difficulty"]["levels"]["normal"][agent]["executor"], (agent, m)
        if dec["refused"]:
            assert not profiles.above_ceiling(m, D)


def test_every_agent_has_hard_and_extreme_rows():
    for lv in ("normal", "hard", "extreme"):
        for a in AGENTS:
            r = D["difficulty"]["levels"][lv][a]
            assert r["executor"] in D["models"] and r["helper"] in D["models"], (lv, a)


ALLOWED = {"jobmodel.py", "profiles.py", "prices.py", "modelnames.py", "modelexception.py", "modelpolicy.py"}  # decision + data readers
PREFIXES = ("claude-sonnet", "claude-opus", "claude-fable", "claude-haiku")


def _offenders(root, extra=None):
    """Modules in lifecycle/ that call standing() or worker_model (or are named) and hold a model id literal."""
    bad = []
    for f in sorted(root.glob("*.py")):
        if f.name in ALLOWED:
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        uses = f.name in ("session_choice.py", "roles.py") or any(
            (n.name if isinstance(n, ast.alias) else getattr(n, "id", getattr(n, "attr", None)))
            in ("standing", "worker_model")
            for n in ast.walk(tree) if isinstance(n, (ast.Name, ast.Attribute, ast.alias)))
        if not uses:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith(PREFIXES):
                bad.append((f.name, n.value))
    return bad


def test_no_other_module_picks_a_worker_model():
    """Fails when any lifecycle module that calls standing()/worker_model names a worker model id as a literal."""
    root = Path(__file__).resolve().parents[1] / "fieldkit" / "lifecycle"
    assert not _offenders(root), f"ask jobmodel.decide instead: {_offenders(root)}"


def test_scan_can_fail(tmp_path):
    (tmp_path / "x.py").write_text("from a import standing\nm = 'claude-opus-5-5'\n", encoding="utf-8")
    assert _offenders(tmp_path) == [("x.py", "claude-opus-5-5")]


def test_menu_text_no_longer_says_task_start_uses_it():
    root = Path(__file__).resolve().parents[1] / "fieldkit" / "lifecycle"
    for f in ("choice.py", "routing.py"):
        txt = (root / f).read_text(encoding="utf-8")
        assert "task start uses it" not in txt and "nobody asks" not in txt, f
        assert "GRANT (models allow)" in txt, f


def test_the_e2e_proof_passes_on_todays_model_table():
    """main went red at ff34f03c: profiles.yaml moved Opus, the e2e proof kept the old id and no PR ran it."""
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / ".github" / "e2e" / "jobmodel.py")], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=str(root)), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr



def _only_allowed(monkeypatch, allowed):
    from fieldkit.lifecycle import models
    monkeypatch.setattr(models, "check_model", lambda m, *a, **k: {"ok": m in allowed or m == SONNET})


def test_hard_uses_the_allowed_sibling_and_says_so(monkeypatch):
    # G19.168: the table says opus-5-6, only opus-5-5 is allowed: the job gets 5-5, with one line
    _only_allowed(monkeypatch, {"claude-opus-5-5"})
    dec = jobmodel.decide({"difficulty": "hard"})
    assert dec["model"] == "claude-opus-5-5" and "claude-opus-5-5" in dec["note"]


def test_hard_with_nothing_allowed_says_why(monkeypatch):
    _only_allowed(monkeypatch, set())
    dec = jobmodel.decide({"difficulty": "hard"})
    assert dec["model"] == SONNET and "no stronger model is allowed" in dec["note"]


def test_short_name_means_the_allowed_model_of_the_family(monkeypatch):
    _only_allowed(monkeypatch, {"claude-opus-5-5"})
    assert jobmodel.decide({"model": "opus"})["model"] == "claude-opus-5-5"


@pytest.mark.parametrize("allowed, says", [({"claude-opus-5-5"}, True), ({OPUS, "opus"}, True), (set(), False)])   # the real guard reads "opus" as OPUS
def test_a_failed_row_may_climb_to_whichever_opus_the_owner_allowed(monkeypatch, allowed, says):
    """2026-12-30: the owner's yes named Opus 5.5, the word opus meant 5.6: the keeper heard no and 0 of 1,281 jobs of
    three days climbed; stuck rows were tried on Sonnet four times and waited for Zero."""
    from fieldkit.lifecycle import slotfill
    _only_allowed(monkeypatch, allowed)
    assert slotfill.opus_allowed() is says


def test_an_unreadable_spend_guard_is_a_no(monkeypatch):
    from fieldkit.lifecycle import models, slotfill

    def broken(*a, **k):
        raise OSError("no ledger")
    monkeypatch.setattr(models, "check_model", broken)
    assert slotfill.opus_allowed() is False

