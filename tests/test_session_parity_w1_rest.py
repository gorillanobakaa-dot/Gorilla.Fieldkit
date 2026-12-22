"""G17.29 wave 1 (rest): the Rust `ga session-cost` reads Codex rollouts, the generic usage contract and IBM Bob
(nothing measured) and gives the same answers as the old Python adapters on the same made-up files."""
import importlib.util
import json
import os
import subprocess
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
    cands = []
    for n in ("gorilla-audit.exe", "gorilla-audit"):
        cands.append(CRATE / "target" / "release" / n)
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        try:
            if Path(c).is_file():
                chk = subprocess.run([str(c), "session-cost", "--source", "codex", "--list", "1", "--json"],
                                     capture_output=True, text=True)
                if "not in the Rust reader yet" not in chk.stderr:
                    return Path(c)
        except OSError:
            continue
    return None


EXE = _exe()
needs_exe = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-1 rest verbs is not here (fieldkit emerge run gorilla-audit)")


def _j(*rows):
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def _codex(home):
    day = home / ".codex" / "sessions" / "2026" / "12" / "20"
    day.mkdir(parents=True)
    t1, t2 = "11111111-aaaa-bbbb-cccc-000000000001", "22222222-aaaa-bbbb-cccc-000000000002"
    rec = lambda ts, rid, usage, **kw: {"timestamp": ts, "type": "token_usage_record",
                                        "payload": dict({"response_id": rid, "usage": usage}, **kw)}
    (day / f"rollout-2026-12-20T09-00-00-{t1}.jsonl").write_text(_j(
        {"timestamp": "2026-12-20T09:00:00Z", "type": "session_meta", "payload": {"model_provider": "openai", "cwd": "/w"}},
        {"timestamp": "2026-12-20T09:00:01Z", "type": "turn_context", "payload": {"model": "gpt-6.2-sol", "cwd": "/w"}},
        rec("2026-12-20T09:00:02Z", "r1", {"input_tokens": 5000, "cached_input_tokens": 3000, "output_tokens": 200}),
        rec("2026-12-20T09:00:02Z", "r1", {"input_tokens": 5000, "cached_input_tokens": 3000, "output_tokens": 200}),
        rec("2026-12-20T09:05:00Z", "r2", {"input_tokens": 9000, "cached_input_tokens": 4000, "cache_write_input_tokens": 1000,
                                           "output_tokens": 300}, thread_id="a", session_id="b"),
        rec("2026-12-20T09:06:00Z", "r3", {}),
        {"timestamp": "2026-12-20T09:07:00Z", "ordinal": 4, "type": "token_usage_record",
         "payload": {"usage": {"input_tokens": 100, "output_tokens": 5}}},
        "not json at all",
    ), encoding="utf-8")
    (day / f"rollout-2026-12-20T10-00-00-{t2}.jsonl").write_text(_j(
        {"timestamp": "2026-12-20T10:00:00Z", "type": "session_meta", "payload": {"model_provider": "mystery"}},
        {"timestamp": "2026-12-20T10:00:01Z", "type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
        {"timestamp": "2026-12-20T10:00:02Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 10}, "last_token_usage": {"input_tokens": 10, "output_tokens": 2}}}},
        {"timestamp": "2026-12-20T10:00:03Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 10}, "last_token_usage": {"input_tokens": 10, "output_tokens": 2}}}},
        {"timestamp": "2026-12-20T10:00:04Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": {"input_tokens": 30}, "last_token_usage": {"input_tokens": 20, "output_tokens": 4}}}},
    ), encoding="utf-8")
    (day / "rollout-bad.jsonl").write_text("{}\n", encoding="utf-8")        # not a rollout name: not a session
    (home / ".codex" / "session_index.jsonl").write_text(_j({"id": t1, "thread_name": "the codex fixture"}), encoding="utf-8")


def _generic(home):
    d = home / "usage" / "agentx"
    d.mkdir(parents=True)
    ok = lambda ts, **kw: dict({"ts": ts, "session": "s9", "model": "gpt-6.2-sol", "input_tokens": 1000,
                                "cached_tokens": 400, "output_tokens": 50, "provider": "openai"}, **kw)
    (d / "s9.jsonl").write_text(_j(
        ok("2026-12-20T08:00:00Z"),
        ok("2026-12-20T08:01:00Z", cache_write_tokens=100, cwd="/g"),
        ok("2026-12-20T08:02:00Z", sub=True),
        ok("2026-12-20T08:03:00Z", session="other"),
        ok("2026-12-20T08:04:00Z", input_tokens=-1),
        ok("2026-12-20T08:05:00Z", cached_tokens=2000),
        ok("2026-12-20T08:06:00Z", provider=None),
        {"ts": "2026-12-20T08:07:00Z", "session": "s9"},
    ), encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "projects").mkdir(parents=True)
    _codex(home)
    _generic(home)
    return {k: v for k, v in dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                                  CODEX_HOME=str(home / ".codex"), FIELDKIT_USAGE_DIR=str(home / "usage"),
                                  LOCALAPPDATA=str(home / "AppData"), XDG_DATA_HOME=str(home / ".local"),
                                  PYTHONPATH=str(ROOT)).items()}


