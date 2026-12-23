"""Time limit and spool for `fieldkit capture hook` (heat emergency, 2026-12-11).

A hook runs on every tool call of every agent: it must cost milliseconds and never hold the agent. The work runs in a
thread with a budget (FIELDKIT_HOOK_BUDGET_S, default 2 s). When the budget is gone the raw event is parked in a small
spool file (O(one event), no journal read), one line goes to hook.log, and the process exits 0 at once: no retry loop.
The next hook that finishes in time, and `capture scan`, drain the spool (admit.drain_all), so nothing is lost and nothing piles up.
"""
import json
import os
import threading
import time
from datetime import datetime, timezone

from . import store as st

BUDGET_S = 2.0
DRAIN_MAX = 20          # spooled events one hook may take over (a scan takes all)


def budget():
    try:
        return max(0.05, float(os.environ.get("FIELDKIT_HOOK_BUDGET_S", BUDGET_S)))
    except ValueError:
        return BUDGET_S


def spool_path():
    return st.capture_dir() / "hook-spool.jsonl"


def log_path():
    return st.capture_dir() / "hook.log"


def park(agent, text, observed, why):
    """Append the event to the spool and one plain line to the hook log. Never raises."""
    try:
        d = st.capture_dir()
        d.mkdir(parents=True, exist_ok=True)
        row = {"agent": agent, "text": text, "observed": observed.isoformat()}
        with st._locked(d / "spool.lock"), open(spool_path(), "ab") as f:     # unlocked appends tore rows on Windows
            f.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} capture hook ({agent}): {why}; "
                    f"event parked in hook-spool.jsonl, the next hook or `fieldkit capture scan` takes it\n")
    except Exception:                                       # noqa: BLE001
        pass


def run_limited(work, agent, text, observed, seconds=None):
    """Run work() with a time limit. -> True when it finished; False when it ran out (the event is parked)."""
    box = {}

    def target():
        try:
            work()
        except Exception as exc:                            # noqa: BLE001
            box["err"] = exc

    t = threading.Thread(target=target, daemon=True)
    t0 = time.monotonic()
    t.start()
    t.join(seconds if seconds is not None else budget())
    if t.is_alive():
        park(agent, text, observed, f"over its {seconds if seconds is not None else budget():g} s limit "
                                    f"({time.monotonic() - t0:.1f} s so far)")
        return False
    if "err" in box:
        raise box["err"]
    return True
