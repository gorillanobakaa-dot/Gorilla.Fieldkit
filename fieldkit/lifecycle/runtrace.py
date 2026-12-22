"""P146 stage 2: what a run did, read from the agent's own JSON / JSON-lines output (no model, offline).

`summarize(text)` returns tokens in/out, cost, each tool call (name, exit code, milliseconds), provider errors
and the thinking text when the provider returned it. Key names differ between agents, so it matches by name
anywhere in the tree. `modelcheck.record` puts the summary into each line of state/autopilot/runs.jsonl.
"""
import json

from .roles import ends

TOK_IN = ("input_tokens", "inputTokens", "prompt_tokens", "input")
TOK_OUT = ("output_tokens", "outputTokens", "completion_tokens", "output")
COST = ("cost", "total_cost", "cost_usd")
TOOL = ("tool", "toolName", "tool_name")
EXIT = ("exit", "exitCode", "exit_code", "returncode")
MS = ("duration_ms", "durationMs", "elapsed_ms")
THINK = ("reasoning", "thinking")
ERR = ("error", "errors")


def _events(text):
    text = (text or "").strip()
    try:
        yield json.loads(text)
        return
    except ValueError:
        pass
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(("{", "[")):
            try:
                yield json.loads(line)
            except ValueError:
                pass


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def summarize(text, max_think=2000):
    out = {"tokens_in": 0, "tokens_out": 0, "cost": 0.0, "tools": [], "errors": [], "thinking": ""}

    def first(o, keys):
        return next((o[k] for k in keys if _num(o.get(k)) is not None), None)

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
            return
        if not isinstance(o, dict):
            return
        v = first(o, TOK_IN)
        out["tokens_in"] += int(v or 0)
        v = first(o, TOK_OUT)
        out["tokens_out"] += int(v or 0)
        v = first(o, COST)
        out["cost"] += float(v or 0)
        name = next((o[k] for k in TOOL if isinstance(o.get(k), str)), None)
        if name:
            call = {"tool": name}
            if first(o, EXIT) is not None:
                call["exit"] = first(o, EXIT)
            if first(o, MS) is not None:
                call["ms"] = first(o, MS)
            out["tools"].append(call)
        for k in THINK:
            if isinstance(o.get(k), str) and len(out["thinking"]) < max_think:
                out["thinking"] += o[k][:max_think - len(out["thinking"])]
        for k in ERR:
            v = o.get(k)
            if v:
                out["errors"].append(ends(str(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)), 300, 1500))
        for v in o.values():
            if isinstance(v, (dict, list)):
                walk(v)

    for ev in _events(text):
        walk(ev)
    out["cost"] = round(out["cost"], 6)
    return out
