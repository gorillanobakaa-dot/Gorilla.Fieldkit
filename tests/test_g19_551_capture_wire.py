"""G19.551 step 14: a lesson distilled from a capture is offered through the learning harness's own table."""
from pathlib import Path

from fieldkit.capture import switch
from fieldkit.method import lessonwire as lw

NOW = 1798545600.0


def harnesses(tmp_path, took=""):
    for n in ("fieldkit", "firefox", "gorilla-web"):
        d = tmp_path / "projects" / n
        d.mkdir(parents=True)
        (d / "cookbook.yaml").write_text(f"procedures: []\n# {took if n == 'firefox' else ''}\n", encoding="utf-8")
    return tmp_path


def test_a_captured_lesson_is_offered_to_its_project(tmp_path):
    f = tmp_path / "lessons.jsonl"
    e = lw.offer_captured("Never build Firefox without the clean folder", "firefox", path=f, now=NOW)
    assert e["id"].startswith("capture.never-build-firefox") and e["every_project"] == ["firefox"]
    root = harnesses(tmp_path)
    tab = lw.table(lw.captured_entries(f), root)
    assert tab["firefox"]["not_taken"] == [e["id"]] and not tab["gorilla-web"]["not_taken"]
    assert lw.offers(lw.captured_entries(f), root)["firefox"][0]["id"] == e["id"]


def test_the_harness_that_names_the_record_has_taken_it(tmp_path):
    f = tmp_path / "lessons.jsonl"
    e = lw.offer_captured("Check the signature first", "firefox", path=f, now=NOW)
    tab = lw.table(lw.captured_entries(f), harnesses(tmp_path, took=e["id"]))
    assert tab["firefox"]["taken"] == [e["id"]] and not tab["firefox"]["not_taken"]


def test_every_project_reaches_every_harness_and_a_lesson_is_kept_once(tmp_path):
    f = tmp_path / "lessons.jsonl"
    e = lw.offer_captured("Say the cost first", "firefox", every_project=True, path=f, now=NOW)
    lw.offer_captured("Say the cost first", "firefox", every_project=True, path=f, now=NOW)
    assert len(f.read_text(encoding="utf-8").splitlines()) == 1
    tab = lw.table(lw.captured_entries(f), harnesses(tmp_path))
    assert all(v["not_taken"] == [e["id"]] for v in tab.values())


def test_the_one_list_holds_the_mistake_records_and_the_captured_lessons(tmp_path):
    f = tmp_path / "lessons.jsonl"
    lw.offer_captured("A taught lesson", "firefox", path=f, now=NOW)
    ids = [x["id"] for x in lw.all_entries(f)]
    assert any(i.startswith("capture.a-taught-lesson") for i in ids) and len(ids) > 1


def test_capture_off_offers_only_a_distilled_lesson(tmp_path, monkeypatch):
    f = tmp_path / "lessons.jsonl"
    monkeypatch.setattr(lw, "captured_path", lambda: f)
    prev = {"lesson": "Keep the build log", "project": "firefox"}
    assert switch._offer_lesson({}, {"episodes": 0, "candidates": [], "adopted": []}, prev, False) == []
    assert not f.exists()
    d = {}
    lines = switch._offer_lesson(d, {"episodes": 2, "candidates": [], "adopted": []}, prev, False)
    assert "learning harness" in lines[0] and d["lesson_offer"]["every_project"] == ["firefox"]
    assert lw.captured_entries(f)[0]["what_happened"] == "Keep the build log"
