"""Every owner item explains its impact in plain words (owner, 2026-12-13, item 450). Fixture stores only."""
import json
import types

import pytest

from fieldkit import cli
from fieldkit.autopilot import inbox

from test_review import env  # noqa: F401

FIELDS = dict(project="Fieldkit", touches="GitHub, accounts", plain="A new key is needed for the release.",
              approve_effect="The release goes out today.", drop_effect="The release is cancelled.",
              ties_to="No: nothing tied to a device or money.", leave_effect="The release waits.",
              recommend="Approve: the tests are green.", worst_case="The release is late.",
              undo="Yes: tag again.", story="Filed by job T-1: it was releasing and the key was missing.", owner_only_because="Only you hold the account key.")


@pytest.fixture(autouse=True)
def ledger(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inbox, "ledger_file", lambda: env / "ledger.jsonl")
    monkeypatch.setenv("COLUMNS", "80")


def _args(**kw):
    base = dict(action="add", rest=["Title", "Why"], kind="hardline", all=False, plan="", what="", if_approve="",
                if_leave="", covers="", item_repo="", branch="", model="", option=[], recommended="", json=False)
    base.update({"x_" + k: v for k, v in kw.pop("fields", {}).items()})
    base.update(kw)
    for k in inbox.EXPLAIN:
        base.setdefault("x_" + k, "")
    return types.SimpleNamespace(**base)


def test_add_without_fields_exits_2_and_names_them(capsys):
    assert cli.cmd_inbox(_args()) == 2
    out = capsys.readouterr().out
    for k in inbox.REQUIRED:
        assert "--" + k.replace("_", "-") + " is missing" in out
    assert "--ties-to is missing" in out and "--drop-effect is missing" in out
    assert "--pros is missing" not in out                 # a trade-off is optional
    assert inbox.items(None) == []


def test_bad_touches_refused(capsys):
    assert cli.cmd_inbox(_args(fields=dict(FIELDS, touches="the moon"))) == 2
    assert "--touches has the moon" in capsys.readouterr().out


def test_add_with_fields_stored_and_shown_first():
    it = inbox.add("Open the account", "why", kind="hardline", explain=FIELDS)
    text = "\n".join(inbox.detail(it))
    assert text.startswith("WHAT THIS IS ABOUT")
    assert "Project: Fieldkit" in text and "Zero advises: Approve" in text and "If you do nothing: The release waits." in text
    assert text.index("WHAT THIS IS ABOUT") < text.index("ITEM ")


def test_old_item_not_explained_asks_zero_once():
    it = inbox._add("Old question", "why", kind="hardline")   # a legacy item, filed before add() required labels
    assert "Not explained yet" in "\n".join(inbox.detail(it))
    inbox.detail(inbox.items()[0])
    rows = [json.loads(l) for l in inbox.ledger_file().read_text(encoding="utf-8").splitlines()]
    assert [r["kind"] for r in rows].count("explain") == 1


def test_explain_fills_open_item_and_refuses_partial():
    it = inbox._add("Old question", "why", kind="hardline")   # a legacy item, filed before add() required labels
    assert cli.cmd_inbox(_args(action="explain", rest=[str(it["n"])], fields=dict(project="Fieldkit"))) == 2
    assert cli.cmd_inbox(_args(action="explain", rest=[str(it["n"])], fields=FIELDS)) == 0
    assert inbox.explained(inbox.items()[0])
    assert "Not explained" not in "\n".join(inbox.detail(inbox.items()[0]))


@pytest.mark.parametrize("reason", ["no GitHub login on this session", "the mandate refused it"])
def test_login_or_mandate_reason_goes_to_zero(reason):
    assert cli.cmd_inbox(_args(fields=dict(owner_only_because=reason))) == 0
    assert inbox.items() == []
    assert len(inbox.done_for_you()) == 1
    inbox.add("Other", "why", kind="hardline", explain=FIELDS)
    assert "DONE FOR YOU: 1" in "\n".join(inbox.lines(inbox.items()))


