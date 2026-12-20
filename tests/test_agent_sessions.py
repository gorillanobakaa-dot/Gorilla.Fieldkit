"""G9.14: one reader for every agent's sessions. A fixture per agent; the test fails if any one adapter breaks, if an
adapter has no fixture, or if a fixture has no adapter. Nothing here is a real transcript."""
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import agent_sessions_fixtures as fx  # noqa: E402

from fieldkit import session_review  # noqa: E402
from fieldkit.agentsessions import adapters, cli  # noqa: E402
from fieldkit.agentsessions.core import Ctx, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"claude", "codex", "antigravity", "agy", "gorilla-opencode", "kiro", "bob", "chatgpt"}


def ctx_for(home, fixture=None, **extra):
    return Ctx(home=home, platform=sys.platform, env={}, **{**(fixture.kwargs if fixture else {}), **extra})


@pytest.fixture
def world(tmp_path):
    return tmp_path, fx.build(tmp_path, sys.platform)


def test_every_agent_has_an_adapter_and_a_fixture():
    assert set(adapters.ADAPTERS) == REQUIRED == set(fx.BUILDERS)
    for name, adapter in adapters.ADAPTERS.items():
        assert adapter.agent == name and adapter.label


@pytest.mark.parametrize("agent", sorted(REQUIRED))
def test_adapter_lists_reads_and_renders(world, agent):
    home, fixtures = world
    fixture = fixtures[agent]
    ctx = ctx_for(home, fixture)
    found, problems = cli.sessions_of(ctx, [agent])
    assert not problems
    mine = [s for s in found if s.sid == fixture.sid]
    assert len(mine) == 1 and mine[0].agent == agent and mine[0].readable
    session = mine[0]
    dialogue = render(session, cli.messages_of(ctx, session), "dialogue")
    assert fixture.user in dialogue and fixture.assistant in dialogue
    if fixture.tool:
        assert fixture.tool not in dialogue
        assert fixture.tool in render(session, cli.messages_of(ctx, session), "full")
    ctx.snap.close()


@pytest.mark.parametrize("agent", sorted(REQUIRED))
def test_cli_find_read_export_for_every_agent(world, agent, capsys, tmp_path):
    home, fixtures = world
    fixture = fixtures[agent]
    base = ["--agent", agent, "--home", str(home)]
    if fixture.kwargs.get("chatgpt"):
        base += ["--chatgpt", str(fixture.kwargs["chatgpt"])]
    if fixture.kwargs.get("database"):
        base += ["--database", str(fixture.kwargs["database"])]
    assert cli.main(["find", fixture.sid, *base]) == 0
    assert fixture.sid in capsys.readouterr().out
    assert cli.main(["find", fixture.user, "--text", *base]) == 0          # the message body, not the id
    assert fixture.sid in capsys.readouterr().out
    assert cli.main(["read", fixture.sid, *base, "--json"]) == 0
    assert fixture.assistant in json.loads(capsys.readouterr().out)["text"]
    out = tmp_path / "out" / "one.md"
    out.parent.mkdir()
    assert cli.main(["export", fixture.sid, "--out", str(out), *base]) == 0
    assert fixture.user in out.read_text(encoding="utf-8")
    assert cli.main(["export", fixture.sid, "--out", str(out), *base]) == 1   # never overwrites


def test_export_all_writes_a_manifest(world, tmp_path):
    home, fixtures = world
    into = tmp_path / "all"
    args = ["export-all", "--into", str(into), "--home", str(home), "--chatgpt", str(fixtures["chatgpt"].kwargs["chatgpt"]),
            "--database", str(fixtures["gorilla-opencode"].kwargs["database"])]
    assert cli.main(args) == 0
    manifest = json.loads((into / "manifest.json").read_text(encoding="utf-8"))
    agents = {row["agent"] for row in manifest["sessions"] if "file" in row}
    assert agents == REQUIRED
    assert not [row for row in manifest["sessions"] if "error" in row]


def test_kiro_state_vscdb_sessions_are_read(world):
    home, _ = world
    ctx = ctx_for(home)
    sessions = [s for s in adapters.ADAPTERS["kiro"].discover(ctx) if s.ref.get("kind") == "vscdb"]
    assert len(sessions) == 1
    text = render(sessions[0], list(adapters.ADAPTERS["kiro"].messages(ctx, sessions[0])))
    assert fx.mark("kiro", "DBUSER") in text and fx.mark("kiro", "DBASSISTANT") in text
    assert [s for s in adapters.ADAPTERS["kiro"].discover(ctx) if s.ref.get("kind") == "file"][0].project == "/syn/kiro-ws"


