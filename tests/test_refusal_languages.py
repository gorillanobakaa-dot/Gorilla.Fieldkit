"""G17.50: the tool router's refusals read in the chosen language; commands and the route id stay; unknown gives English."""
from pathlib import Path

import pytest
import yaml

from fieldkit.autopilot import say
from fieldkit.core import uilang

R = {"route": "git-push-by-hand", "use": "x", "example": "e"}
CMD = "git " + "push"


def test_every_route_sentence_is_in_the_table():
    d = yaml.safe_load(Path(say.__file__).with_name("refusal_words.yaml").read_text(encoding="utf-8"))
    for route, what in say.WHAT.items():
        assert d["en"]["w_" + route] == what
    for route, do in say.DO.items():
        assert d["en"]["d_" + route] == do


@pytest.mark.parametrize("lang", uilang.LANGUAGES[1:])
def test_refusal_is_in_the_language(lang, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", "en")
    en = say.line(R, CMD)
    monkeypatch.setenv("FIELDKIT_LANG", lang)
    out = say.line(R, CMD)
    assert out != en and "refused" not in out and "Copy this" not in out
    assert out.startswith("TOOL ROUTER:") and "(git-push-by-hand)" in out and "fieldkit ship push" in out


def test_unknown_language_is_english(monkeypatch):
    monkeypatch.setenv("FIELDKIT_LANG", "en")
    en = say.line(R, CMD)
    monkeypatch.setenv("FIELDKIT_LANG", "de")
    assert say.line(R, CMD) == en
