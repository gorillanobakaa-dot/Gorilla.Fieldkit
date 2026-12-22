"""G17.50: `fk sitrep` reads in the chosen language; no choice gives English; every phrase exists in all five."""
import argparse
import yaml
from pathlib import Path
from fieldkit import cli
from fieldkit.core import uilang


def _lang(monkeypatch, env, given=None):
    seen = {}
    monkeypatch.setattr(uilang, "chosen", lambda wanted=None, env_=None: env)
    import fieldkit.sitrep as s
    monkeypatch.setattr(s, "doctor", lambda: (_ for _ in ()).throw(RuntimeError))
    a = argparse.Namespace(action="doctor", lang=given, json=False)
    try:
        cli.cmd_sitrep(a)
    except RuntimeError:
        pass
    return a.lang


def test_chosen_language_is_the_default(monkeypatch):
    assert _lang(monkeypatch, "ro") == "ro"


def test_no_choice_is_english(monkeypatch):
    assert _lang(monkeypatch, "") == "en"


def test_a_language_outside_the_five_is_english(monkeypatch):
    assert _lang(monkeypatch, "", "de") == "en"


def test_every_phrase_exists_in_the_five():
    d = yaml.safe_load(Path("fieldkit/sitrep/gather_phrases.yaml").read_text(encoding="utf-8"))
    for lang in uilang.LANGUAGES:
        assert set(d[lang]) == set(d["en"]), lang
