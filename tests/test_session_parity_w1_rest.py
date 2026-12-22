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


def _opencode(home):
    import sqlite3
    d = home / "xdg" / "gorilla-opencode"
    d.mkdir(parents=True)
    con = sqlite3.connect(str(d / "gorilla-opencode.db"))
    con.execute("create table sessions (id text primary key, parent_session_id text, title text, prompt_tokens integer, "
                "cost real, calls_priced integer, calls_unpriced integer, updated_at integer, started_in text, "
                "cost_reread real, last_call_cost real, created_at integer)")
    con.execute("create table messages (id text primary key, session_id text, role text, model text, created_at integer)")
    rows = [("oc-main-0001", None, "the opencode fixture", 120000, 1.5, 10, 2, 1766224800, "/oc", 0.9, 0.2, 1766221200),
            ("oc-kid-0001", "oc-main-0001", "kid", 5000, 0.25, 3, 1, 1766228400, "/oc", 0.1, 0.05, 1766225000),
            ("oc-old-0002", None, "", 0, 0.0, 0, 3, 1766100000, "/oc", 0.0, 0.0, 1766000000)]
    con.executemany("insert into sessions values (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("insert into messages values (?,?,?,?,?)", [
        ("m1", "oc-main-0001", "assistant", "gpt-6.2-sol", 10), ("m2", "oc-main-0001", "assistant", "claude-opus-4-6", 20),
        ("m3", "oc-main-0001", "user", "ignored", 30), ("m4", "oc-main-0001", "assistant", "", 40),
        ("m5", "oc-old-0002", "assistant", "mystery-x", 5)])
    con.commit()
    con.close()


