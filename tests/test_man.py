"""fk man (I-41): every short name has a page, and every example's recorded output is what the command really prints."""
import pytest

from fieldkit import aliases as A, man

NAMES = A.load(local="/nonexistent")[0]
DATA = man.load()
EXAMPLES = [ex for own in DATA["pages"].values() for ex in own["examples"]]


def test_every_short_name_has_a_page_with_all_sections():
    assert set(DATA["pages"]) == set(NAMES)
    for name in NAMES:
        text = man.page(name, DATA, NAMES)
        for part in ("NAME", "WHAT IT DOES", "HOW", "ERRORS", "SEE ALSO"):
            assert chr(10) + part + chr(10) in chr(10) + text + chr(10), (name, part)


@pytest.mark.parametrize("ex", EXAMPLES, ids=lambda ex: " ".join(ex["args"]))
def test_the_example_prints_what_the_page_says(ex, monkeypatch, tmp_path):
    monkeypatch.setattr(A, "LOCAL", tmp_path / "none.yaml")
    assert man.run_example(ex["args"]) == ex["out"], "python -m fieldkit.man --record"


@pytest.mark.parametrize("word", ["man", "manual", "help"])
def test_manual_and_help_are_man(word, capsys):
    assert A.main([word, "--all"]) == 0
    index = capsys.readouterr().out
    assert all(f"fk {name} " in index for name in A.load()[0])
    assert A.main([word, "push"]) == 0
    assert capsys.readouterr().out.startswith("NAME")


def test_help_after_a_name_is_the_page_and_an_unknown_command_names_the_next(capsys):
    assert A.main(["push", "--help"]) == 0
    assert "SEE ALSO" in capsys.readouterr().out
    assert A.main(["man", "no-such-thing"]) == 2
    assert "fk man" in capsys.readouterr().out
    assert man.page("ship", DATA, NAMES).startswith("NAME")


def test_the_recorder_asks_for_the_whole_output(monkeypatch):
    """L39 / G18.28: the page limit cuts a captured run of a command; the recorder must switch it off."""
    seen = {}

    def fake(cmd, **kw):
        seen.update(kw["env"])
        class Done:
            stdout, stderr = "ok", ""
        return Done()
    monkeypatch.setenv("FIELDKIT_BUDGET", "on")
    monkeypatch.setattr(man.fkproc, "run", fake)
    man.run_example(["man"])
    assert seen["FIELDKIT_BUDGET"] == "off"
