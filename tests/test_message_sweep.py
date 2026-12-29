"""E10: no message leaves a reader with an open question (owner 2026-12-19). Runs in CI on Windows and Linux."""
import os
import re

import pytest

from fieldkit.autopilot import inbox
from fieldkit.method import tester_path
from fieldkit.ui import message


def test_say_has_the_four_parts_in_order():
    t = message.say("There is no plan here", "this folder is not a Fieldkit project", "nothing is lost", "type: fk next")
    assert t.splitlines() == ["There is no plan here.", "this folder is not a Fieldkit project.", "nothing is lost.", "type: fk next."]
    assert message.problems(t) == []
    with pytest.raises(ValueError):
        message.say("", "why")


@pytest.mark.parametrize("text,word", [
    ("Traceback (most recent call last):\n  boom", "traceback"),
    ("docs/HARNESS-PLAN.md is missing here", "bare-path-missing"),
    ("this is a trun...ated word", "cut-word"),
    ("files: ?", "unknown-count"),
    ("more to come", "more-to-come"),
    ("see G15.5 for the rest", "internal-code"),
    ("Cannot open the plan.", "no next step"),
    ("Cannot open the plan. Type: fk next.", "no word on whether"),
])
def test_the_check_can_fail(text, word):
    """Each bad message is caught: the proof the sweep bites (fieldkit mutate on message_rules.yaml)."""
    assert any(word in p for p in message.problems(text)), message.problems(text)


def test_a_menu_is_not_a_failure():
    assert message.problems("Short names: wa, has, sw.\nType fk man NAME for a page.") == []


def test_a_status_table_that_ended_well_is_no_failure_but_a_refusal_is():
    assert message.problems("agent claude  MISSING", code=0) == []
    assert message.problems("agent claude  MISSING", code=1)
    assert message.problems("REFUSED: no file given", code=0)


@pytest.mark.parametrize("rc,word", [(2, "Nothing was started, so nothing is lost"), (3, "found something"), (1, "stopped")])
def test_a_command_that_did_not_end_well_says_what_is_lost_and_what_to_type(rc, word, capsys, monkeypatch):
    monkeypatch.setenv("FIELDKIT_PLAIN_USAGE", "1")            # main() sets it for its child; put back after the test
    from fieldkit import aliases
    run = lambda argv, **kw: type("R", (), {"returncode": rc})()           # noqa: E731
    assert aliases.main(["ready"], run=run) == rc
    err = capsys.readouterr().err
    assert word in err and "fk man ready" in err
    assert message.problems("REFUSED: no such file\n" + err, code=rc) == []


def test_a_script_reading_json_gets_no_extra_words(capsys, monkeypatch):
    monkeypatch.setenv("FIELDKIT_PLAIN_USAGE", "1")
    from fieldkit import aliases
    aliases.main(["ready", "--json"], run=lambda argv, **kw: type("R", (), {"returncode": 2})())
    assert "nothing is lost" not in capsys.readouterr().err


@pytest.mark.parametrize("error,word", [
    (RuntimeError("fatal: not a git repository"), "project folder"),
    (EOFError("EOF when reading a line"), "no answer"),
    (KeyError("x"), "not your mistake"),
])
def test_a_crash_is_told_in_plain_words_and_kept_in_full(error, word, tmp_path, monkeypatch):
    from fieldkit import __main__ as front
    monkeypatch.setenv("FIELDKIT_LIVENESS_DIR", str(tmp_path))
    text = front.plain_crash(error)
    assert word in text and message.problems(text, code=1) == []
    assert type(error).__name__ in (tmp_path / "last-crash.txt").read_text(encoding="utf-8")


def test_only_a_person_gets_the_plain_words_a_program_keeps_the_traceback(monkeypatch, capsys):
    from fieldkit import __main__ as front, cli

    def boom():
        raise KeyError("x")
    monkeypatch.setattr(cli, "main", boom)
    monkeypatch.delenv("FIELDKIT_PLAIN_USAGE", raising=False)
    with pytest.raises(KeyError):
        front.run()
    monkeypatch.setenv("FIELDKIT_PLAIN_USAGE", "1")
    monkeypatch.setattr(front, "plain_crash", lambda e: "four plain lines")
    assert front.run() == 1 and "four plain lines" in capsys.readouterr().err


