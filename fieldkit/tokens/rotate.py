# Version: 1.2.0 · updated 26-11-03
"""Session rotation: one rule for every agent: WARN at 320k, ROTATE at 400k (surfaces.yaml rotate_at, G15.33; the Zero seat compacts).
Get rid of the monster sessions before they cost more, and start a fresh one. Deterministic.

    fieldkit rotate check [--hours 24] [--session ID] [--json]   every session active in the last N hours, measured,
                                                                 one verdict each: OK / WARN / ROTATE (exit 0 / 1 / 2); the
                                                                 Zero seat holder: OK / COMPACT (0 / 1), never ROTATE
        [--source AGENT] [--cwd DIR] [--newest]                  an agent asking about itself: its newest session
    fieldkit rotate rule [--install FILE]                        the rule for agents with no hook (AGENTS.md, GEMINI.md)
    fieldkit rotate handover --transcript PATH|--session ID --title T --next TEXT [--done TEXT] [--not-verified TEXT]
                                                                 the dated PLAN.md section + a note file + the brief
                                                                 for the fresh session; prints the exact next step
        [--job-id ID --plan-file FILE] [--ci-run RUN ...]         carry the complete approved plan and pending CI
    fieldkit rotate takeover --job-id ID [--note NOTE --as-session ID] [--json]
                                                                 find the job or acknowledge the current handoff
    fieldkit rotate finished [--hours 72] [--gh] [--json]        ended, idle sessions with no open PR: for archive
    fieldkit rotate log [N]                                      the last N verdicts
    fieldkit rotate endcheck --transcript PATH                   a turn may end only with no open PR it mentioned unless a
                                                                 ci-wait runs for it (exit 0 / 3; fieldkit/method/ci_wake.py)
    fieldkit rotate successor --brief F --title T --origin user|session
                                                                 a VISIBLE successor: when the app refuses (session-
                                                                 started turn) ask Zero; headless Sonnet only last
    fieldkit rotate doctor                                       thresholds, transcript folders, state, PLAN.md, hook
    python -m fieldkit.tokens.rotate --stop-hook                 Claude Code Stop hook: blocks the end of a turn only for an
                                                                 OPEN PR with no ci-wait running (never loops, never raises)
    python -m fieldkit.tokens.rotate --hook                      Claude Code UserPromptSubmit / PostToolUse hook
                                                                 (the room hook calls hook_line() itself)

WHY (owner, 2026-10-26, verbatim): "we need to create a new automated function for this as well in the harness. you
should not have to ask for this. you have a token counter ... you should periodically get rid of the monster sessions
and create new ones that costs less". Every call re-sends the whole conversation: a 64-hour session at ~530k context
per call cost $274 on API credits, about 2.5 times the same work split up (session-cost, 2026-10-21).

THE RULE (defaults below; override under "rotate" in fieldkit.local.json)
    context  tokens sent with the session's last call (its own, not a subagent's): 60% WARN, 75% ROTATE of the
             model's real context window ("window", "windows" below); 120k / 150k only when the window is unknown
    compact  a Claude Code session that can compact itself (auto-compact not switched off) is never blocked on
             context: it compacts before the window fills, so over the ROTATE line it is WARN, not ROTATE (P28 C,
             owner 2026-11-16). Dollars still rotate it: compaction does not refund the bill.
    dollars  the session's bill so far (subagents included, priced from prices.json): >= $40 WARN, >= $75 ROTATE
    A call on a model with no published price adds no dollars; the verdict says how many such calls there were.

THE ZERO SEAT (owner, 2026-12-10: "0 should have a permanence"). The session that holds the Zero seat, and one the
    owner listed in rules/permanent_zero.json, is never told to rotate or hand over: over a line its verdict is
    COMPACT, and its orders and master plan come back to it from the anchor (fieldkit/zero/anchor.py).

WHAT HAPPENS ON ROTATE
    Claude Code / the desktop Code tab: the room hook adds the verdict and the exact next step to the session's
    context at the next prompt (and once, mid-turn, when the line is first crossed): finish the current step, run
    `fieldkit rotate handover`, start a fresh session with the brief it prints, archive this one. No session has to
    remember to ask.
    fieldkit autopilot (headless): the job's PreToolUse budget hook denies everything but the checkpoint once the
    job's session is over the ROTATE line; the job ends as "rotate" and restarts from HANDOFF.md in a NEW session
    (never --resume of the monster), up to max_rotations times (job.py).
    Any other agent (Codex, Antigravity, Gorilla OpenCode, anything writing the generic contract): no hook can reach
    it, so the rule block (`rotate rule`, installed in its own instruction file) tells it to run `rotate check
    --source <agent> --newest` itself and hand over on exit 2. The run guard (core/preflight.py) also names any
    session over a line before every guarded build, test run or gate, whichever agent started it.
    `rotate doctor` lists per agent whether it is measured and whether it is triggered.

Sources: the session-cost adapters (Claude Code CLI + desktop transcripts under $CLAUDE_CONFIG_DIR or ~/.claude,
Windows, Linux and macOS alike; Antigravity's conversation databases; OpenAI Codex rollouts; Gorilla OpenCode's
session table; the generic JSONL contract; IBM Bob not measured yet). Read-only on transcripts: nothing here ever
deletes or edits one. Writes only state/rotate/ (meters, verdicts.jsonl, handovers.jsonl) and, on handover,
state/coordination/. No network, except `finished --gh`, which asks the local gh for the state of the PRs a session
mentioned (the owner's own GitHub, where those PRs live).
"""
import argparse
import json
import os
import re

import subprocess
from fieldkit import proc as fkproc
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import brain
from . import session_cost as sc
from ..core.settings import state_root as _state_root
from fieldkit.core.settings import load_yaml

class _LazySqlite:
    """sqlite3 on first use (R7, 2026-12-13: ~3 ms on every PreToolUse hook, which opens no database)."""
    def __getattr__(self, name):
        import sqlite3 as real
        return getattr(real, name)


sqlite3 = _LazySqlite()

VERSION = "1.2.0"
DEFAULTS = {"ctx_warn": 120_000, "ctx_rotate": 150_000, "usd_warn": 40.0, "usd_rotate": 75.0,
            "hours": 24, "idle_minutes": 60, "finished_hours": 72, "max_rotations": 5, "hook_every_s": 60,
            "window": 200_000, "windows": {}, "ctx_warn_frac": 0.6, "ctx_rotate_frac": 0.75}


def _surface_data():
    """surfaces.yaml: agents (compacts, window) and surfaces (how a hand-over happens)."""
    if not _TABLE:
        _TABLE.update(load_yaml((Path(__file__).parent / "surfaces.yaml").read_text(encoding="utf-8")))
    return _TABLE


class _SourceDefaults(dict):
    """{agent: {window, windows}} from surfaces.yaml, read on first use (a PreToolUse hook imports this module)."""
    def _load(self):
        if not dict.__len__(self):
            self.update({a: {k: v[k] for k in ("window", "windows") if k in v} for a, v in _surface_data()["agents"].items()})
        return self

    def get(self, key, default=None):
        return dict.get(self._load(), key, default)

    def __iter__(self):
        return dict.__iter__(self._load())


_TABLE = {}
SOURCE_DEFAULTS = _SourceDefaults()
#: the environment switches with which Claude Code stops compacting by itself
NO_COMPACT_ENV = ("DISABLE_AUTO_COMPACT", "DISABLE_COMPACT")
ONE_M = "[1m]"
LEVELS = ("OK", "WARN", "ROTATE")
BRAIN_WARN = 0.8            # the brain of extreme-fable is warned at this share of the owner's ceiling
EXIT = {"OK": 0, "WARN": 1, "COMPACT": 1, "ROTATE": 2, "UNKNOWN": 1}      # COMPACT: the Zero seat's only verdict over a line; UNKNOWN: could not be measured
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
#: what the ship push command prints: "pushed SHA (...) to origin/BRANCH (N commit(s)); PR_URL ..." (the line is JSON text)
PUSHED_PR = re.compile(r"\bpushed [0-9a-f]{7,40}\b[^\"\\]{0,200}?\bto origin/[^\"\\]{0,300}?"
                       r"(https://github\.com/[\w.-]+/[\w.-]+/pull/\d+)")
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


# ---------------------------------------------------------------- config and places

def _root():
    from ..core import settings
    return settings.ROOT


def config():
    cfg = dict(DEFAULTS)
    try:
        from ..core import settings
        raw = settings.local_settings().get("rotate") or {}
        cfg.update({k: v for k, v in raw.items() if k in DEFAULTS})
        for src in SOURCE_DEFAULTS:
            if isinstance(raw.get(src), dict):
                cfg[src] = dict(raw[src])
    except Exception:  # noqa: BLE001 - a broken local file must not switch the rule off: the defaults hold
        pass
    return cfg


def cfg_for_source(source, cfg=None):
    """Apply the agent's window (surfaces.yaml) plus local overrides. No agent carries its own warn/rotate line."""
    base = {**DEFAULTS, **(cfg if cfg is not None else config())}
    src_def = SOURCE_DEFAULTS.get(str(source or "").strip().lower())
    if not src_def:
        return base
    for k, v in src_def.items():
        if k not in base or base.get(k) == DEFAULTS.get(k):
            base[k] = v
    override = base.get(str(source or "").strip().lower())
    if isinstance(override, dict):
        for k, v in override.items():
            if k in DEFAULTS:
                base[k] = v
    return base


