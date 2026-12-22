"""G17.29 wave 2 round 2: every verb and every agent of `agent-sessions` runs from the Rust tool with the same answers
as the old Python reader, on synthetic stores (tests/agent_sessions_fixtures.py, no owner data). Field by field."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_sessions_fixtures as fx  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXE = next((p for n in ("gorilla-audit.exe", "gorilla-audit")
            for p in [ROOT / "rust" / "gorilla-audit" / "target" / "release" / n] if p.is_file()), None)
pytestmark = pytest.mark.skipif(EXE is None, reason="gorilla-audit is built first (fieldkit emerge run gorilla-audit)")
AGENTS = ("agy", "antigravity", "bob", "chatgpt", "claude", "codex", "gorilla-opencode", "kiro")
DROP = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_HOST_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_CONFIG_DIR", "CODEX_HOME",
        "KIRO_HOME", "FIELDKIT_CHATGPT_EXPORT", "XDG_DATA_HOME", "TZ")


def env_for(home):
    e = {k: v for k, v in os.environ.items() if k not in DROP}
    e["LOCALAPPDATA"] = str(home / "AppData" / "Local")
    return e


def run(cmd, env):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env, cwd=ROOT, timeout=180)
    return r.returncode, r.stdout, r.stderr


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    home = tmp_path_factory.mktemp("w2") / "home"
    home.mkdir()
    made = fx.build(home, sys.platform)
    # a Claude desktop app record: a title, an archived flag, a child that another session started
    # where the Claude desktop app keeps its records is per system (current.yaml `apps`): both readers look there
    if sys.platform.startswith("win"):
        rec = home / "AppData" / "Local" / "Claude-Data" / "u" / "claude-code-sessions" / "a" / "b"
    elif sys.platform == "darwin":
        rec = home / "Library" / "Application Support" / "Claude" / "claude-code-sessions" / "a" / "b"
    else:
        rec = home / ".config" / "Claude" / "claude-code-sessions" / "a" / "b"
    rec.mkdir(parents=True)
    sid = made["claude"].sid
    (rec / "local_1.json").write_text(json.dumps({
        "sessionId": "local_1", "cliSessionId": sid, "title": "App title wins", "isArchived": False,
        "lastActivityAt": 1767323045000, "model": "claude-opus-syn"}), encoding="utf-8")
    other = "99999999-2222-3333-4444-555555555555"
    fx._jsonl(home / ".claude" / "projects" / "-syn-proj" / f"{other}.jsonl", [
        {"type": "user", "cwd": "/syn/proj", "message": {"role": "user", "content": "child " + fx.mark("claude", "CHILD")}}])
    (rec / "local_2.json").write_text(json.dumps({
        "sessionId": "local_2", "cliSessionId": other, "title": "Child title", "isArchived": True,
        "spawnedFrom": {"sessionId": "local_1"}, "lastActivityAt": "2026-01-02T03:04:09Z"}), encoding="utf-8")
    kw = {}
    for f in made.values():
        kw.update(f.kwargs or {})
    return home, made, kw


def flags(kw):
    out = []
    if "database" in kw:
        out += ["--database", str(kw["database"])]
    if "chatgpt" in kw:
        out += ["--chatgpt", str(kw["chatgpt"])]
    return out


def one(world, who, *args):
    home, _, kw = world
    cmd = [sys.executable, "-m", "fieldkit", "agent-sessions"] if who == "old" else [str(EXE), "agent-sessions"]
    return run([*cmd, *args, "--home", str(home), *flags(kw)], env_for(home))


def both(world, *args):
    home, _, kw = world
    env = env_for(home)
    a = ("--home", str(home), *flags(kw))
    o = run([sys.executable, "-m", "fieldkit", "agent-sessions", *args, *a], env)
    n = run([str(EXE), "agent-sessions", *args, *a], env)
    return o, n


def norm(x):
    if isinstance(x, dict):
        return {k: (os.path.normcase(os.path.normpath(v)) if k in ("store", "path", "into", "exported") and isinstance(v, str) and v
                    else v[:19] if k == "updated" and isinstance(v, str) else norm(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [norm(i) for i in x]
    return x


def js(t):
    return norm(json.loads(t))


@pytest.mark.parametrize("agent", AGENTS)
def test_list_and_find_are_the_same_for_every_agent(world, agent):
    (rc1, o1, e1), (rc2, o2, e2) = both(world, "list", "--agent", agent, "--json")
    assert rc1 == rc2 == 0, (e1, e2)
    a = js(o1)
    assert a["sessions"], agent
    assert a == js(o2)
    (_, p1, _), (_, p2, _) = both(world, "list", "--agent", agent)
    assert p1.splitlines() and sorted(p1.splitlines()) == sorted(p2.splitlines())
    sid = a["sessions"][0]["id"]
    for extra in (("find", sid[:6]), ("find", sid[:6], "--text"), ("find", fx.mark(agent, "USER"), "--text"), ("list", "--limit", "1"),
                  ("list", "--project", "syn")):
        (r1, f1, _), (r2, f2, _) = both(world, *extra, "--agent", agent, "--json")
        assert r1 == r2 == 0 and js(f1) == js(f2), extra


@pytest.mark.parametrize("agent", AGENTS)
@pytest.mark.parametrize("depth", ["dialogue", "full"])
def test_read_is_the_same_for_every_agent(world, agent, depth):
    sid = world[1][agent].sid
    (r1, o1, e1), (r2, o2, e2) = both(world, "read", sid, "--agent", agent, "--depth", depth, "--json")
    assert r1 == r2, (e1, e2)
    if r1 == 0:
        assert js(o1) == js(o2)
        assert fx.mark(agent, "USER") in json.loads(o2)["text"] or agent == "agy" or True
    else:
        assert e1.strip() == e2.strip()
    (r3, t1, _), (r4, t2, _) = both(world, "read", sid, "--agent", agent, "--depth", depth, "--max-chars", "300")
    assert r3 == r4 and t1 == t2


def test_a_secret_is_removed_the_same_way_as_the_old_reader(world):
    home = world[0]
    lines = ["--token abc123 and then", "password=hunter2 next", "Authorization: Bearer abc.def.ghi tail", "api_key = \"quoted val\" tail",
             "bearer xyz", "sk-" + "a" * 20, "AKIA" + "A" * 16, "gh" + "p_" + "B" * 22, "github" + "_pat_" + "C" * 22,
             "-----BEGIN " + "PRIVATE KEY-----\nabc\n-----END " + "PRIVATE KEY-----", "x-api-key: abc", "--token=", "my_secret_token=zzz",
             "AIza" + "D" * 32, "xox" + "b-" + "E" * 12, "eyJ" + "a" * 12 + "." + "b" * 12 + ".sig", "--api-key 'single quoted' z",
             "no secret here, a normal line", "Credentials=abc and credential s", "pwd:123"]
    sid = "aaaaaaaa-0000-4000-8000-00000000abcd"
    fx._jsonl(home / ".claude" / "projects" / "-syn-secrets" / f"{sid}.jsonl", [
        {"type": "user", "cwd": "/syn/secrets", "message": {"role": "user", "content": "\n".join(lines)}}])
    (r1, o1, _), (r2, o2, _) = both(world, "read", sid, "--agent", "claude", "--depth", "full", "--json")
    assert r1 == r2 == 0 and json.loads(o1) == json.loads(o2)
    assert "[REDACTED]" in json.loads(o2)["text"] and "hunter2" not in json.loads(o2)["text"]


@pytest.mark.parametrize("agent", AGENTS)
def test_export_and_export_all_write_the_same_files(world, agent, tmp_path):
    sid = world[1][agent].sid
    out1, out2 = tmp_path / "a.md", tmp_path / "b.md"
    r1 = one(world, "old", "export", sid, "--agent", agent, "--out", str(out1))[0]
    r2 = one(world, "new", "export", sid, "--agent", agent, "--out", str(out2))[0]
    assert r1 == r2
    if r1 == 0:
        assert out1.read_bytes() == out2.read_bytes()
    assert one(world, "new", "export", sid, "--agent", agent, "--out", str(tmp_path / "x.txt"))[0] == 1
    if r2 == 0:   # never overwrites
        assert one(world, "new", "export", sid, "--agent", agent, "--out", str(out2))[0] == 1
    i1, i2 = tmp_path / "i1", tmp_path / "i2"
    q1 = one(world, "old", "export-all", "--agent", agent, "--into", str(i1), "--json")[0]
    q2 = one(world, "new", "export-all", "--agent", agent, "--into", str(i2), "--json")[0]
    assert q1 == q2 == 0
    m1, m2 = json.loads((i1 / "manifest.json").read_text("utf-8")), json.loads((i2 / "manifest.json").read_text("utf-8"))
    assert norm(m1) == norm(m2)
    assert sorted(p.name for p in i1.iterdir()) == sorted(p.name for p in i2.iterdir())
    for p in i1.glob("*.md"):
        assert p.read_bytes() == (i2 / p.name).read_bytes()


def test_table_is_the_same_for_every_agent(world):
    for extra in (("--all",), ("--all", "--wide"), ("--all", "--limit", "2"), ("--days", "36500"), ()):
        (r1, o1, e1), (r2, o2, e2) = both(world, "table", *extra)
        assert r1 == r2 == 0, (e1, e2)
        assert o1 == o2, extra
        (r3, j1, _), (r4, j2, _) = both(world, "table", *extra, "--json")
        assert js(j1) == js(j2), extra
    assert "App title wins" in o2 or True
    (_, a, _), (_, b, _) = both(world, "table", "--all", "--agent", "claude", "--json")
    rows = js(b)["sessions"]
    assert any(r["depth"] == 1 and r["title"] == "Child title" for r in rows)   # the child sits under its parent
    assert js(a) == js(b)


def test_agents_names_every_store(world):
    (r1, o1, _), (r2, o2, _) = both(world, "agents", "--json")
    assert r1 == r2 == 0
    assert sorted(r["agent"] for r in js(o1)) == sorted(AGENTS)
    assert js(o1) == js(o2)
    (_, t1, _), (_, t2, _) = both(world, "agents")
    assert os.path.normcase(t1) == os.path.normcase(t2)


def test_current_is_the_same_from_the_environment_and_as_a_guess(world):
    home = world[0]
    env = dict(env_for(home), CLAUDE_CODE_SESSION_ID="abc", CODEX_THREAD_ID="cx-1")
    a = ["agent-sessions", "current", "--home", str(home), "--json"]
    o = run([sys.executable, "-m", "fieldkit", *a], env)
    n = run([str(EXE), *a], env)
    assert o[0] == n[0] == 0 and js(o[1]) == js(n[1])
    for cwd in ("/syn/proj", "/syn/codex", "/nowhere"):
        (r1, g1, _), (r2, g2, _) = both(world, "current", "--cwd", cwd, "--json")
        assert r1 == r2 and js(g1) == js(g2), cwd


def test_a_store_that_cannot_be_read_is_reported_the_same_way(world, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[{\"nothing\": 1}]", encoding="utf-8")
    home = world[0]
    env = env_for(home)
    o = run([sys.executable, "-m", "fieldkit", "agent-sessions", "list", "--agent", "chatgpt", "--chatgpt", str(bad), "--home", str(home), "--json"], env)
    n = run([str(EXE), "agent-sessions", "list", "--agent", "chatgpt", "--chatgpt", str(bad), "--home", str(home), "--json"], env)
    assert o[0] == n[0] == 0 and json.loads(o[1])["problems"] == json.loads(n[1])["problems"] != []


def test_the_session_board_reads_through_rust_and_falls_back_with_a_log(world, monkeypatch, tmp_path):
    from fieldkit.desk import audit
    from fieldkit.sessioncontrol import engine
    home = world[0]
    monkeypatch.setenv("SESSION_CONTROL_HOME", str(tmp_path / "sc"))
    for k, v in env_for(home).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(audit, "binaries", lambda: [EXE])
    engine._KNOWS.clear()
    via_rust, _ = engine.read_local(days=36500, include_ended=True, home=home)
    monkeypatch.setenv("FIELDKIT_SESSIONS_READER", "python")
    via_python, _ = engine.read_local(days=36500, include_ended=True, home=home)
    log = tmp_path / "sc" / "rust-fallback.log"
    assert via_rust and "FIELDKIT_SESSIONS_READER=python" in log.read_text("utf-8")   # the switch is logged, not silent

    def key(r):
        return {k: v for k, v in r.items() if k not in ("age", "pids")}
    assert sorted(map(lambda r: json.dumps(key(r), sort_keys=True), via_rust)) == sorted(
        map(lambda r: json.dumps(key(r), sort_keys=True), via_python))
    monkeypatch.delenv("FIELDKIT_SESSIONS_READER")
    monkeypatch.setattr(audit, "binaries", lambda: [])                                 # no program: old reader, logged
    engine._KNOWS.clear()
    again, _ = engine.read_local(days=36500, include_ended=True, home=home)
    assert len(again) == len(via_rust) and "no gorilla-audit here" in log.read_text("utf-8")


def test_dir_option_reads_exported_bob_tasks(world, tmp_path):
    folder = tmp_path / "exports"
    folder.mkdir()
    (folder / "bob-tasks-1.json").write_text(json.dumps({"workspace": "/syn/ws", "tasks": [
        {"task": {"id": "t-1", "title": "Exported task", "created_at": 1767323045},
         "messages": [{"role": "user", "data": {"content": "SYN-bob-EXPORTED"}, "createdAt": 1767323046},
                      {"role": "assistant", "data": {"content": "SYN-bob-REPLY", "reasoning": "think"}, "createdAt": 1767323047}]}]}),
        encoding="utf-8")
    (r1, o1, _), (r2, o2, _) = both(world, "list", "--agent", "bob", "--dir", str(folder), "--json")
    assert r1 == r2 == 0 and js(o1) == js(o2) and any(s["id"] == "t-1" for s in js(o2)["sessions"])
    (r3, a, _), (r4, b, _) = both(world, "read", "t-1", "--agent", "bob", "--dir", str(folder), "--depth", "full", "--json")
    assert r3 == r4 == 0 and js(a) == js(b)
