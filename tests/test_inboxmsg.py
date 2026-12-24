"""G15.30: every inbox item reads as one fixed numbered message: what to press first, then how, who, why, words."""
from fieldkit import inbox_index, inboxmsg


def _item(**k):
    base = {"n": 7, "kind": "hardline", "title": "Allow the push", "why": "The CI needs your yes. See I-124 and a mandate.",
            "command": "", "files": ["docs/X.md"], "plan": "G15.30", "added": "2026-12-15 03:45:00", "state": "open"}
    base.update(k)
    return base


def test_the_first_two_lines_say_what_to_press_and_are_painted():
    lines = inboxmsg.message(_item())
    at = next(i for i, x in enumerate(lines) if "1. WHAT TO PRESS" in x)
    assert inboxmsg.strip(lines[at])[0] == "press" and inboxmsg.strip(lines[at + 1])[0] == "press"
    assert inboxmsg.strip(lines[-1])[0] == "keys"


def test_it_runs_in_the_fixed_order_with_every_term_answered():
    text = "\n".join(inboxmsg.strip(x)[1] for x in inboxmsg.message(_item()))
    at = [text.index(f"{n}. ") for n in range(1, 9)]
    assert at == sorted(at)
    assert "G15.30" in text and "2026-12-15 03:45:00" in text and "docs/X.md" in text
    assert "mandate = " in text and "I-124:" in text          # a named idea is explained, even one not on file


def test_the_advice_follows_the_item():
    key, said = inboxmsg.advice(_item())                      # "needs your yes", no command: an agent does it (G18.24)
    assert key == "a" and "an agent does it" in said and "Press d" in said
    assert inboxmsg.advice(_item(at_laptop=True))[0] == "d"   # the owner's own hand: still "do it, then press d"
    assert inboxmsg.advice(_item(approved=True))[0] == "d"
    assert "failed" in inboxmsg.advice(_item(approved=True, failed_rc=3))[1]
    assert inboxmsg.advice(_item(options=[{"key": "1"}]))[0] == "Enter"


def test_the_index_paints_the_marks_and_keeps_them_through_wrapping():
    ix = inbox_index.Index(lambda: "q", __import__("io").StringIO(), root=None, size=lambda: (40, 30))
    long = inboxmsg.HOW + "x " * 60
    rows = ix.wrapped([long, "plain"])
    assert len(rows) > 2 and all(r.startswith(inboxmsg.HOW) for r in rows[:-1])
    assert inboxmsg.PAINT["press"] in inbox_index.inboxmsg.PAINT.values()


def test_review_item_is_numbered_message_with_press_first():
    from fieldkit import review
    e = {"ref": "inbox 7", "plan": "", "title": "T", "what": "w", "if_approve": "x", "if_leave": "y",
         "words": "", "command": "fk x", "raw": {}}
    lines = review._item_lines(1, e, {})
    plain = review.paint(lines, False)
    assert "1. WHAT TO PRESS" in plain[2] and "2. HOW TO DO IT" in plain[4]
    assert all(c not in "".join(plain) for c in "\x01\x02\x03\x04")
    assert "\x1b[" in "".join(review.paint(lines, True))


def test_review_explains_terms_and_points_to_the_source(tmp_path, monkeypatch):
    from fieldkit import ideas, review

    monkeypatch.setattr(ideas, "_load", lambda root: {"ideas": [
        {"id": "I-07", "title": "Keep a receipt", "what": "Save the result.\nKeep its date."},
    ]})
    raw = {"n": 7, "added": "2026-12-15", "files": ["docs/X.md"], "why": "CI needs a receipt for I-07."}
    entry = {"type": "inbox", "ref": "#7", "plan": "P53", "title": "Save proof", "what": "Save the receipt.",
             "if_approve": "The receipt is saved.", "if_leave": "It waits.", "words": False, "command": "", "raw": raw}
    text = "\n".join(review.paint(review._item_lines(2, entry, {"P53": "Readable approvals"}, tmp_path), False))
    assert "1. WHAT TO PRESS:  2 a" in text
    assert "Filed by an agent on 2026-12-15" in text and "fk inbox show 7" in text
    assert "P53 - Readable approvals" in text and "docs/HARNESS-PLAN.md" in text and "docs/X.md" in text
    assert "CI = the automatic tests on GitHub" in text
    assert "I-07: Keep a receipt - Save the result. Keep its date." in text
    assert "state/ideas/ideas.json" in text and "docs/GLOSSARY-PLAIN.md" in text


CONSEQ = dict(plain="Release proof on your own Mac: a choice.", approve_effect="Old-Mac releases can be proven on your Air.",
              drop_effect="Every release is proven on GitHub only.", leave_effect="Nothing changes; the change stays parked.",
              ties_to="No: you need not own a Mac.", worst_case="A wrong setting; nothing is lost.",
              undo="Yes: set it back with one command.", story="Filed by job T-9 while proving the old-Mac browser.", recommend="Press a: it costs nothing.",
              pros="Keeps the old-Mac browser; costs nothing", cons="One more setting to know about")

def test_first_screen_shows_every_consequence_and_the_pinned_line_is_row_one():
    lines = inboxmsg.message(_item(command="fieldkit sync", **CONSEQ))
    assert lines[0].startswith(inboxmsg.PIN) and "Item 7: Allow the push" in lines[0]
    assert "a approve" in lines[1] and "f drop" in lines[1] and "q back" in lines[1]
    first = "\n".join(inboxmsg.strip(x)[1] for x in lines[:30])
    for words in ("WHAT IT IS", "a (approve): Old-Mac", "f (drop): Every release", "nothing: Nothing changes",
                  "No: you need not own a Mac", "WORST CASE: A wrong setting", "CAN IT BE UNDONE: Yes", "ZERO ADVISES", "Press a: it costs", "- Keeps the old-Mac browser"):
        assert words in first, words

def test_an_item_without_consequences_says_not_verified_never_invents():
    text = "\n".join(inboxmsg.strip(x)[1] for x in inboxmsg.message(_item()))
    assert "not verified" in text

def test_the_pinned_line_stays_at_row_one_after_scrolling():
    drawn = []
    ix = inbox_index.Index(lambda: "q", __import__("io").StringIO(), root=None, size=lambda: (80, 12))
    ix.draw = lambda body, foot, wrap=False: drawn.append(body)
    lines = ix.wrapped(inboxmsg.message(_item(command="fieldkit sync", **CONSEQ)))
    ix.page(lines, 0, ("q",))
    ix.page(lines, 9, ("q",))
    for body in drawn:
        assert "Item 7: Allow the push" in body[0][0] and "f drop" in body[1][0]
    assert drawn[0][2][0] != drawn[1][2][0]            # the rest did scroll


def test_a_long_record_keeps_a_short_first_screen_and_loses_nothing():
    from fieldkit import inboxmsg
    it = {"n": 7, "kind": "hardline", "title": "T", "why": "W", "state": "done", "plain": "detail " * 20000, "worst_case": "late " * 9000}
    assert len(" ".join(inboxmsg.first_screen(it)).split()) < 300
    text = " ".join(inboxmsg.message(it))
    assert text.count("detail") >= 20000 and text.count("late") >= 9000
