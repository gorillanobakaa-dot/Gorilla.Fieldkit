"""P170: `rsi` is the tree over capture and learning; every name answers and every old name still works."""
import pytest

from fieldkit import cli
from fieldkit.method import rsi

NAMES = {"capture": ["capture", "status"], "mistakes": ["lessons", "rate"],
         "share": ["lessons", "wire"], "repairs": ["keeper", "repairs"], "floors": ["goals", "show"]}


def _exit(args):
    try:
        return cli.main(args)
    except SystemExit as e:
        return e.code


@pytest.mark.parametrize("name", sorted(NAMES))
def test_every_name_runs_the_command_that_exists(name):
    ran = []
    assert rsi.main([name], run=lambda cmd: ran.append(cmd) or 0) == 0
    assert ran == [NAMES[name]]


def test_typed_words_replace_the_default():
    assert rsi.command(["mistakes", "dont", "guard"]) == ["lessons", "dont", "guard"]


def test_the_tree_shows_every_name(capsys):
    assert _exit(["rsi"]) == 0
    out = capsys.readouterr().out
    assert all(f"\n  {name} " in out for name in NAMES)


@pytest.mark.parametrize("args", [["rsi", n, "--help"] for n in sorted(NAMES)] +
                         [["keeper", "--help"], ["capture", "--help"], ["lessons", "--help"], ["goals", "--help"]])
def test_every_new_and_old_name_answers(args):
    assert _exit(args) in (0, None)


def test_an_unknown_name_says_the_names(capsys):
    assert _exit(["rsi", "nothing"]) == 2
    assert "capture, mistakes, share, repairs, floors" in capsys.readouterr().err


def test_the_page_names_the_one_lesson_store():
    page = (cli.Path(__file__).resolve().parents[1] / "docs" / "RSI.md").read_text(encoding="utf-8")
    assert "fieldkit/method/mistakes.yaml" in page
    assert all(f"fk rsi {name}" in page for name in NAMES)
