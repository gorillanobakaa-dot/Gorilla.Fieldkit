"""E10 owner test 2 (2026-12-19): `fk sitrep` on screen must not frighten the reader it is built for."""
import io
import re

import pytest

from fieldkit import pager, readable, sitrep
from fieldkit.sitrep import asks, gather

LONG = ("Repair (feat/p54-release-lessons): it conflicts with main, generated branch files and tests all differ "
        "here now and nobody has looked at them for a while")


def facts(**kw):
    f = {"hours": 24, "tasks": {"running": [], "blocked": [], "died": [], "failed": [], "done": [], "not-started": []},
         "prs": [], "builds": [], "net": [], "watchers": [], "ideas": [{"id": 1, "title": "x"}] * 8,
         "defects": {"open": 95, "new_today": 2, "blocking": 1}, "sessions": [], "merged": [], "progress": None,
         "inbox": [{"n": 550, "title": "Decide: Choose: " + LONG, "why": "", "do": False},
                   {"n": 583, "title": "A repair job is stuck", "why": "", "do": False}]}
    f.update(kw)
    return f


def test_a_title_is_never_cut_in_a_word():                       # finding 6
    t = gather.short(LONG)
    assert "..." not in t and t in LONG and not LONG[len(t):].lstrip(" ,;:").startswith(t[-1])
    assert LONG.startswith(t)


def test_the_one_line_holds_every_number_in_plain_words():       # finding 4
    f = facts(merged_n=40, prs_counts={"open": 135, "green": 1, "red": 1, "conflicting": 1, "waiting": 1})
    line = sitrep.parse(gather.build_text(f))["sections"]["One line"][0]
    for n in ("135", "8", "95", "2 new", "1 block", "40"):
        assert n in line
    assert "?" not in line and len(line.split()) <= 25


def test_unread_github_says_not_read_never_a_question_mark():    # finding 5
    f = facts(prs={"error": "x"})
    line = sitrep.parse(gather.build_text(f))["sections"]["One line"][0]
    assert "not read" in line and "?" not in line


def test_one_number_for_merges():
    f = facts(merged_n=40, merged=[])
    text = gather.build_text(f)
    assert "40 pull requests merged" in text and not re.search(r"(?<!\d)0 pull requests merged", text)
    assert "merged" not in gather.build_text(facts()).split("Where we started")[1].split("What happened")[0]


def test_a_gathered_report_passes_its_own_check():               # finding 8
    f = facts(inbox=[{"n": i, "title": LONG * 2, "why": "w " * 40, "if_approve": "yes " * 40, "if_leave": "no " * 40,
                      "do": False} for i in (1, 2, 3)])
    chk = gather.render(f)[1]
    assert chk["ok"], chk["problems"]


def test_decide_is_said_once():                                  # finding 3
    text = gather.build_text(facts())
    assert "Decide: Choose:" not in text and "Decide: Decide" not in text and "Decide:" in text


def test_without_a_screen_the_exact_command_is_printed():
    assert asks.commands([{"n": 550}]) == ["  Answer 550: fk inbox show 550"]


def test_keys_run_the_inbox_code(monkeypatch):
    from fieldkit import review
    ran = []
    monkeypatch.setattr(review, "entries", lambda root=None: [{"type": "inbox", "raw": {"n": 550}}])
    monkeypatch.setattr(review, "apply", lambda chosen, kind, words, root, now, say: ran.append(kind))
    keys = iter(["a", "n"])
    got = asks.answer([{"n": 550}, {"n": 999}], key=lambda: next(keys), say=lambda *_: None)
    assert ran == ["a"] and got == [(550, "approved")]


