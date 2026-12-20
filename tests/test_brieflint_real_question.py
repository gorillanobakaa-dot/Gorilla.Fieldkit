"""I-122 / G15.26: the intent bridge. A brief should open with THE REAL QUESTION; stage 1 warns when it is missing."""
from fieldkit.lifecycle import brieflint


def test_real_question_found():
    t = "THE REAL QUESTION: can a small model run the harness alone?\n\nWork: G15.25"
    assert brieflint.real_question(t).startswith("can a small model")


def test_real_question_missing_refused_only_when_asked(tmp_path):
    # main's stage: `task start` / `task lint` pass need_question=True and the brief is refused; library calls stay silent
    findings = brieflint.lint("Do the work for G15.26", str(tmp_path), plan="G15.26", need_question=True)
    assert any(sev == "refuse" and "REAL QUESTION" in m for sev, m in findings)


def test_real_question_present_no_warning(tmp_path):
    findings = brieflint.lint("THE REAL QUESTION: why?\nDo the work for G15.26", str(tmp_path), plan="G15.26")
    assert not any("REAL QUESTION" in m for _, m in findings)


def test_empty_answer_is_not_a_question():
    assert brieflint.real_question("THE REAL QUESTION:\n\n") == ""


def test_keeper_brief_carries_the_real_question(tmp_path):
    from fieldkit.lifecycle import slotfill
    row = {"row": "G15.26", "repo": "Fieldkit", "what": "an intent bridge before every brief", "state": "TODO"}
    text = slotfill.brief_text(row)
    assert brieflint.has_real_question(text)
    assert not any("REAL QUESTION" in m for _, m in brieflint.lint(text, str(tmp_path), plan="G15.26", need_question=True))
