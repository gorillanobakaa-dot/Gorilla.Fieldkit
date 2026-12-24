"""Heat emergency 2026-12-11: the resident hook server spent 2,743 s of CPU in 11 h, mostly parsing a 32 MB unread ledger
on every call. The parse is cached by file stat, and the server reports its own CPU."""
import importlib.machinery
import json
import os
import sys
import time

import pytest

from fieldkit.core import filecache
from fieldkit.hookd import server, switch
from fieldkit.peers import unread_ledger as ul


def test_filecache_parses_once_until_the_file_changes(tmp_path):
    filecache.clear()
    p = tmp_path / "a.json"
    p.write_text('{"n": 1}', encoding="utf-8")
    parsed = []

    def parse(text):
        parsed.append(1)
        return json.loads(text)

    assert filecache.load(p, parse) == {"n": 1} and filecache.load(p, parse) == {"n": 1}
    assert len(parsed) == 1
    p.write_text('{"n": 22}', encoding="utf-8")
    assert filecache.load(p, parse) == {"n": 22} and len(parsed) == 2


def test_filecache_copy_is_private_and_shared_is_not_copied(tmp_path):
    filecache.clear()
    p = tmp_path / "a.json"
    p.write_text('{"x": [1]}', encoding="utf-8")
    a = filecache.load(p, json.loads)
    a["x"].append(2)
    assert filecache.load(p, json.loads) == {"x": [1]}
    assert filecache.load(p, json.loads, shared=True) is filecache.load(p, json.loads, shared=True)


def test_ledger_load_is_cached_and_a_write_is_seen(tmp_path, monkeypatch):
    filecache.clear()
    monkeypatch.setattr(ul, "store_path", lambda: tmp_path / "notes.json")
    ul.save({"notes": {"a": {"state": "unread"}}, "meta": {}})
    calls = []
    real = json.loads
    monkeypatch.setattr(ul.json, "loads", lambda t: calls.append(1) or real(t))
    ul.load(), ul.load(True), ul.load(True)
    assert len(calls) == 1
    d = ul.load()
    d["notes"]["b"] = {"state": "unread"}
    ul.save(d)
    assert set(ul.load(True)["notes"]) == {"a", "b"}


def test_hookd_keeps_the_cache_module_between_calls():
    assert "fieldkit.core.filecache" in server.KEEP


def test_stats_are_written_and_read_back(tmp_path):
    t = [1000.0]
    s = server.Stats(now=lambda: t[0])
    s.add("fieldkit.autopilot.room", 0.4)
    s.add("fieldkit.autopilot.toolrouter", 0.2)
    path = str(tmp_path / "stats.json")
    assert s.write(path=path) is False or os.path.exists(path)      # first write is due at once or after 30 s
    t[0] += 31
    assert s.write(path=path) is True
    assert s.write(path=path) is False                               # not again within 30 s
    d = json.loads(open(path, encoding="utf-8").read())
    assert d["calls"] == 2 and abs(d["cpu_s"] - 0.6) < 1e-6 and d["by_module"]["fieldkit.autopilot.room"]["calls"] == 1


def test_cpu_line_says_go_or_wait_with_the_figure(tmp_path):
    path = str(tmp_path / "stats.json")
    now = time.time()
    for cpu, word in ((10, "GO"), (5000, "WAIT")):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"started": now - 3600, "calls": 100, "cpu_s": cpu}, f)
        line = switch.cpu_line(path, now)
        assert f"hookd CPU: {word}:" in line and f"{cpu} s in 1.0 h" in line
    assert "no figures" in switch.cpu_line(str(tmp_path / "missing.json"))


def test_stats_count_calls_over_100_ms_and_the_slowest(tmp_path):      # G13.3 / F3.4
    s = server.Stats(now=lambda: 0.0)
    for wall in (0.03, 0.2, 0.05, 0.4):
        s.add("fieldkit.autopilot.room", 0.01, wall)
    path = str(tmp_path / "stats.json")
    assert s.write(force=True, path=path)
    d = json.loads(open(path, encoding="utf-8").read())
    assert d["slow_calls"] == 2 and d["wall_max_s"] == 0.4
    line = switch.cpu_line(path, d["started"] + 3600)
    assert "2 of 4 calls over 100 ms, slowest 0.4 s" in line


def test_the_memory_a_hook_leaves_behind_is_counted_under_its_name(tmp_path):
    s = server.Stats()
    s.add("fieldkit.tokens.trim", 0.1, 0.1, 1.5)
    s.add("fieldkit.tokens.trim", 0.1, 0.1, 0.25)
    path = str(tmp_path / "stats.json")
    s.write(force=True, path=path)
    assert json.loads(open(path, encoding="utf-8").read())["by_module"]["fieldkit.tokens.trim"]["grew_mb"] == 1.8


@pytest.fixture()
def module(tmp_path, monkeypatch):
    """A module of the package that lives in a folder of the test, imported through the server's finder."""
    import fieldkit
    f = tmp_path / "kept_probe.py"
    f.write_text("n = []\nword = 'one'\n", encoding="utf-8")
    monkeypatch.setattr(fieldkit, "__path__", [*fieldkit.__path__, str(tmp_path)])
    monkeypatch.setattr(server.KeptCode, "seen", {})
    monkeypatch.setattr(sys, "meta_path", [server.KeptCode, *sys.meta_path])

    def fresh():
        sys.modules.pop("fieldkit.kept_probe", None)
        importlib.invalidate_caches()
        return importlib.import_module("fieldkit.kept_probe")
    yield f, fresh
    sys.modules.pop("fieldkit.kept_probe", None)
    vars(fieldkit).pop("kept_probe", None)


def test_an_unchanged_module_runs_again_without_being_read_again(module, monkeypatch):
    f, fresh = module
    first = fresh()
    first.n.append("left by the call before")
    monkeypatch.setattr(importlib.machinery.SourceFileLoader, "get_code", lambda *a: pytest.fail("read again"))
    monkeypatch.setattr(importlib.machinery.PathFinder, "find_spec", lambda *a: pytest.fail("looked for again"))
    again = fresh()
    assert again is not first and again.n == [] and again.word == "one"


def test_a_module_changed_on_disk_is_read_again_and_a_removed_one_is_gone(module):
    f, fresh = module
    fresh()
    f.write_text("word = 'changed'\n", encoding="utf-8")
    assert fresh().word == "changed"
    f.unlink()
    with pytest.raises(ModuleNotFoundError):
        fresh()


def test_a_package_keeps_its_folder_when_it_runs_again(tmp_path, monkeypatch):
    monkeypatch.setattr(server.KeptCode, "seen", {})
    for _ in range(2):
        spec = server.KeptCode.find_spec("fieldkit.hookd", __import__("fieldkit").__path__)
        spec.loader.get_code("fieldkit.hookd")
        assert [os.path.basename(p) for p in spec.submodule_search_locations] == ["hookd"]
    assert server.KeptCode.find_spec("json") is None              # only Fieldkit's own modules
