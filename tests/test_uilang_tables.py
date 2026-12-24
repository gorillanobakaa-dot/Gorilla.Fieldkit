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


def test_every_screen_a_person_reads_has_a_table_its_code_reads(tmp_path):
    assert t.screens() == {}
    assert {"fk", "next", "master", "progress", "review", "sitrep", "hog", "update", "doctor", "undo", "install"} <= set(
        t._yaml(t.LIST)["screens"])
    (tmp_path / "a.py").write_text("x = 'a_words.yaml'\n", encoding="utf-8")
    (tmp_path / "a_words.yaml").write_text("en: {}\n", encoding="utf-8")
    assert "empty" in t.screens(tmp_path, {"tables": []})["(list)"] and "empty" in t.screens(tmp_path, {"screens": {}})["(list)"]
    row = {"table": "a_words.yaml", "code": "a.py"}
    assert t.screens(tmp_path, {"tables": ["a_words.yaml"], "screens": {"s": row}}) == {}
    assert "no table" in t.screens(tmp_path, {"screens": {"s": {**row, "table": "b_words.yaml"}}})["s"]
    assert "not in `tables`" in t.screens(tmp_path, {"tables": [], "screens": {"s": row}})["s"]
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert "never reads" in t.screens(tmp_path, {"tables": ["a_words.yaml"], "screens": {"s": row}})["s"]


def test_a_screen_speaks_the_chosen_language_and_falls_back_to_english():
    from fieldkit.core import doctor, next as nxt
    d = {"kind": "BLOCKED", "why": "w", "choices": ["a"]}
    assert nxt.lines(d, "ro")[0].startswith("BLOCAT") and nxt.lines(d, "en")[0].startswith("BLOCKED")
    assert nxt.lines(d, "xx")[0].startswith("BLOCKED")
    r = {"family": "debian", "pipeline": "", "rows": [{"ok": True, "kind": "k", "name": "n", "detail": "d"}],
         "install": [], "ok": True, "next": "x"}
    assert doctor.lines(r, "pt")[-2] == "PRONTO" and doctor.lines(r, "en")[-2] == "READY"


def test_a_pipe_gets_english_whatever_was_chosen(monkeypatch):
    from fieldkit.core import uilang
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    assert uilang.screen() == "en"          # the test's stdout is no terminal


def test_progress_review_and_the_captured_screen_speak_the_chosen_language(monkeypatch):
    from fieldkit import plan_progress as pp, review
    c = {"total": 5, "done": 2, "open": 3, "dropped": 0, "added": 1, "done_added": 0, "done_original": 2, "removed": 0}
    r = {"plan": "p", "started": "d", "started_rows": 4, "started_done": 1, "now": c, "commit": "abc", "table": [], "stages": [],
         "window": {"per_day": -1.5, "hours": 24, "added": 1, "done": 2}}
    assert pp.render(r, None, "ro")[0].startswith("PROGRES:") and pp.render(r, None, "en")[0].startswith("PROGRESS:")
    assert pp.next_line({"stages": [], "window": r["window"]}, "es") == "NEXT: no queda nada en este plan"
    monkeypatch.setenv("FIELDKIT_SCREEN_LANG", "ro")        # what `fk master` hands its captured child
    assert review._w("kept") == "Rămâne în așteptare."
    monkeypatch.delenv("FIELDKIT_SCREEN_LANG")
    assert review._w("kept") == "Kept waiting."


def test_sitrep_next_line_holds_the_real_path():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "fieldkit" / "cli.py").read_text(encoding="utf-8")
    assert 'f"\\nNEXT: fill it in, then python -m fieldkit sitrep check {a.out}"' in src
