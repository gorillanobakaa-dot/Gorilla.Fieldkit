"""G17.50: the summary lines of `fk peers unread` read in the chosen language; numbers and ids stay; English by default."""
from pathlib import Path

import pytest
import yaml

from fieldkit.core import uilang
from fieldkit.peers import unread_ledger as ul

WORDS = yaml.safe_load((Path(ul.__file__).with_name("unread_words.yaml")).read_text(encoding="utf-8"))


def test_english_lines_unchanged(monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", "en")
    assert ul._w("all_read") == "UNREAD 0: every note was acked or answered"
    assert ul._w("open_late", n=2, late=1) == "UNREAD 2 open, 1 past the Zero deadline"


@pytest.mark.parametrize("lang", uilang.LANGUAGES[1:])
def test_every_line_is_in_the_language(lang, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", lang)
    assert set(WORDS[lang]) == set(WORDS["en"])
    for key in WORDS["en"]:
        out = ul._w(key, n=7, late=3, zero=4, owner=5, ids="M-1", old=6, days=7, gone=2, age=8)
        assert out != WORDS["en"][key].format(n=7, late=3, zero=4, owner=5, ids="M-1", old=6, days=7, gone=2, age=8)
    assert "7" in ul._w("unread_n", n=7)


def test_main_sync_line_follows_the_language(monkeypatch):
    monkeypatch.setattr(ul, "sync", lambda *a, **k: [1, 2])
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    got = []
    assert ul.main(["sync"], out=got.append) == 0
    assert got == ["2 notă(e) necitită(e)"]
