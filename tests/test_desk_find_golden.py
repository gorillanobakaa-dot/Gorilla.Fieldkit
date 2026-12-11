"""/find works in every language it offers (owner, 2026-12-09): the golden queries of fieldkit/desk/find_golden.yaml put
the right tool first, every language explains every tool it names, and the list of known misses only shrinks."""
from fieldkit.desk import finder, findlist

# Misses measured 2026-12-09 were 8, all fixed by the tie-break on the screen name (rust/fieldkit-find/src/lib.rs
# on_screen) and the file search labels. A miss that cannot be fixed at once is written here with its reason.
KNOWN_MISSES: set = set()


def test_golden_queries_find_the_right_tool_in_every_language():
    assert finder.find_binary() is not None, "the search program is missing: python -m fieldkit emerge run fieldkit-find"
    missed = {(code, query) for code, rows in finder.golden().items() for query, _, _ in rows}
    assert not missed - KNOWN_MISSES, f"new misses: {sorted(missed - KNOWN_MISSES)}"


def test_every_offered_language_has_golden_queries():
    golden = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "find_golden.yaml")
    assert set(findlist.languages()) | {"en"} == set(golden)


def test_every_language_explains_every_tool_and_names_every_goal():
    said = findlist.languages()
    does = set().union(*(set(doc.get("does") or {}) for doc in said.values()))
    goals = set().union(*(set(doc.get("goals") or {}) for doc in said.values()))
    gaps = {code: sorted((does - set(doc.get("does") or {})) | (goals - set(doc.get("goals") or {})))
            for code, doc in said.items()}
    assert not {code: gap for code, gap in gaps.items() if gap}


def test_golden_words_keep_real_words_and_send_how_questions_to_browse():
    """G3.3 and G8.4: "archive gate sitrep shown in chat" is never "did you mean ... shown in what", and the owner's two
    sentences ("vreau sa vad cum functioneaza", "cum se foloseste") are answered with what Find can do."""
    assert finder.find_binary() is not None, "the search program is missing: python -m fieldkit emerge run fieldkit-find"
    assert finder.golden_words() == []


def test_golden_words_fail_on_a_correction_or_a_missed_how(monkeypatch):
    golden = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "find_golden_words.yaml")
    assert golden["asks-how"]["ro"][:2] == ["vreau sa vad cum functioneaza", "cum se foloseste"]
    assert "archive gate sitrep shown in chat" in golden["never-corrected"]["en"]
    monkeypatch.setattr(finder, "find_binary", lambda: finder.Path("fieldkit-find"))
    monkeypatch.setattr(finder, "compact", lambda exe, asked: [{"status": "suggestion"} for _ in asked])
    missed = finder.golden_words()
    assert {group for group, *_ in missed} == {"asks-how", "never-corrected"}
    assert len(missed) == sum(len(q) for spoken in golden.values() for q in spoken.values())


def test_the_words_the_search_carries_are_sound():
    import yaml
    words = yaml.safe_load((findlist.ROOT / "rust" / "fieldkit-find" / "words.yaml").read_text(encoding="utf-8"))
    assert 0 < words["floor"] < 1 and 0 < words["transposition"] <= 1
    assert set(words["little"]) == set(words["known"]) == set(words["intent"]) == {"en", "ro"}
    split = {name: {code: set(str(text).split()) for code, text in words[name].items()} for name in ("little", "known")}
    little = set().union(*split["little"].values())
    known = set().union(*split["known"].values())
    assert not little & known, sorted(little & known)
    pairs = [pair.split("=") for text in words["intent"].values() for pair in str(text).split()]
    assert all(len(pair) == 2 and pair[1] not in little and pair[0] not in known for pair in pairs), pairs
    assert {"chat", "shown"} <= known and {"what", "vreau"} <= little
    assert all(word == word.lower() and word.isalpha() and word.isascii() for word in little | known), "words as typed, no marks"
