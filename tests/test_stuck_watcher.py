import json

from fieldkit.lifecycle import stuckwatch as sw
from fieldkit.thermal import buildguard

NOW = 10_000.0


def _check(cmd, mtime):
    return sw.check("x", now=NOW, commands=[(cmd, "o.output")], mtime=lambda p: mtime)


def test_waiter_counts_even_with_old_output():
    for c in ("fieldkit task watch T-1", "fieldkit ship ci-wait", 'python -m fieldkit wait --until "x" --timeout 900'):
        assert _check(c, NOW - 5000) == []


def test_fresh_output_work_command_counts():
    assert _check("fieldkit guard -- git commit -m x", NOW - 599) == []


def test_old_or_missing_output_work_command_does_not_count():
    assert _check("fieldkit guard -- git commit -m x", NOW - 601)
    assert _check("git push", None)


def test_refusal_prints_next_line_and_no_commands_means_no_refusal():
    why = _check("git merge origin/main", None)[0]
    assert 'NEXT: python -m fieldkit wait --until "' in why and "--timeout 900" in why
    assert sw.check("x", commands=[]) == []


def test_transcript_parse_finds_running_and_finished(tmp_path):
    def use(i, cmd):
        return {"message": {"content": [{"type": "tool_use", "id": i, "input": {"command": cmd, "run_in_background": True}}]}}

    def res(i, p):
        return {"message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": f"Output is being written to: {p}"}]}}
    rows = [use("a", "git commit"), res("a", "C:/t/a.output"), use("b", "git push"), res("b", "C:/t/b.output"),
            {"message": {"content": [{"type": "text", "text": "<task-notification> C:/t/b.output done"}]}}]
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert sw.background_commands(f) == [("git commit", "C:/t/a.output")]


def test_guard_heartbeat_says_step():
    lines = []
    with buildguard.heartbeat(lines.append, "git commit", interval=0.05, step=lambda: "pre-commit testcost"):
        import time
        time.sleep(0.3)
    assert lines and "still running git commit" in lines[0] and "pre-commit testcost" in lines[0]
