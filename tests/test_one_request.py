"""One request opens one request, and a key pressed twice answers once (owner, 2026-12-24). Fixture stores only.

The command given for request 679 opened the whole list. `A A` stays a yes to all there, and only there."""
import contextlib
import datetime
import io

import pytest

from inbox_labels import LABELS

from fieldkit import ideas, inbox_index, review
from fieldkit.autopilot import inbox

from test_review import RAN, _ask, env  # noqa: F401

CMD = "fieldkit ship gh-release v1"


@pytest.fixture
def three(env):  # noqa: F811
    """Two inbox requests and one parked idea, all of today."""
    inbox.add("First", "why", CMD, kind="hardline", explain=LABELS)
    inbox.add("Second", "why", CMD, kind="hardline", explain=LABELS)
    ideas.add("An idea", "does a thing", root=env)
    return env


def _open(root):
    return sorted(i["n"] for i in inbox.items("open")), [i["id"] for i in ideas.listing("parked", root)]


def _screen(monkeypatch, keys):
    """The real run(), with fake keys and no terminal."""
    it, out = iter(keys), io.StringIO()

    class Keys:
        settled = 0

        def __call__(self):
            return next(it)

        def settle(self):
            Keys.settled += 1

    monkeypatch.setattr(inbox_index, "Keyboard", Keys)
    monkeypatch.setattr(inbox_index, "screen", lambda _out: contextlib.nullcontext())
    monkeypatch.setattr(inbox_index, "usable", lambda *_: True)
    monkeypatch.setattr(inbox_index.sys, "__stdout__", out)
    monkeypatch.setattr(review, "can_ask", lambda: True)
    return Keys, it, out


@pytest.mark.parametrize("taps", [["a"], ["A"], ["a", "a"], ["A", "A"]])
@pytest.mark.parametrize("door", [lambda r: review.one("1", r, say=lambda *_: None),
                                  lambda r: review.answer_inbox(1, r, say=lambda *_: None, text=["x"])])
def test_a_pressed_twice_answers_the_one_request_and_the_screen_closes(three, monkeypatch, door, taps):
    keys, left, out = _screen(monkeypatch, [*taps, "enter", "a", "A"])
    idea = _open(three)[1]
    door(three)
    assert _open(three) == ([2], idea) and RAN.calls == [CMD]
    assert "Second" not in out.getvalue() and "An idea" not in out.getvalue()
    assert keys.settled and list(left) == ["a", "A"], "it closed after its own answer and read no further key"


def test_an_idea_opens_alone_too_and_q_changes_nothing(three, monkeypatch):
    before = _open(three)
    _screen(monkeypatch, ["q"])
    review.one(before[1][0], three, say=lambda *_: None)
    assert _open(three) == before


def test_a_request_that_does_not_exist_opens_nothing(three):
    with pytest.raises(review.Refused):
        review.one("999", three)


def test_without_a_drawing_terminal_the_one_request_is_asked_alone(three, monkeypatch):
    monkeypatch.setattr(inbox_index, "usable", lambda *_: False)
    said = []
    review.one("#2", three, ask=_ask("aa"), say=said.append)
    assert _open(three)[0] == [1] and "First" not in "\n".join(said)


def test_the_command_line_takes_the_number(three, monkeypatch):
    got = []
    monkeypatch.setattr(review, "one", got.append)
    monkeypatch.setattr(review, "review", lambda: got.append("the whole list"))
    assert review.main(["679"]) == 0 and got == ["679"]


@pytest.mark.parametrize("key", ["a", "aa", "A", "AA"])
def test_on_the_plain_main_list_a_or_aa_is_a_yes_to_all(three, monkeypatch, key):
    monkeypatch.setattr(inbox_index, "usable", lambda *_: False)
    review.review(three, ask=_ask(key), say=lambda *_: None)
    assert _open(three) == ([], [])


def test_on_the_main_screen_a_fast_double_tap_is_a_yes_to_all(three, monkeypatch):
    """The second tap is already typed when the question is drawn: it must be read, not dropped."""
    keys, _, _ = _screen(monkeypatch, ["A", "A", "q", "q"])
    seen = []
    real = inbox_index.Index.says_yes
    monkeypatch.setattr(inbox_index.Index, "says_yes", lambda self, lines: seen.append(keys.settled) or real(self, lines))
    review.review(three, say=lambda *_: None)
    assert _open(three) == ([], []) and seen == [0]


