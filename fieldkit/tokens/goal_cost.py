"""goal cost: the warning before a repeat-until-done mode (/goal) and the measurement behind it.

usage:
    fieldkit goal-cost                       the warning as a person sees it (Claude Code, your model if known)
    fieldkit goal-cost --agent codex         the same for another agent (claude codex gemini antigravity opencode)
    fieldkit goal-cost SESSION               price one session's turns by what started them: you, the /goal Stop hook,
                                             a background notification (prices from scorecard_cost, no new table)
    fieldkit goal-cost SESSION --write       also refresh `measured` in goal_cost.yaml from that session
    fieldkit goal-cost --hook [--agent A]    the hook: stdin = the agent's hook call; prints the warning when the prompt
                                             is the repeat-until-done command. Never blocks, never fails the call.
    fieldkit goal-cost --json                one JSON object, nothing else on stdout

Every number in the warning is in goal_cost.yaml (the one data file); the prices come from prices.json through
scorecard_cost. Claude Code: after /goal the hook UserPromptSubmit really runs, with the prompt "A session-scoped Stop
hook is now active with condition: ..." (read from transcripts), so the warning comes BEFORE the first restart. Where an
agent's hook cannot see the command, the first restart's prompt carries the warning (fallback, at most one turn lost).
Owner order 2026-12-15 (G15.38).
"""
import argparse
import bisect
import json
import os
import re
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

# yaml is imported where used, never at module level: the room step of every hook imports this module and the
# parser costs 40 ms (test_the_whole_hook_process_measured_and_loads_no_yaml)

DATA = Path(__file__).with_name("goal_cost.yaml")
REFERENCE = "claude-opus-5-5"
ORIGINS = ("owner", "goal", "background", "system")
BACKGROUND = re.compile(r"^\s*(<task-notification>|<system-reminder>|Another Claude session sent a message|<cross-session-message)")
GOAL = re.compile(r"^\s*(Stop hook feedback:|Goal check-in:)")
SYSTEM = re.compile(r"^\s*This session is being continued")
#: a cheap superset of every `match` / `fallback_match` pattern of goal_cost.yaml: a prompt without these words cannot hit
#: one, so hook_line never imports yaml for it (G19.21; test_the_prefilter_covers_every_pattern_of_the_yaml)
MAYBE = re.compile(r"/goal|/loop|Stop hook|Goal check-in")
#: a cheap superset of every `match` / `fallback_match` pattern of goal_cost.yaml: a prompt without these words cannot hit
#: one, so hook_line never imports yaml for it (G19.21; test_the_prefilter_covers_every_pattern_of_the_yaml)
MAYBE = re.compile(r"/goal|/loop|Stop hook|Goal check-in")


def load(path=None):
    return load_yaml(Path(path or DATA).read_text(encoding="utf-8"))


# ---- prices: only from scorecard_cost / prices.json ---------------------------------------------------------------
def _codex_price(model):
    """-> a price entry from lifecycle/models.yaml (Codex / OpenAI table) for a model prices.json lacks, or None."""
    try:
        row = (load_yaml((Path(__file__).resolve().parents[1] / "lifecycle" / "models.yaml").read_text(encoding="utf-8"))
               .get("codex_models") or {}).get(str(model).lower())
    except (OSError, ValueError):
        return None
    if not row:
        return None
    return {"input": row["input_per_1m_usd"], "output": row["output_per_1m_usd"], "cache_read": row["cached_per_1m_usd"]}


def _price(model):
    """-> the saved price of a model: prices.json through scorecard_cost first, else the Codex table; never a guess."""
    from ..lifecycle import scorecard_cost as c
    return c.price_of(c.prices(), model or REFERENCE) or _codex_price(model or REFERENCE)


WRITE_FALLBACK = {"cache_write_1h": ("cache_write_1h", "cache_write_5m", "input"), "cache_read": ("cache_read",)}


def _rate(price, key):
    for k in WRITE_FALLBACK.get(key, (key,)):
        if price.get(k):
            return price[k]
    return None


def scenario_usd(data, scenario, model=None):
    """-> the scenario's dollars for `model` (default: the reference model's, as measured): the measured figure scaled by
    the ratio of the model's price to the reference price on the price that dominates the run. None when the model has
    no saved price (the caller says so; no guess)."""
    usd = float(scenario["usd"])
    if not model or model == data["measured"]["reference_model"]:
        return usd
    mine, ref = _price(model), _price(data["measured"]["reference_model"])
    key = scenario["price_key"]
    if not mine or not ref or not _rate(mine, key) or not _rate(ref, key):
        return None
    return usd * _rate(mine, key) / _rate(ref, key)


def dollars(x):
    x = float(x)
    if x >= 1000:
        return f"{round(x, -2):,.0f}"
    return f"{x:,.0f}"


