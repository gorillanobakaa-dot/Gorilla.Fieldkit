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


def test_what_is_read_beside_the_files_counts_and_its_order_does_not(tmp_path, asked):
    _write(tmp_path / "a.txt", "one")

    def ask(beside):
        with slotfill.one_round():
            filekept.ask("q", [tmp_path / "a.txt"], lambda: asked.calls.append(1) or "yes", beside=beside)
        return len(asked.calls)
    assert [ask({7, 8}), ask([8, 7]), ask({7, 8, 9}), ask({7, 8, 9})] == [1, 1, 2, 2]


def test_two_records_are_compared_again_only_after_a_merge(tmp_path, asked, monkeypatch):
    """The kept list of pull requests is written in every round: its file is new, the merges in it are the same."""
    from fieldkit.lifecycle import keeper, prmirror, tasks
    from fieldkit.method import notice
    from fieldkit.zero import anchor
    (tmp_path / "ledger.json").write_text("{}")
    _write(tmp_path / "ledger.json", "{}")
    monkeypatch.setattr(anchor, "folder", lambda: tmp_path)
    monkeypatch.setattr(tasks, "ledger_files", lambda: [])
    monkeypatch.setattr(notice, "rows_of", lambda root: {})
    monkeypatch.setattr(keeper, "_notice_findings", lambda rows, merged: asked.calls.append(sorted(merged)) or [])
    for f in (keeper, notice, anchor):                    # the code itself was written long ago
        _write(tmp_path / f"{f.__name__}.py", "")
        monkeypatch.setattr(f, "__file__", str(tmp_path / f"{f.__name__}.py"))
    monkeypatch.setattr(prmirror, "path", lambda: tmp_path / "pr-lines.json")
    line = "\n{}\t{}\th\tb\t2026-12-28T10:00:00Z\tmain\t0"
    for n, state in ((8, "OPEN"), (9, "OPEN"), (9, "MERGED")):
        prmirror.path().write_text(json.dumps({"o/r": {"lines": line.format(7, "MERGED") + line.format(n, state), "whole": True}}))
        with slotfill.one_round():
            keeper._notice_kept(tmp_path, "o/r")
    assert asked.calls == [[7], [7, 9]]


def test_a_brief_is_found_by_its_file_name_and_only_likely_paths_are_taken_apart(monkeypatch):
    led = {i: {"id": i, "brief": b} for i, b in enumerate(["C:/x/a.md", "C:/a.md/b.md", "C:/x/aa.md", None, "a.md", *["C:/x/c.md"] * 50])}
    seen = []
    real = slotfill.Path
    monkeypatch.setattr(slotfill, "Path", lambda s: seen.append(s) or real(s))
    assert [t["id"] for t in slotfill.ran_from(led, "a.md")] == [0, 4] and len(seen) == 4


def test_opus_is_asked_about_only_when_a_row_is_about_to_start():
    class P:
        asked = 0

        def opus_allowed(self):
            self.asked += 1
            return True
    p = P()
    assert slotfill._opus_for(p, []) is False and p.asked == 0
    assert slotfill._opus_for(p, [{"row": "G1.1"}]) is True and p.asked == 1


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
