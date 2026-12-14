"""G14.42 (I-42 frog-proof): every help text a person or a tiny model reads is one short plain line.

Tab completion (tests/test_completion.py) and guard lines (tests/test_guard_texts.py,
tests/test_refusal_shape_all.py) are covered elsewhere; this covers the `fk` plain lines and
every top-level command's help, which feed the Tab tooltips and the man pages.
"""
from fieldkit import aliases as A

LIMIT = 160          # one terminal line and a half at most; today's longest is 144


def frog_problems(name, text):
    """-> a list of reasons the text is not frog-proof (empty = fine)."""
    out = []
    if not (text or "").strip():
        out.append(f"{name}: no plain line")
    elif "\n" in text.strip():
        out.append(f"{name}: more than one line")
    elif len(text) > LIMIT:
        out.append(f"{name}: {len(text)} chars > {LIMIT}")
    return out


def test_every_fk_name_has_one_short_plain_line():
    aliases, _ = A.load_all()
    bad = [p for n, e in aliases.items() for p in frog_problems(n, (e or {}).get("does", ""))]
    assert not bad, bad[:20]


def test_every_top_level_command_has_a_help_line():
    helps = A._verb_helps()
    bad = [p for n, h in helps.items() for p in frog_problems(n, h)]
    assert not bad, bad[:20]


def test_the_check_can_fail():
    assert frog_problems("x", "")
    assert frog_problems("x", "a\nb")
    assert frog_problems("x", "w " * 100)
    assert not frog_problems("x", "show the inbox")
