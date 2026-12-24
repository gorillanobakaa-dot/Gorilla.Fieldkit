# Version: 1.0.0 · updated 26-12-01-00-00
"""The front door: `fk`, `fk what`, `fk primer`, the first line of every command (owner order, 2026-12-01)."""
import io
import json
import sys

from fieldkit import aliases as A
from fieldkit import front, man


def _all():
    return A.load_all(local="/nonexistent")[0]


def _tree():
    return json.loads(A.TREE.read_text(encoding="utf-8"))


def test_every_command_is_reachable_from_fk_what_and_fk_man():
    """Typing a command's own words into `fk what` finds it first; it has a page; `fk --all` lists a name for it."""
    aliases = _all()
    lost = []
    for c in A.commands(_tree()):
        best = front.rank(" ".join(c), aliases)[:1]
        if not best or A.key(aliases[best[0][1]]["run"]) != c:
            lost.append(c)
        elif not man.page(best[0][1], aliases=aliases):
            lost.append(c)
    assert not lost, "not reachable: " + ", ".join(" ".join(c) for c in lost[:20])


def test_the_reachability_check_can_fail():
    """A command with no short name cannot be found: the proof that the check bites."""
    aliases = {"push": {"run": "ship push", "does": "send this branch to GitHub"}}
    best = front.rank("ship merge", aliases)[:1]
    assert not best or A.key(aliases[best[0][1]]["run"]) != ("ship", "merge")


def test_plain_words_find_the_right_command():
    aliases = _all()
    assert front.rank("send my branch to github", aliases)[0][1] == "push"
    assert front.rank("wait for the checks", aliases)[0][1] == "ci"
    assert front.rank("move files to the trash", aliases)[0][1] in ("rm", "recycle")


def test_the_menu_is_one_screen_and_every_name_in_it_is_real():
    aliases = _all()
    for g in front._menu()["groups"]:
        for n in g["names"]:
            assert n in aliases, f"menu names '{n}', which is not a short name"
    lines = front.menu(aliases)
    assert len(lines) <= 40, f"{len(lines)} lines: more than a screen"
    assert "fk what" in lines[-2] and "fk man" in lines[-1]
    assert all("= fieldkit " in x for x in lines if x.strip().startswith("="))


def test_no_menu_line_is_cut_or_wider_than_80_columns():
    aliases = _all()
    lines = front.menu(aliases)
    assert not [x for x in lines if len(x) > 80]
    text = " ".join(" ".join(lines).split())
    for g in front._menu()["groups"]:
        for n in g["names"]:
            does = aliases[n]["does"]
            assert " ".join(does.split()) in text, f"'{n}' is cut or split: {does}"

def test_a_long_description_wraps_and_is_never_cut():
    long = "one two three four five six seven eight nine ten eleven twelve thirteen"
    lines = front.menu({"push": {"run": "ship push", "does": long}})
    assert not [x for x in lines if len(x) > 80]
    assert long.split()[-1] in " ".join(lines).split()

def test_plain_fk_prints_the_menu_and_what_prints_the_answer(capsys, monkeypatch):
    # The ranking that answers where the search program is not there: the program itself comes with Fieldkit since
    # 2026-12-07 and needs a real keyboard, which a test does not have.
    monkeypatch.setattr("fieldkit.desk.finder.find_binary", lambda: None)
    assert A.main([]) == 0
    assert "Send work to GitHub" in capsys.readouterr().out
    assert A.main(["what", "send", "my", "branch"]) == 0
    assert "fieldkit ship push" in capsys.readouterr().out
    assert A.main(["what"]) == 2


def test_no_generated_name_takes_a_front_door_word():
    assert not set(_all()) & set(A.FRONT)


def test_the_primer_fits_its_budget_and_names_every_top_level_command():
    text = front.primer(_all())
    assert front.tokens(text) <= front.TOKEN_BUDGET, f"{front.tokens(text)} tokens"
    for verb in _tree()["v"]:
        assert verb in text.split(), verb
    assert "fk what" in text and "fk man" in text


