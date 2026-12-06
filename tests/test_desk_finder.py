import os

import pytest

from fieldkit.desk import finder, findlist


def test_the_list_holds_every_kind_and_only_well_formed_lines():
    rows = findlist.text(findlist.export()).splitlines()
    assert rows[0] == findlist.HEADER
    cells = [r.split("\t") for r in rows[1:]]
    assert all(len(c) == 6 and c[0] == f"{c[1]}:{c[0].split(':', 1)[1]}" and c[2] for c in cells)
    assert len({c[0] for c in cells}) == len(cells)
    assert {"tool", "command", "procedure", "pipeline", "build-recipe", "skill"} <= {c[1] for c in cells}


def test_a_phrase_for_a_tool_that_does_not_exist_is_an_error(monkeypatch):
    real = findlist.read_yaml
    monkeypatch.setattr(findlist, "read_yaml", lambda p: {"goals": {"no-such-tool": ["x"]}} if p.name == "goals.yaml" else real(p))
    with pytest.raises(ValueError, match="no-such-tool"):
        findlist.export()


def test_the_list_is_written_again_only_when_a_source_is_newer(tmp_path, monkeypatch):
    source, out = tmp_path / "s.yaml", tmp_path / "new" / "list.tsv"
    source.write_text("x", encoding="utf-8")
    calls = []
    monkeypatch.setattr(findlist, "sources", lambda root: [source])
    monkeypatch.setattr(findlist, "export", lambda root: calls.append(1) or {"tool:a": ["tool:a", "tool", "a", "s", {"a"}, "r"]})
    findlist.fresh(out)
    findlist.fresh(out)
    assert len(calls) == 1 and out.read_text(encoding="utf-8") == findlist.HEADER + "\ntool:a\ttool\ta\ts\ta\tr\n"
    later = out.stat().st_mtime + 10
    os.utime(source, (later, later))
    findlist.fresh(out)
    assert len(calls) == 2
    # A broken source keeps the old list instead of taking the search away.
    os.utime(source, (later + 10, later + 10))

    def broken(root):
        raise ValueError("bad yaml")
    monkeypatch.setattr(findlist, "export", broken)
    assert findlist.fresh(out).is_file()
    with pytest.raises(ValueError):
        findlist.fresh(tmp_path / "none.tsv")


def test_not_built_says_how_to_build(monkeypatch, capsys):
    monkeypatch.setattr(finder, "find_binary", lambda: None)
    assert finder.main(["x"]) == 1
    assert "emerge run fieldkit-find" in capsys.readouterr().err


def test_words_reach_the_program_as_words(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(finder, "find_binary", lambda: tmp_path / "f")
    monkeypatch.setattr(finder.findlist, "fresh", lambda out: tmp_path / "l.tsv")
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: seen.append(cmd[3:]) or 0)
    for argv in ([], ["list", "--all"], ["--json", "a", "b"], ["--show", "tool:a"]):
        assert finder.main(argv) == 0
    assert seen == [[], ["--words", "list", "--all"], ["--compact", "a", "b"], ["--inspect", "tool:a"]]
