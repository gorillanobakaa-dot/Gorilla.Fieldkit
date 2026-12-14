"""P49 G1: Zero runs Opus at medium or low; an Opus session above medium is warned, never blocked.

Reads the session's model and effort from the environment, else from the user's Claude settings.json.
Unknown values give no warning (silence is not an error). Pure `warning()` is testable without files.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

OK_EFFORT = ("low", "medium")


def _settings():
    try:
        p = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def session_values(env=None, settings=None):
    """-> (model, effort), lowercase, '' when unknown."""
    env = os.environ if env is None else env
    st = _settings() if settings is None else settings
    model = env.get("ANTHROPIC_MODEL") or st.get("model") or ""
    effort = env.get("CLAUDE_CODE_EFFORT_LEVEL") or st.get("effortLevel") or ""
    return str(model).lower(), str(effort).lower()


def warning(model, effort):
    """-> one plain line when an Opus session runs above medium, else ''."""
    if "opus" in (model or "") and (effort or "") and effort not in OK_EFFORT:
        return (f"Opus session at effort {effort}: the strategy is medium or low "
                "(docs/MODEL-EFFORT-STRATEGY.md); set effort to medium")
    return ""


def check(env=None, settings=None):
    return warning(*session_values(env, settings))
