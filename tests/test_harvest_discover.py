"""fk harvest, stage A: every store format is found by its marker and claimed by its agent file; secrets stay shut."""
import json
import os
import sqlite3
import subprocess
import sys

import pytest

from fieldkit.harvest import agents, discover, events

ZST = b"\x28\xb5\x2f\xfd\x00\x00"


def put(home, rel, data=b'{"type": "x"}\n'):
    p = home / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def db(home, rel):
    p = home / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.execute("create table t (a)")
    con.commit()
    con.close()
    return p


# one row per store format the plan names: (relative path, is SQLite, agent, format)
FIXTURES = [
    (".claude/projects/p/s.jsonl", False, "claude", "claude-jsonl"),
    (".claude/history.jsonl", False, "claude", "claude-history"),
    (".codex/sessions/2026/12/05/rollout-a.jsonl.zst", False, "codex", "codex-rollout"),
    (".codex/thread_history_1.sqlite", True, "codex", "codex-thread-db"),
    (".gemini/tmp/h/chats/session-1.json", False, "gemini", "gemini-json"),
    (".gemini/antigravity/conversations/c.db", True, "antigravity", "antigravity-db"),
    (".gemini/antigravity-cli/conversations/c.db", True, "agy", "antigravity-db"),
    (".gemini/antigravity-cli/brain/i/.system_generated/logs/transcript.jsonl", False, "agy", "antigravity-brain"),
    (".gemini/antigravity/state.pbtxt", False, "antigravity", "antigravity-meta"),
    (".copilot/session-store.db", True, "copilot", "copilot-sqlite"),
    (".copilot/session-state/s/events.jsonl", False, "copilot", "copilot-events"),
    (".local/share/gorilla-opencode/gorilla-opencode.db", True, "gorilla-opencode", "opencode-sqlite"),
    (".kiro/sessions/h/sess_1/messages.jsonl", False, "kiro", "kiro-jsonl"),
]


@pytest.fixture
def home(tmp_path):
    for rel, is_db, _agent, _fmt in FIXTURES:
        if is_db:
            db(tmp_path, rel)
        else:
            put(tmp_path, rel, ZST if rel.endswith(".zst") else b'{"type": "x"}\n')
    return tmp_path


def run(home):
    """{path relative to home: row} of everything found."""
    result = discover.discover(home=home, roots=[str(home)])
    base = agents.posix(home) + "/"
    return {r["path"].replace(base, ""): r for r in result["stores"] + result["unclaimed"]}


@pytest.mark.parametrize("rel,is_db,agent,fmt", FIXTURES)
def test_every_store_format_is_claimed(home, rel, is_db, agent, fmt):
    row = run(home)[rel]
    assert (row["agent"], row["format"]) == (agent, fmt)


def test_unknown_stores_are_listed_not_dropped(home):
    db(home, "SomeApp/data.sqlite")
    put(home, "SomeApp/log.jsonl")
    db(home, "other/sessions/store")                        # no extension, but under a folder name agents use
    put(home, "idb/CURRENT", b"MANIFEST-000001\n")
    put(home, "idb/MANIFEST-000001", b"x")
    got = run(home)
    for rel, mark in (("SomeApp/data.sqlite", "sqlite"), ("SomeApp/log.jsonl", "jsonl"),
                      ("other/sessions/store", "sqlite"), ("idb", "leveldb")):
        assert got[rel]["agent"] == "" and got[rel]["marker"] == mark


def test_a_file_called_db_without_the_header_is_not_a_store(home):
    put(home, "SomeApp/thumbs.db", b"not a database at all")
    assert "SomeApp/thumbs.db" not in run(home)


def test_secret_stores_are_never_opened(home, monkeypatch):
    opened = []
    real = discover._head
    monkeypatch.setattr(discover, "_head", lambda path, n: opened.append(path) or real(path, n))
    put(home, ".codex/auth.json", b"{}")
    db(home, ".copilot/data.db")
    db(home, "app/token_cache.db")
    db(home, "app/Local Storage/leveldb.db")
    got = run(home)
    for bad in ("auth.json", "data.db", "token_cache", "Local Storage"):
        assert not [p for p in list(got) + opened if bad in p], bad


def test_links_are_not_followed(home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    put(outside, "far.jsonl")
    try:
        os.symlink(outside, home / "link", target_is_directory=True)
    except OSError:
        made = sys.platform == "win32" and subprocess.run(            # a junction needs no privilege
            ["cmd", "/c", "mklink", "/J", str(home / "link"), str(outside)], capture_output=True).returncode == 0
        if not made:
            pytest.skip("this account may not make links")
    assert not [p for p in run(home) if p.startswith("link/")]


def test_build_and_cache_folders_are_pruned(home):
    put(home, "x/node_modules/a.jsonl")
    assert "x/node_modules/a.jsonl" not in run(home)


def test_an_unchanged_file_is_not_read_again(home, tmp_path_factory, monkeypatch):
    out = tmp_path_factory.mktemp("state")
    first = discover.run(home=home, roots=[str(home)], out=out)
    assert first["new"] == len(FIXTURES)
    monkeypatch.setattr(discover, "_head", lambda path, n: pytest.fail("read again: " + path))
    second = discover.run(home=home, roots=[str(home)], out=out)
    assert second["new"] == 0 and len(second["stores"]) == len(FIXTURES)
    assert json.loads((out / "discovery.json").read_text(encoding="utf-8"))["new"] == 0


def test_summary_counts_per_agent(home):
    table = discover.summary(discover.discover(home=home, roots=[str(home)]))
    assert table["claude"]["claude-jsonl"][0] == 1 and table["agy"]["antigravity-db"][0] == 1


def test_every_agent_file_loads_and_names_unique_ids():
    ids = [a["id"] for a in agents.load()]
    assert len(ids) == len(set(ids))
    assert {"claude", "codex", "gemini", "antigravity", "agy", "copilot", "gorilla-opencode", "kiro"} <= set(ids)


def test_event_schema_redacts_cuts_and_addresses():
    e = events.make("codex", "s1", "command", text="curl -H 'Authorization: Bearer abcdef123456' x",
                    time=1796000000000, result="y" * 20000, exit="1", cwd="/w")
    assert list(e) == list(events.FIELDS)
    assert "abcdef123456" not in e["text"] and len(e["result"]) < 9000
    assert e["time"].endswith("Z") and e["exit"] is None
    again = events.make("codex", "s1", "command", text=e["text"], time=1796000000, result=e["result"])
    assert e["id"] == again["id"]
    with pytest.raises(ValueError):
        events.make("codex", "s1", "thing")
    assert events.iso("2026-12-13T10:00:00+01:00") == "2026-12-13T09:00:00Z" and events.iso("soon") == ""
