"""G17.50: a words table lacking a language, a word, or a {blank}, or adding a language outside the five, fails."""
from fieldkit.core import uilang, uilang_tables as t

GOOD = {c: {"hi": "x {name}", "bye": "y"} for c in uilang.LANGUAGES}


def test_every_listed_table_is_complete():
    assert t.check() == {}


def test_a_complete_table_passes():
    assert t.problems(GOOD) == []


def test_a_missing_language_a_missing_word_other_blanks_and_a_sixth_language_fail():
    assert any("whole language" in p for p in t.problems({k: v for k, v in GOOD.items() if k != "pt"}))
    assert any("no word for bye" in p for p in t.problems({**GOOD, "ro": {"hi": "x {name}"}}))
    assert any("other blanks" in p for p in t.problems({**GOOD, "it": {"hi": "x {nome}", "bye": "y"}}))
    assert any("outside the five" in p for p in t.problems({**GOOD, "de": GOOD["en"]}))
    assert any("not in English" in p for p in t.problems({**GOOD, "es": {**GOOD["es"], "extra": "z"}}))


def test_the_baseline_may_only_shrink_and_every_table_is_listed(tmp_path):
    words = tmp_path / "fieldkit" / "a" / "words.yaml"
    words.parent.mkdir(parents=True)
    words.write_text("en: {hi: x}\n", encoding="utf-8")
    assert "not in uilang_tables" in t.check(tmp_path, {})["fieldkit/a/words.yaml"][0]
    assert t.check(tmp_path, {"baseline": ["fieldkit/a/words.yaml"]}) == {}
    words.write_text("\n".join(f"{c}: {{hi: x}}" for c in uilang.LANGUAGES), encoding="utf-8")
    assert "take it out" in t.check(tmp_path, {"baseline": ["fieldkit/a/words.yaml"]})["fieldkit/a/words.yaml"][0]


def test_find_offers_only_the_five():
    from fieldkit.desk import findlist
    rows = findlist.export()
    assert {k.split(":")[1] for k in rows if k.startswith("lang:")} <= set(uilang.LANGUAGES)
    assert "lang:ro" in rows and "lang:de" not in rows