def test_the_session_start_hook_carries_the_primer():
    from fieldkit.autopilot import room
    out = room._primer({"session_id": "t"}, "SessionStart", "")
    assert out.startswith("FK PRIMER") and "FK ALL COMMANDS" not in out       # fk what finds them; `fk primer` lists them
    assert room._primer({"session_id": "t"}, "PreToolUse", "") == ""


def test_the_rules_and_agents_say_to_use_fk_what_and_fk_man():
    root = A.ROOT
    for f in ("rules/CORE.md", "AGENTS.md"):
        text = (root / f).read_text(encoding="utf-8")
        assert "fk what" in text and "fk man" in text, f
    assert "never by reading source" in (root / "rules" / "CORE.md").read_text(encoding="utf-8")


def test_a_command_says_what_it_is_first_on_a_screen_and_stays_silent_in_a_pipe(monkeypatch):
    class Tty(io.StringIO):
        def isatty(self):
            return True

    err = Tty()
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setattr(sys, "stdout", Tty())
    monkeypatch.delenv("FIELDKIT_QUIET", raising=False)
    front.say_first(["ship", "push", "--auto"])
    assert err.getvalue().startswith("fieldkit ship push: ")
    err.truncate(0)
    front.say_first(["ship", "push", "--json"])
    assert err.getvalue() == ""
    monkeypatch.setattr(sys, "stdout", io.StringIO())              # a pipe: no tty, no line
    front.say_first(["ship", "push"])
    assert err.getvalue() == ""


def test_every_command_has_a_line_to_say():
    aliases = _all()
    said = {A.key(e["run"]) for e in aliases.values() if e.get("does")}
    assert not [c for c in A.commands(_tree()) if c not in said]


def test_a_person_s_first_screen_is_find_and_fits_one_screen(monkeypatch, capsys):
    from fieldkit.desk import finder, findstart
    monkeypatch.setattr(findstart, "person", lambda: True)
    monkeypatch.setattr(finder, "find_binary", lambda: "there")
    monkeypatch.setattr(finder, "language", lambda: "en")
    asked, ran = [], []
    monkeypatch.setattr(finder, "main", lambda argv: ran.append(argv) or 0)
    for typed in ("1", "my computer is slow", "0"):
        monkeypatch.setattr("builtins.input", lambda text, typed=typed: asked.append(text) or typed)
        assert A.main([]) == 0
    assert ran == [[], ["--", "my", "computer", "is", "slow"]]
    assert "Type 1 for: Find what I can do" in asked[0] and "Fieldkit menu >" in asked[0] and len(asked[0].splitlines()) <= 8
    assert "Send work" not in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda text: "2")
    assert A.main([]) == 0 and "Send work to GitHub" in capsys.readouterr().out


def test_a_prompt_gets_only_the_commands_it_is_about_inside_the_budget():
    from fieldkit.autopilot import room
    names = {"hot": {"does": "check why the computer is hot", "run": "thermal"},
             "disk": {"does": "show what takes the disk space", "run": "size"}}
    names.update({f"fan{i}": {"does": "check the computer fan speed " + "y" * 80, "run": f"fan{i}"} for i in range(9)})
    got = front.relevant("why is my computer hot", names)
    assert got.splitlines()[0].startswith("FK: fk hot = ") and "disk" not in got
    many = front.relevant("check computer fan speed", names)
    assert 1 <= len(many.splitlines()) <= front.HITS and len(many) <= front.HIT_CHARS
    long = {"fan" + "x" * 90 + str(i): {"does": "check the computer fan speed " + "y" * 80, "run": "f"} for i in range(4)}
    assert len(front.relevant("check computer fan speed", long)) <= front.HIT_CHARS
    assert front.relevant("computer", names) == "" and front.relevant("", names) == ""      # one word is not enough
    assert "FK PRIMER" not in room._primer({"prompt": "push my work to GitHub"}, "UserPromptSubmit", "")


