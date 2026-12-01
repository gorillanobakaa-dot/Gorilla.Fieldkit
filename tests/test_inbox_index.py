"""The full-screen `fk inbox` index (owner, 2026-12-01), driven by fake keys on Windows and Linux. Fixture stores only."""
import io
import json
import time

import pytest

from fieldkit import ideas, inbox_index, review
from fieldkit.autopilot import inbox

from test_review import PLAN, RAN, env  # noqa: F401

CMD = "fieldkit ship gh-release v1"


@pytest.fixture
def box(env):  # noqa: F811
    inbox.add("Oldest thing", "first", CMD, kind="hardline")
    inbox.add("Reboot the laptop", "it is stuck", "fieldkit sync", kind="hardline")
    inbox.add("Newest\x1b[2J thing", "third", kind="hardline")
    return env


def _index(root, keys=(), size=(80, 24)):
    out, it = io.StringIO(), iter(keys)
    ix = inbox_index.Index(lambda: next(it), out, root=root, size=lambda: size)
    return ix, out


def _states():
    return {i["n"]: (i["state"], i.get("approved")) for i in inbox.items(None)}


def _frame(out):
    return out.getvalue().split("\x1b[H")[-1]


def test_newest_first_with_the_keys_on_screen_and_item_text_cannot_draw(box):
    ix, out = _index(box, ["q"])
    ix.loop()
    shown = _frame(out)
    assert shown.index("Newest") < shown.index("Reboot") < shown.index("Oldest")
    assert "[at the laptop] Reboot" in shown and "a approve" in shown and "q quit" in shown
    assert "\x1b[2J" not in out.getvalue() and not RAN.calls


def test_enter_reads_one_item_and_q_returns_to_the_same_place(box):
    ix, out = _index(box, ["j", "down", "enter", "end", "q", "q"])
    ix.loop()
    text = out.getvalue()
    assert CMD in text and "IF YOU FORGET IT" in text and "press a" in text
    assert ix.sel == 2 and "> " in _frame(out) and set(_states().values()) == {("open", None)}


def test_a_long_list_scrolls_and_pages(env):  # noqa: F811
    for i in range(40):
        inbox.add(f"item number {i}", f"why {i}", f"fieldkit sync --apply {i}", kind="hardline")
    ix, out = _index(env, ["pgdn", "pgdn", "pgdn", "q"], size=(60, 12))
    ix.loop()
    assert ix.sel > 15 and ix.top > 0 and f"item number {39 - ix.sel}" in _frame(out)


def test_a_runs_the_command_and_stays_on_the_result(box):
    ix, out = _index(box, ["end", "a", "q", "q"])
    ix.loop()
    assert RAN.calls == [CMD] and _states()[1] == ("done", True)
    assert [e["raw"]["n"] for e in ix.items] == [3, 2]


def test_at_the_laptop_stays_open_until_d(box):
    ix, _ = _index(box, ["j", "a", "q", "q"])
    ix.loop()
    assert _states()[2] == ("open", True) and not RAN.calls
    ix, _ = _index(box, ["j", "d", "q"])
    ix.loop()
    assert _states()[2] == ("done", True) and not RAN.calls


def test_f_forgets_the_marked_batch_only(box):
    ix, _ = _index(box, [" ", " ", "f", "q"])
    ix.loop()
    assert _states() == {1: ("open", None), 2: ("done", False), 3: ("done", False)} and not RAN.calls


@pytest.mark.parametrize("answer", ["n", "enter", "a", "A", "esc"])
def test_approve_all_does_nothing_without_y(box, answer):
    ix, out = _index(box, ["A", answer, "q"])
    ix.loop()
    assert "1 command(s) will run. y = yes" in out.getvalue()
    assert set(_states().values()) == {("open", None)} and not RAN.calls


def test_approve_all_with_y(box):
    ix, _ = _index(box, ["A", "y", "q", "q"])
    ix.loop()
    assert RAN.calls == [CMD]
    assert _states() == {1: ("done", True), 2: ("open", True), 3: ("open", True)}


def test_a_command_changed_after_it_was_shown_is_not_approved(box):
    ix, _ = _index(box)
    shown = ix.items[-1]
    path = next(inbox.INBOX.glob("0001-*.json"))
    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), command="fieldkit sync")),
                    encoding="utf-8")
    ix.decide("a", [shown])
    assert _states()[1] == ("open", None) and not RAN.calls and "changed" in "\n".join(ix.log)


@pytest.mark.parametrize("chunk,keys", [
    ("\x1b[A\x1b[B", ["up", "down"]), ("\x1b[5~\x1b[6~", ["pgup", "pgdn"]), ("\x1b", ["esc"]), ("\r", ["enter"]),
    ("jk A", ["j", "k", " ", "A"]), ("\x1b[1;5C", []),
])
def test_linux_key_bytes(chunk, keys):
    assert inbox_index.parse(chunk) == keys