def state_dir():
    d = Path(os.environ.get("FIELDKIT_ROTATE_DIR") or (_state_root(_root()) / "state" / "rotate"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def coordination_dir():
    return Path(os.environ.get("FIELDKIT_COORDINATION_DIR") or (_state_root(_root()) / "state" / "coordination"))


# ---------------------------------------------------------------- the verdict (pure)

def window_of(model, cfg=None):
    """-> the model's real context window in tokens: cfg "windows"[model], a "[1m]" model 1M, else cfg "window"."""
    cfg = cfg or DEFAULTS
    windows = cfg.get("windows") or {}
    if model and model in windows:
        return int(windows[model])
    if model and ONE_M in str(model).lower():
        return 1_000_000
    for prefix in sorted(windows, key=len, reverse=True):
        if str(model or "").lower().startswith(str(prefix).lower()):
            return int(windows[prefix])
    return int(cfg.get("window") or DEFAULTS["window"])


def ctx_lines(window, cfg=None):
    """-> (warn, rotate) context lines: a share of the model's real window. The absolute lines hold only when the
    window is unknown; a 1M model is no longer cut at 150k (unhobbling item 3). Dollars stay the safety net."""
    cfg = cfg or DEFAULTS
    if not window:
        return cfg["ctx_warn"], cfg["ctx_rotate"]
    w = int(window * cfg.get("ctx_warn_frac", DEFAULTS["ctx_warn_frac"]))
    r = int(window * cfg.get("ctx_rotate_frac", DEFAULTS["ctx_rotate_frac"]))
    # a line set on purpose (a source such as Antigravity, or the owner's local file) still caps the share
    return (min(w, cfg["ctx_warn"]) if cfg["ctx_warn"] != DEFAULTS["ctx_warn"] else w,
            min(r, cfg["ctx_rotate"]) if cfg["ctx_rotate"] != DEFAULTS["ctx_rotate"] else r)


def surface(row):
    """-> the surfaces.yaml row for this session's application and place, with that agent's `compacts`. An agent
    writing the generic contract is named by its folder (~/.fieldkit/usage/<agent>/). Unknown: advice."""
    place = str(row.get("entrypoint") or "")
    src = str(row.get("source") or "").strip().lower()
    if src == "claude" or (not src and place.startswith("claude-desktop")):
        src = "claude-code"
    agents = _surface_data()["agents"]
    if src == "generic" and row.get("path"):
        folder = Path(str(row["path"]).replace("\\", "/")).parent.name.lower()   # a path from a Windows computer, read on Linux too
        src = folder if folder in agents else src
    compacts = bool((agents.get(src) or {}).get("compacts"))
    for s in _surface_data()["surfaces"]:
        if s["source"] == src and (s["place"] == "*" or place.startswith(s["place"])):
            return {**s, "compacts": compacts}
    return {"source": src, "place": "*", "how": "advise", "compacts": compacts}


def agent_rule(source, key, default=None):
    """One field of an agent's surfaces.yaml row (rotate_at, successor_model, ...), else `default`."""
    own = (_surface_data().get("agents") or {}).get(str(source or "").strip().lower()) or {}
    if key == "rotate_at":                            # the one shared line (G15.33), unless the owner signed another
        return own.get(key, _surface_data().get("rotate_at", default))
    return own.get(key, default)


def can_compact(facts, env=None):
    """True when the application shortens its own conversation (surfaces.yaml); Claude Code's can be switched off."""
    env = os.environ if env is None else env
    s = surface(facts)
    if s["source"] != "claude-code":
        return s["compacts"]
    return not any((env.get(k) or "").strip().lower() not in ("", "0", "false", "no") for k in NO_COMPACT_ENV)


def verdict(context_last, usd, cfg=None, window=None, compact=False, compactions=0, hard=0):
    """-> (level, [reasons]). The worst of the two rules wins. `window`: the model's real context window (the
    context lines become the lower of the absolute line and its share of the window). `compact`: the session
    compacts itself, so context alone never makes it ROTATE (WARN at most) below `hard`, the shared rotate_at line."""
    cfg = cfg or DEFAULTS
    cw, cr = ctx_lines(window, cfg)
    level, why = 0, []
    for value, warn, rot, label in ((context_last, cw, cr, "context per call"),
                                    (usd, cfg["usd_warn"], cfg["usd_rotate"], "session dollars")):
        ctx = label.startswith("context")
        share = (f" ({round(value * 100 / window)}% of the {_fmt(window, label)} window)"
                 if ctx and window and window != DEFAULTS["window"] else "")
        if ctx and hard and value >= hard:            # the one shared line (surfaces.yaml rotate_at): even a compactor hands over
            level = max(level, 2)
            why.append(f"{label} {_fmt(value, label)}{share} >= ROTATE {_fmt(hard, label)} (the rule for every agent)")
        elif ctx and hard and compact and value >= int(hard * 0.8):
            level = max(level, 1)
            why.append(f"{label} {_fmt(value, label)}{share} >= WARN {_fmt(int(hard * 0.8), label)} (80% of the shared rotate line)")
        elif value >= rot:
            if compact and ctx:     # a self-compacting session: context alone is WARN, never ROTATE
                level = max(level, 1)
                why.append(f"{label} {_fmt(value, label)}{share} >= ROTATE {_fmt(rot, label)}, but the session "
                           f"compacts itself (compacted {compactions} time(s)): WARN, not a rotation")
            else:
                level = max(level, 2)
                why.append(f"{label} {_fmt(value, label)}{share} >= ROTATE {_fmt(rot, label)}")
        elif value >= warn:
            level = max(level, 1)
            why.append(f"{label} {_fmt(value, label)}{share} >= WARN {_fmt(warn, label)}")
    return LEVELS[level], why


def _fmt(v, label):
    return f"${v:.2f}" if "dollars" in label else f"{round(v / 1000)}k"


# ---------------------------------------------------------------- measuring (incremental, cached)

def _meter_file(path):
    return state_dir() / "meters" / (_stem(path) + ".json")


def _stem(path):
    """The session id: an Antigravity brain transcript's conversation id, a Codex rollout's thread id, or the stem."""
    p = path if hasattr(path, "stem") else Path(path)
    if getattr(p, "name", "") == "transcript.jsonl" and getattr(p.parent, "name", "") == "logs":
        try:
            if p.parent.parent.name == ".system_generated" and p.parent.parent.parent.name:
                return p.parent.parent.parent.name
        except Exception:  # noqa: BLE001
            pass
    return p.stem


def _load_meter(path):
    try:
        m = json.loads(_meter_file(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    m["read"]["seen"] = set(m["read"].get("seen", []))
    return m


def _save_meter(path, m):
    f = _meter_file(path)
    f.parent.mkdir(parents=True, exist_ok=True)
    out = dict(m)
    # one reply is written as several adjacent lines with the same id: the last ids are all dedup needs
    out["read"] = {**m["read"], "seen": sorted(m["read"].get("seen", ()))[-500:]}
    f.write_text(json.dumps(out), encoding="utf-8")


def _fresh_meter():
    return {"read": {}, "facts_off": 0, "usd": 0.0, "usd_at_most": 0.0, "calls": 0, "unpriced": 0, "context_last": 0,
            "context_peak": 0, "first_ts": None, "last_ts": None, "cwd": None, "branch": None,
            "entrypoint": None, "stop_reason": None, "prs": [], "pushed_prs": [], "task": None, "size": 0,
            "compactions": 0, "compact_at": 0, "model": None}


def _user_text(d):
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return REMINDER.sub("", c).strip() if isinstance(c, str) else ""


def _facts(path, m):
    """Claude Code only: where the session works, how its last reply ended, the PRs it mentioned, its first task."""
    try:
        with open(path, "rb") as fh:
            fh.seek(m["facts_off"])
            chunk = fh.read()
    except OSError:
        return
    end = chunk.rfind(b"\n") + 1
    m["facts_off"] += end
    prs, pushed = set(m["prs"]), set(m["pushed_prs"])
    for line in chunk[:end].splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        text = line.decode("utf-8", "replace")
        prs.update(PR_URL.findall(text))
        pushed.update(PUSHED_PR.findall(text))
        if d.get("isSidechain"):
            continue
        for k, f in (("cwd", "cwd"), ("gitBranch", "branch"), ("entrypoint", "entrypoint")):
            if d.get(k):
                m[f] = d[k]
        if d.get("type") == "assistant":
            m["stop_reason"] = (d.get("message") or {}).get("stop_reason") or m["stop_reason"]
            m["model"] = (d.get("message") or {}).get("model") or m["model"]
        elif d.get("type") == "system" and d.get("subtype") == "compact_boundary":
            m["compactions"] += 1
            pre = (d.get("compactMetadata") or {}).get("preTokens") or 0
            m["compact_at"] = max(m["compact_at"], int(pre) if isinstance(pre, (int, float)) else 0)
        elif d.get("type") == "user" and m["task"] is None:
            t = _user_text(d)
            if t:
                m["task"] = t[:2000]
        if d.get("timestamp"):
            m["last_ts"] = d["timestamp"]
    m["prs"], m["pushed_prs"] = sorted(prs), sorted(pushed)


#: Antigravity writes no mark when it compacts: the context of the calls falls by more than this share and stays down
COMPACT_DROP, COMPACT_MIN = 0.35, 50_000


def _note_drop(m, ctx):
    """Count a compaction when two calls in a row are far below the call before them (one small call is a side call)."""
    before, low = m.pop("drop_from", 0), 1 - COMPACT_DROP
    if before and ctx < before * low:
        m["compactions"] += 1
        m["compact_at"] = max(m["compact_at"], before)
    elif not before and m["context_last"] >= COMPACT_MIN and ctx < m["context_last"] * low:
        m["drop_from"] = m["context_last"]


def measure(adapter, path, use_cache=True):
    """-> the session's facts: dollars, context of its own last call, where it works. Re-reads only new lines."""
    path = path if hasattr(path, "stat") else Path(path)     # a Codex rollout or a database row keeps its type
    m = _load_meter(path) if use_cache else None
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    if (m is None or m.get("source") != adapter.name or "compactions" not in m
            or (adapter.name == "claude-code" and size < m.get("size", 0))):
        m = _fresh_meter()                            # first look, or the file was rewritten: start over
    m["source"] = adapter.name
    for c in adapter.read(path, m["read"]):
        sc.price_call(c, sc.prices())
        if c.get("aggregate"):                        # the product's own session totals: they replace, not add
            m["calls"], m["usd"], m["unpriced"] = c["n"], c["usd"], c["n_unpriced"]
            m["usd_at_most"] = c["usd_at_most"]
        else:
            m["calls"] += 1
            m["usd"] += c["usd"]
            m["usd_at_most"] = m.get("usd_at_most", 0.0) + c["usd_at_most"]
            m["unpriced"] += 0 if c["priced"] else 1
        if c.get("ts"):
            m["first_ts"] = min(m["first_ts"] or c["ts"], c["ts"])
            m["last_ts"] = max(m["last_ts"] or c["ts"], c["ts"])
        if not c.get("sub"):
            if adapter.name == "antigravity":
                _note_drop(m, c["context"])
            m["context_last"] = c["context"]
            m["context_peak"] = max(m["context_peak"], c["context"])
    if adapter.name == "claude-code":
        _facts(path, m)
    elif hasattr(adapter, "facts"):
        m.update({k: v for k, v in adapter.facts(path, m["read"]).items() if v})
    m["size"] = size
    if use_cache:
        _save_meter(path, m)
    title = adapter.title(path)
    if not title and adapter.name == "claude-code":
        title = _title_from_transcript(path)
    return {"session": _stem(path), "source": adapter.name, "path": str(path), "title": title,
            "calls": m["calls"], "usd": round(m["usd"], 4), "usd_at_most": round(max(m.get("usd_at_most", 0.0), m["usd"]), 4), "unpriced_calls": m["unpriced"],
            "context_last": m["context_last"], "context_peak": m["context_peak"],
            "first": m["first_ts"], "last": m["last_ts"], "cwd": m["cwd"], "branch": m["branch"],
            "entrypoint": m["entrypoint"], "stop_reason": m["stop_reason"], "prs": m["prs"], "pushed_prs": m["pushed_prs"], "task": m["task"],
            "compactions": m["compactions"], "compact_at": m["compact_at"], "model": m["model"]}


def _title_from_transcript(path):
    """The desktop app writes {"type": "custom-title", "customTitle": ...} lines; the last one is the title."""
    try:
        with open(path, "rb") as fh:
            fh.seek(max(0, Path(path).stat().st_size - 2_000_000))
            tail = fh.read()
    except OSError:
        return ""
    for line in reversed(tail.splitlines()):
        if b'"custom-title"' in line:
            try:
                return json.loads(line).get("customTitle") or ""
            except ValueError:
                continue
    return ""


def judged(facts, cfg=None, compact=None):
    """-> facts + level, why, window (the model's real context window) and compactable. `compact`: None reads it
    from the session's source and this process's environment (can_compact)."""
    cfg = cfg_for_source(facts.get("source"), cfg)
    compact = can_compact(facts) if compact is None else bool(compact)
    win = window_of(facts.get("model"), cfg)
    hard = int(agent_rule(facts.get("source"), "rotate_at") or 0)
    line = brain.ceiling(str(facts.get("session") or ""))    # extreme-fable: the owner's ceiling is the brain's money line
    if line is not None:
        cfg = {**cfg, "usd_rotate": line, "usd_warn": line * BRAIN_WARN}
    spend = facts.get("usd_at_most", facts["usd"])       # a model with no price never counts as 0 dollars
    level, why = verdict(facts["context_last"], spend, cfg, window=win, compact=compact,
                         compactions=facts.get("compactions") or 0, hard=hard)
    over_hard = bool(hard) and facts["context_last"] >= hard
    if surface(facts)["how"] == "in-place" and level != "OK" and not over_hard:
        level = "WARN"                                # there is no other session to rotate to
        why.append("the conversation is summarized in this window and the work goes on there")
    if level != "OK" and rotate_stop.permanent_zero(str(facts.get("session") or "")):
        level = "COMPACT"                             # a command post does not change its commander
        why = [w.replace(">= ROTATE", "over the line").replace(">= WARN", "over the line")
               .replace(": WARN, not a rotation", "") for w in why]
        why.append("this session holds the Zero seat: compact, never rotate")
    if line is not None and spend >= line:
        level = "ROTATE"                              # the money guard holds for the brain too; it pauses, it is not replaced
        why = [f"session dollars ${spend:.2f} >= the owner's ceiling ${line:g} (extreme fable): the brain pauses "
               "and the owner is asked; no hand-over, no other model"]
    elif line is not None and level != "OK":
        level = "COMPACT"                             # below the ceiling the brain only compacts, like the Zero seat
        why = [w.replace(">= ROTATE", "over the line").replace(">= WARN", "over the line")
               .replace(": WARN, not a rotation", "") for w in why]
        why.append(f"this session is the brain of extreme fable (ceiling ${line:g}): compact, never rotate")
    facts = {**facts, "window": win, "compactable": compact, "ceiling": line}
    if facts.get("unpriced_calls"):
        why.append(f"{facts['unpriced_calls']} call(s) on models with no published price: counted at most ${spend:.2f}, not ${facts['usd']:.2f}")
    return {**facts, "level": level, "why": why}


def budget_spent(row):
    """Dollars at the upper bound: a model with no price row never counts as 0 dollars."""
    return float(row.get("usd_at_most") or row["usd"])

def paused_line(row):
    """What the paused brain is told: the dollars at their upper bound, worded 'at most' when a model has no price."""
    return brain.paused_text(budget_spent(row), row["ceiling"], at_most=budget_spent(row) > row["usd"] + 1e-9)

def log(row, by):
    keep = ("session", "source", "title", "level", "why", "context_last", "usd", "usd_at_most", "calls")
    with open(state_dir() / "verdicts.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by,
                            **{k: row.get(k) for k in keep}}) + "\n")


def _ago_h(ts, now):
    if not ts:
        return None
    if isinstance(ts, str):
        ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    return (now - ts) / 3600


def _activity_mtime(adapter, path):
    """Latest write time for a session file. Antigravity SQLite uses WAL mode, so active sessions update
    `<db>-wal` and `transcript.jsonl` even while `<db>` mtime lags."""
    best = path.stat().st_mtime
    if getattr(adapter, "name", "") == "antigravity" and isinstance(path, (str, os.PathLike)):
        p = Path(path)
        for extra in (Path(f"{p}-wal"), Path(f"{p}-shm")):
            try:
                m = extra.stat().st_mtime
                if m > best:
                    best = m
            except OSError:
                pass
        tx_fn = getattr(adapter, "_transcript_for", None)
        if callable(tx_fn):
            try:
                tx = tx_fn(p)
                if tx is not None:
                    m = tx.stat().st_mtime
                    if m > best:
                        best = m
            except OSError:
                pass
    return best


SESSIONS_TTL = 60   # seconds a Claude Code session list is reused; a changed projects folder ends it at once


def _cached_rows(store, root, stamp, now):
    """The rows kept in `store`, or None when it is another folder, another folder stamp or older than the TTL."""
    try:
        c = json.loads(store.read_text(encoding="utf-8"))
        if c["root"] == root and c["stamp"] == stamp and 0 <= now - c["at"] <= SESSIONS_TTL:
            return [(Path(p), m) for p, m in c["rows"]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _claude_list(a, now):
    """[(path, activity mtime)] for a Claude Code adapter, kept in state/rotate for SESSIONS_TTL seconds and
    dropped when the projects folder itself changed (a new project folder: its time, and how many it holds, because
    two folders made within one 15 ms step of the Windows clock carry the same time). Plain paths only: other adapters
    return their own path types, so they are listed fresh."""
    store = state_dir() / "sessions_cache.json"
    try:
        stamp = [Path(a.root).stat().st_mtime_ns, len(os.listdir(a.root))]
    except OSError:
        stamp = None
    rows = _cached_rows(store, str(a.root), stamp, now)
    if rows is not None:
        return rows
    rows = []
    for p in a.sessions():
        try:
            rows.append((p, _activity_mtime(a, p)))
        except OSError:
            continue
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps({"root": str(a.root), "stamp": stamp, "at": now,
                                     "rows": [[str(p), m] for p, m in rows]}), encoding="utf-8")
    except OSError:
        pass
    return rows


def sessions(hours, adapters=None, now=None):
    """(adapter, path) for every session whose file changed in the last `hours` (all sources)."""
    now = now or time.time()
    out = []
    for a in adapters or sc.adapters_for("all"):
        if type(a).__name__ == "ClaudeCode":
            out += [(a, p) for p, m in _claude_list(a, now) if now - m <= hours * 3600]
            continue
        for p in a.sessions():
            try:
                mtime = _activity_mtime(a, p)
                if now - mtime <= hours * 3600:
                    out.append((a, p))
            except OSError:
                continue
    return out


def _under(cwd, folder):
    try:
        Path(cwd).resolve().relative_to(Path(folder).resolve())
        return True
    except (ValueError, OSError, TypeError):
        return False


def _is_archived(session_id, gone):
    """True if `session_id` matches an archived/rotated ID (exact match or >=8-char prefix match)."""
    if not gone:
        return False
    sid = str(session_id or "").strip()
    if not sid:
        return False
    if sid in gone:
        return True
    low = sid.lower()
    for g in gone:
        gl = str(g or "").strip().lower()
        if not gl:
            continue
        if low == gl:
            return True
        if min(len(low), len(gl)) >= 8 and (low.startswith(gl) or gl.startswith(low)):
            return True
    return False


def archived_ids():
    """-> ids of the sessions that do no more calls: archived in the Claude desktop app, or followed by a CONFIRMED
    successor (a rotated/ mark that names it, or a handoff a successor took over). A handover alone retires nobody:
    budget.py writes one at 90% of a session that is still running, and it goes on when its successor does not start."""
    ids = set()
    try:
        from ..lifecycle import desktop
        ids.update(s["cli"] for s in desktop.sessions() if s["archived"] and s["cli"])
    except Exception:  # noqa: BLE001 - an unreadable app store hides nothing: every session is judged
        pass
    try:
        for f in (state_dir() / "rotated").glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("successor"):
                ids.update(x for x in (f.stem, str(d.get("old_session") or "").strip()) if x)
        ids |= _taken_over_ids()
    except Exception:  # noqa: BLE001 - unreadable rotate state must never break check()
        pass
    return ids


_JOURNAL = {}      # (path, size, mtime_ns) -> the parsed rows: handovers.jsonl is parsed once per change, not once per ask


def _journal_rows():
    """-> every dict row of state/rotate/handovers.jsonl, oldest first. Kept by the file's size and mtime (one file
    held at most), so each check and rotation no longer parses a journal that only grows."""
    journal = state_dir() / "handovers.jsonl"
    try:
        st = journal.stat()
    except OSError:
        return []
    key = (str(journal), st.st_size, st.st_mtime_ns)
    if key not in _JOURNAL:
        rows = []
        for line in journal.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                rows.append(r)
        _JOURNAL.clear()
        _JOURNAL[key] = rows
    return _JOURNAL[key]


def _taken_over_ids():
    """-> the sessions whose scoped handoff a successor acknowledged (`rotate takeover --as-session`)."""
    from contextlib import closing
    store, journal = state_dir() / "takeovers.sqlite3", state_dir() / "handovers.jsonl"
    if not store.is_file() or not journal.is_file():
        return set()
    with closing(sqlite3.connect(store)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'takeover'").fetchone():
            return set()
        claimed = {n for (n,) in db.execute("SELECT note FROM takeover")}
    out = set()
    for rec in _journal_rows():
        if rec.get("note") in claimed and rec.get("session"):
            out.add(str(rec["session"]))
    return out


def check(hours=None, session=None, adapters=None, cfg=None, now=None, source="all", cwd=None, newest=False,
          archived=None):
    """Every session active in the last `hours`, judged. source: one adapter's sessions only; cwd: only sessions
    working in that folder (or under it); newest: only the most recently active one (an agent asking about itself).
    A session the desktop app archived or Fieldkit already rotated (archived: its ids, default archived_ids()) is not
    judged: it does no more calls, and its transcript stays "active" for hours after (C3/I6, 2026-10-28: the guard's
    preflight named the archived Zero 8dc32564 as ROTATE on every job)."""
    cfg = cfg or config()
    adapters = adapters or sc.adapters_for(source)
    me = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    if newest and not session and me:
        own = [a for a in adapters if getattr(a, "name", "") == "antigravity"]
        if own and sc.resolve(me, own)[0]:                  # an Antigravity session asking about itself: no guess by time
            session, adapters = me, own
    if session:
        a, p = sc.resolve(session, adapters)
        if a is None:
            raise FileNotFoundError(session)
        targets = [(a, p)]
    else:
        gone = archived_ids() if archived is None else set(archived)
        targets = [(a, p) for a, p in sessions(hours or cfg["hours"], adapters, now) if not _is_archived(p.stem, gone)]
    targets.sort(key=lambda t: _activity_mtime(t[0], t[1]), reverse=True)
    rows = []
    for a, p in targets:
        try:
            r = judged(measure(a, p), cfg)
        except Exception as e:  # noqa: BLE001 - one unreadable session must not hide the others
            r = {"session": p.stem, "source": a.name, "path": str(p), "level": "UNKNOWN", "error": str(e),
                 "why": [f"could not be measured: {e}"], "usd": 0.0, "context_last": 0, "calls": 0, "title": ""}
        if cwd and not _under(r.get("cwd"), cwd):
            continue
        log(r, "check")
        rows.append(r)
        if session and a.name == "claude-code" and "error" not in r:
            rotate_stop.repair_mark(p.stem, r["level"], surface(r)["how"])      # asked by name: a missing or damaged mark is written again
        if newest:
            break
    return sorted(rows, key=lambda r: (-EXIT[r["level"]], -budget_spent(r)))


#: the variable with which each agent tells the commands it runs which session they belong to
CALLER_ENV = {"claude-code": ("CLAUDE_CODE_SESSION_ID",), "antigravity": ("ANTIGRAVITY_CONVERSATION_ID",),
              "codex": ("CODEX_THREAD_ID", "CODEX_SESSION_ID")}


def caller(env=None):
    """-> (source, session id) of the session that runs this command, or None when none or more than one is named."""
    env = os.environ if env is None else env
    found = [(src, next(env[k] for k in keys if env.get(k))) for src, keys in CALLER_ENV.items()
             if any(env.get(k) for k in keys)]
    return found[0] if len(found) == 1 else None


def preflight_check(ctx=None, env=None):
    """The run guard's check (fieldkit/core/preflight.py STEPS): the session that runs the command is told when it is
    over a line, with the step to take. Never about another session (owner's plan 2026-12-08, A2.1: a session was given
    the rotation orders of others); an unknown caller hears nothing. It informs; it never stops the run (a STOP would
    end the work the handover needs)."""
    me = caller(env)
    if me is None:
        return "ok", ""
    try:
        top = check(session=me[1], adapters=sc.adapters_for(me[0]))[0]
    except FileNotFoundError:
        return "ok", ""
    if top["level"] == "UNKNOWN":
        return "warn", f"rotate: this session could not be measured ({top.get('error')}); its line is not known"
    if top["level"] == "OK":
        return "ok", "rotate: this session is under the WARN line"
    act = (compact_act(top) if top["level"] == "COMPACT"
           else "hand over: fieldkit rotate handover --session " + top["session"][:8] if top["level"] == "ROTATE"
           else "finish this job, the next one in a fresh session")
    return "warn", (f"rotate: {top['level']} {top['source']} {top['session'][:8]} - {'; '.join(top['why'][:2])}; "
                    f"{act}")


# ---------------------------------------------------------------- the next step for the session itself

#: a turn the owner did not type: another session's message, a background task, a side-session or CI event. On such a
#: turn the desktop app refuses start_session, and a model that falls back to an own_initiative card puts a click in
#: front of the owner (2026-10-26 20:2x: the command post's rotation did exactly that; owner: "we really need to fix
#: these problems once for all")
EVENT_TURN = re.compile(r"^\s*(<cross-session-message|<task-notification|<side-sessions-event|<ci-monitor-event|"
                        r"<system-reminder>|\[SYSTEM NOTIFICATION|Another Claude session sent a message)")


def owner_turn(call):
    """True when the prompt of this UserPromptSubmit is the owner's own words (not an event)."""
    prompt = str(call.get("prompt") or "")
    return bool(prompt.strip()) and not EVENT_TURN.match(prompt)       # no prompt seen: not the owner's (fail closed)


def start_text(row, owner=False):
    """How the successor starts. Desktop: start_session user_asked; the app refuses it in a turn another session's
    message started, and then the start goes to Zero (`rotate successor --origin session`, budget.start_successor),
    never a silent headless or Haiku fallback (owner 2026-11-03). CLI: a fresh `claude`."""
    where = row.get("cwd") or "the same folder"
    how = surface(row)["how"]
    if how == "in-place" and row.get("level") != "ROTATE":
        return "start nothing: the conversation is summarized in the same window and the work goes on there"
    if how == "window" and row.get("source") != "antigravity":
        return (f"run `python -m fieldkit rotate successor --brief <the brief file> --title \"<job>\" --origin user`: it "
                f"opens a named terminal window with a fresh `claude` in {where} that reads the brief. This session is "
                "locked only after the new one has written its first record; if the start fails, go on here")
    if row.get("source") == "antigravity":
        return ("call MCP `antigravity_start_session` (or `python -m fieldkit antigravity start-session "
                "--title \"<job>\" --done \"<done>\" --next \"<next>\" --not-verified \"<unverified>\" --learned \"<file:lines finding, ...>\"`) "
                f"to spawn the visible Economy-mode successor in {'a new terminal window' if how == 'window' else 'the left sidebar'}, "
                "then stop immediately")
    if not (row.get("entrypoint") or "").startswith("claude-desktop"):
        src = row.get("source") or ""
        cli = {"claude-code": "claude", "claude": "claude", "codex": "codex",
               "opencode": "opencode", "gemini": "gemini", "kiro": "kiro-cli"}.get(src)
        fresh = f"`{cli}`" if cli else "session of the same application"       # never another application's CLI
        return f"start a fresh {fresh} in {where} with that brief, then end this one"
    refused = ("`fieldkit rotate successor --brief <the brief file> --title \"<job>\" --origin session` (it writes "
               "the refusal where the owner sees it, asks Zero to start the session visibly, and starts headless on "
               "Sonnet only when Zero cannot be reached)")
    archive = "Then archive this one (set_remote_control off if it is on, then archive_session \"self\")"
    if owner:
        return ("start the fresh session: Claude desktop start_session, initiation \"user_asked\", context \"fresh\", "
                f"the brief as its prompt. If the app refuses it, NEVER propose a card: run {refused}. {archive}")
    return ("start the fresh session visibly: Claude desktop start_session, initiation \"user_asked\", context "
            "\"fresh\", the brief as its prompt. This turn was not started by the owner, so the app may refuse it: "
            f"then say so plainly, NEVER propose a card, and run {refused}. {archive}; the command post the owner "
            "talks to may instead wait: this line comes back at the owner's next message")


def next_step(row, transcript=None, owner=False):
    """The exact instruction for a session over the ROTATE line (what the hook shows it). Never a card."""
    tp = transcript or row["path"]
    return (f"SESSION ROTATION (fieldkit rotate): this session is ROTATE - {'; '.join(row['why'])}. Every call now "
            f"re-sends {round(row['context_last'] / 1000)}k tokens. Start no new work here. At the next safe point "
            f"(work committed or written down): 1) python -m fieldkit rotate handover --transcript \"{tp}\" --title "
            "\"<job>\" --done \"<what is done>\" --next \"<what is left>\" --not-verified \"<what is not verified>\" "
            f"(writes the dated PLAN.md section and the note, prints the brief); 2) {start_text(row, owner)}.")


#: what Zero does instead of rotating. Nobody is ever asked to compact (plan G11.19): the application does it.
COMPACT_ACT = ("nothing to do by hand: the application compacts this session by itself; keep the seat and the state file "
               "current, the anchor comes back to you (fieldkit zero anchor show)")
#: the one case the application will not: the switch that stops it. The fix is the switch, never a person's command.
COMPACT_OFF = ("automatic compaction is switched off here: remove DISABLE_AUTO_COMPACT / DISABLE_COMPACT from the env of "
               "the settings file that sets it; keep the seat (fieldkit zero anchor show)")


def compact_act(row):
    return COMPACT_ACT if row.get("compactable", True) else COMPACT_OFF


def compact_line(row):
    return f"session rotation: COMPACT - {'; '.join(row['why'])}. Do not hand over: {compact_act(row)}."


def warn_line(row):
    return (f"session rotation: WARN - {'; '.join(row['why'])}. Room is left: keep working; a hand-over "
            "comes only at ROTATE.")


def hook_line(call, event, now=None):
    """The rotation line plus, when PRs have waited BEHIND main over 15 minutes, the exact batch command (never raises)."""
    text = _hook_line_core(call, event, now)
    try:                                                 # the keeper loop also runs from every hook (due tick + watchdog)
        from ..lifecycle import keeper
        text = chr(10).join(x for x in (text, keeper.hook_tick(now)) if x)
    except Exception:  # noqa: BLE001
        pass
    try:
        if os.environ.get("FIELDKIT_ROTATE") != "off" and event in ("UserPromptSubmit", "SessionStart"):
            from ..method import batchwatch
            text = chr(10).join(x for x in (text, batchwatch.hook_line(now)) if x)
    except Exception:  # noqa: BLE001
        pass
    return text

def _hook_line_core(call, event, now=None):
    """-> text for the session's context, or "". ROTATE: at every prompt and once mid-turn when first crossed;
    WARN: once when first crossed. Inside an autopilot job the budget hook enforces it instead. Never raises."""
    try:
        if os.environ.get("FIELDKIT_JOB_DIR") or os.environ.get("FIELDKIT_ROTATE") == "off":
            return ""
        tp = call.get("transcript_path")
        if not tp or not Path(tp).is_file():
            return ""
        now = now or time.time()
        cfg = config()
        sid = Path(tp).stem
        seat = rotate_stop.permanent_zero(sid)
        if seat and brain.ceiling(sid) is None:          # owner 2026-11-09: Session 0 never rotates (no ROTATE/BUDGET)
            return "\n".join(x for x in (_zero_lines(Path(tp), call, event, now, cfg), *_wakes(sid)) if x)
        wakes = _wakes(sid)                               # a ci-wait that ended wakes its session (method/ci_wake.py)
        mark = state_dir() / "said" / (sid + ".json")
        try:
            said = rotate_stop.read_mark(mark)
        except (OSError, ValueError):
            said = {"level": "OK", "t": 0}
        prompt = event in ("UserPromptSubmit", "SessionStart")
        # mid-turn the turn's kind is the one its prompt had (remembered); unknown = not the owner's (fail closed)
        owner = owner_turn(call) if event == "UserPromptSubmit" else bool(said.get("owner"))
        if not prompt and now - said.get("t", 0) < cfg["hook_every_s"]:
            return "\n".join(wakes)
        facts = measure(sc.ClaudeCode(), Path(tp))
        brain.claim(sid, facts.get("model"))              # extreme-fable: the first live session on the top model is the brain
        row = judged(facts, cfg)
        changed = row["level"] != said.get("level")
        if changed:
            log(row, "hook")
        paused = row.get("ceiling") is not None and row["level"] == "ROTATE"
        rotate_stop.write_mark(mark, {"level": row["level"], "t": now, "owner": owner, "how": surface(row)["how"],
                                      **({"ceiling": row["ceiling"], "usd": round(budget_spent(row), 2)} if paused else {})})
        from . import budget                              # the half-budget and 90% lines (once each per session)
        bud = budget.lines(row, tp, cfg, now, owner)
        text = ""
        if paused:                                        # the brain at the owner's ceiling: it waits, the owner is asked once
            if prompt or changed:
                text = paused_line(row) + ". " + ask_ceiling(row)
        elif row["level"] == "ROTATE" and (prompt or changed):
            text = rotation_done_line(row, owner) if budget.handed_over(sid) else next_step(row, tp, owner)
        elif row["level"] == "WARN" and changed:
            text = warn_line(row)
        elif row["level"] == "COMPACT" and changed:
            text = compact_line(row)
        if seat:                                          # the brain holds the Zero seat: its anchor still comes back
            try:
                from ..zero import anchor
                text = "\n".join(x for x in (anchor.on_zero_event(sid, call, event, now=now), text) if x)
            except Exception:  # noqa: BLE001 - the anchor must never break the session's hook
                pass
        hid = ""
        if prompt:
            from ..lifecycle import hidden                # a hidden live desktop session, named once a day
            hid = hidden.hook_line(now)
        return "\n".join(x for x in (text, bud, *wakes, hid) if x)      # the verdict first: the hook's contract
    except Exception:  # noqa: BLE001 - a courtesy line must never break the session's hook
        return ""


def ask_ceiling(row, add=None):
    """The brain reached the owner's ceiling: ONE owner item per ceiling (the title carries the amount, so the same
    question is not filed twice and a raised ceiling asks anew). -> the sentence the brain reads. Never raises."""
    line = row["ceiling"]
    title = f"Extreme fable reached its ceiling of ${line:g}: raise it?"
    spent = budget_spent(row)                             # the same figure and words as paused_line, which the brain reads
    why = (f"The brain session ({row.get('title') or row.get('session')}) spent "
           f"{'at most ' if spent > row['usd'] + 1e-9 else ''}${spent:.2f}. It is paused and "
           "waits: nothing is handed over and no other model takes its place. Raising the ceiling lets it go on; "
           "leaving it stops the spending here. To end the mode instead: fk profile use economy.")
    try:
        if add is None:
            from ..autopilot import inbox
            add = inbox.add
        add(title, why, f"fk profile ceiling {line * 2:g}", kind="hardline")
        return "The owner was asked (fieldkit inbox list)."
    except Exception as e:  # noqa: BLE001 - the pause holds whether or not the question could be filed
        return f"The question to the owner could not be filed ({str(e)[:120]}): run `fieldkit inbox add` yourself."


def _zero_lines(tp, call, event, now, cfg):
    """The Zero seat's lines: the anchor rewritten, put back after a start or a compaction, and COMPACT once when a
    line is crossed. Never raises."""
    out = []
    try:
        from ..zero import anchor
        out.append(anchor.on_zero_event(tp.stem, call, event, now=now))
    except Exception:  # noqa: BLE001 - the anchor must never break the session's hook
        pass
    try:
        mark = state_dir() / "said" / (tp.stem + ".json")
        try:
            said = rotate_stop.read_mark(mark)
        except (OSError, ValueError):
            said = {"level": "OK", "t": 0}
        if event in ("UserPromptSubmit", "SessionStart") or now - said.get("t", 0) >= cfg["hook_every_s"]:
            row = judged(measure(sc.ClaudeCode(), tp), cfg)
            if row["level"] != said.get("level"):
                log(row, "hook")
                if row["level"] == "COMPACT":
                    out.append(compact_line(row))
            rotate_stop.write_mark(mark, {"level": row["level"], "t": now, "owner": False, "how": surface(row)["how"]})
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(x for x in out if x)


def _wakes(sid):
    try:
        from ..method import ci_wake
        return ci_wake.take(sid)
    except Exception:  # noqa: BLE001
        return []


def rotation_done_line(row, owner=False):
    """ROTATE after the 90% handover was already written: do not hand over twice; start the successor, archive this."""
    return (f"SESSION ROTATION (fieldkit rotate): ROTATE - {'; '.join(row['why'])}. The handover was already written at "
            f"90% (the BUDGET line names its brief): write no second one; {start_text(row, owner)}. Start no new work here.")


from . import rotate_stop  # noqa: E402
from .rotate_stop import HANDOVER_CMD, HANDOVER_FILES, stop_refusal  # noqa: E402,F401 - R1, kept light for the PreToolUse hook


def hook(stdin=None):
    """Standalone hook (for a setup without the room hook): prints additionalContext when there is something."""
    try:
        call = json.loads((stdin or sys.stdin).read() or "{}")
        event = call.get("hook_event_name") or "UserPromptSubmit"
        line = hook_line(call, event)
        if line:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": line}}))
    except Exception:  # noqa: BLE001
        pass
    return 0


# ---------------------------------------------------------------- handover

def _cell(s):
    return " ".join(str(s or "-").split()).replace("|", "/")


def _worktree_branch(folder):
    """-> the branch checked out in the folder now, or None (no checkout, or a detached HEAD)."""
    if not Path(folder).is_dir():
        return None
    try:
        r = fkproc.run(["git", "-C", folder, "symbolic-ref", "--short", "-q", "HEAD"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None if r.returncode == 0 else None


def _worktree_head(folder):
    if not Path(folder).is_dir():
        return None
    try:
        result = fkproc.run(["git", "-C", folder, "rev-parse", "--verify", "HEAD"], capture_output=True,
                                text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    head = result.stdout.strip()
    return head if result.returncode == 0 and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", head) else None


BRIEF_MAX = 4096       # a capped launch brief (Antigravity; 4193 of 4096 chars with the plan line, PR 1021)


def _plan_line(agent, used):
    """The plan's one line for a brief of `used` characters; "" when a capped brief has no room left for it. The line
    is as long as the next open row's name and text, so the cap is kept here, never by the plan staying short (G19.188)."""
    from .. import plan as harness_plan
    pl = harness_plan.line(progress=False)
    if not pl or (agent == "antigravity" and used + len(pl) + 2 >= BRIEF_MAX):
        return ""
    return f"\n{pl}\n"


def handover(transcript, title, next_, done="", not_verified="", now=None, cfg=None, *, job_id=None, plan_file=None,
             ci_runs=(), cwd=None, learned="", plan=None, accept=None):
    """Write the note + the dated PLAN.md section. -> {note, plan, plan_written, brief, row, report}. P24: no rotation
    without a report: an empty Done or Next is refused (ValueError), and the four-part sitrep (started from, done so
    far, doing now, left to do) goes to Zero over the net before the successor starts ("report": what was sent)."""
    if not str(done or "").strip() or not str(next_ or "").strip() or str(done).strip() == "-" or str(next_).strip() == "-":
        raise ValueError("handover refused: Done and Next must both say something (the report Zero receives is built "
                         "from them): --done what was done, --next what is left")
    import hashlib
    import uuid

    job_id = job_id or os.environ.get("FIELDKIT_WORK_ID")
    plan_file = plan_file or os.environ.get("FIELDKIT_WORK_PLAN")
    if bool(job_id) != bool(plan_file) or (ci_runs and not job_id):
        raise ValueError("a durable handoff needs both --job-id and --plan-file")
    if job_id and (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", job_id)
                   or any(type(run) is not int or run <= 0 for run in ci_runs)):
        raise ValueError("expected a short work ID and positive CI run IDs")
    now = now or time.time()
    a, p = sc.resolve(str(transcript), sc.adapters_for("all"))
    if a is None:
        raise FileNotFoundError(str(transcript))
    row = judged(measure(a, p), cfg)
    if cwd:                                            # the session names its own folder (a sibling repository, a worktree)
        if not Path(cwd).is_dir():
            raise ValueError(f"--cwd is not a folder: {cwd}")
        row = {**row, "cwd": str(Path(cwd).resolve()), "branch": None}
    coord = coordination_dir()
    coord.mkdir(parents=True, exist_ok=True)
    if not job_id and not plan_file:
        inh = _inherit_work_for_session(row["session"])
        if inh:
            job_id, plan_file = inh["job_id"], inh["scope_plan"]
        elif row.get("source") == "antigravity":
            cand = None
            task_txt = (row.get("task") or "").strip()
            if task_txt:
                for m in re.finditer(r'''(?:[A-Za-z]:\\[^\s`"'<>|]+?\.md|/[^\s`"'<>|]+?\.md)''', task_txt):
                    cp = Path(m.group(0).rstrip(".,);:`\"'"))
                    if cp.is_file():
                        cand = cp
                        break
            slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(title or "work")).strip("-._")[:48] or f"job-{row['session'][:8]}"
            if not re.match(r"^[A-Za-z0-9]", slug):
                slug = "j-" + slug
            if cand is not None:
                job_id, plan_file = slug, str(cand)
            elif task_txt:
                orig = coord / f"origin-plan-{row['session'][:12]}.md"
                if not orig.exists():
                    orig.write_text(f"# Original Plan ({title})\n\n{task_txt}\n", encoding="utf-8")
                job_id, plan_file = slug, str(orig)
    plan_bytes = None
    if plan_file:
        source = Path(plan_file)
        if source.suffix.casefold() != ".md" or not source.is_file():
            raise ValueError("--plan-file must name the current Markdown plan")
        plan_bytes = source.read_bytes()
        if not plan_bytes.decode("utf-8-sig").strip():
            raise ValueError("the work plan is empty")
    from ..peers import machine                       # the successor runs here: its title starts with this tag
    title = machine.prefix(title)
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    sid = row["session"][:8]
    key = f"{sid}-{uuid.uuid4().hex[:12]}" if job_id else sid
    note = coord / f"rotate-{time.strftime('%Y-%m-%d-%H%M', time.localtime(now))}-{key}.md"
    where = row.get("cwd") or "?"
    branch = _worktree_branch(where) or row.get("branch") or "?"
    head = _worktree_head(where)
    work = {}
    if plan_bytes is not None:
        digest = hashlib.sha256(plan_bytes).hexdigest()
        snapshot = coord / f"job-{job_id}-{digest}.md"
        if not snapshot.exists():
            with snapshot.open("xb") as output:
                output.write(plan_bytes)
        elif snapshot.read_bytes() != plan_bytes:
            raise ValueError("the saved work plan does not match its recorded digest")
        work = {"job_id": job_id, "scope_plan": str(snapshot), "plan_sha256": digest, "ci_runs": list(ci_runs),
                "cwd": where, "branch": branch, "commit": head, "title": title,
                "launch_brief": str(state_dir() / "briefs" / note.name)}
    # a hand-over brief starts as a job the first time: its own question, plan item and acceptance line come along
    # (2026-12-22: `task start` refused the brief this wrote, one missing line per try)
    from ..lifecycle import acceptline, brieflint, jobcard
    task = str(row.get("task") or "")
    asked = re.split(r"\n\s*\n|\n[A-Z][A-Z ]+:", brieflint.real_question(task))[0] or " ".join(task.split()) or " ".join(str(next_).split())
    plan_id = plan or brieflint.plan_id_of(f"{task}\n{next_}", where if Path(str(where)).is_dir() else os.getcwd())
    accept = accept or acceptline.find(task)
    head_lines = (f"# {jobcard.plain_title('', title)[0] or 'Continue a rotated session'}\n"
                  f"THE REAL QUESTION: {' '.join(asked.split())[:200]}\n"
                  + (f"PLAN ITEM: {plan_id}\n" if plan_id else "") + (f"ACCEPT: {accept}\n" if accept else ""))
    brief = (f"{head_lines}You are continuing \"{title}\" from session {sid}, rotated by fieldkit rotate ({row['level']}: "
             f"{'; '.join(row['why']) or 'by hand'}). Do NOT start over. "
             f"Full handover metadata is archived at {note} (only for the audit trail).\n"
             f"Working folder: {where} (branch {branch}, commit {head or 'unknown'}).\n"
             f"Done: {done or '-'}\nNext: {next_}\nNOT verified: {not_verified or '-'}\n"
             f"SESSION TITLE: {title} (title yourself exactly this; it starts with the machine's tag)\n")
    prior_done = _cumulative_done(job_id) if job_id else []
    prior_learned = _earlier_learned(job_id) if job_id else []       # read before this handover is recorded
    if prior_done:
        brief += "\nCumulative Done Across Previous Sessions:\n" + "\n".join(f"- {d}" for d in prior_done) + "\n"
    if work:
        brief += (f"\nWork ID: {job_id}\nHandoff note: {note}\n"
                  f"Approved plan (governance reference): {snapshot} (SHA-256 {digest}). "
                  "Its scope wins over older summaries; "
                  "read only the section(s) relevant to Next above.\n"
                  f"Plan SHA-256: {digest}\nRecorded worktree commit: {work['commit'] or 'unknown'}\n"
                  f"Outstanding CI run IDs: {', '.join(map(str, ci_runs)) or 'none supplied'}\n"
                  f'Before continuing, run fieldkit rotate takeover --job-id "{job_id}" --note "{note}" '
                  "--as-session YOUR_SESSION_ID. Continue only after it confirms your claim. "
                  "Keep this work ID and plan when you hand off again.\n")
    elif row.get("task"):
        brief += "\nThe original task (its first message, trimmed):\n" + row["task"] + "\n"
    plan = coord / "PLAN.md"
    written = plan.is_file()                           # a missing PLAN.md is reported
    from ..lifecycle import sessionmode               # F0.6: the caps travel with the work, never reset by a rotation
    mode = sessionmode.current(row["session"])
    spent = float(mode.get("search_spent") or 0)
    if row.get("source") == "claude-code" and mode.get("speed") == "economy":
        from ..lifecycle import subslots
        try:
            spent += subslots.spent(row["path"])
        except Exception:  # noqa: BLE001 - an unreadable bill is a used-up one: the successor starts no search
            spent = subslots.JOB_USD
    if mode.get("speed") == "economy":
        if row.get("source") == "antigravity":
            cap_note = (f"no general sub-agents or swarms; up to {sessionmode.ECONOMY_SEARCHES} read-only "
                        'research sub-agents via invoke_subagent(TypeName="research", Model="flash_lite") '
                        "are allowed to offload broad reads and protect main context.")
        else:
            from ..lifecycle import subslots          # Claude Code counts what RUNS and what the job's searches cost
            cap_note = ("no general sub-agents; read/search sub-agents (Explore on haiku) are allowed, "
                        f"{subslots.RUNNING['economy']} running at a time (a second only when the owner opens it), "
                        f"at most ${subslots.JOB_USD:.2f} for the whole job.")
    else:
        cap_note = "no sub-agents past that cap."
    brief += (f"\nSESSION MODE {mode['mode']} ({mode.get('speed')}, cap {mode.get('cap')}"
              f"{' per node' if mode.get('per_node') else ''}), inherited from the rotated session: your first step is "
              f"`python -m fieldkit route choose --session-mode {mode['mode']}{f' --search-spent {spent:.2f}' if spent else ''}`; "
              f"{cap_note}\n")
    record = {"at": stamp, "session": row["session"], "title": title, "level": row["level"],
              "note": str(note), "plan_written": written, "session_mode": mode,
              "done": done, "next": next_, "not_verified": not_verified or "-", "learned": learned or "", **work}
    if work:
        _register_work(record)
    from ..lifecycle import protocol                  # start side jobs headless; clean up and archive when done
    if row.get("source") == "antigravity" and _has_lifecycle_rule(RULE_FILES["antigravity"]):
        brief += ("\nLIFECYCLE: follow the standing fieldkit-lifecycle-rule in global GEMINI.md "
                  "(headless side jobs, cleanup, archive when done).\n")
    else:
        brief += protocol.brief_tail()
    from ..zero import net as zero_net                # a rotated Zero leaves a pending handover for its relief
    brief += zero_net.on_rotate(row["session"], now)
    log_file = a._transcript_for(p) if a.name == "antigravity" else None      # the database is not text
    if a.name == "antigravity":                         # it does not summarize itself: say what its files taught (A5)
        from ..antigravity import reads
        brief += reads.brief_section(log_file, learned, prior_learned)
    elif learned:
        brief += f"\nLearned from the files (do not read them again for this):\n{learned}\n"
    honest = _honesty(log_file or p, done, not_verified)          # rule HONESTY: the Done line backed by recorded tool output
    if honest:
        brief += ("\nHONESTY: the hand-over's claims were NOT backed (fieldkit honesty check): "
                  + "; ".join(f"{x['kind']} {x['detail']}" for x in honest) + ". Verify them before relying on them.\n")
    brief += _plan_line(a.name, len(brief))
    cum_section = (
        "\n## Cumulative Done\n\n" + "\n".join(f"- {d}" for d in prior_done) + "\n"
        if prior_done else ""
    )
    launch_brief = state_dir() / "briefs" / note.name   # the one copy of the brief, for every handover
    note.write_text(
        f"# Session rotated: {title}\n\n"
        f"- when: {stamp} (local)\n- session: {row['session']} ({row['source']}, {row.get('entrypoint') or '?'})\n"
        f"- transcript: {row['path']}\n- verdict: {row['level']} - {'; '.join(row['why']) or '-'}\n"
        f"- measured: {row['calls']} calls, {sc.dollars(row)}, last call sent {round(row['context_last'] / 1000)}k "
        f"tokens (peak {round(row['context_peak'] / 1000)}k)\n- working folder: {where}\n- branch: {branch}\n"
        f"- commit: {head or 'unknown'}\n"
        f"- PRs it mentioned: {', '.join(row['prs']) or 'none'}\n"
        f"- launch_brief: {launch_brief}\n"
        f"- honesty: {len(honest)} finding(s)"
        f"{': ' + '; '.join(x['kind'] + ' ' + x['detail'] for x in honest) if honest else ''}\n\n"
        f"## Done\n\n{done or '-'}\n\n## Next\n\n{next_}\n\n## NOT verified\n\n{not_verified or '-'}\n\n"
        f"## Learned\n\n{learned or '-'}\n{cum_section}", encoding="utf-8")
    launch_brief.parent.mkdir(parents=True, exist_ok=True)
    launch_brief.write_text(brief, encoding="utf-8")
    if not work:
        _journal_handoff(record)
    if written:                                       # never creates the plan: a missing PLAN.md is said, not hidden
        with open(plan, "a", encoding="utf-8") as f:
            f.write(f"\n## {stamp}: session rotated: {_cell(title)} ({sid})\n\n"
                    "| Session | Verdict | Done | Next | NOT verified | Note |\n|---|---|---|---|---|---|\n"
                    f"| {sid} ({_cell(where)}, {_cell(branch)}) | {row['level']}: {_cell('; '.join(row['why']))} | "
                    f"{_cell(done)} | {_cell(next_)} | {_cell(not_verified)} | {note.name} |\n")
    started = f"work {job_id}, approved plan {work['scope_plan']}" if work else (
        (row.get("task") or "").strip() or f"session {sid} in {where}")
    report = zero_net.report_rotation(row["session"], title, started, done, next_, not_verified, branch, now)
    return {"note": str(note), "plan": str(plan), "plan_written": written, "brief": brief, "row": row,
            "honesty": honest, "report": report, "session_mode": mode, "launch_brief": str(launch_brief), **work}


def start_missing(r, root=None):
    """-> what `task start` would still refuse in this hand-over's brief. Asked by the command, never by the hook: it
    reads the whole command tree."""
    from ..lifecycle import brieflint
    return brieflint.start_refusals(r["brief"], root or os.getcwd(), need_question=True, need_accept=True,
                                    path=r.get("launch_brief") or "the brief")


def _inherit_work_for_session(session_id):
    """If `session_id` was the successor of an earlier scoped handoff, inherit its job_id and scope_plan."""
    sid = str(session_id or "").strip().casefold()
    if not sid:
        return None
    by_note = {}
    for r in _journal_rows():
        if r.get("note") and r.get("job_id") and r.get("scope_plan"):
            by_note[str(Path(r["note"]).resolve())] = r
    # 1. Check takeovers.sqlite3 where this session claimed a note
    dbp = state_dir() / "takeovers.sqlite3"
    if dbp.is_file():
        from contextlib import closing
        try:
            with closing(sqlite3.connect(dbp)) as db:
                rows = db.execute("SELECT note FROM takeover WHERE lower(session) = ? ORDER BY at DESC", (sid,)).fetchall()
                for (n,) in rows:
                    rec = by_note.get(str(Path(n).resolve()))
                    if rec and Path(rec["scope_plan"]).is_file():
                        return {"job_id": rec["job_id"], "scope_plan": rec["scope_plan"]}
        except Exception:  # noqa: BLE001
            pass
    # 2. Check state/rotate/rotated/*.json where successor == session_id
    rdir = state_dir() / "rotated"
    if rdir.is_dir():
        for f in sorted(rdir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if str(d.get("successor") or "").strip().casefold() == sid:
                if d.get("job_id") and d.get("scope_plan") and Path(d["scope_plan"]).is_file():
                    return {"job_id": d["job_id"], "scope_plan": d["scope_plan"]}
                if d.get("note"):
                    rec = by_note.get(str(Path(d["note"]).resolve()))
                    if rec and Path(rec["scope_plan"]).is_file():
                        return {"job_id": rec["job_id"], "scope_plan": rec["scope_plan"]}
    return None


def _cumulative_done(job_id, max_items=3, max_chars=300):
    """Collect recent prior Done summaries across earlier rotations of the same job_id (bounded)."""
    journal = state_dir() / "handovers.jsonl"
    out = []
    for r in _journal_rows():
        if r.get("job_id") == job_id and r.get("done"):
            s = str(r.get("session") or "?")[:8]
            prefix = f"[{s}] "
            text = " ".join(str(r["done"]).split())
            budget_ch = max(16, max_chars - len(prefix))
            if len(text) > budget_ch:
                text = text[: budget_ch - 3].rstrip() + "..."
            out.append(prefix + text)
    if len(out) > max_items:
        older = len(out) - max_items
        return [f"(+{older} earlier handover(s) archived in {journal})"] + out[-max_items:]
    return out[-max_items:]


def _earlier_learned(job_id):
    """-> [(session, learned)] of the earlier handovers of this job, oldest first."""
    return [(r.get("session") or "?", r["learned"]) for r in _journal_rows()
            if r.get("job_id") == job_id and r.get("learned")]


def _latest_work(job_id):
    for row in reversed(_journal_rows()):
        if row.get("job_id") == job_id:
            return row
    return None


def _journal_handoff(record):
    with open(state_dir() / "handovers.jsonl", "a", encoding="utf-8") as journal:
        journal.write(json.dumps(record) + "\n")


def _begin_takeover_write(db):
    db.execute("CREATE TABLE IF NOT EXISTS takeover (note TEXT PRIMARY KEY, session TEXT NOT NULL, at REAL)")
    db.execute("CREATE TABLE IF NOT EXISTS launch (note TEXT PRIMARY KEY, at REAL)")
    db.execute("BEGIN IMMEDIATE")


def reserve_launch(job_id, note):
    """Allow exactly one launch through Fieldkit for a particular scoped handoff."""
    from contextlib import closing

    with closing(sqlite3.connect(state_dir() / "takeovers.sqlite3")) as db, db:
        _begin_takeover_write(db)
        record = _latest_work(job_id)
        if not record or Path(note).resolve() != Path(record["note"]).resolve():
            raise ValueError("this launch does not match the current scoped handoff")
        if db.execute("SELECT 1 FROM takeover WHERE note = ?", (record["note"],)).fetchone():
            return False
        return db.execute("INSERT OR IGNORE INTO launch VALUES (?, ?)", (record["note"], time.time())).rowcount == 1


def release_launch(job_id, note):
    """Undo an unused launch reservation when spawning the successor failed before it started."""
    from contextlib import closing

    with closing(sqlite3.connect(state_dir() / "takeovers.sqlite3")) as db, db:
        _begin_takeover_write(db)
        record = _latest_work(job_id)
        if not record or Path(note).resolve() != Path(record["note"]).resolve():
            return False
        if db.execute("SELECT 1 FROM takeover WHERE note = ?", (record["note"],)).fetchone():
            return False
        return db.execute("DELETE FROM launch WHERE note = ?", (record["note"],)).rowcount == 1


def _register_work(record):
    """Only the current session can issue a newer handoff for an existing work ID."""
    from contextlib import closing

    with closing(sqlite3.connect(state_dir() / "takeovers.sqlite3")) as db, db:
        _begin_takeover_write(db)
        previous = _latest_work(record["job_id"])
        if previous:
            claimed = db.execute("SELECT session FROM takeover WHERE note = ?", (previous["note"],)).fetchone()
            current = claimed[0] if claimed else previous["session"]
            if current.casefold() != record["session"].casefold():
                raise ValueError(f"work {record['job_id']} is held by session {current}")
        _journal_handoff(record)


def takeover(job_id, note=None, successor=None):
    """Resolve a handoff directly by work ID or acknowledge it once from an eligible successor."""
    import hashlib
    from contextlib import closing

    if bool(note) != bool(successor):
        raise ValueError("claiming a handoff requires both --note and --as-session")
    claim_store = state_dir() / "takeovers.sqlite3"
    record = _latest_work(job_id)
    if not record:
        raise ValueError(f"no handoff recorded for {job_id}")
    if not successor and not claim_store.is_file():
        return {**record, "successor": None}
    with closing(sqlite3.connect(claim_store)) as db, db:
        if successor:
            _begin_takeover_write(db)
            record = _latest_work(job_id)
            if not record:
                raise ValueError(f"no handoff recorded for {job_id}")
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", successor)
                    or successor.casefold() == record["session"].casefold()):
                raise ValueError("use the distinct session ID of the successor")
            issued_note = Path(record["note"])
            if Path(note).resolve() != issued_note.resolve():
                raise ValueError("this handoff has been superseded; read the latest work record")
            if not issued_note.is_file():
                raise ValueError("the handoff note has not been written")
            snapshot = Path(record["scope_plan"])
            if not snapshot.is_file() or hashlib.sha256(snapshot.read_bytes()).hexdigest() != record["plan_sha256"]:
                raise ValueError("the saved work plan does not match its recorded digest")
            db.execute("INSERT OR IGNORE INTO takeover VALUES (?, ?, ?)", (record["note"], successor, time.time()))
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'takeover'").fetchone():
            return {**record, "successor": None}
        claimed = db.execute("SELECT session, at FROM takeover WHERE note = ?", (record["note"],)).fetchone()
        if successor and claimed[0] != successor:
            raise ValueError(f"handoff already accepted by {claimed[0]}")
    return {**record, "successor": claimed[0] if claimed else None, "accepted_at": claimed[1] if claimed else None}


def _honesty(path, done, not_verified):
    """-> fieldkit honesty findings of the hand-over's Done / NOT verified text against the session's tool output.
    Never blocks a rotation (a session at its limit must still hand over): the findings go into the note and brief."""
    try:
        from ..method import honesty
        ev, _kind = honesty.session_evidence(path)
        return honesty.check(f"Done: {done or '-'}\nNOT verified: {not_verified or ''}\n", ev)
    except Exception as e:  # noqa: BLE001 - a checker crash is said, not hidden
        return [{"kind": "ERROR", "line": 0, "text": "", "detail": f"fieldkit honesty could not run: {e}"}]


# ---------------------------------------------------------------- finished side sessions

PR_OPEN_TTL_S = 120          # an OPEN answer is reused this long; MERGED / CLOSED never change, so they are kept for good
PR_GH_TIMEOUT_S = 5          # F3.2: the Stop hook waits at most this long for gh (was 30 s)


def _pr_cache_file():
    return rotate_stop._said_dir().parent / "prstate.json"


def pr_state(url, run=None):
    """OPEN / MERGED / CLOSED from the local gh, or None when gh cannot say. F3.2: the answer is cached per URL
    (MERGED / CLOSED for good, OPEN for PR_OPEN_TTL_S), so a turn with no new PR makes no network call; gh waits at most
    PR_GH_TIMEOUT_S. A caller that passes its own `run` (tests) bypasses the cache."""
    cache_f, cache = None, {}
    if run is None:
        run = fkproc.run
        try:
            cache_f = _pr_cache_file()
            cache = json.loads(cache_f.read_text(encoding="utf-8"))
            hit = cache.get(url)
            if hit and (hit["state"] != "OPEN" or time.time() - hit["at"] < PR_OPEN_TTL_S):
                return hit["state"]
        except (OSError, ValueError, KeyError, TypeError):
            cache = {}
    try:
        r = run(["gh", "pr", "view", url, "--json", "state", "-q", ".state"], capture_output=True, text=True,
                timeout=PR_GH_TIMEOUT_S)
        st = r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None
    if st and cache_f is not None:
        try:
            cache[url] = {"state": st, "at": time.time()}
            cache_f.parent.mkdir(parents=True, exist_ok=True)
            cache_f.write_text(json.dumps(cache), encoding="utf-8")
        except OSError:
            pass
    return st


def endcheck(transcript, state_fn=None, alive=None):
    """The end-of-turn check (owner, 2026-11-03): a session ending its turn while a PR it PUSHED (the push command's
    output in its transcript; I-16: not every PR it mentioned, another worker's PR is not its to wait for) is OPEN, with no
    `fieldkit ship ci-wait` running for it, fails. -> (ok, [reasons]). Reads the transcript, asks gh (through
    state_fn) for each PR's state; never edits anything."""
    from ..method import ci_wake
    a, p = sc.resolve(str(transcript), [sc.ClaudeCode(), sc.Antigravity()])
    if a is None:
        raise FileNotFoundError(str(transcript))
    fails = ci_wake.check(measure(a, p)["pushed_prs"], state_fn or pr_state, session=p.stem,
                          alive=alive or ci_wake.pid_alive)
    return (not fails), fails


def permanence_reasons(transcript):
    """UNCOMMITTED / UNPUSHED work of the ending session (fieldkit/lifecycle/permanence.py). Fails open: []."""
    try:
        from ..lifecycle import permanence
        return permanence.stop_reasons(transcript)
    except Exception:  # noqa: BLE001
        return []


def _in_background(fn, *args):
    """-> a future of fn(*args), run on one thread; the caller takes its result()."""
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(1)
    fut = pool.submit(fn, *args)
    pool.shutdown(wait=False)
    return fut


def stop_hook(stdin=None, state_fn=None, alive=None):
    """Claude Code Stop hook (`rotate --stop-hook`): stdin {transcript_path, stop_hook_active}. Prints
    {"decision":"block","reason":...} ONLY for a PR whose gh state is really OPEN with no ci-wait running. A state gh
    cannot give: a note, no block. stop_hook_active true: never blocks (no loop). Never raises. -> 0."""
    try:
        call = json.loads((stdin or sys.stdin).read() or "{}")
        tp = call.get("transcript_path")
        early = None
        if tp and not call.get("stop_hook_active") and not rotate_stop.permanent_zero(Path(tp).stem):
            early = _in_background(permanence_reasons, str(tp))   # its git calls overlap the checks below (hook latency)
        if not call.get("stop_hook_active"):            # P9: jobs in flight and no keeper timer: a note for every session, Zero too
            from ..lifecycle import keeper
            warn = keeper.stop_guard()
            if warn:
                print(warn, file=sys.stderr)
            pulse = keeper.hook_tick()                   # a due tick runs from this hook; a dead timer is restarted, loudly
            if pulse:
                print(pulse, file=sys.stderr)
        if not call.get("stop_hook_active") and tp:     # the auto-report to Zero (an order holder only; Zero exempt)
            from ..zero import autoreport
            autoreport.report(call)
        if tp and not call.get("stop_hook_active"):       # G12.2: Zero too; refused once, a second stop passes
            from ..lifecycle import tasks as _tasks, watchguard
            why = watchguard.check(watchguard.session_id(call), _tasks.ledger())
            if why:
                print(json.dumps({"decision": "block", "reason": "WATCHGUARD: " + " | ".join(why)}))
                return 0
        if not tp or rotate_stop.permanent_zero(Path(tp).stem):
            return _zero_steps_left(call)                 # the permanent Zero is exempt from the worker's end check
        if call.get("stop_hook_active"):                  # a turn the hook continued: only the next order (own brakes)
            return _next_order(call)
        from ..method import ci_wake
        get = state_fn or pr_state
        unknown = []

        def known(url):
            st = get(url)
            if st is None:
                unknown.append(url)
                return "MERGED"                           # not proven open: no block, only a note
            return st
        a, p = sc.resolve(str(tp), [sc.ClaudeCode()])
        lost = (early.result() if early else permanence_reasons(str(tp))) + _steps_owed(tp)   # not yet permanent: blocks once
        if a is None and not lost:
            return 0
        fails = list(lost)
        if a is not None:
            fails += ci_wake.check(measure(a, p)["pushed_prs"], known, session=p.stem, alive=alive or ci_wake.pid_alive)
        if fails:
            print(json.dumps({"decision": "block", "reason": "ENDCHECK: " + " | ".join(fails)}))
            return 0
        if unknown:                                       # not proven open: a note, never a block
            print("endcheck: PR state unknown (gh could not say), not blocking: " + ", ".join(unknown), file=sys.stderr)
        return _next_order(call)
    except Exception as e:  # noqa: BLE001 - a Stop hook must never break the session
        print(f"endcheck: stop hook failed ({type(e).__name__}: {str(e)[:200]}); not blocking", file=sys.stderr)
    return 0


def _steps_owed(tp):
    """G19.460 step 4: a worker's own task list counts at the stop like Zero's (fieldkit/zero/owed.py). -> [] or one reason."""
    from ..zero import owed
    say = owed.refusal(tp)
    return [say] if say else []


def _zero_steps_left(call):
    """G19.460: Zero has no worker's end check (owner 2026-11-09), but its own task list counts: a step on it that is not
    done refuses the stop once, with the steps named (fieldkit/zero/owed.py). A turn the hook already sent back passes.
    2026-12-27: Zero ended a turn with two steps not begun and stood idle for 32 minutes. -> 0."""
    tp, sent_back = call.get("transcript_path"), call.get("stop_hook_active")
    if tp and not sent_back:
        from ..zero import listen, owed
        why = " ".join(x for x in (owed.refusal(tp), listen.refusal(), listen.unshown(tp)) if x)   # G19.469: and no stop without a listener
        if why:
            print(json.dumps({"decision": "block", "reason": why}))
    return 0


def _next_order(call):
    """G11.42: a worker that tries to stop gets its next order (held PR, Zero's unread order, an orphaned order, the
    oldest free plan row: fieldkit/lifecycle/nextorder.py); Zero and the owner's chats are exempt. Never raises. -> 0."""
    try:
        from ..lifecycle import nextorder
        out = nextorder.stop_hook(call, "claude")
        if out:
            print(json.dumps(out))
    except Exception as e:  # noqa: BLE001
        print(f"next-order: stop hook failed ({type(e).__name__}: {str(e)[:200]}); not blocking", file=sys.stderr)
    return 0


def finished(hours=None, use_gh=False, cfg=None, now=None, adapters=None, exclude=(), gh=pr_state,
             source=None):
    """Sessions (Claude Code unless source names another agent or "all") whose last reply ended its turn, idle for
    idle_minutes, with no open PR. A session that mentioned a PR whose state is unknown is never listed as finished (fail closed). -> (finished, held)."""
    cfg = cfg or config()
    now = now or time.time()
    done, held = [], []
    adapters = adapters or (sc.adapters_for(source) if source else [sc.ClaudeCode()])
    for a, p in sessions(hours or cfg["finished_hours"], adapters, now):
        if p.stem in exclude:
            continue
        r = measure(a, p)
        idle_h = _ago_h(r["last"], now)
        r["idle_minutes"] = None if idle_h is None else int(idle_h * 60)
        reasons = []
        if r["stop_reason"] not in ("end_turn", "stop_sequence"):
            reasons.append(f"last reply did not end its turn ({r['stop_reason'] or 'no reply'})")
        if idle_h is None or idle_h * 60 < cfg["idle_minutes"]:
            reasons.append(f"active {r['idle_minutes']} min ago (< {cfg['idle_minutes']})")
        states = {u: (gh(u) if use_gh else None) for u in r["prs"]}
        r["pr_states"] = states
        open_ = [u for u, s in states.items() if s == "OPEN"]
        unknown = [u for u, s in states.items() if s is None]
        if open_:
            reasons.append("open PR " + ", ".join(open_))
        if unknown:
            reasons.append("PR state not checked (add --gh): " + ", ".join(unknown))
        r["held_by"] = reasons
        (held if reasons else done).append(r)
    return done, held


# ---------------------------------------------------------------- the rule for agents without a hook

RULE_BEGIN, RULE_END = "<!-- fieldkit-rotate-rule v1 -->", "<!-- /fieldkit-rotate-rule -->"
#: where each agent reads its own standing instructions for every session (its global file), so the rule reaches it
RULE_FILES = {"antigravity": Path.home() / ".gemini" / "GEMINI.md",
              "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "AGENTS.md"}
#: how each agent is told: "hook" = the harness adds the line itself; "rule" = the agent runs check itself
TRIGGER = {"claude-code": "room hook (UserPromptSubmit) + the tool router (PreToolUse) + autopilot budget hook",
           "antigravity": "rule in GEMINI.md + autopilot budget hook",
           "codex": "rule in AGENTS.md",
           "gorilla-opencode": "rule in the project's AGENTS.md (it has no global instruction file)",
           "generic": "rule in the agent's own instruction file (AGENTS.md is read by most)",
           "ibm-bob": "none: not measured"}


def rule_text():
    """The ROTATE block, from rules/rules.yaml (A4 2026-11-01: one file holds every rule)."""
    from .. import rules_lint
    p = rules_lint.parts("ROTATE")
    return f"{RULE_BEGIN}\n{p['heading']}\n\n{p['text']}\n{RULE_END}\n"


def rule_present(path):
    try:
        return RULE_BEGIN in Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _has_lifecycle_rule(path):
    """True when the agent's standing instructions already carry the lifecycle rules (a brief need not repeat them)."""
    from ..lifecycle import protocol
    try:
        return protocol.RULE_BEGIN in Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def install_rule(path):
    """Add the rule block to an instruction file, or replace an older copy of it. Keeps the file's line endings.
    -> "added" | "updated" | "same"."""
    path = Path(path)
    raw = path.read_bytes() if path.is_file() else b""
    nl = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8").replace("\r\n", "\n")
    block = rule_text()
    if RULE_BEGIN in text and RULE_END in text:
        head, rest = text.split(RULE_BEGIN, 1)
        tail = rest.split(RULE_END, 1)[1]
        new = head + block + (tail[1:] if tail.startswith("\n") else tail)
        how = "same" if new == text else "updated"
    else:
        new = text + ("" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n") + block
        how = "added"
    if how != "same":
        path.parent.mkdir(parents=True, exist_ok=True)
        from ..method import undo
        with undo.record("setting", [path], what="of the instruction file (the rotation rule)"):
            path.write_bytes(new.replace("\n", nl).encode("utf-8"))
    return how


def agents_status(project_agents_md=None):
    """Per agent: is it measured (an adapter that reads its sessions) and is it triggered (something puts the
    verdict in front of it). -> [{agent, measured, sessions, triggered, how, note}]."""
    out = []
    try:
        from ..autopilot import room
        hook_ok = not room.doctor()["missing"]                # a stale PostToolUse entry still triggers (C6)
    except Exception:  # noqa: BLE001
        hook_ok = False
    project = Path(project_agents_md) if project_agents_md else _root() / "AGENTS.md"
    for name, cls in sc.ADAPTERS.items():
        a = cls()
        verified = getattr(a, "verified", True)
        n = len(a.sessions()) if verified else 0
        if name == "claude-code":
            trig, note = hook_ok, "" if hook_ok else "room hook not wired: fieldkit room doctor"
        elif name in RULE_FILES:
            trig = rule_present(RULE_FILES[name])
            note = "" if trig else f"no rule in {RULE_FILES[name]}: fieldkit rotate rule --install {RULE_FILES[name]}"
        elif name == "ibm-bob":
            trig, note = False, (f"format not verified ({'found' if a.root.is_file() else 'not installed'}: "
                                 f"{a.root}); see session_cost.IBMBob, or write the generic contract")
        else:
            trig = rule_present(project)
            note = "" if trig else f"no rule in {project}: fieldkit rotate rule --install {project}"
        out.append({"agent": name, "measured": verified, "sessions": n, "triggered": trig, "how": TRIGGER[name],
                    "where": str(a.root), "note": note})
    return out


# ---------------------------------------------------------------- doctor and CLI

def doctor():
    cfg = config()
    ok = True
    print(f"rotate {VERSION} doctor")
    print(f"  [ok] thresholds: context WARN {cfg['ctx_warn']:,} / ROTATE {cfg['ctx_rotate']:,} tokens per call; "
          f"dollars WARN ${cfg['usd_warn']:.2f} / ROTATE ${cfg['usd_rotate']:.2f} (\"rotate\" in fieldkit.local.json)")
    if not (cfg["ctx_warn"] <= cfg["ctx_rotate"] and cfg["usd_warn"] <= cfg["usd_rotate"]):
        ok = False
        print("  [--] a WARN line is above its ROTATE line")
    try:
        p = sc.prices()
        dates = ", ".join("%s %s" % (k, v["fetched"]) for k, v in p["providers"].items())
        print(f"  [ok] prices.json: {dates}")
    except (OSError, ValueError, KeyError) as e:
        ok = False
        print(f"  [--] prices.json: {e}")
    print("  per agent: measured (its sessions are read) / triggered (the verdict reaches it):")
    for s in agents_status():
        mark = "ok" if s["measured"] and s["triggered"] else "WARN" if not s["measured"] or s["sessions"] else ".."
        print(f"  [{mark}] {s['agent']:16} measured {'yes' if s['measured'] else 'NO '} ({s['sessions']} session(s), "
              f"{s['where']}); triggered {'yes' if s['triggered'] else 'NO '}: {s['how']}")
        if s["note"]:
            print(f"         {s['note']}")
    print("  the run guard (fieldkit.core.preflight) tells the session that runs a heavy command when it is over a line")
    try:
        d = state_dir()
        (d / ".probe").write_text("x", encoding="utf-8")
        (d / ".probe").unlink()
        print(f"  [ok] state: {d}")
    except OSError as e:
        ok = False
        print(f"  [--] state not writable: {e}")
    plan = coordination_dir() / "PLAN.md"
    print(f"  [{'ok' if plan.is_file() else '..'}] PLAN.md for handovers: {plan}")
    try:
        from ..autopilot import room
        r = room.doctor()
        print(f"  [{'ok' if r['ok'] else '--'}] room hook (carries the rotation line): "
              + ("wired" if r["ok"] else "MISSING " + ", ".join(r["missing"]) + "; fieldkit room doctor prints it"))
        ok = ok and r["ok"]
    except Exception as e:  # noqa: BLE001
        print(f"  [..] room hook not checked: {e}")
    print("  reads transcripts, never edits or deletes one; no network (finished --gh asks the local gh)")
    return 0 if ok else 1


def _table(rows, out=sys.stdout):
    from . import budget
    for r in rows:
        out.write(f"{r['level']:7} {r['source'][:6]:6} {r['session'][:8]:8} ${r['usd']:8.2f} "
                  f"{round(r['context_last'] / 1000):5d}k/call {r['calls']:5d} calls {round(budget.fraction(r) * 100):3d}% "
                  f"budget  {(r.get('title') or '')[:48]}\n")
        for w in r["why"]:
            out.write(f"          {w}\n")
        lv = None if r["level"] == "COMPACT" else budget.level(budget.fraction(r))   # Zero has no handover
        if lv == "HALF":
            out.write(f"          BUDGET: {budget.HALF_TEXT}\n")
        elif lv == "STOP":
            out.write("          BUDGET: 90% or more: the next prompt writes the handover and names the successor\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--hook"]:
        return hook()
    if argv[:1] == ["--stop-hook"]:
        return stop_hook()
    p = argparse.ArgumentParser(prog="fieldkit rotate", description="Session rotation: OK / WARN / ROTATE.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("WHY")[0])
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="measure every recent session's length")
    c.add_argument("--hours", type=float)
    c.add_argument("--session")
    c.add_argument("--source", choices=["all"] + list(sc.ADAPTERS), default="all", help="one agent's sessions")
    c.add_argument("--cwd", help="only sessions working in this folder (or under it)")
    c.add_argument("--newest", action="store_true", help="only the most recently active session (an agent's own)")
    c.add_argument("--json", action="store_true")
    rl = sub.add_parser("rule", help="the rule for agents without a hook; --install adds it to an instruction file")
    rl.add_argument("--install", action="append", default=[], metavar="FILE")
    h = sub.add_parser("handover", help="write the hand-over to a new session")
    g = h.add_mutually_exclusive_group(required=True)
    g.add_argument("--transcript")
    g.add_argument("--session")
    h.add_argument("--title", required=True)
    h.add_argument("--next", required=True, dest="next_")
    h.add_argument("--done", default="")
    h.add_argument("--not-verified", default="")
    h.add_argument("--learned", default="", help="what the files read taught: file, lines, finding")
    h.add_argument("--plan", help="the plan row the work serves, for a successor started as a job")
    h.add_argument("--accept", help="the command that proves the work is done, for a successor started as a job")
    h.add_argument("--job-id", help="stable work ID carried into the successor")
    h.add_argument("--plan-file", help="complete Markdown plan and current scope for that work ID")
    h.add_argument("--cwd", help="the folder the work is in, when the session's own record does not say")
    h.add_argument("--ci-run", action="append", type=int, default=[], help="outstanding GitHub Actions run ID")
    h.add_argument("--json", action="store_true")
    take = sub.add_parser("takeover", help="look up a work ID or acknowledge its latest scoped handoff")
    take.add_argument("--job-id", required=True)
    take.add_argument("--note", help="the handoff note issued to this successor")
    take.add_argument("--as-session", help="the successor's own session ID")
    take.add_argument("--json", action="store_true")
    f = sub.add_parser("finished", help="list ended sessions ready to archive")
    f.add_argument("--hours", type=float)
    f.add_argument("--gh", action="store_true", help="ask the local gh for each mentioned PR's state")
    f.add_argument("--exclude", action="append", default=[], help="a session id to leave out (your own)")
    f.add_argument("--source", choices=["all"] + list(sc.ADAPTERS), help="one agent's sessions (default claude-code)")
    f.add_argument("--json", action="store_true")
    lg = sub.add_parser("log", help="show the last verdicts")
    lg.add_argument("n", nargs="?", type=int, default=20)
    sub.add_parser("doctor", help="check thresholds, folders and hook")
    ec = sub.add_parser("endcheck", help="a session ending its turn: no open PR it mentioned without a ci-wait running")
    ec.add_argument("--transcript", required=True)
    su = sub.add_parser("successor", help="start a VISIBLE successor; a refused start goes to Zero, never Haiku")
    su.add_argument("--brief", required=True)
    su.add_argument("--title", required=True)
    su.add_argument("--origin", choices=["user", "session"], required=True)
    a = p.parse_args(argv)
    if a.cmd in (None, "check"):
        try:
            rows = check(getattr(a, "hours", None), getattr(a, "session", None), source=getattr(a, "source", "all"),
                         cwd=getattr(a, "cwd", None), newest=getattr(a, "newest", False))
        except FileNotFoundError as e:
            print(f"rotate: not found: {e}", file=sys.stderr)
            return 3
        if getattr(a, "json", False):
            print(json.dumps(rows, indent=1))
        else:
            _table(rows)
            n = {lv: sum(r["level"] == lv for r in rows) for lv in LEVELS}
            zero = sum(r["level"] == "COMPACT" for r in rows)
            unknown = sum(r["level"] == "UNKNOWN" for r in rows)
            print(f"{len(rows)} session(s): {n['ROTATE']} ROTATE, {n['WARN']} WARN, {n['OK']} OK"
                  + (f", {zero} COMPACT" if zero else "") + (f", {unknown} UNKNOWN (could not be measured)" if unknown else ""))
        return max([EXIT[r["level"]] for r in rows] or [0])
    if a.cmd == "handover":
        try:
            r = handover(a.transcript or a.session, a.title, a.next_, a.done, a.not_verified,
                         job_id=a.job_id, plan_file=a.plan_file, ci_runs=a.ci_run, cwd=a.cwd, learned=a.learned,
                         plan=a.plan, accept=a.accept)
            r["missing"] = start_missing(r)
        except FileNotFoundError as e:
            print(f"rotate: not found: {e}", file=sys.stderr)
            return 3
        except ValueError as e:
            print(f"rotate: {e}", file=sys.stderr)
            return 2
        except (OSError, sqlite3.Error) as e:
            print(f"rotate: {e}", file=sys.stderr)
            return 3
        if a.json:
            print(json.dumps({k: v for k, v in r.items() if k != "row"}, indent=1))
        else:
            print(f"note: {r['note']}")
            print(f"brief file: {r['launch_brief']}")
            print(f"REPORT to Zero: {r['report']['why']}")
            print(f"PLAN.md: {'section appended' if r['plan_written'] else 'NOT FOUND, nothing written'}: {r['plan']}")
            for x in r.get("honesty") or []:
                print(f"HONESTY {x['kind']}: {x['detail']}")
            if r.get("job_id"):
                print(f'NEXT: fieldkit rotate successor --brief "{r["launch_brief"]}" --title "{r["title"]}" '
                      '--origin user (use session for a turn started by another session).')
                print(f'Check fieldkit rotate takeover --job-id "{r["job_id"]}" for acknowledgement before archiving.\n')
            else:
                print(f"NEXT: {start_text(r.get('row') or {})} (the brief is below).\n")
            if r.get("missing"):
                from ..lifecycle import brieflint      # said here, once, not by four refusals later
                print("Before `fieldkit task start` takes this brief (a headless job): "
                      + brieflint.refusal_text(r["missing"]) + "\n")
            print(r["brief"])
        return 0 if r["plan_written"] else 1
    if a.cmd == "takeover":
        try:
            r = takeover(a.job_id, a.note, a.as_session)
        except (ValueError, OSError, sqlite3.Error) as e:
            print(f"rotate: {e}", file=sys.stderr)
            return 3
        if a.json:
            print(json.dumps(r, indent=1))
        else:
            print(f"work {a.job_id}: " + (f"accepted by {r['successor']}" if r["successor"] else "awaiting takeover"))
            print(f"note: {r['note']}\nplan: {r['scope_plan']}")
            print("NEXT: resume from the saved plan" if a.as_session else
                  "NEXT: retire the previous session" if r["successor"] else "NEXT: the successor acknowledges the handoff")
        return 0
    if a.cmd == "finished":
        done, held = finished(a.hours, a.gh, exclude=a.exclude, source=a.source)
        if a.json:
            print(json.dumps({"finished": done, "held": held}, indent=1))
            return 0
        print(f"{len(done)} finished session(s), ready to archive (archive them in the app; this tool deletes nothing):")
        for r in done:
            print(f"  {r['session'][:8]}  idle {r['idle_minutes']} min  {sc.dollars(r)}  {(r.get('title') or '')[:50]}"
                  f"  {r.get('cwd') or ''}")
        print(f"{len(held)} held (still working, an open PR, or a PR not checked)")
        return 0
    if a.cmd == "log":
        f = state_dir() / "verdicts.jsonl"
        lines = f.read_text(encoding="utf-8").splitlines()[-a.n:] if f.is_file() else []
        print("\n".join(lines))
        return 0
    if a.cmd == "rule":
        if not a.install:
            print(rule_text(), end="")
        for f in a.install:
            print(f"{install_rule(f)}: {f}")
        return 0
    if a.cmd == "doctor":
        return doctor()
    if a.cmd == "successor":
        from . import budget
        try:
            r = budget.start_successor(a.brief, a.title, a.origin)
        except (OSError, ValueError, sqlite3.Error) as e:
            print(f"rotate: {e}", file=sys.stderr)
            return 3
        print(r["line"])
        print({"self": "NEXT: call start_session now", "zero": "NEXT: archive this session once Zero confirms",
               "headless-sonnet": "NEXT: fieldkit task status", "failed": "NEXT: fieldkit inbox add",
               "window": "NEXT: stop here; the work goes on in that window",
               "window-failed": "NEXT: go on in this session; it is not blocked",
               "already-requested": "NEXT: use rotate takeover to read the acknowledgement"}[r["step"]])
        return 3 if r["step"] in ("failed", "window-failed") else 0
    if a.cmd == "endcheck":
        try:
            ok, fails = endcheck(a.transcript)
        except FileNotFoundError as e:
            print(f"rotate: not found: {e}", file=sys.stderr)
            return 3
        if ok:
            print("endcheck: ok - no open PR without a ci-wait running")
            return 0
        for f in fails:
            print(f"ENDCHECK FAILED: {f}")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