def _v(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _f(field, val):
    if isinstance(val, int):
        return _v(field << 3) + _v(val)
    return _v(field << 3 | 2) + _v(len(val)) + val


def _antigravity(home):
    import sqlite3
    conv = home / ".gemini" / "antigravity" / "conversations"
    cli = home / ".gemini" / "antigravity-cli" / "conversations"
    conv.mkdir(parents=True)
    cli.mkdir(parents=True)

    def make(path, gens, steps):
        con = sqlite3.connect(str(path))
        con.execute("create table gen_metadata (idx integer primary key, data blob)")
        con.execute("create table steps (idx integer primary key, metadata blob)")
        for i, g in gens:
            con.execute("insert into gen_metadata values (?,?)", (i, g))
        for i, secs in steps:
            con.execute("insert into steps values (?,?)", (i, _f(1, _f(1, secs) + _f(2, 500000000))))
        con.commit()
        con.close()

    def gen(model, inp, out, write, read, prov, steps):
        u = _f(2, inp) + _f(3, out) + _f(4, write) + _f(5, read) + (_f(6, prov) if prov else b"")
        cm = _f(4, u) + (_f(19, model.encode()) if model else b"")
        return _f(1, cm) + _f(2, b"".join(_v(x) for x in steps))

    make(conv / "ag-one-0001.db",
         [(1, gen("gemini-4-neon", 5000, 200, 0, 3000, 24, [7, 8])), (2, gen("claude-opus-4-6", 9000, 300, 1000, 2000, 26, [9])),
          (3, gen("", 0, 0, 0, 0, 0, [])), (4, b"\x08")],
         [(7, 1766224800), (8, 1766224700), (9, 1766225000)])
    make(cli / "ag-two-0002.db", [], [])
    brain = home / ".gemini" / "antigravity-cli" / "brain" / "ag-two-0002" / ".system_generated" / "logs"
    brain.mkdir(parents=True)
    (brain / "transcript.jsonl").write_text(_j(
        {"type": "USER_INPUT", "text": "<USER_REQUEST>/goal fix the thing\nmore</USER_REQUEST>"},
        {"type": "PLANNER_RESPONSE", "model": "gemini-4-neon", "input_tokens": 100, "cache_read_tokens": 40, "output_tokens": 7,
         "timestamp": "2026-12-20T07:00:00Z"},
        {"type": "PLANNER_RESPONSE", "model": "claude-opus-4-6", "input_tokens": 50, "cache_write_tokens": 10,
         "output_tokens": 3, "ts": "2026-12-20T07:05:00Z"},
        {"type": "PLANNER_RESPONSE", "model": "x"},
    ), encoding="utf-8")


def _facts_fixture(home):
    """Two Antigravity sessions whose transcripts hold a task, a folder, a repo, a plan file and pull requests."""
    import sqlite3
    conv = home / ".gemini" / "antigravity" / "conversations"
    repo = home / "work" / "repo"
    (repo / "src").mkdir(parents=True)
    import subprocess
    try:        # a real repository with one commit, so the branch is read by git itself
        for cmd in (["init", "-q", "-b", "wave1"], ["-c", "user.name=t", "-c", "user.email=nobody", "commit", "-q",
                                                  "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(repo)] + cmd, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        (repo / ".git").mkdir(exist_ok=True)
    plan = home / "work" / "PLAN-x.md"
    plan.write_text("# plan\n", encoding="utf-8")
    for name, lines in (
        ("ag-three-0003", [
            {"type": "USER_INPUT", "text": "<USER_REQUEST>/goal Do the plan at %s, then stop.\nsecond line</USER_REQUEST>" % plan.as_posix()},
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-neon", "text": "pushed abc1234def to origin/feat-x https://github.com/me/repo/pull/12",
             "tool_calls": [{"name": "write_file", "args": {"Path": (repo / "src" / "a.py").as_posix()}},
                            {"name": "view_file", "args": {"Path": json.dumps("/elsewhere/b.py")}},
                            {"name": "write_file", "args": {"Path": "/x/coordination/c.md"}}]},
            {"type": "PLANNER_RESPONSE", "text": "see https://github.com/me/repo/pull/13 and https://github.com/o/x/pull/1 and https://github.com/me/repo/pull/13"},
            {"type": "USER_INPUT", "text": "pushed abcdef0 to origin/old https://github.com/me/repo/pull/99"}]),
        ("ag-four-0004", [
            {"type": "USER", "text": "just a plain task\nCommand Working Directory:   `/ws/dir`  \nmore"},
            {"type": "SYSTEM", "model": "m-1", "metadata": {"model": "inner"}, "text": "Active Workspaces:\n- /never/used"},
            {"cwd": "/late", "metadata": {"model": " meta-model "}}])):
        con = sqlite3.connect(str(conv / (name + ".db")))
        con.execute("create table gen_metadata (idx integer primary key, data blob)")
        con.execute("create table steps (idx integer primary key, metadata blob)")
        con.commit()
        con.close()
        brain = home / ".gemini" / "antigravity" / "brain" / name / ".system_generated" / "logs"
        brain.mkdir(parents=True)
        (brain / "transcript.jsonl").write_text(_j(*lines), encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "projects").mkdir(parents=True)
    _codex(home)
    _generic(home)
    _opencode(home)
    _antigravity(home)
    _facts_fixture(home)
    return {k: v for k, v in dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                                  CODEX_HOME=str(home / ".codex"), FIELDKIT_USAGE_DIR=str(home / "usage"),
                                  LOCALAPPDATA=str(home / "AppData"), XDG_DATA_HOME=str(home / "xdg"),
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


@needs_exe
def test_opencode_session_totals_are_the_same_as_the_old_reader(env):
    rows = check_json(env, ["--source", "gorilla-opencode", "--list", "5", "--calls", "--json"])
    assert [r["session"] for r in rows] == ["oc-main-0001", "oc-old-0002"]
    main = rows[0]
    assert main["calls"] == 16 and main["models"] == {"claude-opus-4-6": 1} and main["title"] == "the opencode fixture"
    assert main["call_list"][0]["aggregate"] is True and "aggregate" in rows[1]["unpriced"]["mystery-x"]
    pc, po, ro = both(env, ["--source", "gorilla-opencode", "--list", "5", "--calls"])
    assert po == ro and "NOT PRICED" in po


@needs_exe
def test_opencode_by_id_since_and_all_sources_are_the_same(env):
    check_json(env, ["--source", "gorilla-opencode", "oc-main", "--json"])
    check_json(env, ["--since", "2025-12-20T00:00:00Z", "--json"])
    check_json(env, ["--list", "9", "--json"])
    rep = ["--since", "2025-12-19T00:00:00Z", "--until", "2025-12-22T00:00:00Z", "--mine", "--json"]
    py = [os.sys.executable, "-m", "fieldkit.tokens.cost_report"] + rep
    ga = [str(EXE), "cost-report", "--prices", str(proof.PRICES)] + rep
    (pc, po, _), (rc, ro, _) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0 and proof.diff(proof.lines(po), proof.lines(ro)) == []


@needs_exe
def test_antigravity_database_and_transcript_are_the_same_as_the_old_reader(env):
    rows = check_json(env, ["--source", "antigravity", "--list", "5", "--calls", "--json"])
    assert {"ag-one-0001", "ag-two-0002"} <= {r["session"] for r in rows}
    by = {r["session"]: r for r in rows}
    assert by["ag-one-0001"]["calls"] == 2 and by["ag-two-0002"]["title"] == "fix the thing"
    pc, po, ro = both(env, ["--source", "antigravity", "--list", "5", "--calls"])
    assert po == ro and "does not record cache writes" in po


@needs_exe
def test_antigravity_by_id_and_in_the_cost_report_is_the_same(env):
    check_json(env, ["--source", "antigravity", "ag-one", "--json"])
    check_json(env, ["--list", "9", "--json"])
    rep = ["--since", "2025-12-19T00:00:00Z", "--until", "2026-12-22T00:00:00Z", "--mine", "--json"]
    py = [os.sys.executable, "-m", "fieldkit.tokens.cost_report"] + rep
    ga = [str(EXE), "cost-report", "--prices", str(proof.PRICES)] + rep
    (pc, po, _), (rc, ro, _) = proof.run(py, env), proof.run(ga, env)
    assert pc == rc == 0 and proof.diff(proof.lines(po), proof.lines(ro)) == []
    assert "antigravity" in proof.lines(po)[0]["by_source"]


FACTS_PY = """
import json, sys
from fieldkit.tokens import session_cost as sc
for ad in sc.adapters_for(sys.argv[1]):
    for s in ad.sessions()[:9]:
        st = {}
        ad.read(s, st)
        print(json.dumps(ad.facts(s, st) if hasattr(ad, "facts") else {}))
"""


@needs_exe
def test_facts_are_the_same_for_every_source(env):
    for source in ("antigravity", "codex", "generic", "gorilla-opencode"):
        py = proof.run([os.sys.executable, "-c", FACTS_PY, source], env)
        ga = proof.run([str(EXE), "session-cost", "--source", source, "--list", "9", "--facts"], env)
        assert py[0] == ga[0] == 0, (source, py[2][-300:], ga[2][-300:])
        assert py[1].strip(), source
        assert proof.lines(py[1]) == proof.lines(ga[1]), source
    facts = proof.lines(proof.run([str(EXE), "session-cost", "--source", "antigravity", "--list", "9", "--facts"], env)[1])
    three = next(f for f in facts if f.get("pushed_prs"))
    assert three["pushed_prs"] == ["https://github.com/me/repo/pull/12"]
    assert three["prs"] == ["https://github.com/me/repo/pull/12", "https://github.com/me/repo/pull/13"]
    assert three["plan_candidate"].endswith("PLAN-x.md") and three["cwd"].endswith("repo")
    assert any(f.get("cwd") == "/ws/dir" for f in facts)
    import shutil
    if shutil.which("git"):
        assert three["branch"] == "wave1"


# ---------- zstd rollouts, the doctor, the opencode data folder, the cost report's own text and peer files ----------

def _zstd_here():
    try:
        import zstandard  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        from compression import zstd  # noqa: F401
        return True
    except ImportError:
        return False


needs_zstd = pytest.mark.skipif(not _zstd_here(), reason="the old reader needs the zstandard package or Python 3.14 to read .zst")


def _zst_rollout(home, name, level, records):
    import random
    import zstandard
    rnd = random.Random(level)
    day = home / ".codex" / "sessions" / "2026" / "12" / "21"
    day.mkdir(parents=True, exist_ok=True)
    rows = [{"timestamp": "2026-12-21T08:00:00Z", "type": "session_meta", "payload": {"model_provider": "openai", "cwd": "/z"}},
            {"timestamp": "2026-12-21T08:00:01Z", "type": "turn_context", "payload": {"model": "gpt-6.2-sol"}}]
    for i in range(records):
        rows.append({"timestamp": "2026-12-21T08:%02d:%02dZ" % (i // 60 % 60, i % 60), "type": "token_usage_record", "payload": {
            "response_id": "r%d-%x" % (i, rnd.getrandbits(40)), "usage": {"input_tokens": rnd.randint(100, 90000),
            "cached_input_tokens": rnd.randint(0, 50), "output_tokens": rnd.randint(1, 4000)},
            "note": " ".join(rnd.choice(["alpha", "beta", "gamma", "delta", "tokens", "cache", "run", "fix"]) for _ in range(rnd.randint(0, 40)))}})
    data = _j(*rows).encode()
    out = day / ("rollout-2026-12-21T08-00-00-%s.jsonl.zst" % name)
    out.write_bytes(zstandard.ZstdCompressor(level=level).compress(data))
    return out


@needs_exe
@needs_zstd
def test_zstd_rollouts_are_read_and_the_same_at_every_level(env):
    home = Path(env["HOME"])
    paths = [_zst_rollout(home, "3333333%d-aaaa-bbbb-cccc-00000000000%d" % (i, i), lvl, n)
             for i, (lvl, n) in enumerate(((1, 40), (3, 2500), (9, 9000), (19, 4000), (-5, 300)))]
    rows = check_json(env, ["--source", "codex", "--list", "9", "--calls", "--json"])
    assert sum(1 for r in rows if r["session"].startswith("3333333")) == 5
    big = max(rows, key=lambda r: r["calls"])
    assert big["calls"] == 9000
    for p in paths:       # a file named on the command line (its stem is the file's, not the thread id)
        check_json(env, ["--source", "codex", str(p), "--json"])


@needs_exe
def test_doctor_lists_the_same_prices_and_sources(env):
    py = proof.run([os.sys.executable, "-m", "fieldkit.tokens.session_cost", "--doctor"], env)
    ga = proof.run([str(EXE), "session-cost", "--prices", str(proof.PRICES), "--doctor"], env)
    assert py[0] == ga[0] == 0

    def facts(out):
        return [x for x in out.splitlines() if x.startswith("  [") and "Python" not in x] + [x for x in out.splitlines() if "standard library only" in x]
    assert facts(py[1]) == facts(ga[1])
    assert sum(1 for x in facts(ga[1]) if "session(s) under" in x) == 6


@needs_exe
def test_opencode_data_folder_follows_the_same_rules(env, tmp_path):
    home = tmp_path / "home2"
    (home / ".claude" / "projects").mkdir(parents=True)
    base = {k: v for k, v in env.items() if k not in ("XDG_DATA_HOME",)}
    base.update(HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"))
    old = home / ".local" / "share"
    (old / "gorilla-opencode").mkdir(parents=True)
    import shutil
    shutil.copy(Path(env["HOME"]) / "xdg" / "gorilla-opencode" / "gorilla-opencode.db", old / "gorilla-opencode" / "gorilla-opencode.db")
    (home / ".config" / "gorilla-opencode").mkdir(parents=True)
    (home / ".config" / "gorilla-opencode" / "settings.json").write_text("{}", encoding="utf-8")
    rows = check_json(base, ["--source", "gorilla-opencode", "--list", "5", "--json"])        # the old folder, still holding files
    assert len(rows) == 2
    new = home / ".gorilla-opencode"
    new.mkdir()
    shutil.copy(old / "gorilla-opencode" / "gorilla-opencode.db", new / "gorilla-opencode.db")
    (new / ".migrated").write_text("", encoding="utf-8")
    assert len(check_json(base, ["--source", "gorilla-opencode", "--list", "1", "--json"])) == 1
    doc = [proof.run(c, base)[1] for c in ([os.sys.executable, "-m", "fieldkit.tokens.session_cost", "--doctor"],
                                          [str(EXE), "session-cost", "--prices", str(proof.PRICES), "--doctor"])]
    pick = [next(x for x in o.splitlines() if "gorilla-opencode" in x and "session(s)" in x) for o in doc]
    assert pick[0] == pick[1] and str(new) in pick[0]


def _peer_name(env):
    r = proof.run([os.sys.executable, "-c", "from fieldkit.tokens import cost_daily as cd; print(cd.peer_name())"], env)
    return r[1].strip()


@needs_exe
def test_cost_report_text_and_peer_candidates_are_the_same(env, tmp_path):
    link = tmp_path / "link"
    (link / "received").mkdir(parents=True)
    (link / "received" / "cost-report-B.json").write_text(json.dumps(
        {"kind": "cost-report", "machine": "B-PEER", "days": {"2026-12-20": {"usd": 5.5}, "2026-12-21": {"usd": 1.25}}}), encoding="utf-8")
    (link / "received" / "cost-daily-B.json").write_text(json.dumps({"machine": "B-PEER", "date": "2026-12-19", "usd": 0.5}), encoding="utf-8")
    e = dict(env, FIELDKIT_LINK_HOME=str(link), FIELDKIT_SCRATCH_ROOT=str(tmp_path / "scratch"))
    peer_name = _peer_name(e)
    rep = ["--since", "2026-12-19T00:00:00Z", "--until", "2026-12-22T00:00:00Z"]
    py = [os.sys.executable, "-m", "fieldkit.tokens.cost_report"] + rep
    machine = proof.lines(proof.run(py + ["--mine", "--json"], e)[1])[0]["machine"]      # the old reader asks the peers registry
    ga = [str(EXE), "cost-report", "--prices", str(proof.PRICES), "--peer-name", peer_name, "--machine", machine] + rep
    # no --peer file: the newest cost-report-*/cost-daily-* in the link's received folder is found
    (pc, po, _), (rc, ro, _) = proof.run(py + ["--json"], e), proof.run(ga + ["--json"], e)
    assert pc == rc == 0
    a, b = proof.lines(po)[0], proof.lines(ro)[0]
    assert a["peer_machine"] == "B-PEER" and a["usd_peer"] > 0, a
    for x in (a, b):
        x.pop("peer_measured_at", None)
    assert proof.diff([a], [b]) == []
    for extra in ([], ["--bill", "40"], ["--mine"]):      # the text a person reads, byte for byte
        (pc, po, _), (rc, ro, _) = proof.run(py + extra, e), proof.run(ga + extra, e)
        assert pc == rc == 0 and po.strip() and po == ro, extra


@needs_exe
def test_a_file_named_on_the_command_line_is_read_by_the_source_that_owns_it(env):
    home = Path(env["HOME"])
    rollout = next((home / ".codex" / "sessions").rglob("rollout-2026-12-20T09-00-00-*.jsonl"))
    usage = home / "usage" / "agentx" / "s9.jsonl"
    db = home / ".gemini" / "antigravity" / "conversations" / "ag-one-0001.db"
    tx = home / ".gemini" / "antigravity-cli" / "brain" / "ag-two-0002" / ".system_generated" / "logs" / "transcript.jsonl"
    for f in (rollout, usage, db, tx):
        rows = check_json(env, [str(f), "--calls", "--json"])
        assert len(rows) == 1 and rows[0]["calls"] > 0, f
    assert check_json(env, [str(rollout), "--json"])[0]["session"] == rollout.stem      # a named file keeps its own stem
    assert check_json(env, ["--source", "codex", "--list", "1", "--json"])[0]["session"] != rollout.stem
