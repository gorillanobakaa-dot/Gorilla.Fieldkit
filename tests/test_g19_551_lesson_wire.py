from fieldkit.method import lessonwire


def _root(tmp_path, books):
    for name, text in books.items():
        d = tmp_path / "projects" / name
        d.mkdir(parents=True)
        (d / "cookbook.yaml").write_text(text, encoding="utf-8")
    return tmp_path


def test_a_lesson_recorded_in_one_harness_shows_in_another(tmp_path):
    root = _root(tmp_path, {"fieldkit": "x: a.lesson", "gorilla-web": "x: nothing", "firefox": "x: nothing"})
    entries = [{"id": "a.lesson", "every_project": ["fieldkit", "web"]}, {"id": "b.lesson", "every_project": ["all"]}]
    tab = lessonwire.table(entries, root)
    assert tab["fieldkit"] == {"taken": ["a.lesson"], "not_taken": ["b.lesson"]}
    assert tab["gorilla-web"]["not_taken"] == ["a.lesson", "b.lesson"]       # alias web -> gorilla-web
    assert tab["firefox"] == {"taken": [], "not_taken": ["b.lesson"]}         # `all` reaches every harness
    assert "gorilla-web: 0 taken, 2 not taken" in "\n".join(lessonwire.lines(tab))


def test_g19_560_a_lesson_of_one_project_is_offered_as_a_check_in_a_second(tmp_path):
    root = _root(tmp_path, {"fieldkit": "x: a.lesson", "firefox": "x: nothing"})
    entries = [{"id": "a.lesson", "every_project": ["all"], "what_happened": "main\n went red"}]
    got = lessonwire.offers(entries, root)
    assert got["fieldkit"] == []                          # taken: nothing to offer
    assert [o["id"] for o in got["firefox"]] == ["a.lesson"]   # the case is there: offered to the second project
    assert got["firefox"][0]["check"] == "main went red" and "firefox/cookbook.yaml" in got["firefox"][0]["why"]


def test_a_lesson_whose_test_and_proof_stand_in_the_tree_is_taken_at_home_only(tmp_path):
    """2026-12-30: the count said 0 of 69 lessons taken by Fieldkit although most had a running test; it read words only."""
    root = _root(tmp_path, {"fieldkit": "x: nothing", "firefox": "x: nothing"})
    (root / "tests").mkdir()
    for f in ("test_a.py", "a_mutations.yaml"):
        (root / "tests" / f).write_text("", encoding="utf-8")
    both = {"ci_test": "tests/test_a.py::test_x", "mutation": "tests/a_mutations.yaml"}
    entries = [{"id": "has.both", "every_project": ["all"], "barriers": both},
               {"id": "no.proof", "every_project": ["fieldkit"], "barriers": {**both, "mutation": "pending: a job builds it"}},
               {"id": "no.test", "every_project": ["fieldkit"], "barriers": {**both, "ci_test": "open"}},
               {"id": "test.gone", "every_project": ["fieldkit"], "barriers": {**both, "ci_test": "tests/test_a.py and tests/test_b.py"}}]
    tab = lessonwire.table(entries, root)
    assert tab["fieldkit"] == {"taken": ["has.both"], "not_taken": ["no.proof", "no.test", "test.gone"]}
    assert tab["firefox"]["not_taken"] == ["has.both"]
