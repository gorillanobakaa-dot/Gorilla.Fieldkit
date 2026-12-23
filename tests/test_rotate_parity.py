"""One rotate rule for every agent: context alone never rotates an application that compacts itself, and the context
of a session is its LAST request, never a sum (owner 2026-12-14: Antigravity sessions rotated every few minutes)."""
import json

import pytest

from fieldkit.antigravity import hooks, session_start
from fieldkit.tokens import rotate, session_cost as sc

AGENTS = ["claude-code", "antigravity", "codex", "kiro", "ibm-bob", "gorilla-opencode"]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rotate"))
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    for name in rotate.NO_COMPACT_ENV:
        monkeypatch.delenv(name, raising=False)


def _row(source, context, model=None, path="s.jsonl"):
    return {"source": source, "session": "s", "path": path, "model": model, "context_last": context, "usd": 0.0}


@pytest.mark.parametrize("agent", AGENTS)
def test_no_agent_that_compacts_is_rotated_for_context(agent):
    r = rotate.judged(_row(agent, 390_000), dict(rotate.DEFAULTS))
    assert r["compactable"] and r["level"] == "WARN", r

@pytest.mark.parametrize("agent", AGENTS)
def test_every_agent_rotates_at_the_one_shared_line(agent):
    """G15.33: 400k for every agent, one place (surfaces.yaml rotate_at); WARN at 80% of it."""
    assert rotate.agent_rule(agent, "rotate_at") == rotate._surface_data()["rotate_at"] == 400_000
    assert rotate.judged(_row(agent, 400_000), dict(rotate.DEFAULTS))["level"] == "ROTATE"
    assert rotate.judged(_row(agent, 330_000), dict(rotate.DEFAULTS))["level"] == "WARN"

def test_an_own_line_needs_an_owner_signed_why():
    for name, a in rotate._surface_data()["agents"].items():
        assert "rotate_at" not in a or a.get("rotate_at_why"), name

@pytest.mark.parametrize("agent", ["codex", "kiro", "ibm-bob"])
def test_agents_that_only_advised_now_hand_over(agent):
    assert rotate.surface({"source": agent})["how"] == "handover"

def test_the_zero_seat_still_only_compacts(monkeypatch):
    monkeypatch.setattr(rotate.rotate_stop, "permanent_zero", lambda sid: True)
    assert rotate.judged(_row("claude-code", 900_000), dict(rotate.DEFAULTS))["level"] == "COMPACT"


@pytest.mark.parametrize("agent", AGENTS)
def test_no_agent_has_a_stricter_line_than_the_common_share(agent):
    cfg = rotate.cfg_for_source(agent, dict(rotate.DEFAULTS))
    window = rotate.window_of(None, cfg)
    assert window >= rotate.DEFAULTS["window"]
    assert rotate.ctx_lines(window, cfg) == (int(window * 0.6), int(window * 0.75))


def test_every_agent_that_cannot_compact_says_why():
    for name, a in rotate._surface_data()["agents"].items():
        assert a.get("evidence") if a["compacts"] else a.get("why"), name


def test_an_agent_that_cannot_compact_rotates_at_the_share_of_its_window(tmp_path):
    assert rotate.judged(_row("generic", 149_000), dict(rotate.DEFAULTS))["level"] == "WARN"
    assert rotate.judged(_row("generic", 150_000), dict(rotate.DEFAULTS))["level"] == "ROTATE"
    path = str(tmp_path / "usage" / "kiro" / "s.jsonl")       # the generic contract names the agent by its folder
    assert rotate.judged(_row("generic", 190_000, path=path), dict(rotate.DEFAULTS))["level"] == "WARN"


def test_the_window_follows_the_model():
    cfg = rotate.cfg_for_source("antigravity", dict(rotate.DEFAULTS))
    assert rotate.window_of("gemini-4-neon", cfg) == 1_000_000
    assert rotate.window_of("claude-sonnet-5-5", cfg) == 200_000