def _days_ago(n):
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


def test_only_a_new_request_is_part_of_a_yes_to_all():
    assert review.aside({"added": _days_ago(0) + " 10:00:00"}) == "" == review.aside({"date": _days_ago(7)})
    assert "8" in review.aside({"added": _days_ago(8)})
    assert review.aside({"date": _days_ago(0)}, built="ALREADY BUILT in PR 5")
    assert review.aside({"date": _days_ago(0)}, built="ALREADY IN THE PLAN as row P1")
    assert "17" in review.aside({"date": _days_ago(0)}, partly=["17"]) and review.aside({})


@pytest.mark.parametrize("full", [True, False])
def test_an_old_request_is_left_out_and_named(three, monkeypatch, full):
    path = next(inbox.INBOX.glob("0001-*.json"))
    text = path.read_text(encoding="utf-8")
    import json
    path.write_text(json.dumps(dict(json.loads(text), added=_days_ago(30) + " 10:00:00")), encoding="utf-8")
    said = []
    if full:
        _, _, out = _screen(monkeypatch, ["A", "A", "q", "q"])
        review.review(three, say=said.append)
        shown = out.getvalue()
        assert "LEFT OUT" in shown and "[old: 30 days]" in shown
    else:
        monkeypatch.setattr(inbox_index, "usable", lambda *_: False)
        review.review(three, ask=_ask("a"), say=said.append)
        assert "fk review 1" in "\n".join(said)
    assert _open(three) == ([1], [])


def test_when_everything_is_old_a_yes_to_all_asks_nothing(three, monkeypatch):
    monkeypatch.setattr(review, "FRESH_DAYS", -1)
    before = _open(three)
    _screen(monkeypatch, ["A", "q"])
    review.review(three, say=lambda *_: None)
    assert _open(three) == before


def test_the_reason_stands_on_the_request_itself(three, monkeypatch):
    monkeypatch.setattr(review, "FRESH_DAYS", -1)
    _, _, out = _screen(monkeypatch, ["q"])
    review.one("1", three, say=lambda *_: None)
    assert "CHECK FIRST: old: 0 days" in out.getvalue()


def test_a_second_tap_just_after_the_first_is_dropped(monkeypatch):
    """The keyboard is read empty until it has been quiet for a double click's time."""
    late, dropped, waited = [True, True, False], [], []
    kb = inbox_index.Keyboard(size=lambda: (80, 24), ready=lambda t: waited.append(t) or late.pop(0), read=list)
    monkeypatch.setattr(kb, "flush", lambda: dropped.append(1))
    kb.settle()
    assert len(dropped) == 3 and not late and set(waited) == {inbox_index.Keyboard.QUIET}


def test_the_answer_of_one_request_stays_on_screen_until_a_key(three, monkeypatch):
    """Owner 2026-12-26: after `a` the screen was gone at once, and the next `a` went to the shell."""
    inbox.add("No command", "why", kind="hardline", explain=LABELS)
    keys, left, out = _screen(monkeypatch, ["a", "x", "enter", "a"])
    review.one("3", three, say=lambda *_: None)
    shown = out.getvalue()
    assert "YOUR ANSWER IS RECORDED" in shown and "Enter or q = leave" in shown
    assert "[ x ] does nothing here" in shown and list(left) == ["a"], "it waited for Enter and read no further key"


@pytest.mark.parametrize("screen", [True, False])
def test_a_printed_page_says_on_a_screen_that_it_ended(monkeypatch, screen):
    """Owner, 2026-12-26: the page of an approved request ended, its key line still said `q leave`, and the next key
    went to the command line. On a screen the last line says so; in a pipe or a job nothing is added."""
    monkeypatch.setattr(review.sys.stdout, "isatty", lambda: screen, raising=False)
    said = []
    assert review._only_print(["PAGE"], [], said.append, one=True) == []
    assert said == (["PAGE", review._w("page_end")] if screen else ["PAGE"])
    assert "command line" in review._w("page_end")
    said.clear()
    assert review._only_print([], [], said.append) == [] and said == []