def test_a_missing_file_is_fine_only_when_the_message_goes_on_to_help():
    bare = "sensors.gorilla not found"
    assert any("missing-here" in p for p in message.problems(bare, code=2))
    assert message.problems(bare + "\nNothing was started, so nothing is lost.\nAbout this command: fk man sensors", code=2) == []
    assert any("traceback" in p for p in message.problems("Traceback (most recent call last)\nnothing is lost. type: fk next", code=1))


def test_a_git_range_is_no_cut_word():
    assert message.problems("git rev-list --count HEAD...origin/main") == []


def test_a_refusal_with_exit_0_counts_at_the_start_of_a_line_only():
    assert message.problems("reads: 0 sessions; the guard refused 0", code=0) == []
    assert message.problems("one line\nCannot read the plan", code=0) != []


def test_every_banned_rule_is_exercised():
    names = {b["name"] for b in message.rules()["banned"]}
    assert names >= {"traceback", "bare-path-missing", "cut-word", "unknown-count", "more-to-come", "internal-code"}


def test_the_skip_list_gives_a_reason_for_each_name():
    assert all(str(v).strip() for v in tester_path.skipped().values())


def test_a_tester_command_is_judged_from_an_empty_home():
    r = tester_path.judge("fieldkit tester-path")
    assert r["problems"] == [], r


def test_hand_over_refused_while_a_question_is_left(monkeypatch, capsys):
    monkeypatch.setattr(tester_path, "judge", lambda c, idle=None: {"command": c, "exit": 1, "output": "x is missing",
                                                                      "problems": ["no next step"]})
    assert tester_path.main(["fk next"]) == 3
    assert "HAND OVER" not in capsys.readouterr().out


def test_hand_over_when_clean(monkeypatch, capsys):
    monkeypatch.setattr(tester_path, "judge", lambda c, idle=None: {"command": c, "exit": 0, "output": "ok", "problems": []})
    assert tester_path.main(["fk next"]) == 0
    assert "HAND OVER: fk next" in capsys.readouterr().out


