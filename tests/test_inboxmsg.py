"""G15.30: every inbox item reads as one fixed numbered message: what to press first, then how, who, why, words."""
from fieldkit import inbox_index, inboxmsg


def _item(**k):
    base = {"n": 7, "kind": "hardline", "title": "Allow the push", "why": "The CI needs your yes. See I-124 and a mandate.",
            "command": "", "files": ["docs/X.md"], "plan": "G15.30", "added": "2026-12-15 03:45:00", "state": "open"}
    base.update(k)
    return base


def test_the_first_two_lines_say_what_to_press_and_are_painted():
    lines = inboxmsg.message(_item())
    assert inboxmsg.strip(lines[0])[0] == "press" and "1. WHAT TO PRESS" in lines[0]
    assert inboxmsg.strip(lines[1])[0] == "press"
    assert inboxmsg.strip(lines[-1])[0] == "keys"


def test_it_runs_in_the_fixed_order_with_every_term_answered():
    text = "\n".join(inboxmsg.strip(x)[1] for x in inboxmsg.message(_item()))
    at = [text.index(f"{n}. ") for n in range(1, 9)]
    assert at == sorted(at)
    assert "G15.30" in text and "2026-12-15 03:45:00" in text and "docs/X.md" in text
    assert "mandate = " in text and "I-124:" in text          # a named idea is explained, even one not on file


def test_the_advice_follows_the_item():
    assert inboxmsg.advice(_item())[0] == "d"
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
