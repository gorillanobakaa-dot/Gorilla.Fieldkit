"""G11.45 memory gap 10: Codex's own memory store is read like a Claude memory file."""
import sqlite3

from fieldkit.capture import codex_scan


def _store(home, rows):
    (home / ".codex").mkdir(parents=True)
    c = sqlite3.connect(home / ".codex" / "memories_1.sqlite")
    c.execute("CREATE TABLE stage1_outputs (thread_id TEXT PRIMARY KEY, source_updated_at INTEGER NOT NULL, "
              "raw_memory TEXT NOT NULL, rollout_summary TEXT NOT NULL, rollout_slug TEXT, generated_at INTEGER NOT NULL)")
    c.executemany("INSERT INTO stage1_outputs VALUES (?,?,?,?,?,?)", rows)
    c.commit()
    c.close()


def test_codex_memories_are_read_in_order_and_missing_or_foreign_stores_read_as_none(tmp_path):
    assert codex_scan.memories(tmp_path) == []                                    # no store at all
    _store(tmp_path, [("t2", 1, "rule two", "sum two", None, 20), ("t1", 1, "rule one", "sum one", None, 10)])
    got = codex_scan.memories(tmp_path)
    assert [m["thread"] for m in got] == ["t1", "t2"] and got[0]["memory"] == "rule one"
    other = tmp_path / "other"
    (other / ".codex").mkdir(parents=True)
    (other / ".codex" / "memories_1.sqlite").write_bytes(b"not a database at all")
    assert codex_scan.memories(other) == []                                       # unreadable: no memories, no crash
