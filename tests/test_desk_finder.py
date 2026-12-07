import os

import pytest

from fieldkit.desk import finder, findlist


def test_the_list_holds_every_kind_and_only_well_formed_lines():
    rows = findlist.text(findlist.export()).splitlines()
    assert rows[0] == findlist.HEADER
    cells = [r.split("\t") for r in rows[1:]]
    assert all(len(c) == 7 and c[0] == f"{c[1]}:{c[0].split(':', 1)[1]}" and c[2] for c in cells)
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
    assert len(calls) == 1 and out.read_text(encoding="utf-8") == findlist.HEADER + "\ntool:a\ttool\ta\ts\ta\tr\t\n"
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


def test_the_shelves_hold_only_what_is_in_the_list(monkeypatch):
    rows = [r.split("\t") for r in findlist.text(findlist.export()).splitlines()[1:]]
    ids = {r[0] for r in rows}
    shelves = [r for r in rows if r[1] == "topic"]
    assert shelves and all(set(r[5].split("|")) <= ids for r in shelves)
    real = findlist.read_yaml
    monkeypatch.setattr(findlist, "read_yaml",
                        lambda p: {"topics": {"Shelf": ["no-such-tool"]}} if p.name == "goals.yaml" else real(p))
    with pytest.raises(ValueError, match="no-such-tool"):
        findlist.export()


def test_install_puts_the_build_where_every_checkout_looks(monkeypatch, tmp_path):
    built = tmp_path / "repo" / "rust" / "fieldkit-find" / "target" / "release" / finder.EXE
    built.parent.mkdir(parents=True)
    built.write_bytes(b"new")
    monkeypatch.setattr(finder.findlist, "ROOT", tmp_path / "repo")
    monkeypatch.setattr(finder.findlist, "fresh", lambda out: out.write_text("list", encoding="utf-8"))
    monkeypatch.setattr(finder, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(finder.Path, "home", lambda: tmp_path / "home")
    target = finder.Path(finder.install()["installed"])
    assert target.read_bytes() == b"new" and target.with_name("fieldkit-find.tsv").is_file()
    assert len(list(target.parent.iterdir())) == 2


def test_a_page_says_what_to_type_what_it_needs_and_what_it_changes(capsys):
    said = finder.page({"id": "x", "title": "Does x", "entry": ["python", "-m", "fieldkit", "x", "--json"], "safety": "read-only",
                        "inputs": [{"name": "path", "required": True, "help": "the folder"},
                                   {"name": "deep", "flag": "--deep", "help": "look deeper"}]})
    assert "Type:  fieldkit x PATH\n" in said and "PATH: the folder" in said and "--deep: look deeper" in said
    assert said.endswith("It only reads.")
    assert finder.page({"id": "y"}).endswith("It can change things on this computer.")
    assert finder.read("tool:hog") == 0 and "Type:  fieldkit hog" in capsys.readouterr().out


def test_reading_never_starts_what_was_found(monkeypatch, capsys):
    started = []
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: started.append(cmd) or 0)
    rows = {f"k:{i}": ["", "", "", "", set(), ref] for i, ref in enumerate(
        ("fieldkit emerge plan a", "fieldkit ship push", "fk man a", "fieldkit size find --help"))}
    monkeypatch.setattr(finder.findlist, "export", lambda: rows)
    assert [finder.read(k) for k in rows] == [0, 0, 0, 0] and finder.read("k:none") == 3
    assert [c[1:] for c in started] == [["-m", "fieldkit", "size", "find", "--help"]]


def test_every_other_search_puts_the_one_search_first(monkeypatch, capsys):
    from fieldkit import agent, cli
    from fieldkit.skills import ondemand
    cat = {"b-skill": (None, "zebra"), "a-skill": (None, "x")}
    asked = []
    found = {"tool": ["tool:lmstudio-log", "tool:no-such"], "skill": ["skill:a-skill", "skill:no-such"]}
    monkeypatch.setattr(finder, "search", lambda words, kind=None: asked.append(kind) or found[kind])
    assert cli.main(["tools", "find", "lmstudoi"]) == 0
    assert "NEXT: fieldkit cards show lmstudio-log" in capsys.readouterr().out
    assert agent.discover("is this docx safe to send", include_drafts=True)[0]["tool"] == "lmstudio-log"
    assert [n for n, _ in ondemand.find(["zebra"], cat)] == ["a-skill", "b-skill"]
    assert asked == ["tool", "tool", "skill"]
    monkeypatch.setattr(finder, "search", lambda words, kind=None: None)          # not built here
    assert cli.main(["tools", "find", "lmstudoi"]) == 3
    assert agent.discover("is this docx safe to send", include_drafts=True)[0]["tool"] != "lmstudio-log"
    assert [n for n, _ in ondemand.find(["zebra"], cat)] == ["b-skill"]


def test_a_search_program_that_hangs_is_no_answer(monkeypatch, tmp_path):
    def hangs(cmd, **kw):
        raise finder.subprocess.TimeoutExpired(cmd, 15)
    monkeypatch.setattr(finder, "find_binary", lambda: tmp_path / "f")
    monkeypatch.setattr(finder.findlist, "fresh", lambda out: tmp_path / "l.tsv")
    monkeypatch.setattr(finder.fkproc, "run", hangs)
    assert finder.search(["x"], "tool") is None


def test_not_built_says_how_to_build(monkeypatch, capsys):
    monkeypatch.setattr(finder, "find_binary", lambda: None)
    assert finder.main(["x"]) == 1
    assert "emerge run fieldkit-find" in capsys.readouterr().err


