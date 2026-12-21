"""P146 stage 2: tokens, cost, tool timings, errors and thinking are read from the agent output."""
import json

from fieldkit.lifecycle import modelcheck, runtrace

OUT = "\n".join(json.dumps(e) for e in [
    {"type": "step", "usage": {"input_tokens": 100, "output_tokens": 20}, "cost": 0.01},
    {"type": "tool", "tool": "bash", "exitCode": 124, "duration_ms": 5000},
    {"type": "reasoning", "thinking": "plan it"},
    {"type": "err", "error": "429 quota"},
    "x"])


def test_summarize():
    s = runtrace.summarize(OUT)
    assert (s["tokens_in"], s["tokens_out"], s["cost"]) == (100, 20, 0.01)
    assert s["tools"] == [{"tool": "bash", "exit": 124, "ms": 5000}]
    assert s["thinking"] == "plan it" and s["errors"] == ["429 quota"]


def test_plain_text_is_empty():
    s = runtrace.summarize("hello")
    assert s["tokens_in"] == 0 and s["tools"] == []


def test_record_carries_trace(tmp_path):
    r = {"agent": "a", "model": "m", "rc": 0, "stdout": OUT, "stderr": "boom"}
    log = tmp_path / "r.jsonl"
    modelcheck.record(r, path=log)
    line = json.loads(log.read_text(encoding="utf-8"))
    assert line["trace"]["tools"][0]["exit"] == 124 and line["stderr_tail"] == "boom"