def _transcript(home, conv, requests, product="antigravity"):
    """The shape of a real brain transcript: each PLANNER_RESPONSE carries the tokens of its own request."""
    tp = home / ".gemini" / product / "brain" / conv / ".system_generated" / "logs" / "transcript.jsonl"
    tp.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "status": "DONE",
             "created_at": "2026-12-08T05:54:00Z", "content": "<USER_REQUEST>do it</USER_REQUEST>"}]
    for i, (inp, cached) in enumerate(requests, 1):
        rows.append({"step_index": i, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                     "created_at": "2026-12-08T05:55:00Z", "model": "gemini-4-neon", "input_tokens": inp,
                     "cache_read_tokens": cached, "output_tokens": 400})
    tp.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return tp


REQUESTS = [(15_548, 0), (6_860, 25_102), (12_248, 208_982), (4_016, 300_070)]


def test_context_is_the_last_request_never_a_sum(tmp_path):
    tp = _transcript(tmp_path, "c-1", REQUESTS)
    assert hooks._current_context("c-1", str(tp), tmp_path)[0] == 304_086
    calls = sc.Antigravity(tmp_path).read(tp, {})
    assert [c["input"] + c["cache_read"] for c in calls][-1] == 304_086


def test_after_a_compaction_an_older_copy_does_not_count(tmp_path):
    _transcript(tmp_path, "c-2", [(4_000, 700_000)], product="antigravity-cli")
    tp = _transcript(tmp_path, "c-2", [(20_000, 40_000)])
    assert hooks._current_context("c-2", str(tp), tmp_path)[0] == 60_000


@pytest.mark.parametrize("context", [160_000, 420_000, 900_000])
def test_without_a_hard_line_the_antigravity_hook_never_locks_a_session(tmp_path, context, monkeypatch):
    real = rotate.agent_rule
    monkeypatch.setattr(rotate, "agent_rule", lambda s, k, d=None: None if k == "rotate_at" else real(s, k, d))
    tp = _transcript(tmp_path, "c-3", [(10_000, context - 10_000)])
    payload = {"conversationId": "c-3", "transcriptPath": str(tp),
               "toolCall": {"name": "view_file", "args": {"Path": "a.py"}}}
    status = hooks.context_status(payload, home=tmp_path, cfg=dict(rotate.DEFAULTS))
    assert (status is None) == (context < 600_000)
    assert status is None or (status["level"] == "WARN" and "compacts" in status["system"])
    assert hooks.midturn_context_gate(payload, state_file=tmp_path / "st.json", home=tmp_path) is None
    assert "never start a new session" in session_start._build_goal_prompt("Do B1")


@pytest.mark.parametrize("context,level", [(300_000, None), (330_000, "WARN"), (410_000, "ROTATE")])
def test_antigravity_rotates_at_the_owner_hard_line_400k(tmp_path, context, level):
    """Owner 2026-12-14 23:50 (inbox 509): Antigravity rotates like Claude, at 400k, into a fresh visible /goal session."""
    tp = _transcript(tmp_path, "c-4", [(10_000, context - 10_000)])
    status = hooks.context_status({"conversationId": "c-4", "transcriptPath": str(tp)}, home=tmp_path,
                                  cfg=dict(rotate.DEFAULTS))
    assert (status or {}).get("level") == level
    if status:
        assert status["limit"] == 400_000 and "compacts this conversation" not in status["system"]


def test_a_rotation_successor_keeps_the_owners_model_never_carbon_on_its_own(monkeypatch):
    monkeypatch.setattr(session_start, "owner_model", lambda remembered=None: "gemini-4-hydrogen")
    assert session_start.resolve_model(None, env={}, rotation=True) == "gemini-4-hydrogen"
    assert session_start.resolve_model("neon", env={}, rotation=True) == "gemini-4-neon-medium"
    assert session_start.resolve_model(None, env={}) == "gemini-4-hydrogen"   # side sessions keep the owner's choice
