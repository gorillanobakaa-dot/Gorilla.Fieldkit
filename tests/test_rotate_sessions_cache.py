"""G19.23 B004-08: the Claude Code session list is walked once a minute, not on every check."""
import os

import pytest

from fieldkit.tokens import rotate, session_cost as sc


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))


def _adapter(tmp_path):
    d = tmp_path / "projects" / "p"
    d.mkdir(parents=True)
    (d / "a.jsonl").write_text("{}\n", encoding="utf-8")
    return sc.ClaudeCode(tmp_path / "projects"), d


def test_second_check_inside_a_minute_does_not_walk_the_folders(tmp_path, monkeypatch):
    a, d = _adapter(tmp_path)
    now = os.path.getmtime(d / "a.jsonl") + 5
    assert [p.name for _, p in rotate.sessions(1, [a], now)] == ["a.jsonl"]
    walks = []
    monkeypatch.setattr(sc.ClaudeCode, "sessions", lambda self: walks.append(1) or [])
    assert [p.name for _, p in rotate.sessions(1, [a], now + 30)] == ["a.jsonl"]
    assert walks == []
    rotate.sessions(1, [a], now + rotate.SESSIONS_TTL + 1)
    assert walks == [1]


def test_a_new_project_folder_ends_the_cache_at_once(tmp_path):
    a, d = _adapter(tmp_path)
    before = os.stat(tmp_path / "projects").st_mtime_ns
    now = os.path.getmtime(d / "a.jsonl") + 5
    rotate.sessions(1, [a], now)
    n = tmp_path / "projects" / "q"
    n.mkdir()
    (n / "b.jsonl").write_text("{}\n", encoding="utf-8")
    os.utime(tmp_path / "projects", ns=(before, before))       # both folders in one step of the Windows clock
    assert sorted(p.name for _, p in rotate.sessions(1, [a], now + 1)) == ["a.jsonl", "b.jsonl"]
