# Version: 1.0.0 · updated 26-10-22-14-00
"""Per-job budgets and what ended a headless Claude run (long horizon step 1; DESIGN.md sections 2 and 0b).

Owner, 2026-10-22: "A turn cap can end an unfinished task, so the caller needs a controlled failure or handoff path
... set it high to 10000". The night run's job 2 ran out of its 40 turns after 31 min, mid-mutate, nothing committed;
a hidden 7200 s timeout sat behind it. Here:

  budget      {turns, wall_minutes, cost_usd} per attempt; defaults turns 10000, no wall limit, $25 (I3 in
              docs/HARNESS-PLAN.md: no job runs uncapped; a session in the 10-23..27 audit averaged $13)
              wall_minutes 0 = no time limit: a job that works is never stopped by a clock; only no output AND no
              processor time for the idle limit stops it (run.py). `fieldkit task start` uses 0 (owner 2026-12-22)
  meter       the job's own counter, kept by the hook (claude_hook.py) in <job>/meter.json: tool calls (the turn
              proxy), wall time since the attempt started, dollars from the transcript (fieldkit/tokens/session_cost.py)
  thresholds  50 / 80 / 95 %: the job is told where it stands; at 80 % it must checkpoint (HANDOFF.md) before any
              further non-read call; at 100 % only a checkpoint is allowed
  classify    what ended a run: success | turns | wall | budget | usage_limit | rate_limit | api_error | crash
  reset_at    when a "usage limit reached / resets at" answer says the window reopens (epoch, or a clock time)
"""
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT = {"turns": 10000, "wall_minutes": 0, "cost_usd": 25.0}   # wall 0: a clock never ends a working job (audit B002-02)
LEVELS = (50, 80, 95)
EXIT_PAUSED = 75                     # sysexits EX_TEMPFAIL: budget exhausted, resumable from the checkpoint
COST_EVERY = 10                      # the hook re-reads the transcript's cost every N tool calls
MTIME_SLACK_S = 1.0                  # file times vs time.time(): see checkpointed_since


def merge(*budgets):
    """Later budgets override earlier ones key by key; None/absent keeps the earlier value."""
    out = dict(DEFAULT)
    for b in budgets:
        for k, v in (b or {}).items():
            if k in DEFAULT and v is not None:
                out[k] = v
    out["turns"] = int(out["turns"])
    out["wall_minutes"] = float(out["wall_minutes"])
    return out


# ---- the meter (written by the hook, read by the runner) --------------------------------------------------------
def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def start(job_dir, budget, now=None):
    """A new attempt: its budget and a fresh meter."""
    d = Path(job_dir)
    d.mkdir(parents=True, exist_ok=True)
    now = now or time.time()
    (d / "budget.json").write_text(json.dumps({**budget, "started": now}, indent=1), encoding="utf-8")
    (d / "meter.json").write_text(json.dumps({"calls": 0, "usd": None, "usd_at_most": None, "said": [], "mark80": None,
                                              "exhausted": None}, indent=1), encoding="utf-8")


def spent(meter):
    """Dollars at the upper bound (a model with no price never counts as 0 dollars); None when nothing was measured."""
    known = [meter[k] for k in ("usd", "usd_at_most") if meter.get(k) is not None]
    return max(known) if known else None


def shares(budget, meter, now=None):
    """-> {turns, wall, cost}: the used share (0..) of each budget; cost None when unknown or uncapped."""
    now = now or time.time()
    out = {"turns": meter.get("calls", 0) / max(1, budget["turns"]),
           "wall": (now - budget.get("started", now)) / 60 / budget["wall_minutes"] if budget["wall_minutes"] else 0.0,
           "cost": None}
    if budget.get("cost_usd") and spent(meter) is not None:
        out["cost"] = spent(meter) / budget["cost_usd"]
    return out


def used(budget, meter, now=None):
    """-> (share, which): the budget nearest its end."""
    s = shares(budget, meter, now)
    which = max((k for k in s if s[k] is not None), key=lambda k: s[k])
    return s[which], which


def describe(budget, meter, now=None):
    now = now or time.time()
    mins = (now - budget.get("started", now)) / 60
    usd = spent(meter)
    cost = "$ unknown" if usd is None else f"{'at most ' if usd > (meter.get('usd') or 0) else ''}${usd:.2f}"
    cap = f" of ${budget['cost_usd']:.2f}" if budget.get("cost_usd") else ""
    wall = f"{int(mins)} of {int(budget['wall_minutes'])} min" if budget["wall_minutes"] else f"{int(mins)} min (no limit)"
    return f"turns {meter.get('calls', 0)} of {budget['turns']}, wall {wall}, cost {cost}{cap}"


