"""Explore savings (fieldkit/tokens/explore_savings.py, P57 E4): a cheaper child SAVES, a dearer one COSTS MORE, and a
run that cannot be measured is UNKNOWN, never counted as a saving."""
import json

from fieldkit.tokens import agent_models as am
from fieldkit.tokens import explore_savings as es

PRICES = {"providers": {"anthropic": {"models": {
    "parent": [{"input": 10.0, "output": 50.0, "cache_read": 1.0, "cache_write_5m": 12.0}],
    "child": [{"input": 1.0, "output": 5.0, "cache_read": 0.1, "cache_write_5m": 1.0}]}}}}


def _write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _assistant(mid, model, blocks, usage=None):
    return {"type": "assistant", "message": {"id": mid, "model": model, "content": blocks,
                                             "usage": usage or {"input_tokens": 1, "output_tokens": 1}}}


def _run(home, *, read_chars, child_input, child_model="child", use="u1", started=True):
    session = home / "projects" / "p" / "s1"
    (session / "subagents").mkdir(parents=True)
    start = [{"type": "tool_use", "id": use if started else "other", "name": "Agent", "input": {"prompt": "find x"}}]
    _write(session.with_suffix(".jsonl"), [_assistant("m1", "parent", start), _assistant("m2", "parent", [])])
    (session / "subagents" / "agent-a.meta.json").write_text(
        json.dumps({"agentType": "Explore", "toolUseId": use}), encoding="utf-8")
    _write(session / "subagents" / "agent-a.jsonl", [
        _assistant("c1", child_model, [], {"input_tokens": child_input, "output_tokens": 10}),
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * read_chars}]}},
        _assistant("c2", child_model, [{"type": "text", "text": "found: a.py:1"}])])


def test_a_big_read_by_a_cheap_child_saves(tmp_path):
    _run(tmp_path, read_chars=400_000, child_input=1000)
    r = es.report(tmp_path, prices=PRICES)
    assert r["counts"] == {"SAVES": 1, "COSTS MORE": 0, "UNKNOWN": 0}
    assert r["paid"] < r["direct_low"] < r["direct_high"]


def test_a_small_read_by_a_costly_child_costs_more(tmp_path):
    _run(tmp_path, read_chars=40, child_input=1_000_000)
    assert es.report(tmp_path, prices=PRICES)["counts"]["COSTS MORE"] == 1


def test_unpriced_or_unattributed_runs_are_unknown_not_savings(tmp_path):
    _run(tmp_path / "a", read_chars=400_000, child_input=1000, child_model="no-such-model")
    _run(tmp_path / "b", read_chars=400_000, child_input=1000, started=False)
    for home in (tmp_path / "a", tmp_path / "b"):
        r = es.report(home, prices=PRICES)
        assert r["counts"] == {"SAVES": 0, "COSTS MORE": 0, "UNKNOWN": 1} and r["paid"] == 0


def test_cli_says_which_products_are_not_readable(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_CLAUDE_HOME", str(tmp_path))
    assert am.main(["savings"]) == 0
    out = capsys.readouterr().out
    assert "no retained Explore run" in out and "antigravity: helpers NOT readable" in out


def test_explore_template_is_bounded():
    fm = am.frontmatter(am.TEMPLATE)
    assert fm["maxturns"] == "12" and "Agent" not in fm["tools"] and "Write" not in fm["tools"]


def test_a_parent_with_many_explore_runs_is_read_once(tmp_path, monkeypatch):
    """G19.20: report() read the whole parent transcript once per Explore run; now once per parent."""
    _run(tmp_path, read_chars=400_000, child_input=1000)
    session = tmp_path / "projects" / "p" / "s1"
    parent = session.with_suffix(".jsonl")
    start2 = [{"type": "tool_use", "id": "u2", "name": "Agent", "input": {"prompt": "find y"}}]
    rows = [json.loads(x) for x in parent.read_text(encoding="utf-8").splitlines()]
    _write(parent, rows + [_assistant("m3", "parent", start2)])
    (session / "subagents" / "agent-b.meta.json").write_text(
        json.dumps({"agentType": "Explore", "toolUseId": "u2"}), encoding="utf-8")
    (session / "subagents" / "agent-b.jsonl").write_bytes((session / "subagents" / "agent-a.jsonl").read_bytes())
    es._index.cache_clear()
    reads = []
    real = es._lines
    monkeypatch.setattr(es, "_lines", lambda p: reads.append(str(p)) or real(p))
    r = es.report(tmp_path, prices=PRICES)
    assert len(r["runs"]) == 2 and reads.count(str(parent)) == 1
    assert r["counts"]["SAVES"] == 2