def test_windows_arrow_keys_are_two_reads():
    reads = iter(["\xe0", "H", "\x00", "Q", "\r", "\x1b", "a"])
    got = [inbox_index.windows_key(lambda: next(reads)) for _ in range(5)]
    assert got == ["up", "pgdn", "enter", "esc", "a"]


def test_no_terminal_means_no_index_and_no_screen_codes(box, monkeypatch):
    assert not inbox_index.usable(io.StringIO())
    monkeypatch.setattr(review, "can_ask", lambda: False)
    said = []
    review.answer_inbox(root=box, say=said.append, text=["INBOX"], index=True)
    assert said == ["INBOX", review.NOT_ASKED]


def test_the_index_replaces_the_prompt_only_when_the_terminal_can_draw(box, monkeypatch):
    monkeypatch.setattr(review, "can_ask", lambda: True)
    monkeypatch.setattr(inbox_index, "run", lambda root, say: ["index"])
    monkeypatch.setattr(inbox_index, "usable", lambda: True)
    assert review.answer_inbox(root=box, text=["INBOX"], index=True) == ["index"]
    monkeypatch.setattr(inbox_index, "usable", lambda: False)
    asked = []
    review.answer_inbox(root=box, ask=lambda p: asked.append(p) or "", say=lambda *_: None, text=["INBOX"], index=True)
    assert asked


@pytest.fixture
def both(env):  # noqa: F811
    for title, command in (("Old release", CMD), ("New reboot", "fieldkit sync")):
        inbox.add(title, "why", command, kind="hardline")
    for path, added in zip(sorted(inbox.INBOX.glob("*.json")), ("2026-01-01 10:00:00", "2026-01-03 10:00:00")):
        it = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(dict(it, added=added)), encoding="utf-8")
    ideas.add("Middle\x1b[2J idea", "does a thing", root=env, now=time.mktime((2026, 1, 2, 10, 0, 0, 0, 0, -1)))
    (env / "docs").mkdir(exist_ok=True)
    (env / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")
    return env


def _review(root, keys):
    out, it = io.StringIO(), iter(keys)
    ix = inbox_index.Index(lambda: next(it), out, root=root, size=lambda: (100, 30), view=inbox_index.ReviewView())
    return ix, out


def _idea(root):
    return ideas.listing(root=root)[0]["status"]


def test_review_lists_ideas_and_inbox_together_newest_first(both):
    ix, out = _review(both, ["q"])
    ix.loop()
    shown = _frame(out)
    assert shown.index("New reboot") < shown.index("[idea] Middle") < shown.index("Old release")
    assert "p keep" in shown and "d done" not in shown and "\x1b[2J" not in out.getvalue()


def test_review_reads_an_idea_and_p_and_d_change_nothing(both):
    ix, out = _review(both, ["j", "enter", "p", "d", "p", "q"])
    ix.loop()
    assert "IF YOU APPROVE IT" in out.getvalue() and "does a thing" in out.getvalue()
    assert _idea(both) == "parked" and set(_states().values()) == {("open", None)} and not RAN.calls


def test_review_a_accepts_an_idea_and_shows_the_next_command(both):
    ix, _ = _review(both, ["j", "a", "q", "q"])
    ix.loop()
    assert _idea(both) == "accepted" and "NEXT: fieldkit task " in "\n".join(ix.log)
    assert [e["type"] for e in ix.items] == ["inbox", "inbox"] and not RAN.calls


def test_review_f_forgets_an_idea(both):
    ix, _ = _review(both, ["j", "f", "q"])
    ix.loop()
    assert _idea(both) == "forgotten" and set(_states().values()) == {("open", None)}


@pytest.mark.parametrize("answer", ["n", "y"])
def test_review_approve_all_counts_and_needs_y(both, answer):
    ix, out = _review(both, ["A", answer, "q", "q"])
    ix.loop()
    assert "1 idea(s) become plan rows. y = yes" in out.getvalue()
    assert _idea(both) == ("accepted" if answer == "y" else "parked")
    assert bool(RAN.calls) == (answer == "y")


def test_review_uses_the_index_only_when_the_terminal_can_draw(both, monkeypatch):
    seen = {}
    monkeypatch.setattr(inbox_index, "run", lambda root, say, view, intro: seen.update(view=view) or ["index"])
    monkeypatch.setattr(inbox_index, "usable", lambda: True)
    assert review.review(root=both, say=lambda *_: None) == ["index"]
    assert isinstance(seen["view"], inbox_index.ReviewView)
    monkeypatch.setattr(inbox_index, "usable", lambda: False)
    asked = []
    assert review.review(root=both, ask=lambda p: asked.append(p) or "", say=lambda *_: None) == [] and asked
