"""fk man (I-41): every short name has a page, and every example's recorded output is what the command really prints."""
import pytest

from fieldkit import aliases as A, man, pager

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


def test_the_recorder_stores_the_whole_output_whoever_runs_it(monkeypatch, tmp_path):
    """2026-12-22: run by an agent, the recorder stored '... 8 more lines. Next page:' as a page's example."""
    monkeypatch.setattr(A, "LOCAL", tmp_path / "none.yaml")
    monkeypatch.setenv("FIELDKIT_BUDGET", "on")             # the limit an agent's shell gets, here for certain
    ex = max(EXAMPLES, key=lambda e: len(e["out"]))
    assert len(ex["out"]) > pager.CHARS, "this test needs one example longer than one page of the limit"
    assert man.run_example(ex["args"]) == ex["out"]


def test_recording_named_pages_runs_only_their_examples(monkeypatch, tmp_path, capsys):
    copy = tmp_path / "man.yaml"
    copy.write_bytes(man.DATA.read_bytes())
    ran = []
    monkeypatch.setattr(man, "run_example", lambda args: ran.append(list(args)) or "RECORDED")
    name = next(n for n, own in DATA["pages"].items() if own["examples"])
    assert man.record(copy, names=[name]) == 0
    after = man.load(copy)["pages"]
    assert ran == [ex["args"] for ex in DATA["pages"][name]["examples"]]
    assert all(ex["out"] == "RECORDED" for ex in after[name]["examples"])
    assert all(after[n] == DATA["pages"][n] for n in after if n != name)
    before = copy.read_bytes()
    assert man.record(copy, names=["no-such-page"]) == 2 and copy.read_bytes() == before
    assert "Nothing was written" in capsys.readouterr().out
    assert man.main(["--record", "no-such-page"]) == 2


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
