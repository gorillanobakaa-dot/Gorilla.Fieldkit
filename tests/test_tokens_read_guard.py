"""G13.4 part 1: one read guard for every agent."""
import json

from fieldkit.tokens import cost_daily, read_guard


def _big(tmp_path, n=400):
    f = tmp_path / "big.py"
    f.write_text("\n".join(f"def f{i}():\n    return {i} # padding padding" for i in range(n)), encoding="utf-8")
    return f


def test_every_agent_gets_the_outline_for_a_large_whole_read(tmp_path):
    f = _big(tmp_path)
    cases = {"claude": ("Read", {"file_path": str(f)}), "antigravity": ("view_file", {"AbsolutePath": str(f)}),
             "gemini-cli": ("read_file", {"absolute_path": str(f)}), "opencode": ("read", {"filePath": str(f)})}
    for agent, (tool, args) in cases.items():
        why = read_guard.check(agent, tool, args, "c-" + agent)
        assert why and "READ TOO LARGE" in why and "def f0" in why, agent


def test_a_narrow_read_passes_and_ranges_are_translated(tmp_path):
    f = _big(tmp_path)
    assert read_guard.check("claude", "Read", {"file_path": str(f), "offset": 10, "limit": 50}, "c") is None
    assert read_guard.call_target("claude", {"file_path": "x", "offset": 10, "limit": 5}) == ("x", 10, 14)
    assert read_guard.call_target("gemini-cli", {"absolute_path": "x", "offset": 0, "limit": 5}) == ("x", 1, 5)
    assert read_guard.check("claude", "Bash", {"file_path": str(f)}, "c") is None   # not a read tool


def test_walking_one_file_in_pieces_is_refused_once(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    f = _big(tmp_path)
    got = [read_guard.check("claude", "Read", {"file_path": str(f), "offset": 1 + i * 100, "limit": 100}, "s")
           for i in range(8)]                      # 8 x 100 lines = the whole file, about 17,800 chars > PAGED 16,000
    assert sum(1 for g in got if g) == 1 and "IN PIECES" in next(g for g in got if g)


def test_one_rule_file_feeds_antigravity():
    from fieldkit.antigravity import reads
    assert reads.LIMIT == read_guard.LIMITS["limit"] == 8000




def test_measure_counts_rereads(tmp_path):
    rows = []
    for i, path in enumerate(["/a.py", "/b.py", "/a.py"]):
        rows.append({"message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": "Read",
                                              "input": {"file_path": path}}]}})
        rows.append({"message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "x" * 100}]}})
    t = tmp_path / "s.jsonl"
    t.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    m = read_guard.measure(t)
    assert (m["reads"], m["chars"], m["reread_chars"], m["files"]) == (3, 300, 100, 2)
    assert cost_daily.main(["reads", str(t)]) == 0


def test_a_broken_guard_passes_the_read_and_leaves_one_line(tmp_path, monkeypatch):
    from fieldkit.antigravity import reads
    monkeypatch.setenv("FIELDKIT_READGUARD_DIR", str(tmp_path / "log"))
    monkeypatch.setattr(reads, "refusal", lambda payload: (_ for _ in ()).throw(RuntimeError("outline broke")))
    f = _big(tmp_path)
    assert read_guard.check("claude", "Read", {"file_path": str(f)}, "c-x") is None
    assert read_guard.error_count() == 1
    assert "outline broke" in read_guard.errors_file().read_text(encoding="utf-8")


def test_the_rules_are_parsed_once_per_process(monkeypatch):
    """G19.22: each read call parsed read_guard.yaml up to three times; now once."""
    import yaml
    read_guard.rules.cache_clear()
    parsed = []
    real = yaml.safe_load
    monkeypatch.setattr(yaml, "safe_load", lambda *a, **k: parsed.append(1) or real(*a, **k))
    for _ in range(3):
        read_guard.rules()
    assert len(parsed) == 1
    read_guard.rules.cache_clear()
