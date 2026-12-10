"""Every git that Fieldkit starts runs with `core.fsmonitor=false` (plan G10.4c).

Why: on Windows each `git` with fsmonitor on can start a `git fsmonitor--daemon` that outlives its worktree; the L15
had 42 orphaned git.exe holding desktop-heap slots, and new git processes then failed to start (0xC0000142). The
setting goes into the environment through GIT_CONFIG_COUNT/KEY_n/VALUE_n (git 2.31+), so every child git of this
process gets it, whichever helper starts it. On Linux it changes nothing visible. The owner can keep the daemon with
FIELDKIT_GIT_FSMONITOR=1.
"""
import os

KEY = "core.fsmonitor"


def no_fsmonitor(env=None):
    """Add core.fsmonitor=false to env (default os.environ) once; return True when it is (now) in place."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_GIT_FSMONITOR") == "1":
        return False
    try:
        n = int(env.get("GIT_CONFIG_COUNT") or 0)
    except ValueError:
        return False                       # someone else's malformed list: leave it alone
    for i in range(n):
        if env.get(f"GIT_CONFIG_KEY_{i}", "").lower() == KEY:
            return env.get(f"GIT_CONFIG_VALUE_{i}", "").lower() == "false"
    env[f"GIT_CONFIG_KEY_{n}"] = KEY
    env[f"GIT_CONFIG_VALUE_{n}"] = "false"
    env["GIT_CONFIG_COUNT"] = str(n + 1)
    return True
