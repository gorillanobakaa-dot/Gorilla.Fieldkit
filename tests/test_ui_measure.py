"""G15.49 fourth run: `fk theme audit --layout` measures what a person SEES, and fails the wall of text it used to pass."""
from pathlib import Path

import pytest

from fieldkit import aliases as A, man
from fieldkit.ui import audit

WALL = (Path(__file__).parent / "fixtures" / "fk_help_wall.txt").read_text(encoding="utf-8")   # the old `fk help` output
RULE = "-" * 60
GOOD = "\n".join(["fk thing: what it is", "", "SECTION ONE", "  a line", "  another line", "", "SECTION TWO", "  third", "",
                  RULE, "Next: fk man thing"])


def rules(text, paged=False):
    return {f.split(": ")[1] for f in audit.measure(text, "x", paged)}


def test_a_good_screen_passes():
    assert audit.measure(GOOD, "x") == []


def test_the_old_fk_help_wall_fails_every_rule_it_breaks():
    assert {"too-long", "wide-line", "no-title", "no-sections", "no-keybox"} <= rules(WALL)


@pytest.mark.parametrize("rule,mutate", [
    ("too-long", lambda t: t.replace("  a line", "\n".join(f"  l{i}" for i in range(40)))),
    ("wide-line", lambda t: t.replace("  a line", "  " + "w" * 101)),
    ("no-title", lambda t: t.replace("fk thing: what it is\n\n", "")),
    ("no-sections", lambda t: t.replace("  a line", "\n".join(f"  item {i}" for i in range(14)))
                                .replace("SECTION TWO", "section two").replace("SECTION ONE", "section one")),
    ("no-gap", lambda t: t.replace("\n\nSECTION TWO", "\nSECTION TWO")),
    ("no-keybox", lambda t: t.replace("Next: fk man thing", "that is all")),
])
def test_each_rule_fails_when_its_mutation_breaks_it(rule, mutate):
    assert rule in rules(mutate(GOOD))
    assert rule not in rules(GOOD)


def test_a_paged_screen_may_be_long():
    long = GOOD.replace("  a line", "\n".join(f"  l{i}" for i in range(40)))
    assert "too-long" in rules(long) and "too-long" not in rules(long, paged=True)


def test_a_windows_pipe_with_crlf_is_measured_as_the_person_sees_it():
    assert audit.measure(GOOD.replace("\n", "\r\n"), "x") == []


def test_the_runner_text_is_measured():
    assert audit.audit_layout((("fk", "a"),), runner=lambda s, env: WALL)


def test_fk_help_first_screen_is_groups_not_a_wall():
    title, body, hint, data = man.help_screen(A.load_all()[0])
    assert audit.measure("\n".join([title, "", *body, "", RULE, hint]), "fk help") == []
    assert 1 < len(data) <= 12 and all(g["count"] for g in data)


def test_every_alias_is_in_a_help_group():
    al = A.load_all()[0]
    assert sorted(n for g in man.help_groups(al) for n in g["names"]) == sorted(al)


def test_a_man_page_has_the_sections_and_no_wide_line():
    text = man.page("inbox", aliases=A.load_all()[0])
    heads = [x for x in text.split("\n") if x and not x.startswith(" ")]
    assert heads[:3] == ["NAME", "WHAT IT DOES", "HOW"] and "OPTIONS" in heads and heads[-2:] == ["ERRORS", "SEE ALSO"]
    assert max(map(len, text.split("\n"))) <= 100
    assert "--json" in text                                   # one option per line, with its meaning