def transcript_summary(transcript_path):
    """The session's own transcript measured by session-cost (fieldkit/tokens/session_cost.py): {usd, context_last,
    ...}. None when it cannot be read (the cost is then known only at the end, from total_cost_usd)."""
    if not transcript_path or not Path(transcript_path).is_file():
        return None
    try:
        from ..tokens import session_cost as sc
        adapter, path = sc.resolve(str(transcript_path), sc.adapters_for("claude-code"))
        return sc.measure(adapter, path)[1] if adapter else None
    except Exception:  # noqa: BLE001 - a meter must never break the run it measures
        return None


def rotate_verdict(transcript_path):
    """-> the session rotation row ({level, why, ...}) for the job's own transcript, or None (fieldkit rotate)."""
    if not transcript_path or not Path(transcript_path).is_file():
        return None
    try:
        from ..tokens import rotate, session_cost as sc
        return rotate.judged(rotate.measure(sc.ClaudeCode(), Path(transcript_path)))
    except Exception:  # noqa: BLE001 - a meter must never break the run it measures
        return None


def transcript_dollars(transcript_path):
    """-> {usd, usd_at_most} of the transcript, or {} when it cannot be read."""
    s = transcript_summary(transcript_path)
    return {"usd": s["usd"], "usd_at_most": s.get("usd_at_most", s["usd"])} if s else {}


def checkpointed_since(job_dir, t):
    h = Path(job_dir) / "HANDOFF.md"
    # Windows stamps files from the coarse system tick (~16 ms) while time.time() is precise: a HANDOFF.md written
    # right after t can carry an mtime a few ms before it (test_long_horizon failed 2 runs in 4, 2026-10-26)
    return t is not None and h.is_file() and h.stat().st_mtime >= t - MTIME_SLACK_S


def is_checkpoint_call(tool, args):
    """Writing HANDOFF.md or committing: the only work allowed once a checkpoint is due."""
    name = (tool or "").lower()
    text = json.dumps(args or {}).replace("\\\\", "/").lower()
    if "handoff.md" in text and (name in ("write", "edit", "multiedit") or "command" in (args or {})):
        return True
    cmd = (args or {}).get("command") or ""
    return bool(re.search(r"\bgit\b[^\n]*\b(add|commit|status|diff|log)\b", cmd)) and "push" not in cmd


def _transcript_changed(m, transcript):
    """True when the transcript's size or mtime differ from the last call's (kept in meter.json): a re-measure of an
    unchanged file cannot give a new answer."""
    try:
        st = Path(transcript).stat()
    except (OSError, TypeError):
        return False
    key = [st.st_size, st.st_mtime_ns]
    if m.get("transcript_stat") == key:
        return False
    m["transcript_stat"] = key
    return True


def _measure_rotate(m, transcript, due):
    """R19: every 10th call, and every call once the last reading was WARN and the file changed: a session near the
    line must not run up to nine more calls past it (Zero 21 ran at 364k per call against ROTATE 350k)"""
    if m.get("exhausted") == "rotate" or not due:
        return
    row = rotate_verdict(transcript)
    m["rotate_level"] = row["level"] if row else None
    if row and row["level"] == "ROTATE":
        m["exhausted"] = "rotate"
        m["rotate_why"] = "; ".join(row["why"])


def _measure(b, m, transcript):
    """Cost and rotate readings of the transcript: every 10th call, and in between only when the file changed."""
    if not transcript:
        return
    changed = _transcript_changed(m, transcript)
    tenth = m["calls"] % COST_EVERY == 1
    if (tenth or (m.get("usd") is None and changed)) and b.get("cost_usd"):
        m.update(transcript_dollars(transcript))          # unreadable: the last reading stays
    warn = m.get("rotate_level") == "WARN" and changed
    _measure_rotate(m, transcript, tenth or warn)


