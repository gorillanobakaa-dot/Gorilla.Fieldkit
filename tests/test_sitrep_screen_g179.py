"""G17.9 (owner test 2, 2026-12-19): the report on screen keeps the running jobs, passes its own check once wrapped,
and leaves no ' : : ' or ', , ,' where a plan code was taken out."""
from fieldkit import sitrep
from fieldkit.sitrep import gather

JOB = "- Job 0b442c: finish the two red pull requests, started, PR none."


def _with_hidden():
    return sitrep.example().rstrip() + "\n\n# Hidden sessions\n\n" + JOB + "\n"


def test_the_screen_keeps_hidden_sessions():
    r = sitrep.render(_with_hidden())
    assert r["ok"] and "Hidden sessions" in r["text"] and "0b442c" in r["text"]


def test_a_one_line_wrapped_on_screen_still_passes_its_check():
    text = sitrep.example()
    sec = sitrep.parse(text)["sections"]["One line"][0]
    words = sec.split()
    wrapped = text.replace(sec, " ".join(words[:4]) + "\n" + " ".join(words[4:]), 1)
    assert not [p for p in sitrep.check(wrapped)["problems"] if "'One line'" in p]


def test_two_sentences_on_two_lines_still_fail():
    text = sitrep.example()
    sec = sitrep.parse(text)["sections"]["One line"][0]
    two = text.replace(sec, sec + "\nAnd a second sentence.", 1)
    assert [p for p in sitrep.check(two)["problems"] if "'One line' has 2 lines" in p]


def test_removed_codes_leave_no_debris():
    assert gather.plain("Carry G17.3: : every cookbook step") == "Carry: every cookbook step"
    assert ", ," not in gather.plain("Rows G17.9, G17.11, G17.12, the rules file")
    assert gather.plain("use --flag here") == "use --flag here"
