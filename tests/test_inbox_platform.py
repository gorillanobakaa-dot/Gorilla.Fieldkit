"""G11.45: an inbox command works on every system and does the work. Fixture stores only."""
import sys

import pytest

from inbox_labels import LABELS  # noqa: E402

from fieldkit import review
from fieldkit.autopilot import inbox

from test_review import env  # noqa: F401


@pytest.fixture(autouse=True)
def ledger(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(inbox, "ledger_file", lambda: env / "ledger.jsonl")


@pytest.mark.parametrize("cmd", ["notepad C:\\x.txt", "explorer .", "xdg-open f", "open f", "powershell -c x",
                                 "cmd /c dir", "start x", "cat /home/me/a", "type C:\\a\\b"])
def test_one_system_command_refused(cmd):
    r = inbox.add("T", "W", cmd, kind="hardline", explain=LABELS)
    assert r["routed"] == "refused" and "fieldkit command" in r["why"]


def test_platform_flag_allows_and_is_recorded():
    r = inbox.add("T2", "W", "notepad f.txt", kind="hardline", explain=LABELS, platform="windows")
    assert r.get("routed") != "refused" and r["platform"] == "windows"


def test_fieldkit_command_passes_and_records_system():
    assert inbox.one_system_problem("fieldkit review") == ""
    r = inbox._add("T3", "W", "", kind="hardline", explain=LABELS)
    assert r["made_on"] == inbox.system_name(sys.platform)


def test_run_approved_skips_other_system():
    other = "linux" if inbox.system_name() != "linux" else "windows"
    calls = []
    said = []
    row = review.run_approved({"n": 1, "command": "fieldkit review", "made_on": other}, say=said.append,
                              run=lambda *a, **k: calls.append(a))
    assert not calls and row["status"] == "not-run" and "stays open" in said[0] and other in said[0]
    assert review.left_to_owner({"command": "fieldkit review", "platform": other})


def test_same_system_still_runs():
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""
    review.run_approved({"n": 1, "command": "fieldkit review", "made_on": inbox.system_name()}, say=lambda *_: None,
                        run=lambda *a, **k: calls.append(a) or R())
    assert calls


def test_plain_sentence_shown_first():
    e = {"ref": "inbox 1", "plan": "", "title": "T", "what": "w", "if_approve": "a", "if_leave": "l", "words": False,
         "command": "", "raw": {"plain": "Press A and the key is made."}}
    lines = review._item_lines(1, e, {})
    plain = review.paint(lines, False)   # G15.30: press and how come first, then the plain sentence under WHAT IT IS
    assert plain[2].lstrip().startswith("1. WHAT TO PRESS")
    i = next(n for n, ln in enumerate(plain) if ln.strip().startswith("3. WHAT IT IS"))
    assert plain[i + 1].endswith("Press A and the key is made.")


@pytest.mark.parametrize("cmd", ["fieldkit zero check", "fk zero check", "fieldkit status", "fieldkit show 3", "fieldkit list"])
def test_read_only_command_refused(cmd):
    r = inbox.add("T9", "W", cmd, kind="hardline", explain=LABELS)
    assert r["routed"] == "refused" and "only reads status" in r["why"]


def test_working_command_not_read_only():
    assert inbox.read_only_problem("fieldkit ship push --auto") == ""


def test_word_inside_quoted_argument_is_not_a_program():
    assert inbox.one_system_problem('fieldkit inbox add "T" "why open it" --kind hardline') == ""
    assert inbox.one_system_problem("fieldkit say 'a cmd is slow'") == ""
    assert inbox.one_system_problem("start notepad f.txt") != ""
    assert inbox.one_system_problem('fieldkit show "C:\\x\\f.txt"') != ""
