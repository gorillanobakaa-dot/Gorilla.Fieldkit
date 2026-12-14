"""G14.105 stage 1: one read-only map of every agent's session stores; a missing agent is a row, never silent."""
from pathlib import Path

from fieldkit.capture import profiles, stores


def test_light_inventory_counts_history_by_metadata_and_keeps_the_outermost_match(tmp_path):
    root = tmp_path / ".codex"
    (root / "sessions" / "2026").mkdir(parents=True)
    (root / "sessions" / "2026" / "a.jsonl").write_text("x" * 10)
    (root / "sessions" / "b.jsonl").write_text("y" * 5)
    (root / "cache.bin").write_text("z")
    rules = [profiles.Rule("native", "sessions", "history", "Codex sessions"),
             profiles.Rule("native", "sessions/2026", "history", "inner"),
             profiles.Rule("native", "cache.bin", "cache", "cache")]
    items, _, errors = stores.light_inventory([profiles.Root("native", root)], rules, {"history"})
    assert errors == [] and len(items) == 1
    it = items[0]
    assert Path(it.path).name == "sessions" and it.files == 2 and it.size == 15 and it.newest > 0


def test_scan_lists_every_agent_and_a_failing_or_empty_one_stays_a_row():
    one = type("I", (), {"path": "/x/s", "detail": "d", "files": 3, "size": 30, "newest": 0})

    def discover(name):
        if name == "codex":
            raise OSError("boom")
        return [], [], None, []

    def inventory(roots, rules, groups, cutoff):
        assert groups == {"history"}
        inventory.n += 1
        return ([one] if inventory.n == 1 else []), [], []     # only the first agent has a store
    inventory.n = 0
    rows = stores.scan(["antigravity", "codex", "kiro"], discover, inventory)
    assert [r["agent"] for r in rows] == ["antigravity", "codex", "kiro"]
    assert rows[0]["files"] == 3 and rows[0]["bytes"] == 30
    assert rows[1]["stores"] == [] and "boom" in rows[1]["errors"][0]
    text = "\n".join(stores.lines(rows))
    assert "/x/s" in text and "none found" in text and "1 of 3 agents" in text


def test_every_profile_is_scanned_by_default_including_codex_and_antigravity():
    rows = stores.scan(discover=lambda n: ([], [], None, []), inventory=lambda *a: ([], [], []))
    names = {r["agent"] for r in rows}
    assert {"codex", "antigravity", "claude"} <= names and len(rows) == len(profiles.profile_names())
