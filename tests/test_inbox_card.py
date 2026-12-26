"""G15.30/G15.31/G15.28 (owner, 2026-12-15): one inbox item in fixed numbered lines, action first, in colour; no nested review;
a bad command refused at add; a failed command keeps the item open. Fixture stores only."""
import io
import subprocess

from fieldkit import ideas, inbox_index, review
from fieldkit.autopilot import inbox, inbox_card

from inbox_labels import LABELS
from test_review import RAN, env  # noqa: F401

NOW = 1798000000.0
IT = {"n": 9, "kind": "hardline", "title": "Decide the 3 parked ideas", "why": "Only you may say yes to the plan.",
      "command": "fieldkit sync", "added": "2026-12-15 03:00:00", "recommend": "approve"}


class _Tty(io.StringIO):
    def isatty(self):
        return True


def _ideas(root):
    for t in ("Alpha thing", "Beta thing", "Gamma thing"):
        ideas.add(t, f"{t} does a plain job", root=root, now=NOW)


def test_the_action_line_comes_first_with_the_key_and_zeros_advice(env):
    lines = inbox_card.plain(IT, root=env)
    assert lines[0] == "PRESS a TO APPROVE  (Zero advises: approve)"
    assert lines[1] == "" and lines[2] == "IN SHORT (item 9)" and "HOW TO DO IT" in lines and lines[-1].startswith("KEYS:")


def test_a_hand_item_shows_the_command_to_copy_instead(env):
    lines = inbox_card.plain(dict(IT, command="& C:\\x\\fieldkit.exe sync", title="click the UAC box"), root=env)
    assert lines[0].startswith("DO THIS BY HAND: COPY THE COMMAND BELOW") and "& C:\\x\\fieldkit.exe sync" in lines


def test_the_fixed_lines_answer_who_what_where_why_and_every_outcome(env):
    text = " ".join("\n".join(inbox_card.plain(dict(IT, asked_by="claude:abc"), root=env)).split())
    for label in ("1. WHO ASKED, WHEN:", "2. WHAT", "3. WHERE IT LIVES:", "4. WHY IT NEEDS YOU", "5. IF YOU APPROVE (a):",
                  "6. IF YOU LEAVE IT (q):", "7. IF YOU FORGET IT (f):", "8. WORDS EXPLAINED:", "9. LISTED HERE"):
        assert label in text
    assert "claude:abc, on 2026-12-15 03:00:00" in text and "the plan = the master plan file" in text


def test_an_item_naming_n_ideas_lists_them_all(env):
    _ideas(env)
    text = "\n".join(inbox_card.plain(IT, root=env))
    for t in ("Alpha thing", "Beta thing", "Gamma thing"):
        assert t in text
    assert len(inbox_card.ideas_listed(IT, env)) == 3


def test_colour_is_present_when_on_and_absent_with_no_colour(env):
    pairs = inbox_card.card(IT, root=env)
    on = "\n".join(inbox_card.painted(pairs, True))
    off = "\n".join(inbox_card.painted(pairs, False))
    assert inbox_card.STYLES["action"] in on and inbox_card.STYLES["keys"] in on
    assert "\x1b" not in off and off.splitlines()[0].startswith("PRESS a")
    assert not inbox_card.use_color(io.StringIO(), {})
    assert not inbox_card.use_color(_Tty(), {"NO_COLOR": "1"})
    assert inbox_card.use_color(_Tty(), {})


def test_the_index_paints_the_action_and_plain_output_has_no_escape(env, monkeypatch):
    inbox.add("Sync the thing", "it is stuck", "fieldkit sync", kind="hardline", explain=LABELS)
    for tty, no_color in ((True, False), (True, True), (False, False)):
        monkeypatch.delenv("NO_COLOR", raising=False)
        if no_color:
            monkeypatch.setenv("NO_COLOR", "1")
        out, keys = (_Tty() if tty else io.StringIO()), iter(["enter", "q", "q"])
        ix = inbox_index.Index(lambda: next(keys), out, root=env, size=lambda: (80, 40))
        ix.read()
        shown = out.getvalue()
        assert "WHAT TO PRESS" in shown


def test_nested_review_is_refused_at_add(env):
    for cmd in ("fk review", "fieldkit review", "fieldkit inbox", "cd repo; fk review", "fieldkit inbox show 3"):
        r = inbox.add("Look", "why", cmd, kind="hardline", explain=LABELS)
        assert r["routed"] == "refused" and "opens the review" in r["why"], cmd
    assert inbox.add("Look", "why", "fieldkit sync", kind="hardline", explain=LABELS)["n"] == 1