def test_command_problem_g15_31():
    assert "review itself" in inbox.command_problem("fk review")
    assert "command tree" in inbox.command_problem("fieldkit nosuchverb now")
    assert "no row" in inbox.command_problem("fieldkit plan row G99.999")
    assert inbox.command_problem("") == ""
    assert inbox.command_problem("cd x; ls") == ""


def test_add_refuses_a_review_command(capsys):
    a = _args(rest=["Title", "Why", "fk review"], fields=FIELDS)
    assert cli.cmd_inbox(a) == 2
    assert "not filed" in capsys.readouterr().out
    assert inbox.items(None) == []


def test_review_never_runs_review():
    from fieldkit import review
    assert review.NEEDS_PERSON.search("fk review")
    assert review.NEEDS_PERSON.search("fieldkit review --all")


def test_story_worst_case_and_undo_are_required(capsys):
    assert cli.cmd_inbox(_args(fields={k: v for k, v in FIELDS.items() if k not in ("story", "worst_case", "undo")})) == 2
    out = capsys.readouterr().out
    assert "--story is missing" in out and "--worst-case is missing" in out and "--undo is missing" in out


def test_story_is_filled_from_the_job_when_known(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_JOB_DIR", str(tmp_path / "T-1" / "work"))
    assert "job T-1" in inbox.auto_story("Reboot", "stuck")
    monkeypatch.delenv("FIELDKIT_JOB_DIR")
    assert inbox.auto_story("Reboot", "stuck") == ""


def test_the_real_inbox_refuses_a_test_or_a_fixture_text(monkeypatch):
    """Item 601: a screenshot run filed "Reboot the laptop" into the owner's real inbox four times."""
    monkeypatch.setattr(inbox, "REAL_INBOX", inbox.INBOX)   # the fixture store plays the real one: a leak writes nowhere real
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "x")
    with pytest.raises(ValueError, match="real"):
        inbox.add("Anything", "why", kind="hardline", explain=FIELDS)
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    with pytest.raises(ValueError, match="fixture"):
        inbox.add("Reboot the laptop", "it is stuck", "fieldkit sync", kind="hardline", explain=FIELDS)


def test_the_same_question_in_other_words_is_stopped_with_the_answer(capsys):
    # 2026-12-22: the Google account for Antigravity was asked six times in other words, answered each time
    n = inbox.add("Verify your free cloud account for the builder", "why", kind="hardline", explain=FIELDS)["n"]
    inbox.done(n, "the account exists")
    ask = dict(rest=["Confirm your cloud account for the builder program", "Why"], fields=FIELDS)
    assert cli.cmd_inbox(_args(**ask)) == 3
    out = capsys.readouterr().out
    assert "ASKED BEFORE, IN OTHER WORDS" in out and "the account exists" in out and "--changed" in out
    assert inbox.items("open") == []


def _short_names(monkeypatch):
    from fieldkit import aliases
    table = {"profile": {"run": "models profile"}, "master": {"run": "plan master"}}
    monkeypatch.setattr(aliases, "load_all", lambda *a, **k: (table, {}))


def test_a_short_name_is_read_as_the_command_it_runs_never_as_the_verb_of_the_same_name(monkeypatch):
    # 2026-12-22: `fk profile` runs `fieldkit models profile`; the check read it as the other program `fieldkit
    # profile` and refused the real start command of a model mode, so the owner never got the item
    _short_names(monkeypatch)
    assert inbox.command_problem("fk profile use extreme-fable --ceiling 300 --session local_x") == ""
    assert inbox.command_problem("fieldkit models profile use extreme-fable --hours 8") == ""
    assert inbox.command_problem("fk help") == ""                       # the launcher's own page: nothing to judge


def test_a_short_name_the_launcher_does_not_have_is_refused(monkeypatch):
    _short_names(monkeypatch)
    assert "no short name 'profil'" in inbox.command_problem("fk profil use extreme-fable")


def test_a_command_that_lacks_what_it_needs_is_refused_before_the_owner_sees_it(monkeypatch):
    _short_names(monkeypatch)
    assert "needs 1 argument" in inbox.command_problem("fk profile use")
    assert "needs 1 argument" in inbox.command_problem("fieldkit models allow")
