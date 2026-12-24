"""One sentence of a `fieldkit firefox` screen in the person's language (G17.50). English is the literal and reads no table;
a pipe, a job or --json is always English (uilang.screen)."""
from pathlib import Path

TABLE = Path(__file__).with_name("firefox_words.yaml")


def say(key, en, **kw):
    from ..core import uilang
    lang = uilang.screen()
    return en.format(**kw) if lang == "en" else uilang.say(TABLE, key, lang, **kw)
