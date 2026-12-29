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
