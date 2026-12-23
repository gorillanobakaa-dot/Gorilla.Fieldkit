"""G17.50: the summary lines of `fk peers ear` read in the chosen language; the fix command stays; English by default."""
import pytest

from fieldkit.core import uilang
from fieldkit.peers import ear_keep


def test_english_lines_unchanged(monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", "en")
    assert ear_keep._w("ok") == "EAR OK: every note on this computer is taken in and escalated"
    assert ear_keep._w("down", fix="X").endswith("FIX: X")


@pytest.mark.parametrize("lang", uilang.LANGUAGES[1:])
def test_lines_follow_the_language(lang, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", lang)
    assert ear_keep._w("ok") != "EAR OK: every note on this computer is taken in and escalated"
    assert "fk-cmd" in ear_keep._w("down", fix="fk-cmd")
    assert "EAR DOWN" not in ear_keep._w("down", fix="fk-cmd")