def fields(data, agent="claude", model=None):
    """-> the {placeholder: text} of the warning. Pure: the same data, agent and model give the same words."""
    m, by = data["measured"], {s["id"]: s for s in data["scenarios"]}
    f = {"turns": m["turns"], "days": m["days"], "million_tokens": m["million_tokens"], "usd": f"{m['usd']:.0f}",
         "off": data["agents"][agent]["off"], "model": model or m["reference_model"], "agent": agent}
    for i, s in by.items():
        v = scenario_usd(data, s, model)
        f[i] = dollars(v) if v is not None else None
        f["m_" + i] = f"{s['context_tokens'] * s['calls'] / 1e6:.0f}"      # million tokens re-read, any price
    f["priced"] = all(f[i] is not None for i in by)
    return f


def warning(data=None, agent="claude", lang="en", model=None):
    """-> the warning, plain and firm, in the user's language (en when that language has no text)."""
    data = data or load()
    t = data["text"].get(lang) or data["text"]["en"]
    f = fields(data, agent, model)
    parts = ["head", "measured"]
    if not f["priced"]:
        parts.append("unknown")                       # no saved price: the tokens, never a guessed dollar figure
    else:
        parts.append("scenarios")
        if model and model != data["measured"]["reference_model"]:
            parts.append("model")
    parts += ["cheaper", "ask", "never_blocks"]
    return "\n".join(t[p].format(**f) for p in parts)


def language(env=None):
    from fieldkit.core import uilang          # one list, one choice; the computer's own language never decides (G17.50)
    return uilang.pick(env=env)


# ---- the hook ---------------------------------------------------------------------------------------------------
def matches(data, agent, prompt):
    """-> "command" (the repeat command itself), "fallback" (its first restart) or None."""
    a = data["agents"].get(agent)
    text = str(prompt or "")[:4000]
    if not a:
        return None
    if any(re.search(p, text) for p in a.get("match") or ()):
        return "command"
    if any(re.search(p, text) for p in a.get("fallback_match") or ()):
        return "fallback"
    return None


def _stamp(session):
    from ..core import settings
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", str(session or "none"))
    return Path(settings.state_root()) / "state" / "tokens" / "goal-warned" / safe