def test_kiro_cli_v3_session_folder(world):
    home, _ = world
    ctx = ctx_for(home)
    session, = [s for s in adapters.ADAPTERS["kiro"].discover(ctx) if s.ref.get("kind") == "kiro3"]
    assert session.title == "Synthetic Kiro CLI title" and session.project == "/syn/kiro-cli" and session.readable
    messages = list(adapters.ADAPTERS["kiro"].messages(ctx, session))
    assert [m.kind for m in messages] == ["text", "text", "tool_call"]      # turn_start is bookkeeping, not a message
    assert fx.mark("kiro", "CLITOOL") not in render(session, messages)
    assert fx.mark("kiro", "CLITOOL") in render(session, messages, "full")


def test_bob_every_source_shape(tmp_path):
    """bob.db, an old on-disk task folder and a bob-tasks-*.json export all read; a shape nobody knows is kept raw."""
    fx.bob(tmp_path)
    task = fx.app_data(tmp_path, sys.platform) / "IBM Bob" / "User" / "globalStorage" / "ibm.bob-code" / "tasks" / "task-old"
    task.mkdir(parents=True)
    (task / "api_conversation_history.json").write_text(json.dumps([
        {"role": "user", "content": "SYN-old-USER"},
        {"role": "assistant", "content": [{"type": "text", "text": "SYN-old-ASSISTANT"}, {"type": "mystery", "x": 1}]}]))
    exports = tmp_path / "exports"
    exports.mkdir()
    (exports / "bob-tasks-1.json").write_text(json.dumps({"workspace": "/syn/ws", "tasks": [{
        "task": {"id": "task-file", "title": "Exported"},
        "messages": [{"role": "user", "data": {"role": "user", "content": "SYN-file-USER"}}]}]}))
    ctx = ctx_for(tmp_path, dirs=[exports])
    by_id = {s.sid: s for s in adapters.ADAPTERS["bob"].discover(ctx)}
    assert set(by_id) == {"bob-1", "task-old", "task-file"}
    for sid, marker in (("task-old", "SYN-old-USER"), ("task-file", "SYN-file-USER"), ("bob-1", fx.mark("bob", "USER"))):
        assert marker in render(by_id[sid], list(adapters.ADAPTERS["bob"].messages(ctx, by_id[sid])))
    raw = render(by_id["task-old"], list(adapters.ADAPTERS["bob"].messages(ctx, by_id["task-old"])), "full")
    assert "mystery" in raw
    assert fx.mark("bob", "TOOLRESULT") in render(by_id["bob-1"], list(adapters.ADAPTERS["bob"].messages(ctx, by_id["bob-1"])), "full")


def test_chatgpt_zip(world):
    home, fixtures = world
    archive = fx.chatgpt_zip(home)
    ctx = ctx_for(home, chatgpt=archive)
    session, = adapters.ADAPTERS["chatgpt"].discover(ctx)
    assert fixtures["chatgpt"].user in render(session, list(adapters.ADAPTERS["chatgpt"].messages(ctx, session)))


def test_absent_stores_return_nothing(tmp_path):
    ctx = ctx_for(tmp_path)
    for name, adapter in adapters.ADAPTERS.items():
        assert list(adapter.discover(ctx)) == [], name
    assert cli.main(["list", "--home", str(tmp_path), "--json"]) == 0


def test_a_native_only_antigravity_conversation_is_listed_not_read(tmp_path):
    folder = tmp_path / ".gemini" / "antigravity-cli" / "conversations"
    folder.mkdir(parents=True)
    (folder / "native.db").write_bytes(b"not a transcript")
    ctx = ctx_for(tmp_path)
    session, = adapters.ADAPTERS["agy"].discover(ctx)
    assert session.sid == "native" and not session.readable
    with pytest.raises(ValueError, match="no readable"):
        list(adapters.ADAPTERS["agy"].messages(ctx, session))