def test_words_reach_the_program_as_words(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(finder, "find_binary", lambda: tmp_path / "f")
    monkeypatch.setattr(finder.findlist, "fresh", lambda out: tmp_path / "l.tsv")
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: seen.append(cmd[3:]) or 0)
    for argv in ([], ["list", "--all"], ["--json", "a", "b"], ["--show", "tool:a"], ["--", "--json"]):
        assert finder.main(argv) == 0
    assert seen[0][:2] == ["--python", finder.sys.executable] and seen[0][2] == "--lang" and len(seen[0]) == 6
    assert [s[6:] for s in seen[1:]] == [["--words", "list", "--all"], ["--compact", "a", "b"], ["--inspect", "tool:a"], ["--words", "--json"]]


def test_every_language_says_everything_and_names_only_what_exists(monkeypatch):
    spoken = findlist.languages()
    said = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")
    shelved = {name for names in said["topics"].values() for name in names}
    assert {"ro", "es", "pt", "fr", "it", "ca", "gl", "de", "ru"} <= set(spoken)
    for code, doc in spoken.items():
        assert doc["say"].keys() == spoken["ro"]["say"].keys(), code
        assert all(("{typed}" in doc["say"][k]) and ("{found}" in doc["say"][k]) for k in ("corrected", "maybe")), code
        assert doc["topics"].keys() == said["topics"].keys() and shelved <= doc["goals"].keys(), code
        assert not any(c in p for p in [*doc["say"].values(), *sum(doc["goals"].values(), [])] for c in "|\t"), code
        assert not any(";" in p for p in sum(doc["goals"].values(), [])), code
    rows = {r.split("\t")[0]: r.split("\t") for r in findlist.text(findlist.export()).splitlines()[1:]}
    assert rows["lang:ro"][2] == "Română" and "back=Înapoi" in rows["lang:ro"][4].split("|")
    assert "de=mein Computer ist langsam;" in rows["tool:hog"][6]
    with pytest.raises(ValueError, match="no-such-tool"):
        findlist.speak(findlist.export(), {"xx": {"name": "X", "say": {}, "goals": {"no-such-tool": ["x"]}}})


def test_the_language_is_asked_for_then_chosen_then_the_system_s(monkeypatch, tmp_path):
    monkeypatch.setattr(finder, "home", lambda: tmp_path)
    monkeypatch.setattr(finder.sys, "platform", "linux")
    monkeypatch.delenv("FIELDKIT_LANG", raising=False)
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.setenv("LANG", "fr_FR.UTF-8")
    assert finder.language() == "fr_FR.UTF-8"
    (tmp_path / "find-language").write_text("de", encoding="utf-8")
    assert finder.language() == "de"
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    assert finder.language() == "ro"


def test_a_page_in_another_language_says_what_is_still_english():
    card = {"id": "hog", "title": "Does x", "safety": "read-only", "inputs": [{"name": "deep"}]}
    said = finder.page(card, findlist.languages()["ro"], "Plain.")
    assert said.startswith("Calculatorul merge greu\n\nArată ce") and "în engleză" in said and said.endswith("Doar citește.")
    assert "Does x" not in said and finder.page(card, findlist.languages()["de"], "Plain.").split("\n")[2] == "Plain."


def test_everything_on_a_shelf_is_explained_in_short_plain_sentences():
    said = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")
    shelved = {name for names in said["topics"].values() for name in names}
    for does in (said["does"], findlist.languages()["ro"]["does"]):
        assert shelved <= does.keys()
        assert all(len(s.split()) <= 20 for text in does.values() for s in text.split(". "))
    with pytest.raises(ValueError, match="no-such"):
        findlist.explain({}, "en", {"tool:no-such": "x"})


def test_tab_completes_a_person_s_words_only_after_find(monkeypatch):
    from fieldkit import completion
    monkeypatch.setattr(finder, "complete", lambda words: [words[-1] + "!"])
    tree = {"v": {"find": {}, "size": {"v": {"find": {}}}}}
    assert completion.candidates(["fieldkit", "find", "my", "comp"], tree, {}) == ["comp!"]
    assert completion.candidates(["fieldkit", "size", "fi"], tree, {}) == ["find"]


def test_the_shortcut_opens_the_search_and_only_ours_is_removed(tmp_path, capsys):
    from fieldkit.academic import shortcut
    for system, name in (("linux", "fieldkit-find.desktop"), ("darwin", "Find with Fieldkit.command")):
        home = tmp_path / system
        assert shortcut.make(home, system, link=shortcut.FIND)["ok"]
        made = home / "Desktop" / name
        assert "-m fieldkit find" in made.read_text(encoding="utf-8")
        assert shortcut.check(home, system, link=shortcut.FIND)["ok"]
        made.write_text("another program", encoding="utf-8")
        assert shortcut.remove(home, system, link=shortcut.FIND)["kept_not_ours"] == [str(made)]
    assert finder.main(["--shortcut", "--what"]) == 2


def test_opencode_is_given_only_reviewed_tools_and_no_shelves(tmp_path):
    records = findlist.export()
    tools = [r for r in records.values() if r[1] == "tool"]
    kept = finder.carried(records, {"tools": [{"id": "gorilla-size"}]})
    assert len(tools) > 1 and [k for k, r in kept.items() if r[1] == "tool"] == ["tool:gorilla-size"]
    assert any(r[1] == "topic" for r in records.values()) and not any(r[1] in ("topic", "lang") for r in kept.values())
    assert any(r[1] == "build-recipe" for r in kept.values())
    assert finder.carry(opencode=str(tmp_path))["ok"] is False
    assert finder.carry()["ok"] is False