def both(env, args, text=False):
    py = [os.sys.executable, "-m", "fieldkit.tokens.session_cost"] + args
    ga = [str(EXE), "session-cost", "--prices", str(proof.PRICES)] + args
    (pc, po, pe), (rc, ro, re_) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc, f"exit {pc} (Python) {rc} (Rust)\n{pe[-400:]}\n{re_[-400:]}"
    return pc, po, ro


def check_json(env, args):
    pc, po, ro = both(env, args)
    assert pc in (0, 3) and po.strip(), "the old reader printed nothing, so nothing was compared"
    assert proof.diff(proof.lines(po), proof.lines(ro)) == []
    return proof.lines(po)


@needs_exe
def test_codex_json_and_calls_are_the_same_as_the_old_reader(env):
    rows = check_json(env, ["--source", "codex", "--list", "5", "--calls", "--json"])
    assert len(rows) == 2 and {r["source"] for r in rows} == {"codex"}
    assert any(r["title"] == "the codex fixture" for r in rows)
    assert sum(1 for r in rows for c in r["call_list"] if c.get("sub")) == 1


@needs_exe
def test_codex_text_is_the_same_bytes(env):
    pc, po, ro = both(env, ["--source", "codex", "--list", "5", "--calls", "--warn-usd", "0.0001"])
    assert po == ro and "COST WARNING" in po


@needs_exe
def test_generic_json_and_text_are_the_same_as_the_old_reader(env):
    rows = check_json(env, ["--source", "generic", "--list", "3", "--calls", "--json"])
    assert rows[0]["calls"] == 4 and rows[0]["session"] == "s9"
    pc, po, ro = both(env, ["--source", "generic", "--list", "3", "--calls"])
    assert po == ro


@needs_exe
def test_all_sources_window_and_session_id_are_the_same(env):
    check_json(env, ["--list", "5", "--json"])
    check_json(env, ["--since", "2026-12-20T00:00:00Z", "--until", "2026-12-21T00:00:00Z", "--json"])
    check_json(env, ["--source", "codex", "11111111", "--json"])
    check_json(env, ["--assume", "mystery-model=gpt-6.2-sol", "--source", "codex", "--list", "1", "--json"])


@needs_exe
def test_ibm_bob_has_no_sessions_in_either_reader(env):
    pc, po, ro = both(env, ["--source", "ibm-bob", "--json"])
    assert pc == 2 and po == ro == ""


@needs_exe
def test_cost_report_counts_codex_and_generic_by_source(env):
    rep = ["--since", "2026-12-19T00:00:00Z", "--until", "2026-12-22T00:00:00Z", "--mine", "--json"]
    py = [os.sys.executable, "-m", "fieldkit.tokens.cost_report"] + rep
    ga = [str(EXE), "cost-report", "--prices", str(proof.PRICES)] + rep
    (pc, po, _), (rc, ro, _) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0
    assert proof.diff(proof.lines(po), proof.lines(ro)) == []
    assert {"codex", "generic"} <= set(proof.lines(po)[0]["by_source"])


def test_the_rollout_name_pattern_is_the_old_one():
    """The old pattern and the Rust reader's hand-written one accept the same names (checked in Rust by sources.rs)."""
    import re
    pat = re.compile(r"^rollout-[0-9T:-]+-([0-9a-f]{8}-[0-9a-f-]{27})\.jsonl(?:\.zst)?$")
    assert pat.match("rollout-2026-12-20T09-00-00-11111111-aaaa-bbbb-cccc-000000000001.jsonl")
    assert not pat.match("rollout-bad.jsonl")
