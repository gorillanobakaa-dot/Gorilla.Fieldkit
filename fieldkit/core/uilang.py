# Version: 1.0.0 · updated 26-12-22
"""The language a person reads on a Fieldkit page or screen: one list and one choice, for every tool (G17.50).

Owner, 2026-12-22: English, Spanish, Italian, Portuguese and Romanian; no dialects and no small languages. A computer
in any other language reads English."""
import os

LANGUAGES = ("en", "es", "it", "pt", "ro")


def short(code):
    """pt_BR, es-MX and ro_RO.UTF-8 are pt, es and ro; "" for a language Fieldkit does not write."""
    c = str(code or "").strip().lower().replace("-", "_").split(".")[0].split("_")[0]
    return c if c in LANGUAGES else ""


def pick(wanted=None, env=None):
    """The first one Fieldkit writes: `wanted` (a page's own setting), FIELDKIT_LANG, FK_LANG (its old name),
    fieldkit.local.json "language", the choice made on the Find screen or this computer's language, else English."""
    env = os.environ if env is None else env
    for c in (wanted, env.get("FIELDKIT_LANG"), env.get("FK_LANG"), _setting(), _computer()):
        if short(c):
            return short(c)
    return "en"


def _setting():
    try:
        from fieldkit.core import settings
        return (settings.local_settings() or {}).get("language")
    except (OSError, ValueError):
        return ""


def _computer():
    from fieldkit.desk import finder
    return finder.language()