def digest(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_stores_are_never_changed(world, tmp_path):
    home, fixtures = world
    before = digest(home)
    ctx = ctx_for(home, chatgpt=fixtures["chatgpt"].kwargs["chatgpt"], database=fixtures["gorilla-opencode"].kwargs["database"])
    for session in cli.sessions_of(ctx)[0]:
        try:
            cli.messages_of(ctx, session)
        except ValueError:
            pass
    ctx.snap.close()
    assert digest(home) == before


def test_rows_still_in_the_wal_are_seen(tmp_path):
    """A running app has rows only in its -wal file; the copy takes the -wal with it, so they are read."""
    db = tmp_path / ".bob" / "db" / "bob.db"
    db.parent.mkdir(parents=True)
    live = sqlite3.connect(db)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("PRAGMA wal_autocheckpoint=0")
    live.execute("CREATE TABLE tasks(id TEXT, title TEXT, created_at INTEGER, directory TEXT)")
    live.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY, task_id TEXT, role TEXT, data TEXT, created_at INTEGER)")
    live.execute("INSERT INTO tasks VALUES('live-1','Live task',1767323045000,'/syn')")
    live.execute("INSERT INTO messages(task_id,role,data,created_at) VALUES('live-1','user','{\"content\": \"SYN-wal-USER\"}',1)")
    live.commit()                       # in the -wal file, never checkpointed; the connection stays open
    try:
        ctx = ctx_for(tmp_path)
        session, = adapters.ADAPTERS["bob"].discover(ctx)
        assert "SYN-wal-USER" in render(session, list(adapters.ADAPTERS["bob"].messages(ctx, session)))
        live.execute("INSERT INTO tasks VALUES('live-2','Second',1767323046000,'/syn')")
        live.commit()                   # the running app keeps writing: the reader neither blocks nor is blocked
        assert len(list(adapters.ADAPTERS["bob"].discover(ctx_for(tmp_path)))) == 2
    finally:
        live.close()


def test_secrets_are_redacted(world):
    home, fixtures = world
    ctx = ctx_for(home)
    session = next(s for s in cli.sessions_of(ctx, ["claude"])[0])
    assert fx.FAKE_TOKEN not in render(session, cli.messages_of(ctx, session))


def test_one_broken_agent_does_not_hide_the_others(world, monkeypatch):
    home, fixtures = world

    def broken(ctx):
        raise RuntimeError("store of a version nobody has seen")

    monkeypatch.setattr(adapters.ADAPTERS["kiro"], "discover", broken)
    found, problems = cli.sessions_of(ctx_for(home, chatgpt=fixtures["chatgpt"].kwargs["chatgpt"]))
    assert {s.agent for s in found} >= {"claude", "codex", "bob"} and any(p.startswith("kiro:") for p in problems)


@pytest.mark.parametrize("platform,env,expect", [
    ("win32", {"APPDATA": "C:/syn-roaming"}, "syn-roaming/Kiro"),
    ("linux", {}, ".config/Kiro"),
    ("darwin", {}, "Library/Application Support/Kiro")])
def test_store_paths_per_system(tmp_path, platform, env, expect):
    ctx = Ctx(home=tmp_path, platform=platform, env=env)
    paths = [str(p).replace("\\", "/") for _, p in adapters.ADAPTERS["kiro"].stores(ctx)]
    assert any(expect in p for p in paths)
    assert any("/.bob/db/bob.db" in str(p).replace("\\", "/") for _, p in adapters.ADAPTERS["bob"].stores(ctx))


def test_agents_verb_says_which_stores_exist(world, capsys):
    home, _ = world
    assert cli.main(["agents", "--home", str(home), "--json"]) == 0
    rows = {r["agent"]: r for r in json.loads(capsys.readouterr().out)}
    assert set(rows) == REQUIRED
    assert any(s["present"] for s in rows["claude"]["stores"])

def test_old_command_name_still_reaches_every_agent(world, capsys, monkeypatch):
    """session-review find/export keep working and now also reach the agents only the one reader knows."""
    home, fixtures = world
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert session_review.main(["find", "Synthetic", "--source", "claude"]) == 0
    assert fixtures["claude"].sid in capsys.readouterr().out


