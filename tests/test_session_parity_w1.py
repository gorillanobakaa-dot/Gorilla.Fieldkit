"""G17.29 wave 1 (cost): the Rust `session-cost` and `cost-report` against the old Python readers, on a made-up home
(rust/gorilla-audit/parity_proof.py fixture, no owner data): same exit codes, JSON keys, numbers and text bytes.
Claude Code sessions only: the other agents' readers are still `gap` rows in parity.yaml."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, CRATE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


proof = _load("parity_proof")


def _exe():
    cands = [proof.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "ga session-cost" in subprocess.run([str(c), "help", "session-cost"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
needs_exe = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-1 verbs is not here (fieldkit emerge run gorilla-audit)")


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    proof.fixture(home)
    peer = tmp_path / "peer.json"
    peer.write_text(json.dumps({"kind": "cost-report", "machine": "B-PEER", "days": {"2026-12-20": {"usd": 12.345}}}), encoding="utf-8")
    return dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                CODEX_HOME=str(home / ".codex"), LOCALAPPDATA=str(home / "AppData"), XDG_DATA_HOME=str(home / ".local"),
                PYTHONPATH=str(ROOT), _PEER=str(peer))


def same(env, prefix, expected):
    """Run the proof's pairs whose name starts with prefix; every one must be equal. -> [(name, python output)]"""
    picked = [p for p in proof.pairs(EXE, env, False) if p[0].startswith(prefix)]
    assert len(picked) == expected, [p[0] for p in picked]
    clean, out = {k: v for k, v in env.items() if not k.startswith("_")}, []
    for name, pcmd, rcmd in picked:
        (pc, po, pe), (rc, ro, re_) = proof.run(pcmd, clean), proof.run(rcmd, clean)
        assert pc == rc and pc in (0, 3), f"{name}: exit {pc} (Python) {rc} (Rust)\n{pe[-500:]}\n{re_[-500:]}"
        assert po.strip(), f"{name}: the old reader printed nothing, so nothing was compared"
        if " text " in name:
            assert po == ro, name
        else:
            assert proof.diff(proof.lines(po), proof.lines(ro)) == [], name
        out.append((name, po))
    return out


@needs_exe
def test_session_cost_json_is_the_same_for_one_list_calls_assume_window_and_warning(env):
    got = dict(same(env, "session-cost --", 5) + same(env, "session-cost newest", 1))
    assert len(proof.lines(got["session-cost --list 5 --json"])) == 2
    assert any(x["usd"] > 0 for x in proof.lines(got["session-cost --list 5 --json"]))


@needs_exe
def test_usd_at_most_is_the_same_to_the_cent_for_a_model_with_no_price(env):
    """G17.74: the fixture holds internal-model-x (no price row): both readers count it at the dearest row of the table."""
    got = dict(same(env, "session-cost --", 5))["session-cost --list 5 --json"]
    rows = proof.lines(got)
    assert any(r["usd_at_most"] > r["usd"] for r in rows), "the fixture has no unpriced call"
    for r in rows:
        assert r["usd_at_most"] >= r["usd"]


@needs_exe
def test_session_cost_text_is_the_same_bytes(env):
    same(env, "session-cost text", 3)


@needs_exe
def test_cost_report_mine_is_the_same(env):
    same(env, "cost report --mine", 1)


@needs_exe
def test_cost_report_peer_and_bill_is_the_same(env):
    (_, out), = same(env, "cost report --peer --bill", 1)
    assert json.loads(out)["usd_peer"] == round(12.345, 2)     # the peer's dollars were read, not skipped (cents)


@needs_exe
@pytest.mark.skipif(sys.version_info < (3, 12), reason="sum() of floats is compensated from Python 3.12 on")
def test_the_float_sum_is_the_compensated_one_python_uses(env):
    """Six calls of $0.000225: a plain left-to-right sum ends a hair under the tie and rounds to 0.0013, Python's to 0.0014."""
    rows = [proof.line(f"m{i}", "claude-opus-4-6", f"2026-12-20T09:00:0{i}Z", 45, 0, 0, 0, 0) for i in range(6)]
    log = Path(env["CLAUDE_CONFIG_DIR"]) / "projects" / "p" / "s3.jsonl"
    log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    args = [str(log), "--calls", "--json"]
    clean = {k: v for k, v in env.items() if not k.startswith("_")}
    pc, po, pe = proof.run([sys.executable, "-m", "fieldkit.tokens.session_cost", *args], clean)
    rc, ro, re_ = proof.run([str(EXE), "session-cost", "--prices", str(proof.PRICES), *args], clean)
    assert (pc, rc) == (0, 0), pe + re_
    (old,), (new,) = proof.lines(po), proof.lines(ro)
    naive = 0.0
    for c in old["call_list"]:
        naive += c["usd"]
    assert round(naive, 4) != old["usd"], "the fixture no longer tells the two sums apart"
    assert new["usd"] == old["usd"]


def test_the_proof_sees_a_different_number_key_and_length():
    assert proof.diff({"usd": 1.0}, {"usd": 1.0}) == []
    assert proof.diff({"usd": 1.0}, {"usd": 1.01}) and proof.diff({"usd": 1}, {"eur": 1}) and proof.diff([1], [1, 2])
