"""The owner's live test, 2026-12-01: `fk` is a person's terminal, pages go back, `a` closes only what ran."""
import io
import json

import pytest

from fieldkit import pager, review
from fieldkit.autopilot import inbox
from fieldkit.buildh import task
from test_inbox_answers import _person, _states, box  # noqa: F401

CHAIN = ["python.exe", "python.exe", "fk.exe", "powershell.exe", "WindowsTerminal.exe", "explorer.exe"]


def _why(names, env=None):
    return task.agent_shell(env=env or {}, ancestors=[(n, n) for n in names], elevated=False)


def test_the_fk_launcher_is_a_persons_terminal_and_an_agent_still_is_not():
    assert _why(CHAIN) == ""
    assert _why(CHAIN, {"CLAUDECODE": "1"})
    assert _why(["python.exe", "fk.exe", "claude.exe", "explorer.exe"])
    assert _why(["python.exe", "fkx.exe", "explorer.exe"])


LINES = [f"row {i}" for i in range(70)]


def _browse(keys, typed=""):
    out, it = io.StringIO(), iter(keys)
    return pager.browse(LINES, ask=lambda *_: typed, key=lambda: next(it), out=out), out.getvalue()


def test_enter_and_space_go_on_b_goes_back_and_the_last_page_ends_in_the_question():
    got, out = _browse(["\r", "b", " ", " ", "\r"])
    assert got is None and out.count("row 0\n") == 2 and "row 69" in out and "type your answer" in out


def test_an_answer_typed_on_any_page_is_the_answer_and_q_answers_nothing():
    assert _browse(["1"], ",3 a")[0] == "1,3 a"
    assert _browse(["q"])[0] == ""


def test_the_command_pager_goes_back():
    out, keys = io.StringIO(), iter(["\r", "b", "\r", "\r"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    b.write("\n".join(LINES) + "\n")
    assert out.getvalue().count("row 0\n") == 2 and "row 69" in out.getvalue()


def test_the_listing_is_followed_by_the_question(box, monkeypatch):  # noqa: F811
    root, ran = box
    _person(monkeypatch, True)
    asked = []
    review.answer_inbox(root=root, ask=lambda p: asked.append(p) or "", say=lambda *_: None, text=["INBOX"])
    assert len(asked) == 1 and "approve all" in asked[0]


@pytest.mark.parametrize("extra", [
    {"title": "fan test at the laptop"},
    {"command": "Get-Content C:/x.log -Wait"},
    {"command": "fieldkit release-publish send v1"},
    {"command": "sudo fieldkit sync"},
])
def test_a_never_closes_or_runs_what_the_owner_must_do(box, monkeypatch, extra):  # noqa: F811
    root, ran = box
    p = inbox.INBOX / "0003-hardline.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text(encoding="utf-8")), **extra)), encoding="utf-8")
    _person(monkeypatch, True)
    said = []
    review.answer_inbox(3, root=root, ask=lambda *_: "a", say=said.append)
    assert not ran and _states()[3][:2] == ("open", True)
    assert "fk inbox done 3" in "\n".join(said)


def test_a_yes_to_an_item_with_no_command_leaves_the_owner_nothing(box, monkeypatch):  # noqa: F811
    """An item with nothing to run is an agent's to do and close: the owner is not handed 'fk inbox done N'."""
    root, ran = box
    p = inbox.INBOX / "0003-hardline.json"
    p.write_text(json.dumps(dict(json.loads(p.read_text(encoding="utf-8")), command="")), encoding="utf-8")
    _person(monkeypatch, True)
    said = []
    review.answer_inbox(3, root=root, ask=lambda *_: "a", say=said.append)
    text = "\n".join(said)
    assert not ran and _states()[3][:2] == ("open", True)
    assert "Nothing more for you" in text and "fk inbox done 3" not in text
    assert "[APPROVED, not done]" in "\n".join(inbox.lines(inbox.items("open")))
    inbox.done(3, "did it")
    assert _states()[3][:2] == ("done", True)