def test_registered_everywhere():
    """The card, its harness, the short names and the find sentences: remove one and this fails."""
    import yaml
    cards = yaml.safe_load((ROOT / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8"))
    cards = cards["tools"] if isinstance(cards, dict) else cards
    card = next(c for c in cards if c["id"] == "sessions")
    assert "agent-sessions" in (card.get("aliases") or []) and "agent-sessions" in (card.get("modes") or {})
    domains = (ROOT / "fieldkit" / "desk" / "domains.yaml").read_text(encoding="utf-8")
    assert "agent-sessions" in domains
    from fieldkit.desk import cards
    assert cards.domain({"id": "agent-sessions"}) == "fieldkit"
    aliases = (ROOT / "fieldkit" / "desk" / "aliases.yaml").read_text(encoding="utf-8")
    assert "agent-sessions find" in aliases and "agent-sessions read" in aliases and "agent-sessions current" in aliases
    plain = (ROOT / "fieldkit" / "desk" / "find_plain.txt").read_text(encoding="utf-8")
    assert "command:agent-sessions read|" in plain
    tree = json.loads((ROOT / "fieldkit" / "core" / "cmdtree.json").read_text(encoding="utf-8"))
    assert {"agents", "list", "find", "read", "export", "export-all", "current", "table"} <= set(tree["v"]["agent-sessions"]["v"])


def test_current_reads_the_agents_own_variables(tmp_path, capsys):
    """`fk id`: the running session's ids come from the variables in current.yaml, for whichever agent set them."""
    env = {"CLAUDE_CODE_SESSION_ID": "syn-claude-1", "CLAUDE_CODE_HOST_SESSION_ID": "local_syn-app"}
    rows, how = cli.current_ids(Ctx(home=tmp_path, platform=sys.platform, env=env), cwd=str(tmp_path))
    assert how == "environment"
    assert {(r["agent"], r["kind"], r["id"]) for r in rows} == {("claude", "session", "syn-claude-1"),
                                                                ("claude", "app", "local_syn-app")}
    rows, how = cli.current_ids(Ctx(home=tmp_path, platform=sys.platform, env={"CODEX_THREAD_ID": "syn-codex"}))
    assert how == "environment" and rows[0]["agent"] == "codex" and rows[0]["id"] == "syn-codex"


def test_current_every_agent_is_in_the_table():
    import yaml
    table = yaml.safe_load(cli.CURRENT_YAML.read_text(encoding="utf-8"))["agents"]
    assert set(table) == REQUIRED
    for entries in table.values():
        for entry in entries:
            assert entry["env"].isupper() and entry["kind"] in ("session", "app") and entry["note"]


def test_current_falls_back_to_the_newest_session_in_the_folder_as_a_guess(world, capsys):
    home, fixtures = world
    ctx = ctx_for(home)
    claude = next(s for s in cli.sessions_of(ctx, ["claude"])[0] if s.sid == fixtures["claude"].sid)
    rows, how = cli.current_ids(ctx, ["claude"], claude.project.replace("/", "\\") + "/")
    assert how == "guess" and [r["id"] for r in rows] == [claude.sid]
    assert cli.current_ids(ctx, ["claude"], str(home / "elsewhere")) == ([], "guess")
    assert cli.main(["current", "--agent", "claude", "--home", str(home), "--cwd", str(home / "elsewhere")]) == 3
    assert "No session found" in capsys.readouterr().out


def test_same_folder_ignores_separators_and_trailing_slash():
    assert cli._same_folder("C:/Work/Proj/", r"C:\Work\Proj")
    assert not cli._same_folder("", "")
    assert not cli._same_folder("/a/b", "/a/bc")


def test_claude_app_records_give_title_parent_and_archive(tmp_path):
    """The desktop app's own record wins for the title; a child sits under its parent; detached means top level."""
    import datetime as dt
    home = tmp_path
    projects = home / ".claude" / "projects" / "p"
    projects.mkdir(parents=True)
    for sid in ("cli-parent", "cli-child", "cli-detached", "cli-gone"):
        (projects / f"{sid}.jsonl").write_text(json.dumps({"type": "user", "cwd": "/syn", "message": {
            "role": "user", "content": f"first words of {sid}"}}) + chr(10), encoding="utf-8")
    apps = home / "AppData" / "Local" / "Claude-Data" / "x" / "claude-code-sessions" / "a" / "o"
    apps.mkdir(parents=True)
    records = [("local_p", "cli-parent", "Parent title", False, {}, False),
               ("local_c", "cli-child", "Child title", False, {"sessionId": "local_p"}, False),
               ("local_d", "cli-detached", "Detached", False, {"sessionId": "local_p"}, True),
               ("local_g", "cli-gone", "Archived one", True, {}, False)]
    for app_id, cli_id, title, archived, spawned, detached in records:
        (apps / f"{app_id}.json").write_text(json.dumps({
            "sessionId": app_id, "cliSessionId": cli_id, "title": title, "isArchived": archived,
            "spawnedFrom": spawned, "lineageDetached": detached, "lastActivityAt": 1796977627043}), encoding="utf-8")
    ctx = Ctx(home=home, platform="win32", env={"LOCALAPPDATA": str(home / "AppData" / "Local")})
    found, _ = cli.sessions_of(ctx, ["claude"])
    by = {s.sid: s for s in found}
    assert by["cli-parent"].title == "Parent title" and by["cli-parent"].app_id == "local_p"
    assert by["cli-child"].parent == "local_p" and by["cli-detached"].parent == ""
    rows = [(d, s.app_id) for d, s in cli.table_rows(found)]
    assert ("local_g" not in [a for _, a in rows]) and (1, "local_c") in rows and (0, "local_d") in rows
    assert rows.index((1, "local_c")) == rows.index((0, "local_p")) + 1
    assert "local_g" in [s.app_id for _, s in cli.table_rows(found, show_all=True)]


def test_table_without_app_records_uses_recent_activity():
    from fieldkit.agentsessions.core import Session
    now = __import__("datetime").datetime(2026, 12, 11, tzinfo=__import__("datetime").timezone.utc)
    fresh = Session("kiro", "k1", "new", updated="2026-12-10T12:00:00+00:00")
    old = Session("kiro", "k2", "old", updated="2026-11-01T12:00:00+00:00")
    assert [s.sid for _, s in cli.table_rows([fresh, old], now=now)] == ["k1"]
    assert [s.sid for _, s in cli.table_rows([fresh, old], show_all=True, now=now)] == ["k1", "k2"]


def test_provider_comes_from_the_agent_record_else_from_the_model_name():
    from fieldkit.agentsessions.core import Session
    assert cli.provider_of(Session("codex", "c", "", provider="openai")) == "OpenAI"
    assert cli.provider_of(Session("claude", "a", "", model="claude-opus-5-5")) == "Anthropic"
    assert cli.provider_of(Session("agy", "g", "", model="gemini-3-pro")) == "Google"
    assert cli.provider_of(Session("gorilla-opencode", "o", "", model="qwen3-coder-30b")) == "Local model"
    assert cli.provider_of(Session("kiro", "k", "")) == "unknown provider"


def test_codex_provider_and_opencode_parent_and_model_are_read(tmp_path):
    rollout = tmp_path / ".codex" / "sessions" / "2026" / "12" / "11" / "rollout-2026-12-11T01-02-03-0b7c1d2e-3f40-4a51-8c62-7d83e94fa5b6.jsonl"
    rollout.parent.mkdir(parents=True)
    rollout.write_text(chr(10).join(json.dumps(row) for row in (
        {"type": "session_meta", "payload": {"id": "0b7c1d2e-3f40-4a51-8c62-7d83e94fa5b6", "cwd": "/syn", "model_provider": "openai"}},
        {"type": "turn_context", "payload": {"model": "gpt-6-codex"}})) + chr(10), encoding="utf-8")
    db = tmp_path / "opencode-data" / "gorilla-opencode.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE sessions(id TEXT, title TEXT, started_in TEXT, updated_at INTEGER, parent_session_id TEXT)")
    con.execute("CREATE TABLE messages(session_id TEXT, role TEXT, created_at INTEGER, parts TEXT, model TEXT)")
    con.execute("INSERT INTO sessions VALUES('p','parent','/syn',1,NULL)")
    con.execute("INSERT INTO sessions VALUES('c','child','/syn',2,'p')")
    con.execute("INSERT INTO messages VALUES('c','assistant',1,'[]','old-model')")
    con.execute("INSERT INTO messages VALUES('c','assistant',2,'[]','qwen3-coder')")
    con.commit()
    con.close()
    ctx = Ctx(home=tmp_path, platform=sys.platform, env={}, database=db)
    sessions, problems = cli.sessions_of(ctx, ["codex", "gorilla-opencode"])
    assert problems == []
    found = {s.sid: s for s in sessions}
    assert (found["0b7c1d2e-3f40-4a51-8c62-7d83e94fa5b6"].provider, found["0b7c1d2e-3f40-4a51-8c62-7d83e94fa5b6"].model) == ("openai", "gpt-6-codex")
    assert cli.provider_of(found["0b7c1d2e-3f40-4a51-8c62-7d83e94fa5b6"]) == "OpenAI"
    assert (found["c"].parent, found["c"].model) == ("p", "qwen3-coder")
    assert cli.provider_of(found["c"]) == "Local model"
    rows = cli.table_rows([found["p"], found["c"]], show_all=True)
    assert [(depth, s.sid) for depth, s in rows] == [(0, "p"), (1, "c")]
