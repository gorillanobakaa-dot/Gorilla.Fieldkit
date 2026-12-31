"""2026-12-30: every keeper round worked out the same answers from the same files again. An answer is kept on disk until
one of its files changes (lifecycle/filekept.py), and a time stamp is read from its fixed places (core/stamp.py)."""
import json
import os
import time

import pytest

from fieldkit.core import stamp
from fieldkit.lifecycle import filekept, slotfill

OLD = time.time_ns() - 3600 * 10 ** 9


def _write(f, text, at=OLD):
    f.write_bytes(text.encode())
    os.utime(f, ns=(at, at))


@pytest.fixture
def asked(tmp_path, monkeypatch):
    monkeypatch.setattr(filekept, "path", lambda: tmp_path / "keeper" / "file-answers.json")
    calls = []

    def ask(files, say="yes"):
        with slotfill.one_round():
            return filekept.ask("q", files, lambda: calls.append(1) or say)
    ask.calls = calls
    return ask


def test_the_next_round_does_not_work_it_out_again(tmp_path, asked):
    a = tmp_path / "a.txt"
    _write(a, "one")
    assert [asked([a]) for _ in range(3)] == ["yes"] * 3 and len(asked.calls) == 1


def test_a_changed_new_or_missing_file_asks_again(tmp_path, asked):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    _write(a, "one")
    asked([a, b])
    _write(a, "two", OLD + 10 ** 9)                       # same size, another time
    asked([a, b])
    assert len(asked.calls) == 2
    _write(b, "new")
    asked([a, b])
    assert len(asked.calls) == 3
    b.unlink()
    asked([a, b])
    assert len(asked.calls) == 4


def test_a_file_written_just_now_and_a_failed_answer_are_not_kept(tmp_path, asked):
    a = tmp_path / "a.txt"
    _write(a, "one", time.time_ns())
    asked([a]), asked([a])
    assert len(asked.calls) == 2, "it can change again with the same size and time"
    _write(a, "one")
    asked([a], None), asked([a], None)
    assert len(asked.calls) == 4, "not known is never kept"


def test_outside_a_round_every_question_is_asked(tmp_path, asked):
    a = tmp_path / "a.txt"
    _write(a, "one")
    asked([a])
    assert filekept.ask("q", [a], lambda: "live") == "live"


def test_a_damaged_file_of_answers_is_no_answer(tmp_path, asked):
    a = tmp_path / "a.txt"
    _write(a, "one")
    asked([a])
    for text in ("{", "[]", json.dumps({"q": "x"})):
        filekept.path().write_text(text, encoding="utf-8")
        assert asked([a]) == "yes"


def test_the_cookbook_check_sees_each_file_it_reads(tmp_path, asked, monkeypatch):
    from fieldkit.cookbook import audit
    ran = []
    monkeypatch.setattr(audit, "audit", lambda root, rules=None: ran.append(1) or {"problems": [], "gaps": [], "steps": 1})
    monkeypatch.setattr(filekept, "SETTLED_NS", -10 ** 18)          # a fresh checkout: every file was written just now
    book = tmp_path / "projects" / "x" / "cookbook.yaml"
    book.parent.mkdir(parents=True)
    _write(book, "a: 1")
    guard = tmp_path / "hooks" / "pre-commit"                       # named in enforcement.yaml
    guard.parent.mkdir()
    _write(guard, "privacy")

    def look(rules):
        with slotfill.one_round():
            audit.kept(rules, tmp_path)
        return len(ran)
    assert look({"a": 1}) == look({"a": 1}) == 1
    assert look({"a": 2}) == 2, "a changed rule table"
    _write(book, "a: 2", OLD + 10 ** 9)
    assert look({"a": 2}) == 3, "a changed cookbook"
    _write(guard, "nothing", OLD + 10 ** 9)
    assert look({"a": 2}) == 4, "a guard that lost its words"


@pytest.mark.parametrize("text", ["2026-12-30 23:19:07", "2028-02-29 00:00:00", "2026-01-31 12:00:59", "2026-1-3 4:05:06"])
def test_a_stamp_reads_as_before(text):
    assert stamp.seconds(text) == time.mktime(time.strptime(text, stamp.FORMAT))


@pytest.mark.parametrize("text", ["2026-13-01 00:00:00", "2026-02-30 00:00:00", "2026-12-01 24:00:00", "2026-12-01 10:60:00",
                                  "2026-12-30T23:19:07", "2026-00-10 10:00:00", "", "soon", "2026-12-01 10:00:+1"])
def test_a_wrong_stamp_is_refused_as_before(text):
    with pytest.raises(ValueError):
        stamp.seconds(text)


def test_the_usual_stamp_does_not_read_the_format(monkeypatch):
    def slow(*_a):
        raise AssertionError("strptime was asked")
    monkeypatch.setattr(stamp.time, "strptime", slow)
    assert stamp.seconds("2026-12-28 23:19:07") > 0