def test_the_sweep_never_runs_on_a_persons_computer(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(tester_path, "names", lambda shard: ([], 0))
    with pytest.raises(SystemExit, match="nothing was changed"):
        tester_path.sweep()


def test_a_command_of_the_sweep_changes_its_own_copy_never_this_checkout(monkeypatch):
    """2026-12-22: `fk hold` of the sweep refused the pushes that tests/test_hook_rust_parity.py replayed beside it, and a
    proof rewrote a file another test read. No command runs here: a wrong copy would hold the person's own pushes."""
    from fieldkit.core import settings
    monkeypatch.setenv("CI", "1")
    monkeypatch.setattr(tester_path, "names", lambda shard: (["hold"], 0))
    seen = []

    def judge(command, idle=None, root=tester_path.ROOT):
        seen.append((root, settings.state_root(root), (root / "fieldkit" / "method" / "weaken.py").is_file()))
        return {"command": command, "exit": 0, "problems": [], "output": ""}

    monkeypatch.setattr(tester_path, "judge", judge)
    tester_path.sweep()
    (root, state, code), = seen
    assert root != tester_path.ROOT and state == root and code       # its files and its state/ are its own
    assert not root.exists()                                         # and gone when the sweep ends


def test_a_command_that_stays_open_holds_its_place_for_seconds_not_minutes(monkeypatch):
    """2026-12-24: 15 windows and watches were each waited for 120 s, and the slowest test machine took 11 minutes."""
    from fieldkit.core.settings import load_yaml
    monkeypatch.setenv("CI", "1")
    monkeypatch.setattr(tester_path, "names", lambda shard: (["wlan-gui", "next"], 0))
    seen = {}
    monkeypatch.setattr(tester_path, "judge", lambda c, idle=None, root=None: seen.update({c: idle}) or {"problems": []})
    tester_path.sweep()
    assert seen == {"fk wlan-gui": tester_path.STAYS_OPEN_S, "fk next": None}
    listed = load_yaml(tester_path.SKIP.read_text(encoding="utf-8"))["stays_open"]
    monkeypatch.undo()
    assert set(listed) <= set(tester_path.names()[0]) and all(str(v).strip() for v in listed.values())


def test_the_parts_of_the_sweep_cover_every_command_once():
    """The parts run on different CI machines (tests/test_command_sweep_N.py): one test part held them all and took 17
    minutes while the others took 4 (2026-12-22)."""
    from pathlib import Path
    asked = []
    for f in sorted(Path(__file__).parent.glob("test_command_sweep_*.py")):
        asked += [tuple(int(x) for x in m) for m in re.findall(r"\((\d+), (\d+)\)", f.read_text(encoding="utf-8"))]
    ran = [n for shard in asked for n in tester_path.names(shard)[0]]
    assert len(asked) == 32 and sorted(ran) == sorted(tester_path.names()[0])
    assert all(len(tester_path.names(shard)[0]) * 32 <= len(ran) + 32 for shard in asked)      # no part grows back: a part
                                                                # of 8 hit the 5 minute limit of one test (2026-12-23);
                                                                # with 16, two of up to 6 minutes waited for one worker


@pytest.mark.parametrize("changed", ["fieldkit/cli.py", "fieldkit/aliases.py", "fieldkit/__main__.py",
                                     "fieldkit/autopilot/inbox.py", "fieldkit/ui/message.py", "fieldkit/core/settings.py"])
def test_a_change_every_command_feels_runs_the_whole_sweep(changed):
    from fieldkit import testcost
    added = {t for glob, tests in testcost.testmap_also(tester_path.ROOT) if glob == changed for t in tests}
    assert {f"tests/test_command_sweep_{i}.py" for i in range(1, 5)} <= added


def test_a_command_that_passed_may_be_sent_to_the_owner_and_an_offender_may_not(monkeypatch, capsys):
    marked = []
    monkeypatch.setattr(inbox, "mark_tested", marked.append)
    monkeypatch.setattr(tester_path, "judge", lambda c, idle=None: {
        "command": c, "exit": 0, "output": "", "problems": ["traceback: x"] if "bad" in c else []})
    assert tester_path.main(["fk next", "fk bad"]) == 3
    assert marked == ["next"]


def test_inbox_refuses_settings_without_a_place(tmp_path, monkeypatch):
    assert "no place" in inbox.place_problem("Tick two boxes in GitHub settings")
    assert inbox.place_problem("Open https://github.com/settings/emails and tick 'Keep my email addresses private'") == ""
    assert inbox.place_problem("Settings > Privacy > General, tick 'Let apps show me ads'") == ""
    assert inbox.place_problem("Sign the release") == ""
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "leak_reason", lambda *a: "")
    r = inbox.add("Tick two boxes", "in GitHub settings", kind="hardline")
    assert r["routed"] == "refused" and "settings" in r["why"]


def test_ci_sweeps_every_short_name_on_both_systems():
    """G17.10: the sweep of every fk name from a fresh HOME runs in CI, on Linux and Windows, every shard."""
    from pathlib import Path
    import yaml
    wf = yaml.safe_load((Path(__file__).resolve().parent.parent / ".github/workflows/message-sweep.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["sweep"]
    m = job["strategy"]["matrix"]
    assert {"ubuntu-latest", "windows-latest"} <= set(m["os"])
    runs = " ".join(s.get("run", "") for s in job["steps"])
    assert "tester-path --sweep" in runs
    n = len(m["shard"])
    assert f"/{n}" in runs and sorted(m["shard"]) == list(range(n))


LIVE_NAMES = ("busy", "memory", "storm", "procs", "talkers", "startup")


def test_g19_546_a_live_program_name_holding_a_plan_code_fails_no_sweep(monkeypatch):
    """2026-12-29 10:39 (and 00:55): `fk busy` listed a running program whose command line held an old plan code; the
    sweep failed the merge batch for it, at random, and the batch was run again. The names of running programs are
    the computer's words. Every other rule still judges these commands, and every other command keeps the rule."""
    out = "CPU 99%: python reading docs/P53-ACTION-PLAN.md 43%\nNEXT: fieldkit who started 2770"
    monkeypatch.setattr(tester_path, "run_fresh", lambda command, idle, root: (0, out))
    for name in LIVE_NAMES:
        assert tester_path.judge("fk " + name)["problems"] == [], name
    assert tester_path.judge("fk kpi")["problems"] == ["internal-code: P53"]
    monkeypatch.setattr(tester_path, "run_fresh", lambda command, idle, root: (1, "Traceback (most recent call last):"))
    assert tester_path.judge("fk busy")["problems"], "a crash of the same command is still a finding"