def test_the_ranking_is_unchanged_by_the_speed_up_and_a_prefix_still_counts():
    """`fk what` finds a name by the start of a word ('recyc' -> recycle) and a missing route is still missing."""
    aliases = {"recycle": {"run": "size recycle", "does": "move files to the recycle bin"},
               "push": {"run": "ship push", "does": "send this branch to GitHub"}}
    assert front.rank("recyc", aliases)[0][1] == "recycle"
    assert front.rank("ship push", aliases)[0][1] == "push"
    assert not front.rank("zzzz", aliases)


def test_man_reads_its_files_once_but_notices_a_change(tmp_path):
    f = tmp_path / "m.yaml"
    f.write_text("a: 1\n", encoding="utf-8")
    assert man.load(f) == {"a": 1} and man.load(f) is man.load(f)
    f.write_text("a: 2222\n", encoding="utf-8")
    assert man.load(f) == {"a": 2222}


def test_fk_warns_when_run_from_another_checkout(tmp_path):
    """G5: the installed code runs inside a worktree; the warning says so. The checkout itself gets none."""
    other = tmp_path / "wt"
    (other / "fieldkit").mkdir(parents=True)
    (other / "fieldkit" / "front.py").write_text("")
    (other / ".git").write_text("gitdir: x")
    assert "not the checkout" in front.foreign_checkout(cwd=other, root=front.ROOT)
    assert front.foreign_checkout(cwd=other, root=other) is None
    assert front.foreign_checkout(cwd=tmp_path, root=front.ROOT) is None


CARDS = [{"id": "gorilla-size-recycle", "entry": ["python", "-m", "fieldkit", "size", "recycle", "--json"]},
         {"id": "no-short-name", "entry": ["python", "-m", "fieldkit", "odd", "thing"]},
         {"id": "a-window", "entry": ["powershell", "-File", "x.ps1"]}]
NAMES = {"rm": {"run": "size recycle", "does": "x"}, "recycle": {"run": "size recycle", "does": "x"}}


def test_the_search_names_the_command_to_type_not_the_card():
    """2026-12-24: a local model found the right tool, then typed its card's name; it solved 2 of 10 everyday tasks."""
    text = "Delete a file  (tool)\n    Moves files.\n    NEXT: fieldkit cards show %s\n"
    said = front.name_the_commands(text % "gorilla-size-recycle", CARDS, NAMES)
    assert "NEXT: fk recycle   (its page: fk man recycle)" in said and "cards show" not in said
    assert "NEXT: fieldkit odd thing --help" in front.name_the_commands(text % "no-short-name", CARDS, NAMES)
    assert front.name_the_commands(text % "a-window", CARDS, NAMES) == text % "a-window"
    assert front.name_the_commands(text % "not-a-card", CARDS, NAMES) == text % "not-a-card"


def test_the_words_a_script_searches_come_back_with_commands(monkeypatch, capsys):
    from types import SimpleNamespace

    from fieldkit.desk import finder
    monkeypatch.setattr(finder, "find_binary", lambda: "there")
    monkeypatch.setattr(finder, "snapshot", lambda: "s")
    monkeypatch.setattr(finder, "language", lambda: "en")
    monkeypatch.setattr(finder.findstart, "person", lambda: False)
    monkeypatch.setattr(finder.fkproc, "run", lambda cmd, **kw: SimpleNamespace(
        returncode=0, stdout="    NEXT: fieldkit cards show gorilla-size-find\n", stderr=""))
    assert finder.main(["--", "find"]) == 0
    assert "NEXT: fk find " in capsys.readouterr().out


def test_man_opens_the_command_behind_a_card_name(capsys):
    assert man.main(["gorilla-size-find"]) == 0
    assert "fk find" in capsys.readouterr().out
    assert man.main(["no-such-card-or-command"]) == 2
