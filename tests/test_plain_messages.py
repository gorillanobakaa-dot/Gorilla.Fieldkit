# Version: 1.0.0 · updated 26-12-19-20-40
"""E10: no message may leave a reader with an open question. The rule, the check and the sweep's ratchet."""
import pytest

from fieldkit.ui import plainmsg, sweep

GOOD = plainmsg.say("The plan list is not here.", "You are in a folder that is not a Fieldkit project.",
                    "Nothing is lost.", "cd to your project, then type fk next")


def test_say_has_four_parts_in_order():
    assert GOOD.splitlines()[-1].startswith("Next: ") and len(GOOD.splitlines()) == 4


def test_say_refuses_an_internal_code_or_a_missing_part():
    with pytest.raises(ValueError):
        plainmsg.say("Stopped.", "Row G15.5 said so.", "Nothing is lost.", "type fk next")
    with pytest.raises(ValueError):
        plainmsg.say("Stopped.", "", "Nothing is lost.", "type fk next")


def test_a_good_message_passes():
    assert plainmsg.check(GOOD, failed=True) == []


@pytest.mark.parametrize("text,kind", [
    ("PLAN: docs/HARNESS-PLAN.md is missing here", "path_missing"),
    ("fatal: not a git repository", "path_missing"),
    ("Traceback (most recent call last):\n  File \"x.py\", line 3, in f", "traceback"),
    ("the fo...ing word", "cut_word"),
    ("rows: ? left", "count_unknown"),
    ("total: ?", "count_unknown"),
    ("more to come", "more_to_come"),
    ("Cannot open the list. Try later.", "missing_part"),
    ("Cannot open the list. Nothing is lost.", "missing_part"),
])
def test_the_check_can_fail(text, kind):
    assert kind in [k for k, _ in plainmsg.check(text)], text


def test_a_failure_with_no_words_is_an_offender():
    assert plainmsg.check("", failed=True) == [("missing_part", "failed and said nothing")]


def test_the_rule_is_data():
    assert len(plainmsg.data()["rule"]) == 4


def test_the_skip_list_matches_whole_words():
    skip = {"words": {"push": "sends"}, "names": {"x": "why"}}
    assert sweep.skipped("p", {"run": "ship push --auto"}, skip) == "sends"
    assert sweep.skipped("q", {"run": "pushover list"}, skip) == ""
    assert sweep.skipped("x", {"run": "a"}, skip) == "why"


def test_the_sweep_runs_from_an_empty_home(tmp_path):
    env = sweep.clean_env(str(tmp_path))
    assert env["HOME"] == env["USERPROFILE"] == str(tmp_path)
    assert not any(k.startswith("FIELDKIT_") for k in env)


def test_the_known_offenders_list_names_real_short_names():
    import yaml
    if not sweep.OFFENDERS.is_file():      # no baseline committed yet: the sweep only reports, nothing to compare
        pytest.skip("no offender baseline yet")
    known = yaml.safe_load(sweep.OFFENDERS.read_text(encoding="utf-8")) or {}
    assert set(known) <= set(sweep.names()), "an offender that is no longer a short name: remove it"
