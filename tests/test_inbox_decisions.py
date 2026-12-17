"""Decisions the owner answers with one key (owner, 2026-12-11, item 433): numbered options, Enter = the recommended one,
and an owner item in words a lay person reading in a second language can follow. Fake keys, fixture stores only."""
import io

import pytest

from fieldkit import inbox_index, review
from fieldkit.autopilot import inbox

from test_review import env  # noqa: F401

QUESTION = "When a test fails by chance, should all work stop?"
OPTIONS = ["No, only show a warning|Work goes on. You see a yellow message.",
           "Yes, stop everything until it is fixed|Safer, but all work can wait for hours."]


@pytest.fixture
def narrow(monkeypatch):
    """A leftover narrow terminal (COLUMNS) from another test or shell, which the text wrapping reads."""
    monkeypatch.setenv("COLUMNS", "20")


@pytest.fixture
def asked(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("COLUMNS", "80")     # the wrapping reads the terminal width; these tests do not depend on it
    it = inbox.add(QUESTION, "the release checks treat a red test run as a stop; this one fails one run in twenty",
                   kind="hardline", options=OPTIONS, recommend="1")
    assert it["n"] and len(it["options"]) == 2
    return env


def _read(root, keys):
    out, it = io.StringIO(), iter(keys)
    ix = inbox_index.Index(lambda: next(it), out, root=root, size=lambda: (80, 30))
    return ix, out


def _item():
    return inbox.items(None)[0]


def _body(lines):
    """The item screen starts with the plain-words block (W3); the question follows its first blank line."""
    return lines[lines.index("") + 1:]


def test_the_question_shows_numbered_options_the_recommended_one_and_the_keys_once(asked):
    lines = _body(inbox.detail(_item(), here=True))
    text = "\n".join(lines)
    assert lines[0] == QUESTION and lines[2] == "  1  No, only show a warning <- recommended"   # no repeated title
    assert "  1  No, only show a warning <- recommended" in lines and "  2  Yes, stop everything until it is fixed" in lines
    assert "Press 1 or 2.  Enter = 1, the recommended one." in lines
    assert text.index("Press 1 or 2") < text.index("MORE DETAIL") < text.index("twenty")
    assert "WHAT TO DO" not in text and "IF YOU DO IT" not in text and "COPY THIS" not in text


def test_the_question_stays_whole_whatever_the_terminal_width_was(narrow, asked):
    assert _body(inbox.detail(_item(), here=True))[0] == QUESTION


def test_enter_picks_the_recommended_option(asked):
    ix, out = _read(asked, ["enter", "enter", "q"])
    ix.loop()
    it = _item()
    assert it["state"] == "done" and it["approved"] is True and it["answer"] == "1: No, only show a warning"
    assert "Enter = 1 (recommended)" in out.getvalue()


def test_a_number_picks_that_option(asked):
    ix, _ = _read(asked, ["enter", "2", "q"])
    ix.loop()
    assert _item()["answer"] == "2: Yes, stop everything until it is fixed"


def test_a_alone_does_not_answer_a_decision_on_its_screen(asked):
    ix, _ = _read(asked, ["enter", "a", "q", "q"])
    ix.loop()
    assert _item()["state"] == "open"


def test_q_leaves_it_open_and_f_drops_it(asked):
    ix, _ = _read(asked, ["enter", "q", "q"])
    ix.loop()
    assert _item()["state"] == "open"
    ix, _ = _read(asked, ["enter", "f", "q"])
    ix.loop()
    assert _item()["state"] == "done" and _item()["approved"] is False


def test_the_typed_prompt_takes_the_number_too(asked):
    e = next(e for e in review.entries(asked) if e["type"] == "inbox")
    assert e["words"]
    review.apply([e], "a", "2", asked, say=lambda *_: None)
    assert _item()["answer"].startswith("2: Yes, stop")


def test_the_list_row_says_it_is_a_choice(asked):
    ix, out = _read(asked, ["q"])
    ix.loop()
    assert "[choose 1-2]" in out.getvalue()


@pytest.mark.parametrize("title", ["Recommended: let it warn instead of refuse the push to main?",
                                   "Should the flaky CI check stop the merge?",
                                   "Can fix/main-ci-red wait?", "Is row C6 done?"])
def test_jargon_in_a_decision_is_refused(env, title):  # noqa: F811
    it = inbox.add(title, "why", kind="hardline", options=OPTIONS)
    assert it["routed"] == "refused" and "not plain words" in it["why"] and inbox.items(None) == []


def test_a_long_sentence_is_refused(env):  # noqa: F811
    long_label = "Yes " + "and then " * 12 + "it stops|It stops."
    it = inbox.add(QUESTION, "why", kind="hardline", options=[OPTIONS[0], long_label])
    assert it["routed"] == "refused" and "at most 20" in it["why"]


def test_options_need_two_a_result_each_a_real_recommendation_and_no_command(env):  # noqa: F811
    assert inbox.add(QUESTION, "w", kind="hardline", options=OPTIONS[:1])["routed"] == "refused"
    assert inbox.add(QUESTION, "w", kind="hardline", options=["No", OPTIONS[1]])["routed"] == "refused"
    assert inbox.add(QUESTION, "w", kind="hardline", options=OPTIONS, recommend="3")["routed"] == "refused"
    assert inbox.add(QUESTION, "w", "fieldkit sync", kind="hardline", options=OPTIONS)["routed"] == "refused"


def test_plain_check_on_the_command_line_but_not_on_old_callers(env):  # noqa: F811
    assert inbox.add("Push the release branch", "w", kind="hardline", plain=True)["routed"] == "refused"
    assert inbox.add("Allow the new program", "w", kind="hardline", plain=True)["n"]
    assert inbox.add("P5b toolbox", "w", kind="hardline")["n"]          # code callers keep their titles


def test_plain_problems_finds_the_words_and_passes_everyday_ones():
    assert inbox.plain_problems("The main goal is one command.") == []
    assert inbox.plain_problems("Let it go on to main") and inbox.plain_problems("a mandate")


def test_i124_a_failed_approved_command_keeps_the_item_open_and_says_what_failed(env):  # noqa: F811
    import subprocess
    inbox.add("Run the failing step", "a plain reason", command="fieldkit status", kind="approval")
    e = next(e for e in review.entries(env) if e["type"] == "inbox")
    out = []
    review.apply([e], "a", "", env, say=out.append,
                 run=lambda c, **k: subprocess.CompletedProcess(c, 3, "", "boom"))
    it = _item()
    assert it["state"] == "open" and it["approved"] is True and it["failed_rc"] == 3
    assert "failed" in it["note"] and "fk inbox done" in it["note"]
    assert any("NOT done" in str(x) for x in out)
    assert inbox.plain_problems("Work goes on. You see a yellow message.") == []


def test_failed_command_keeps_item_open(env):  # noqa: F811
    """I-124: done with a failing exit code never closes the item; it says what failed and what to do next."""
    it = inbox.add("Run the thing", "why", kind="hardline")
    r = inbox.done(it["n"], "ran it", exit_code=2)
    assert r["state"] == "open" and "exit 2" in r["failed"] and "fk inbox done" in r["next_step"]
    assert [i["n"] for i in inbox.items("open")] == [it["n"]]
    assert inbox.done(it["n"], "ran it")["state"] == "done"
