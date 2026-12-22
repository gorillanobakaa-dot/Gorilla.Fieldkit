"""Did the agent answer with the model it was asked for? (plan row P143) and one record per run (P146 stage 1).

P143: Gorilla OpenCode was asked for `gemini-helium-low` (OPENCODE_MODEL) and silently answered with the model
saved in its config.json. A run must use the model it was given, or refuse and say so: never a quiet switch.
`check(result)` reads the model names the agent's JSON output reports; any name that is not the asked model turns
the result into a refusal (rc 3, `refused`, a plain `why`). No model named at all leaves `model_verified: false`.

P146 stage 1: `record(result)` appends one JSON line per run to state/autopilot/runs.jsonl: a header (OS, Python,
shell, folder), agent, model asked and answered, thinking level, exit code, timeout and seconds. P146 stage 2: the line also
carries `trace` (runtrace.py: tokens, cost, tool calls with exit and ms, errors, thinking). Per-turn context kept/pruned
and hook names need Gorilla OpenCode's own export (its repo).

Applied by `fieldkit autopilot AGENT PROMPT --model M` (fieldkit/cli.py) around autopilot.run.agent_run.
"""

import json
import os
import platform
import sys
import time
from .roles import ends as _ends

PROVIDERS = ("antigravity", "google", "gemini-cli", "openai", "anthropic", "local", "ollama", "llamacpp",
             "openrouter", "copilot")
MODEL_KEYS = ("model", "modelID", "modelId", "model_id")
LOG = "runs.jsonl"


def key(name):
    """`antigravity.gemini-helium-low`, `antigravity/gemini-helium-low` and `gemini-helium-low` are one model."""
    s = str(name or "").strip().lower()
    for sep in ("/", "."):
        head, _, tail = s.partition(sep)
        if tail and head in PROVIDERS:
            s = tail
    return s


def answered(text):
    """Every model name a JSON or JSON-lines agent output reports."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in MODEL_KEYS and isinstance(v, str) and v.strip():
                    found.append(v.strip())
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    text = text or ""
    try:
        walk(json.loads(text))
    except (ValueError, TypeError):
        for line in text.splitlines():
            line = line.strip()
            if line.startswith(("{", "[")):
                try:
                    walk(json.loads(line))
                except ValueError:
                    pass
    return sorted(set(found))


def check(result):
    """Mark an agent_run result: model_answered, model_verified; a different model makes it a refusal."""
    if not isinstance(result, dict) or not result.get("model"):
        return result
    asked = result["model"]
    seen = answered(result.get("stdout"))
    wrong = [m for m in seen if key(m) != key(asked)]
    result["model_answered"] = seen
    result["model_verified"] = bool(seen) and not wrong
    if wrong:
        result.update(ok=False, rc=3, refused=True,
                      why=f"{result.get('agent', 'the agent')} was asked for model {asked!r} but answered with "
                          f"{', '.join(wrong)}: the result is not used. Fix the agent's saved model or its per-run "
                          "model setting, then run again")
    return result


def default_log():
    from ..autopilot import hardlines
    return hardlines.STATE / LOG


def record(result, cwd=None, timeout=None, path=None):
    """Append one line about this run to state/autopilot/runs.jsonl; never fails the run."""
    if not isinstance(result, dict):
        return None
    line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "os": platform.platform(), "python": sys.version.split()[0],
            "shell": os.environ.get("SHELL") or os.environ.get("COMSPEC") or "", "folder": str(cwd or os.getcwd()),
            "agent": result.get("agent"), "model_asked": result.get("model"),
            "model_answered": result.get("model_answered", []), "thinking": result.get("thinking"),
            "rc": result.get("rc"), "timed_out": result.get("timed_out"), "deadline_s": timeout,
            "seconds": result.get("seconds"), "why": result.get("why", "")}
    try:
        from . import runtrace
        line["trace"] = runtrace.summarize(result.get("stdout"))
        line["stderr_tail"] = _ends(result.get("stderr") or "", 500, 1500)
    except Exception:
        pass
    try:
        p = path or default_log()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        return None
    return line


def checked(result, cwd=None, timeout=None):
    """check + record: what the CLI applies to every `autopilot AGENT PROMPT` run."""
    result = check(result)
    record(result, cwd=cwd, timeout=timeout)
    return result