def hook_pre(job_dir, tool, args, transcript=None, now=None, read_tool=False):
    """The budget part of the PreToolUse hook. -> None (allow) or the deny reason. Counts the call."""
    d = Path(job_dir)
    b, m = _read(d / "budget.json"), _read(d / "meter.json")
    if not b:
        return None
    now = now or time.time()
    m["calls"] = m.get("calls", 0) + 1
    _measure(b, m, transcript)
    share, which = used(b, m, now)
    why = None
    if share >= 0.8 and m.get("mark80") is None:
        m["mark80"] = now
    # past ROTATE even a read is refused (R19): every call re-sends the whole context, a read costs as much as a write
    if m.get("exhausted") == "rotate" and not is_checkpoint_call(tool, args):
        read_tool = False
    if not read_tool and not is_checkpoint_call(tool, args):
        if m.get("exhausted") == "rotate":
            why = (f"SESSION ROTATION: this session is over the ROTATE line ({m.get('rotate_why')}). Write "
                   f"{d / 'HANDOFF.md'} now (done / next / blockers / commands that worked / evidence), commit your "
                   "work in progress on your branch, and end your turn; the harness restarts the job from it in a "
                   "fresh session.")
        elif share >= 1.0 and which != "turns":
            m["exhausted"] = m.get("exhausted") or which
            why = (f"BUDGET EXHAUSTED ({which}: {describe(b, m, now)}). Write {d / 'HANDOFF.md'} now (done / next / "
                   "blockers / commands that worked / evidence) and end your turn; the harness resumes you from it.")
        elif share >= 0.8 and not checkpointed_since(d, m.get("mark80")):
            why = (f"CHECKPOINT REQUIRED at {int(share * 100)} % of the {which} budget ({describe(b, m, now)}). "
                   f"First write {d / 'HANDOFF.md'} (done / next / blockers / commands that worked / evidence) and "
                   "commit your work in progress on your branch; then carry on.")
    (d / "meter.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    return why


def hook_post(job_dir, now=None):
    """The PostToolUse part: a one-time message as each of 50 / 80 / 95 % is crossed. -> text or None."""
    d = Path(job_dir)
    b, m = _read(d / "budget.json"), _read(d / "meter.json")
    if not b:
        return None
    share, which = used(b, m, now)
    due = [lv for lv in LEVELS if share * 100 >= lv and lv not in m.get("said", [])]
    if not due:
        return None
    lv = max(due)
    m["said"] = sorted(set(m.get("said", [])) | set(due))
    (d / "meter.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    msg = f"BUDGET {lv} %: {describe(b, m, now)} ({which} is nearest its end)."
    if lv >= 80:
        msg += f" Checkpoint now: write {d / 'HANDOFF.md'} and commit your work in progress on your branch."
    return msg


# ---- what ended a run -------------------------------------------------------------------------------------------
USAGE = re.compile(r"usage limit reached|hit your (?:usage |session |weekly |5-hour |opus )?limit|(?:5-hour|weekly|session|opus) limit reached|"
                   r"out of (?:extra )?usage|limit will reset", re.I)
EPOCH = re.compile(r"limit reached\|(\d{10})")
RESETS = re.compile(r"reset[s]?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?", re.I)
RATE = re.compile(r"\b(429|529)\b|rate[_ ]?limit|overloaded", re.I)
RETRY_AFTER = re.compile(r"retry[-_ ]after\D{0,6}(\d+)", re.I)
API_4XX = re.compile(r"API Error:\s*4(?!29)\d\d", re.I)


def _text(r):
    res = r.get("result") if isinstance(r.get("result"), dict) else {}
    return "\n".join(str(x) for x in (res.get("result", ""), r.get("stdout", ""), r.get("stderr", "")) if x)


def classify(r, meter=None):
    """-> (kind, detail) for one claude() result (run.claude's dict)."""
    res = r.get("result") if isinstance(r.get("result"), dict) else None
    text = _text(r)
    if r.get("timed_out"):
        return "wall", f"killed after {r.get('seconds')} s (the wall-time budget)"
    if res and res.get("subtype") == "error_max_turns":
        return "turns", f"turn budget reached after {res.get('num_turns')} turns"
    if USAGE.search(text):
        return "usage_limit", text.strip()[:300]
    if RATE.search(text) and (not res or res.get("is_error") or r.get("rc")):
        return "rate_limit", text.strip()[:300]
    if API_4XX.search(text) and (not res or res.get("is_error")):
        return "api_error", text.strip()[:300]
    if (meter or {}).get("exhausted") == "rotate":
        return "rotate", f"session over the ROTATE line ({meter.get('rotate_why')}); restart from the checkpoint"
    if (meter or {}).get("exhausted"):
        return "budget", f"{meter['exhausted']} budget exhausted (the hook allowed only a checkpoint)"
    if res and not res.get("is_error") and r.get("rc") == 0:
        return "success", str(res.get("result", ""))[:300]
    if res:
        return "crash", f"{res.get('subtype')}: {str(res.get('result', ''))[:300]}"
    return "crash", f"exit {r.get('rc')} with no JSON result: {text.strip()[-300:]}"


def retry_after(text):
    m = RETRY_AFTER.search(text or "")
    return int(m.group(1)) if m else None


def reset_at(text, now=None):
    """-> (epoch seconds, how it was known). Unknown -> 30 minutes from now, said so (the next attempt probes)."""
    now = now or time.time()
    m = EPOCH.search(text or "")
    if m:
        return int(m.group(1)), "the epoch in the message"
    m = RESETS.search(text or "")
    if m:
        h, mi, ap, tz = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        base = datetime.fromtimestamp(now)
        zone = None
        if tz:
            try:
                from zoneinfo import ZoneInfo
                zone = ZoneInfo(tz.strip())
                base = datetime.fromtimestamp(now, zone)
            except Exception:  # noqa: BLE001 - no tz database: read it as local time and say so
                zone = None
        t = base.replace(hour=h % 24, minute=mi, second=0, microsecond=0)
        if t.timestamp() <= now:
            t += timedelta(days=1)
        return int(t.timestamp()), f"'resets {m.group(0).split(None, 1)[-1]}' read as " + (tz if zone else "local time")
    return int(now + 1800), "no reset time in the message: probe again in 30 min"
