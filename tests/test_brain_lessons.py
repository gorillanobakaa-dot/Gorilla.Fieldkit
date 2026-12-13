"""G9.19: brain-lessons on a fixture Estate.Memory (never the owner's lessons)."""
import pytest

from fieldkit.brain import lessons

ATOM = """<concept name="{name}">
  <category>{cat}</category><aliases>{aliases}</aliases><symptoms>{sym}</symptoms>
  <when_to_recall>{when}</when_to_recall><wrong_instinct>{wrong}</wrong_instinct>
  <human_rationale>why</human_rationale><execution_logic>how</execution_logic>
  <related>{rel}</related><verified>2026-08-21</verified>
</concept>"""


def atom(root, folder, name, **kw):
    d = root / "Estate.Memory" / folder
    d.mkdir(parents=True, exist_ok=True)
    f = dict(cat=folder, aliases="", sym="", when="always", wrong="guess", rel="")
    f.update(kw)
    (d / f"{name}.xml").write_text(ATOM.format(name=name, **f), encoding="utf-8")


@pytest.fixture()
def estate(tmp_path, monkeypatch):
    atom(tmp_path, "03.SHELL", "Sed_Matches_More", aliases="sed -i, replace in many files", when="BEFORE a global sed",
         wrong="the pattern is safe", rel="[[Missing_One]]")
    atom(tmp_path, "04.SYSTEM", "Background_Process_Memory", sym="memory is gone but no app is open",
         when="when free memory is low and nothing runs", wrong="it must be the browser")
    monkeypatch.setenv("FIELDKIT_BRAIN_DIR", str(tmp_path))
    return tmp_path


def test_find_ranks_the_cue_fields_and_returns_the_two_fields_that_matter(estate):
    h = lessons.find(["global", "sed"])
    assert [x["name"] for x in h] == ["Sed_Matches_More"] and h[0]["when_to_recall"] == "BEFORE a global sed"
    assert h[0]["wrong_instinct"] == "the pattern is safe"
    assert [x["name"] for x in lessons.find(["memory", "gone"])] == ["Background_Process_Memory"]
    assert lessons.find(["zebra", "quartz", "violin"]) == []
    assert lessons.find(['"', "*"]) == []


def test_check_flags_missing_cue_fields_and_unknown_related(estate):
    assert lessons.main(["check"]) == 0                       # a note is not a failure
    notes = lessons.check()
    assert any("Missing_One" in n["what"] for n in notes)
    atom(estate, "03.SHELL", "No_Cue", when="", wrong="")
    (estate / "Estate.Memory" / "03.SHELL" / "Broken.xml").write_text("<concept><x>", encoding="utf-8")
    bad = [n for n in lessons.check() if n["level"] == "fail"]
    assert {n["file"] for n in bad} == {"03.SHELL/No_Cue.xml", "Broken.xml"}
    assert lessons.main(["check"]) == 3


def test_long_atom_is_a_note_then_a_failure(estate):
    atom(estate, "01.BRAIN", "Long_One", sym="word " * 600)
    assert [n["level"] for n in lessons.check() if "Long_One" in n["file"]] == ["note"]
    atom(estate, "01.BRAIN", "Huge_One", sym="word " * 900)
    assert [n["level"] for n in lessons.check() if "Huge_One" in n["file"]] == ["fail"]


def test_list_and_find_exit_codes_and_missing_folder(estate, tmp_path, monkeypatch, capsys):
    assert lessons.main(["list"]) == 0
    assert lessons.main(["find", "sed"]) == 0
    assert lessons.main(["find", "zzzz"]) == 3
    monkeypatch.setenv("FIELDKIT_BRAIN_DIR", str(tmp_path / "gone"))
    capsys.readouterr()
    assert lessons.main(["list"]) == 3
    assert "FIELDKIT_BRAIN_DIR" in capsys.readouterr().err
    assert not (tmp_path / "gone").exists()
