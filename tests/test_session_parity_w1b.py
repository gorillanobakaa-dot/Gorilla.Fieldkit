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

from fieldkit.tokens import session_cost as sc  # noqa: E402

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


# ---- G17.74: a session whose only model has no price, big enough that every dollar line sees it ----

@pytest.fixture
def unpriced(env):
    """-> (env, the transcript, its local day): 0 dollars known, about 2 to 25 at most."""
    ts = "2026-12-21T12:00:00Z"
    log = Path(env["CLAUDE_CONFIG_DIR"]) / "projects" / "p" / "s9.jsonl"
    log.write_text(proof.line("z", "internal-model-x", ts, 100_000, 0, 0, 0, 20_000) + "\n", encoding="utf-8")
    return env, log, sc._parse_ts(ts).astimezone().date().isoformat()


def cost_pair(env, *args):
    py = [sys.executable, "-m", "fieldkit.tokens.session_cost", *args]
    ga = [str(EXE), "session-cost", "--prices", str(proof.PRICES), *args]
    return proof.run(py, env), proof.run(ga, env)


@needs_exe
def test_cost_daily_of_an_unpriced_day_is_the_same(unpriced):
    env, _, day = unpriced
    po, ro = both(env, day)
    r = json.loads(po)
    assert proof.diff([r], [json.loads(ro)]) == []
    assert r["usd_at_most"] > r["usd"] and r["unpriced_models"] == ["internal-model-x"] and r["top"]["session"] == "s9"
    po, ro = both(env, day, json_out=False)
    assert po == ro and "counting models with no price yet: internal-model-x" in po


@needs_exe
def test_cost_report_of_an_unpriced_day_is_the_same(unpriced):
    env, _, _ = unpriced
    rep = ["--since", "2026-12-19T00:00:00Z", "--until", "2026-12-23T00:00:00Z", "--mine"]
    py = [sys.executable, "-m", "fieldkit.tokens.cost_report", *rep]
    peer = proof.run([sys.executable, "-c", "from fieldkit.tokens import cost_daily as cd; print(cd.peer_name())"], env)[1].strip()
    ga = [str(EXE), "cost-report", "--prices", str(proof.PRICES), "--machine", machine(env), "--peer-name", peer, *rep]
    (pc, po, pe), (rc, ro, re_) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0, (pe[-400:], re_[-400:])
    assert po == ro and "counted at most, this machine is $" in po and ", internal-model-x)" in po
    (pc, po, _), (rc, ro, _) = proof.run(py + ["--json"], env), proof.run(ga + ["--json"], env)
    assert pc == rc == 0 and proof.diff(proof.lines(po), proof.lines(ro)) == []


@needs_exe
def test_an_unpriced_session_over_the_warning_line_exits_3_in_both(unpriced):
    env, log, _ = unpriced
    (pc, po, _), (rc, ro, _) = cost_pair(env, str(log), "--warn-usd", "1")
    assert (pc, rc) == (3, 3) and po == ro and "COST WARNING" in po and "at most $" in po
    (pc, _, _), (rc, _, _) = cost_pair(env, str(log), "--warn-usd", "1000")
    assert (pc, rc) == (0, 0)


@needs_exe
def test_the_live_line_warns_for_an_unpriced_session_in_both(unpriced):
    env, log, _ = unpriced
    (pc, po, _), (rc, ro, _) = cost_pair(env, str(log), "--live", "--interval", "0", "--polls", "1", "--warn-usd", "1")
    assert pc == rc == 0 and "COST WARNING" in po
    assert CLOCK.sub("", po) == CLOCK.sub("", ro)