def test_a_command_naming_a_row_that_does_not_exist_is_refused_at_add(env):
    r = inbox.add("Row", "why", "fieldkit plan row Z99.99", kind="hardline", explain=LABELS)
    assert r["routed"] == "refused" and "Z99.99" in r["why"] and "no row" in r["why"]


def test_review_never_runs_review_and_the_item_stays_open(env):
    res = review.run_approved(dict(IT, command="fk review"), say=lambda *_: None)
    assert res["failed"] and not RAN.calls


def _failing(cmd, **kw):
    RAN.calls.append(cmd)
    assert kw.get("stdin") is subprocess.DEVNULL        # a command that reads the keyboard gets end-of-input
    return subprocess.CompletedProcess(cmd, 3, "", "boom")


def test_a_failed_command_keeps_the_item_open_and_says_what_to_do(env):
    inbox.add("Sync it", "why", "fieldkit sync", kind="hardline", explain=LABELS)
    said = []
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    res = review.apply([e], "a", "", env, say=said.append, run=_failing)
    assert res[0]["status"] == "approved-open" and inbox.items("open")[0]["n"] == 1 and inbox.items("done") == []
    assert any("still open" in s and "exit 3" in s for s in said)


def test_a_command_that_works_still_closes_the_item(env):
    inbox.add("Sync it", "why", "fieldkit sync", kind="hardline", explain=LABELS)
    e = next(x for x in review.entries(env) if x["type"] == "inbox")
    review.apply([e], "a", "", env, say=lambda *_: None, run=RAN.record)
    assert inbox.items("open") == [] and inbox.items("done")[0]["approved"] is True


LONG = {k: f"{k} starts here. " + "detail " * 12000 for k in
        ("plain", "approve_effect", "leave_effect", "worst_case", "undo", "recommend")}


def test_a_record_of_60000_words_has_its_abstract_and_the_keys_on_page_one(env):
    from fieldkit import pager
    for it in (dict(IT, **LONG), dict(IT, why="detail " * 60000), dict(IT, plain="x" * 5000)):
        for here in (True, False):
            pages = pager.split("\n".join(inbox_card.painted(inbox_card.card(it, here, env), True)))
            first = "\n".join(pages[0])
            for label in ("WHAT:", "IF YOU APPROVE:", "IF YOU LEAVE IT:", "WORST CASE:", "CAN IT BE UNDONE:", "ZERO ADVISES:", "KEYS:"):
                assert label in first, label
    whole = " ".join("\n".join(inbox_card.plain(dict(IT, **LONG), root=env)).split())
    assert whole.count("detail") > 36000                    # the full record is still there, to check


def test_a_on_page_one_of_a_long_record_approves_it_with_no_page_turned(env, monkeypatch):
    import types

    from fieldkit import cli, pager
    inbox.add("Sync it", "why " * 60000, "fieldkit sync", kind="hardline", explain=LABELS)
    monkeypatch.setattr(review, "can_ask", lambda: True)
    monkeypatch.setattr(review, "_owner_only", lambda: None)
    pressed, real = [], review.answer_inbox

    def key():
        pressed.append("a")
        return "a"
    monkeypatch.setattr(review, "answer_inbox", lambda n, **kw: real(n, env, ask=lambda p: "", key=key, **kw))
    monkeypatch.setattr(review, "run_approved", lambda it, *a, **kw: {"ran": True, "rc": 0, "failed": False})
    monkeypatch.setattr(pager, "is_terminal", lambda s: True)
    cli.cmd_inbox(types.SimpleNamespace(action="show", rest=["1"], all=False, json=False))
    assert pressed == ["a"]
    assert inbox.items("done")[0]["approved"] is True


def test_an_approved_item_says_so_first_and_offers_no_key(env):
    """Owner, 2026-12-26: an item approved a minute earlier still said "a approve", read no key, and the a went to the shell."""
    lines = inbox_card.plain(dict(IT, state="open", approved=True, approved_at="2026-12-26 08:37:38"), root=env)
    assert lines[0].startswith("YOU APPROVED THIS ON 2026-12-26 08:37:38")
    assert "a approve" not in "\n".join(lines) and "PRESS a" not in "\n".join(lines)


def test_a_window_that_takes_no_answer_says_so_first_and_names_the_command(env):
    lines = inbox_card.plain(IT, here=False, root=env, can=False)
    assert lines[0].startswith("YOU CANNOT ANSWER IN THIS WINDOW") and "fk inbox show 9" in lines[0]
    assert "a approve" not in "\n".join(lines)
    assert inbox_card.plain(IT, root=env)[0].startswith("PRESS a")          # a person's own window still answers


def test_a_closed_item_asks_for_no_answer(env):
    lines = inbox_card.plain(dict(IT, state="done", approved=True), root=env)
    assert lines[0].startswith("THIS ITEM IS CLOSED (done)") and "a approve" not in "\n".join(lines)
