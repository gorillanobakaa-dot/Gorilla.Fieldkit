"""G19.199: a clean start runs in the order map, harvest, clean, record; each later step refuses out of order.
The order is for the slate of EVERY tool before a lesson: one tool alone and the everyday cleans are never refused."""
import types

import pytest

from fieldkit.aiclean import cli, order
from fieldkit.capture import cleanslate


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.mapper.out_root", lambda: str(tmp_path))
    return str(tmp_path)


def _start(**over):
    return types.SimpleNamespace(**{"action": "start", "dry_run": False, "dispose": None, **over})


def test_the_order_is_data():
    assert [r["id"] for r in order.steps()] == ["map", "harvest", "clean", "record"]


def test_each_step_refuses_while_an_earlier_one_is_open(root, capsys):
    for step in ("harvest", "clean"):
        assert order.check(step, root) == 3
        assert "NEXT: " + order.steps()[0]["command"] in capsys.readouterr().err
    order.mark("map", root)
    assert order.check("clean", root) == 3
    assert "NEXT: fieldkit aiclean order done harvest" in capsys.readouterr().err
    order.mark("harvest", root)
    assert order.check("clean", root) == 0
    assert order.check("record", root) == 3
    assert "fieldkit aiclean slate" in capsys.readouterr().err


def test_a_step_is_marked_done_only_in_order(root, capsys):
    assert cli.main(["order", "done", "harvest"]) == 3
    assert "NEXT: fieldkit aiclean map" in capsys.readouterr().err
    assert order.done(root) == set()
    order.mark("map", root)
    assert cli.main(["order", "done", "harvest"]) == 0
    assert order.done(root) == {"map", "harvest"}


def test_slate_out_of_order_changes_nothing(root, capsys, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: pytest.fail("cleaner ran"))
    assert cli.main(["slate"]) == 3
    assert cli.main(["slate", "--yes", "--include-state"]) == 3
    assert "NEXT:" in capsys.readouterr().err


def test_slate_in_order_marks_clean_and_record_opens(root, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: 0)
    order.mark("map", root)
    order.mark("harvest", root)
    assert cli.main(["slate"]) == 0
    assert order.check("record", root) == 0


def test_preview_needs_no_order(root, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: 0)
    assert cli.main(["slate", "--preview"]) == 0
    assert order.done(root) == set()


@pytest.mark.parametrize("words", (["slate", "--only", "cursor"], ["slate", "--only=cursor,kiro", "--yes"],
                                   ["tidy"], ["leftovers"], ["uninstall"], ["menu"]))
def test_one_tool_alone_and_the_everyday_cleans_are_never_refused(root, monkeypatch, words):
    ran = []
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: ran.append(a) or 0)
    assert cli.main(words) == 0
    assert ran == [cli.VERBS[words[0]] + words[1:]]      # the cleaner got the person's own words
    assert order.done(root) == set()        # an everyday clean is not the lesson's clean slate: it marks nothing


def test_a_lesson_waits_only_for_a_clean_start_somebody_began(root, capsys, monkeypatch):
    ran = []
    monkeypatch.setattr(cleanslate, "cmd", lambda a: ran.append(a.action) or 0)
    assert cleanslate.cmd_in_order(_start()) == 0            # nothing begun: a lesson starts as it always did
    order.mark("map", root)
    assert cleanslate.cmd_in_order(_start()) == 0            # a look at the map begins nothing
    assert ran == ["start", "start"]
    order.mark("map", root)
    order.mark("harvest", root)
    assert cleanslate.cmd_in_order(_start()) == 3            # harvest kept, slate not run: the lesson waits
    assert "NEXT: fieldkit aiclean slate" in capsys.readouterr().err
    assert ran == ["start", "start"]
    assert cleanslate.cmd_in_order(_start(dry_run=True)) == 0     # a dry run and a dispose are never held
    assert cleanslate.cmd_in_order(_start(action="clean")) == 0
    assert order.done(root) == {"map", "harvest"}


def test_a_started_lesson_uses_up_the_marks_and_a_failed_start_keeps_them(root, monkeypatch):
    for step in ("map", "harvest", "clean"):
        order.mark(step, root)
    monkeypatch.setattr(cleanslate, "cmd", lambda a: 1)
    assert cleanslate.cmd_in_order(_start()) == 1
    assert order.done(root) == {"map", "harvest", "clean"}
    monkeypatch.setattr(cleanslate, "cmd", lambda a: 0)
    assert cleanslate.cmd_in_order(_start()) == 0
    assert order.done(root) == set()
    assert order.check("clean", root) == 3                   # the next lesson needs its own harvest


def test_a_computer_that_never_used_the_order_gets_no_file(root, tmp_path, monkeypatch):
    monkeypatch.setattr(cleanslate, "cmd", lambda a: 0)
    assert cleanslate.cmd_in_order(_start()) == 0
    assert list(tmp_path.iterdir()) == []


def test_help_is_shown_and_marks_nothing(root, capsys):
    assert cli.main(["order", "--help"]) == 0          # every short name answers --help (tests/test_aliases.py)
    assert "order done STEP" in capsys.readouterr().out
    assert cli.main(["order", "done", "map", "--help"]) == 0
    assert order.done(root) == set()
