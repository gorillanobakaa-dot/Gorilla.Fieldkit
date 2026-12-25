# Version: 1.0.0 · updated 26-12-22
"""The language a person reads on a Fieldkit page or screen: one list and one choice, for every tool (G17.50).

Owner, 2026-12-22: English, Spanish, Italian, Portuguese and Romanian; no dialects and no small languages. English
unless a person chose another one; a page asks once and keeps the answer."""
from fieldkit import asking
import os

LANGUAGES = ("en", "es", "it", "pt", "ro")
NAMES = {"en": "English", "es": "Español", "it": "Italiano", "pt": "Português", "ro": "Română"}


def short(code):
    """pt_BR, es-MX and ro_RO.UTF-8 are pt, es and ro; "" for a language Fieldkit does not write."""
    c = str(code or "").strip().lower().replace("-", "_").split(".")[0].split("_")[0]
    return c if c in LANGUAGES else ""


def chosen(wanted=None, env=None):
    """The language somebody chose, or "": `wanted` (a page's own setting), FIELDKIT_LANG, FK_LANG (its old name),
    fieldkit.local.json "language", the answer kept by `ask`, the choice made on the Find screen."""
    env = os.environ if env is None else env
    for c in (wanted, env.get("FIELDKIT_LANG"), env.get("FK_LANG"), _setting(), _read(saved()), _read(_home() / "find-language")):
        if short(c):
            return short(c)
    return ""


def pick(wanted=None, env=None):
    """The chosen language, else English. The computer's own language never decides (owner, 2026-12-22)."""
    return chosen(wanted, env) or "en"


def screen(wanted=None):
    """The language of a screen a person reads: the chosen one at a terminal, English in a pipe, a job or a log."""
    import sys
    if short(os.environ.get("FIELDKIT_SCREEN_LANG")):   # `fk NAME` at a terminal captures a child: it hands the language down
        return short(os.environ["FIELDKIT_SCREEN_LANG"])
    return pick(wanted) if sys.stdout.isatty() else "en"


_TABLES = {}


def words(table):
    """The parsed words table, read once per process: kept by path, file time and size (at most 16 tables)."""
    import yaml
    from pathlib import Path

    from .settings import load_yaml
    p = Path(table)
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if key not in _TABLES:
            if len(_TABLES) >= 16:
                _TABLES.clear()
            _TABLES[key] = load_yaml(p.read_text(encoding="utf-8")) or {}
        return _TABLES[key]
    except (OSError, ValueError, yaml.YAMLError):
        return {}


def say(table, key, lang=None, **blanks):
    """One word of a screen. `table` is the path of the words table next to the calling module.
    English where the language or the word is missing."""
    d = words(table)
    text = (d.get(lang or screen()) or {}).get(key) or (d.get("en") or {}).get(key) or key
    return text.format(**blanks) if blanks else text


def tell(table, key, english, lang, /, **blanks):
    """One sentence whose English stays in the code: English (a journal, --json, a pipe) never opens the table.
    tests/test_uilang_tables.py holds every `english` equal to the table's `en`."""
    if lang == "en":
        return english.format(**blanks) if blanks else english
    return say(table, key, lang, **blanks)


def saved():
    return _home() / "language"


def save(code):
    p = saved()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(short(code) + "\n", encoding="utf-8")
    return p


def ask(read=asking.read, say=print):
    """One question, once per computer, answered by a person and kept. Enter is English. No model takes part."""
    say("Which language would you like to read?")
    say("")
    for n, code in enumerate(LANGUAGES, 1):
        say(f"  {n}  {NAMES[code]}" + ("   (just press Enter)" if code == "en" else ""))
    say("")
    while True:
        try:
            said = read("Number: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "en"                              # nothing chosen, nothing kept: the question comes back next time
        code = "en" if not said else LANGUAGES[int(said) - 1] if said in ("1", "2", "3", "4", "5") else short(said)
        if code:
            save(code)
            return code
        say("Type a number from 1 to 5, or just press Enter for English.")


def _home():
    from fieldkit.desk import finder
    return finder.home()


def _read(path):
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def _setting():
    try:
        from fieldkit.core import settings
        return (settings.local_settings() or {}).get("language")
    except (OSError, ValueError):
        return ""