def test_every_page_says_its_count_from_the_first():            # finding 1
    out, keys = io.StringIO(), iter(["\r", "\r", "q", "q"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    lines = [f"row {i}" for i in range(70)]
    b.total = len(pager.split("\n".join(lines)))
    b.write("\n".join(lines) + "\n")
    shown = out.getvalue()
    assert "page 1 of 3" in shown and "more to come" not in shown


def test_a_heading_gets_color_on_its_words_only(monkeypatch):    # finding 2
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    out = io.StringIO()
    b = pager.Budget(out, True, key=lambda: "q")
    b.write("What I need\n-----------\n\n1. Decide: a thing (inbox [1]).\n")
    b.close_page()
    got = out.getvalue()
    assert re.search(r"\x1b\[[0-9;]*mWhat I need\x1b\[0m\n-----------\n", got)
    assert re.search(r"1\. \x1b\[[0-9;]*mDecide:\x1b\[0m a thing", got)
    assert readable.highlight("plain line", True) == "plain line"


def test_the_progress_line_is_one_line_replaced_in_place(capsys, monkeypatch):    # finding 7
    monkeypatch.setattr(gather, "SAY_STEPS", True)
    gather.step("reading jobs...")
    gather.step("reading inbox...")
    gather.step_done()
    err = capsys.readouterr().err
    assert "\n" not in err and err.count("\r") >= 3


def test_numbers_explain_every_number_of_the_one_line(capsys):
    gather.numbers()
    text = capsys.readouterr().out.lower()
    for name in ("running", "need a look", "pull requests", "waiting for you", "ideas", "defects", "merged today"):
        assert name in text
    assert text.count("list them:") == 7


def test_short_title_never_ends_on_a_comma():
    """Owner test 2 (G17.9): a title cut at WORDS_MAX ended on ',' and the hidden-session line read 'page N of M,, started'."""
    from fieldkit.sitrep.gather import short
    t = ("Owner test 2 (2026-12-19): fk sitrep on screen: page N of M, highlighted headings, asks answerable with keys, "
         "every number in the first line, no cut words, no reading noise")
    out = short(t)
    assert not out.endswith((",", ";", ":", "-")), out


def test_at_a_screen_the_asks_come_first_with_their_keys(monkeypatch, capsys):      # the screen path of show()
    import types
    from fieldkit import aliases
    monkeypatch.setattr(aliases, "person_at_console", lambda: True)
    asked = []
    monkeypatch.setattr(asks, "answer", lambda items, **kw: asked.append([i["n"] for i in items]) or [])
    monkeypatch.setattr(pager, "expect", lambda lines: None)
    f = facts()
    text = gather.build_text(f)
    gather.show(f, text, types.SimpleNamespace(lang="en"))
    out = capsys.readouterr().out
    assert asked == [[550, 583]]
    assert out.index(asks.word("keys")) < out.index(sitrep.heading("Where we started", "en"))
    assert "fk inbox show 550" not in out                 # the keys answer it; no command list under a screen


SLOTS = ("SLOTS 0 of 8 busy (-); 0 waiting; 3 ended unhandled - IDLE SLOT: the keeper starts nothing now, because one row "
         "waits for the owner and two have a job already")
FULL = ("GitHub now: FULL: the account's 40 GitHub computers are in use (up to 40 at once in the last 15 min); 12 jobs wait "
        "their turn; nothing is broken, but merges are slow until this queue is empty (fk gh runs shows who holds the computers).")


@pytest.mark.parametrize("line", [SLOTS, FULL, "word " * 60, "One. " + SLOTS])
def test_a_long_line_of_another_tool_becomes_short_sentences_and_loses_no_word(line):
    from fieldkit.sitrep import _sentences
    said = gather.fit(line)
    assert max(len(x.split()) for x in _sentences(said)) <= 25
    bare = lambda t: [w for w in re.sub(r"[;:,.]|(?<= )- ", "", t).lower().split()]  # noqa: E731
    assert bare(said) == bare(line)


def test_a_short_line_stays_as_it_was():
    for line in ("Nothing yet.", "fk next shows the first one.", "Job a: done; next is b - soon.", "First. Second, with a comma."):
        assert gather.fit(line) == line


def test_the_page_is_shown_when_another_tool_writes_a_long_line(monkeypatch):
    f = facts()
    f["slots"], f["github"] = SLOTS, {"verdict": FULL}
    text, check = gather.render(f)
    assert check["ok"], check["problems"]
    said = " ".join(text.split())                             # the screen wraps its lines
    assert "IDLE SLOT" in said and "holds the computers" in said

