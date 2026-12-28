"""G15.50: an owner item needs KIND, PROJECT, plain line and both effects; a command that would prompt is refused."""
import pytest

from fieldkit.autopilot import inbox

FULL = dict(project="Fieldkit", plain="Fix the thing.", approve_effect="It is fixed.", leave_effect="Nothing changes.")


@pytest.fixture(autouse=True)
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    inbox.INBOX.mkdir()


@pytest.mark.parametrize("field", ["project", "plain", "approve_effect", "leave_effect"])
def test_missing_field_is_refused_and_named(field):
    facts = {k: v for k, v in FULL.items() if k != field}
    r = inbox.add("t", "w", kind="hardline", explain=facts)
    assert r["routed"] == "refused" and "needs" in r["why"]


def test_prompting_command_is_refused():
    r = inbox.add("t", "w", "fieldkit ship doctor --loosen", kind="hardline", explain=FULL)
    assert r["routed"] == "refused" and "--yes" in r["why"]


def test_complete_item_passes_the_new_checks():
    r = inbox.add("t", "w", "fieldkit ship doctor --loosen --yes", kind="hardline", explain=FULL)
    assert "needs" not in r.get("why", "") and "--yes" not in r.get("why", "")


# ---- the program's own questions: each must pass the check it is held to, or its warning is lost without a word
def _filed(title_part):
    got = [i for i in inbox.items("open") if title_part in i["title"]]
    assert len(got) == 1 and got[0].get("project") and got[0].get("leave_effect"), inbox.items("open")


def test_a_lost_login_still_reaches_the_owner(monkeypatch):
    from fieldkit.lifecycle import modelauth
    monkeypatch.setattr(modelauth, "fix_command", lambda: "C:\\Tools\\claude.EXE auth login")   # found on Windows, 2026-12-22: refused for its path
    modelauth.file_inbox("Not logged in")
    _filed(modelauth.TITLE)


def test_the_github_settings_question_still_reaches_the_owner():
    from fieldkit.github import standing
    standing._file_item([{"gaps": ["x"]}])
    _filed(standing.INBOX_TITLE)


def test_a_roadblock_question_still_reaches_the_owner():
    from fieldkit.github import findings
    row = {"id": "R-1", "what": "a check runs twice", "owner_decision": True, "status": "open", "cost_per_day": 5}
    assert findings.ask_owner([row]) == ["R-1"], row
    _filed("R-1")


def test_the_end_of_a_recording_still_reaches_the_owner(monkeypatch):
    from fieldkit.capture import switch
    d = {"owner": "a long job", "lesson": "l", "until": "2026-12-24T00:00:00"}
    monkeypatch.setattr(switch, "read", lambda: d)
    monkeypatch.setattr(switch, "extension_due", lambda *a, **k: 5.0)
    monkeypatch.setattr(switch, "_write", lambda x: None)
    switch.ask_extension()
    _filed("a long job")


def test_rule_item_without_a_counted_refuses_line_is_refused():
    r = inbox.add("Approve a 10-branch limit", "w", kind="hardline", explain=FULL)
    assert r["routed"] == "refused" and "--refuses" in r["why"]


def test_rule_item_with_a_counted_refuses_line_is_not_refused_for_it():
    r = inbox.add("Approve a 10-branch limit", "w", kind="hardline",
                  explain={**FULL, "refuses": "2 tools: the cleaner is held until split"})
    assert "--refuses" not in r.get("why", "")


def test_g19_306_an_answered_question_leaves_the_count_and_the_next_is_asked():
    from fieldkit.github import findings
    def row(i, cost, asked=None):
        return {"id": i, "what": "w" + i, "owner_decision": True, "status": "open", "cost_per_day": cost, "asked": asked}
    rows = [row("A", 9, 1), row("B", 8, 2), row("C", 7, 3), row("D", 1)]
    asked = []
    add = lambda *a, **k: asked.append(a[0]) or {"n": 10 + len(asked)}
    assert findings.ask_owner(rows, add, open_numbers={1, 2, 3}) == [] and not asked    # three open: D waits
    assert findings.ask_owner(rows, add, open_numbers={1, 3}) == ["D"]                  # B answered: its place is free
    assert rows[1]["answered"] == "closed" and rows[1]["asked"] is None
