"""Per-session multi-agent launch choice (owner order 2026-11-25, P39 hook enforcement).

Whenever an interactive AI session wants to start another coding session (`fieldkit peers link ask` over the cable or
`fieldkit task start` locally/remotely), it MUST NOT default to Claude or guess an agent on its own:
1. The PreToolUse hook blocks the launch until the owner has been asked (AskUserQuestion / ask_question) to pick from
   the available agents (Claude, Antigravity IDE, agy, Gemini CLI, OpenAI Codex, Gorilla OpenCode), provider, model,
   and reasoning level (`fieldkit models menu` / `fieldkit models menu --device peer`).
2. The owner's answer is recorded for this session via:
   `python -m fieldkit route choose --session-agent AGENT [--session-provider PROV] --session-model MODEL --session-thinking LEVEL [--session SID]`
3. Subsequent `peers link ask` / `task start` commands in this session are allowed only when their `--agent`, `--model`,
   and `--thinking` match what the owner chose. Headless autopilot runs (`FIELDKIT_AUTOPILOT=1` / `FIELDKIT_JOB_DIR`)
   continue to use `choices.json` (`fieldkit models remember`) without blocking.
"""
import json
import os
import re
import shlex
import time

from . import modelnames, sessionmode

LAUNCH_RE = re.compile(
    r"(?:^|[;&|]\s*|\s)"
    r"(?:fieldkit(?:\.exe)?|python[\d.]*(?:\.exe)?\s+-m\s+fieldkit)\s+"
    r"(?:(peers\s+link\s+ask)|(task\s+start))\b",
    re.I,
)


def _path(sid):
    clean = sessionmode.SAFE.sub("_", str(sid or "unknown"))[:80]
    return sessionmode.mode_dir() / f"{clean}.agent.json"


def current(sid):
    """-> the owner's recorded {agent, provider, model, thinking, at} for session `sid`, or None."""
    try:
        d = json.loads(_path(sid).read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("agent") and d.get("model") and d.get("thinking"):
            return d
    except (OSError, ValueError, TypeError):
        pass
    return None


def write(sid, agent, model, thinking, provider=None):
    """Validate `(agent, provider, model, thinking)` against choice.yaml + spend/quota guards and record for `sid`."""
    from . import choice, models

    chk = models.validate_agent_choice(
        agent=agent, model=model, thinking=thinking, require_explicit=True, role="worker", origin="route choose"
    )
    if not chk["ok"]:
        raise ValueError(chk["why"])
    cdata = choice.load()
    ainfo = (cdata.get("agents") or {}).get(chk["agent"]) or {}
    provs = list(ainfo.get("providers") or [])
    prov = (provider or "").strip().lower()
    if prov and prov not in provs:
        raise ValueError(f"{chk['agent']} does not drive provider {prov!r}; valid: {', '.join(provs)}")
    if not prov:
        prov = provs[0] if len(provs) == 1 else ""
    rec = {
        "agent": chk["agent"],
        "provider": prov,
        "model": chk["model"],
        "thinking": chk["thinking"],
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    p = _path(sid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec), encoding="utf-8")
    return rec


def _extract_flag(tokens, *names):
    want = {n.lower() for n in names}
    for i, tok in enumerate(tokens):
        low = tok.lower()
        if low in want and i + 1 < len(tokens):
            return tokens[i + 1]
        for n in want:
            if low.startswith(n + "="):
                return tok.split("=", 1)[1]
    return None


def _tokens(seg):
    try:
        return shlex.split(seg, posix=os.name != "nt")
    except ValueError:
        return seg.split()


def _segments(command):
    """Split on ; && || and newlines, but never inside quotes (a `--again "why; more"` text is one argument)."""
    out, cur, q, i = [], [], None, 0
    while i < len(command):
        c = command[i]
        if q:
            if c == "\\" and q == '"' and i + 1 < len(command):  # an escaped quote does not close the text
                cur.append(command[i:i + 2])
                i += 2
                continue
            if c == q:
                q = None
        elif c in "\"'":
            q = c
        elif c == ";" or c == "\n" or command.startswith("&&", i) or command.startswith("||", i):
            out.append("".join(cur).replace("\r", ""))
            cur = []
            i += 2 if c in "&|" else 1
            continue
        cur.append(c)
        i += 1
    out.append("".join(cur).replace("\r", ""))
    return out


def command_refusal(command, sid="unknown"):
    """-> refusal message when `command` launches `peers link ask` or `task start` without the owner's confirmed agent
    choice for `sid` (or with mismatched `--agent`/`--model`/`--thinking`), else None."""
    if not command or os.environ.get("FIELDKIT_AUTOPILOT") == "1" or os.environ.get("FIELDKIT_JOB_DIR"):
        return None
    for seg in _segments(command):
        m = LAUNCH_RE.search(seg)
        if not m:
            continue
        toks = [t.strip("\"'") for t in _tokens(seg)]
        low_toks = {t.lower() for t in toks}
        if "-h" in low_toks or "--help" in low_toks:
            continue
        if m.group(2) and "--run" in low_toks:  # `fieldkit task start --run` is a plain deterministic command, no AI
            continue
        # P78 (owner 2026-12-18): no question, no inherited model. jobmodel.decide is the one decision: no flags -> the
        # cheap normal row starts; flags are checked against the job's level and the live ceiling. A grant only raises the
        # ceiling, and the session's own (coordinator's) recorded model is not an input.
        from . import jobmodel
        asked_agent = (_extract_flag(toks, "--agent") or "").strip().lower()
        asked_model = (_extract_flag(toks, "--model") or "").strip()
        asked_think = (_extract_flag(toks, "--thinking") or "").strip().lower()
        asked_diff = (_extract_flag(toks, "--difficulty") or "").strip().lower()
        if not (asked_agent or asked_model or asked_think or asked_diff):
            continue
        dec = jobmodel.decide({"agent": asked_agent, "model": asked_model, "thinking": asked_think,
                               "difficulty": asked_diff})
        if dec["refused"]:
            return f"MODEL REFUSED: {dec['reason']}."
    return None


def call_refusal(call):
    """PreToolUse check for shell calls in `toolrouter.verdict`."""
    tool = str((call or {}).get("tool_name") or "").strip().lower()
    if tool not in ("bash", "powershell", "exec_command", "run_shell_command", "run_command"):
        return None
    ti = (call or {}).get("tool_input") or {}
    cmd = ti.get("command") or ti.get("CommandLine") or ""
    return command_refusal(str(cmd), sessionmode.session_id(call))
