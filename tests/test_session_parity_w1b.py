"""G17.29 wave 1, the rest: `ga cost-daily` and the session-cost live line against the old Python readers, on the made-up
home of rust/gorilla-audit/parity_proof.py (no owner data). Claude Code sessions only."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_session_parity_w1 as w1  # noqa: E402  (the fixture, the binary and the skip mark)

proof, EXE, needs_exe, ROOT = w1.proof, w1.EXE, w1.needs_exe, w1.ROOT

def machine(env):
    """The tag the old reader stamps, asked of a child that has the same environment (the test process has its own
    patched tag, which the child never sees)."""
    code, out, err = proof.run([sys.executable, "-c", "from fieldkit.peers import machine; print(machine.current())"], env)
    assert code == 0, err[-400:]
    return out.strip()

@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    proof.fixture(home)
    e = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
             CODEX_HOME=str(home / ".codex"), LOCALAPPDATA=str(home / "AppData"), XDG_DATA_HOME=str(home / ".local"),
             PYTHONPATH=str(ROOT), FIELDKIT_LINK_HOME=str(tmp_path / "link"),
             FIELDKIT_COORDINATION_DIR=str(tmp_path / "coord"))
    (tmp_path / "coord").mkdir()
    return e

def both(env, day, extra=(), json_out=True):
    tail = ["--json"] if json_out else []
    py = [sys.executable, "-m", "fieldkit.tokens.cost_daily", "daily", "--date", day, *extra, *tail]
    ga = [str(EXE), "cost-daily", "--prices", str(proof.PRICES), "--machine", machine(env), "--date", day, *extra, *tail]
    (pc, po, pe), (rc, ro, re_) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0, (pe[-400:], re_[-400:])
    return po, ro

@needs_exe
def test_cost_daily_json_is_the_same(env):
    po, ro = both(env, "2026-12-20")
    p, r = json.loads(po), json.loads(ro)
    assert p["usd"] > 0 and p["top"], "the fixture must have a session on that day"
    assert proof.diff([p], [r]) == []

@needs_exe
def test_cost_daily_text_with_board_row_and_peer_is_the_same_bytes(env, tmp_path):
    first = json.loads(both(env, "2026-12-20")[0])["top"]["session"][:8]
    Path(env["FIELDKIT_COORDINATION_DIR"], "PLAN.md").write_text(
        f"| Row | Sessions |\n| G17.29 wave | {first} did it |\n", encoding="utf-8")
    peer = tmp_path / "cost-daily-B.json"
    peer.write_text(json.dumps({"date": "2026-12-20", "machine": "B-PEER", "usd": 3.456}), encoding="utf-8")
    po, ro = both(env, "2026-12-20", ["--peer", str(peer)], json_out=False)
    assert po == ro and "both machines" in po and "did: G17.29 wave: " in po
    pj, rj = both(env, "2026-12-20", ["--peer", str(peer)])
    assert json.loads(pj)["peer"]["usd"] == json.loads(rj)["peer"]["usd"] == 3.46
    assert proof.diff([json.loads(pj)], [json.loads(rj)]) == []

@needs_exe
def test_cost_daily_first_prompt_and_no_peer_text_is_the_same_bytes(env):
    po, ro = both(env, "2026-12-20", json_out=False)
    assert po == ro and "not counted" in po

@needs_exe
def test_cost_daily_a_missing_peer_file_and_a_bad_date_exit_2_in_both(env):
    for extra in (["--peer", "nope.json"], ["--date", "x"]):
        py = [sys.executable, "-m", "fieldkit.tokens.cost_daily", "daily", "--date", "2026-12-20", *extra]
        ga = [str(EXE), "cost-daily", "--prices", str(proof.PRICES), "--date", "2026-12-20", *extra]
        assert proof.run(py, env)[0] == proof.run(ga, env)[0] == 2

CLOCK = re.compile(r"^\d\d:\d\d:\d\d  ", re.M)

@needs_exe
def test_session_cost_live_is_the_same_apart_from_the_clock(env):
    base = ["--source", "claude-code", "--live", "--interval", "0", "--polls", "1"]
    py = [sys.executable, "-m", "fieldkit.tokens.session_cost", *base]
    ga = [str(EXE), "session-cost", "--prices", str(proof.PRICES), *base]
    (pc, po, _), (rc, ro, _) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0 and po.strip()
    assert CLOCK.sub("", po) == CLOCK.sub("", ro)