def _model_of(call):
    """-> the model a session last used (read from the tail of its transcript), or None."""
    path = call.get("transcript_path")
    if not path and isinstance(call.get("model"), str):
        return call["model"]
    try:
        if path and Path(path).is_file():
            with open(path, "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 400_000))
                tail = f.read().decode("utf-8", "replace").splitlines()
            for line in reversed(tail):
                m = re.search(r'"model":"([a-z0-9.\-]+)"', line)
                if m and not m.group(1).startswith("<"):
                    return m.group(1)
    except OSError:
        pass
    return call.get("model") if isinstance(call.get("model"), str) else os.environ.get("ANTHROPIC_MODEL") or None


def hook_line(call, event, agent=None, data=None, lang=None):
    """-> the warning text for this hook call, or "". Said at the command itself; at a fallback restart only when this
    session was not warned yet. Never raises, never blocks."""
    try:
        if event not in ("UserPromptSubmit", "BeforeAgent", "PreInvocation"):
            return ""
        if data is None and not MAYBE.search(str(call.get("prompt") or "")[:4000]):
            return ""                                 # most prompts: no yaml import, no 40 ms parse
        if data is None and not MAYBE.search(str(call.get("prompt") or "")[:4000]):
            return ""                                 # most prompts: no yaml import, no 40 ms parse
        data = data or load()
        agent = agent or call.get("_agent_kind") or "claude"
        agent = agent if agent in data["agents"] else "claude"
        hit = matches(data, agent, call.get("prompt"))
        if not hit:
            return ""
        stamp = _stamp(call.get("session_id"))
        if hit == "fallback" and stamp.exists():
            return ""
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass
        return warning(data, agent, lang or language(), _model_of(call))
    except Exception:  # noqa: BLE001 - a warning that cannot be built never breaks the prompt
        return ""


def hook(stdin=None, agent=None):
    """Standalone hook: JSON for the agent, with the text for the model (additionalContext) and for the person
    (systemMessage)."""
    try:
        call = json.loads((stdin or sys.stdin).read() or "{}")
        event = call.get("hook_event_name") or "UserPromptSubmit"
        text = hook_line(call, event, agent)
        if text:
            print(json.dumps({"systemMessage": text, "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    except Exception:  # noqa: BLE001
        pass
    return 0


# ---- the measurement: one session, every turn charged to what started it ------------------------------------------
def origin(text):
    if SYSTEM.match(text):
        return "system"
    if GOAL.match(text):
        return "goal"
    if BACKGROUND.match(text):
        return "background"
    return "owner"


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def find(session):
    """-> the transcript of a session id (or its first characters) or a path."""
    p = Path(session)
    if p.is_file():
        return p
    for base in (Path.home() / ".claude" / "projects",):
        for f in sorted(base.glob(f"*/{session}*.jsonl"), key=lambda x: x.stat().st_size, reverse=True):
            return f
    return None


def measure(path):
    """-> {origin: {turns, calls, tokens, usd}} for one Claude Code transcript, each message id priced once."""
    from ..lifecycle import scorecard as sc
    from ..lifecycle import scorecard_cost as c
    table = c.prices()
    starts = []                                       # (timestamp, origin) of every human-side turn start
    for r in sc.jsonl(str(path)):
        if r.get("type") != "user" or r.get("isSidechain") or not isinstance(r.get("message"), dict):
            continue
        text = _text(r["message"].get("content"))
        if text.strip() and str(r.get("timestamp") or ""):
            starts.append((str(r["timestamp"]), origin(text)))
    starts.sort()
    keys = [s[0] for s in starts]
    out = {o: {"turns": 0, "calls": 0, "tokens": 0, "usd": 0.0} for o in ORIGINS}
    for _, o in starts:
        out[o]["turns"] += 1
    unpriced = set()
    for m in c.messages(sc, str(path)).values():
        i = bisect.bisect_right(keys, m["at"]) - 1
        o = starts[i][1] if i >= 0 else "owner"
        price = c.price_of(table, m["model"], m["at"])
        row = out[o]
        row["calls"] += 1
        row["tokens"] += sum(m["tok"].values())
        if price:
            row["usd"] += c.dollars(m["tok"], price, m["fast"])
        else:
            unpriced.add(str(m["model"]))
    out["_unpriced"] = sorted(unpriced)
    return out


def table(res):
    rows = ["| Started by | Turns | Model calls | Million tokens | USD |", "|---|---|---|---|---|"]
    names = {"owner": "You (typed messages and their work)", "goal": "The /goal Stop hook",
             "background": "Background notifications and other sessions", "system": "Context summaries"}
    for o in ORIGINS:
        r = res[o]
        rows.append(f"| {names[o]} | {r['turns']} | {r['calls']} | {r['tokens'] / 1e6:.1f} | {r['usd']:.2f} |")
    return "\n".join(rows)


def log(session, res, path=None):
    from ..core import settings
    p = Path(path) if path else Path(settings.state_root()) / "state" / "tokens" / "goal-cost.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": str(session)[:8],
           **{o: {k: round(v, 4) for k, v in res[o].items()} for o in ORIGINS}}
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return p


def refresh(res, session, path=None, days=None, first=None, last=None):
    """Rewrite the `measured:` numbers in the data file from a measurement (comments and the rest are kept)."""
    p = Path(path or DATA)
    g = res["goal"]
    new = {"session": str(session)[:8], "turns": g["turns"], "calls": g["calls"],
           "million_tokens": round(g["tokens"] / 1e6, 1), "usd": round(g["usd"], 2)}
    if days:
        new.update(days=days, **{"from": first, "to": last})
    text = p.read_text(encoding="utf-8")
    for k, v in new.items():
        v = f'"{v}"' if isinstance(v, str) else v
        text, n = re.subn(rf'(?m)^(  {k}:\s*)("[^"]*"|[\d.]+)', lambda m: m.group(1) + str(v), text, count=1)
        if n != 1:
            raise ValueError(f"goal_cost.yaml: no measured.{k} to refresh")
    p.write_text(text, encoding="utf-8")
    return new


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")   # the warning may be in any language
    ap = argparse.ArgumentParser(prog="fieldkit goal-cost", description="What /goal costs, and the warning before it.")
    ap.add_argument("session", nargs="?", help="a session id (or its first characters) or a transcript file to price")
    ap.add_argument("--agent", default="claude", help="claude codex gemini antigravity opencode")
    ap.add_argument("--hook", action="store_true", help="the hook: read the call on stdin, print the warning if due")
    ap.add_argument("--write", action="store_true", help="refresh `measured` in goal_cost.yaml from SESSION")
    ap.add_argument("--model", help="price the scenarios for this model (default: the measured reference)")
    ap.add_argument("--lang", help="en or ro (default: the computer's language)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.hook:
        return hook(agent=a.agent)
    data = load()
    if a.agent not in data["agents"]:
        print(f"goal-cost: unknown agent {a.agent}; one of {', '.join(data['agents'])}", file=sys.stderr)
        return 2
    if not a.session:
        text = warning(data, a.agent, a.lang or language(), a.model)
        print(json.dumps({"agent": a.agent, "warning": text}) if a.json else text)
        return 0
    path = find(a.session)
    if not path:
        print(f"goal-cost: no session {a.session}", file=sys.stderr)
        return 1
    res = measure(path)
    where = log(path.stem, res)
    if a.write:
        refresh(res, path.stem)
    g = res["goal"]
    if a.json:
        print(json.dumps(res))
        return 0
    print(table(res))
    print(f"The /goal Stop hook forced {g['turns']} turns and {g['calls']} model calls: {g['tokens'] / 1e6:.1f} million "
          f"tokens, ${g['usd']:.2f}. Logged in {where}." + (" Data file refreshed." if a.write else ""))
    if res["_unpriced"]:
        print("NO_PRICE for: " + ", ".join(res["_unpriced"]) + " (not counted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
