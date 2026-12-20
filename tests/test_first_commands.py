"""Owner test 1 (2026-12-19): the first commands a person types must land somewhere, say the error first, work from
anywhere, and the sitrep asks must be whole plain sentences."""
import re
import subprocess

from fieldkit import aliases
from fieldkit.sitrep import gather

PICKER = "Pick a group"


def test_menu_and_its_neighbours_show_the_group_picker(capsys):
    for word in ("menu", "start", "options", "Menu"):   # fk home is a real command (a project)
        assert aliases.main([word]) == 0, word
        assert PICKER in capsys.readouterr().out, word


def test_the_long_form_menu_shows_the_picker_too(capsys, monkeypatch):
    from fieldkit import cli
    monkeypatch.setattr("sys.argv", ["fieldkit", "menu"])
    assert cli.main(["menu"]) in (0, None)
    assert PICKER in capsys.readouterr().out


def test_ask_help_lands_on_the_picker(capsys):
    from fieldkit.desk import finder
    for word in ("help", "menu", "start", "home", "options"):
        assert finder.main([word]) == 0
        assert PICKER in capsys.readouterr().out, word


def test_the_refusal_says_the_error_first_in_three_lines_with_no_rule_or_blank(capsys):
    assert aliases.main(["zzqxunknownname"]) == 2
    out = capsys.readouterr().out
    lines = out.rstrip("\n").split("\n")
    assert lines[0].startswith("fk: no short name 'zzqxunknownname'")
    assert len(lines) <= 3 and all(x.strip() for x in lines)
    assert not re.search(r"-{5,}", out) and "Next: fk man NAME" not in out
    assert "fk ask WORDS" in out


def _facts(**item):
    return {"hours": 24, "tasks": {"error": "x"}, "prs": [], "builds": [], "net": [], "watchers": [], "ideas": [],
            "defects": {"open": 0}, "inbox": [dict({"n": 7, "title": "Choose a plan", "do": False}, **item)]}


def test_an_ask_is_one_whole_sentence_from_the_items_own_words():
    text = gather.build_text(_facts(why="because g13.5 needs a person at the console",
                                    if_approve="The plan starts tomorrow.", if_leave="Nothing changes."))
    line = next(x for x in text.splitlines() if x.startswith("1. Decide"))
    assert "yes: the plan starts tomorrow" in line and "no: nothing changes" in line
    assert "g13.5" not in line and "done as asked" not in line and "because" not in line


def test_a_missing_yes_or_no_is_said_plainly_never_cut():
    text = gather.build_text(_facts(why="needs a person at the machine"))
    line = next(x for x in text.splitlines() if x.startswith("1. Decide"))
    assert ("does not say what yes does" in line and "does not say what no does" in line) or "says nothing of yes or no" in line
    assert "done as asked" not in line and "left as is" not in line


def test_an_own_sentence_with_a_row_code_is_not_used():
    text = gather.build_text(_facts(why="x", if_approve="Row g13.5 is closed.", if_leave="It stays."))
    assert "g13.5" not in text and "does not say what yes does" in text


def test_a_short_name_typed_in_capitals_runs_the_same_command(capsys, monkeypatch):
    # owner, 2026-12-20: `FK RELAPSE OPEN` answered "fk: no short name 'RELAPSE'"
    seen = []
    monkeypatch.setattr(aliases, "load_all", lambda *a, **k: ({"relapse": {"run": "relapse"}}, {}))
    monkeypatch.setattr(aliases, "_spoken_screen", lambda *a: seen.append(a))      # no spoken answer: an unknown name is refused
    for name in ("FIELDKIT_PLAIN_USAGE", "FK_ECHO"):                 # fk sets them for the child: put back after
        monkeypatch.setenv(name, "")
    ran = []
    aliases.main(["RELAPSE", "OPEN"], run=lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    assert "no short name" not in capsys.readouterr().out and ran[0][-2:] == ["relapse", "OPEN"]
