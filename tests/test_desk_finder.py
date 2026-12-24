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


def test_each_checkout_keeps_its_own_list(tmp_path):
    """A worktree and the main checkout on one computer: neither writes its tools over the other's (2026-12-09)."""
    main, worktree = finder.snapshot_name(tmp_path / "main"), finder.snapshot_name(tmp_path / "wt")
    assert main != worktree and main.startswith("fieldkit-find-2-") and main.endswith(".tsv")
    assert finder.snapshot_name(tmp_path / "main") == main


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


def test_a_page_says_what_to_type_what_it_needs_and_what_it_changes(capsys, monkeypatch):
    monkeypatch.delenv("FIELDKIT_PLAIN_PAGE", raising=False)
    said = finder.page({"id": "x", "title": "Does x", "entry": ["python", "-m", "fieldkit", "x", "--json"], "safety": "read-only",
                        "inputs": [{"name": "path", "required": True, "help": "the folder"},
                                   {"name": "deep", "flag": "--deep", "help": "look deeper"}]})
    assert "Type:  fieldkit x .\n" in said and "the folder (for example: .)" in said and "--deep: look deeper" in said
    assert "PATH" not in said                                                  # never a placeholder to type back
    assert said.endswith("It only reads.")
    assert finder.page({"id": "y"}).endswith("It can change things on this computer.")
    assert finder.read("tool:models-menu") == 0 and "Type:  fieldkit models menu" in capsys.readouterr().out
    assert finder.read("tool:hog") == 0 and "Type:" in capsys.readouterr().out         # a model needs the command
    monkeypatch.setenv("FIELDKIT_PLAIN_PAGE", "1")                                    # the screens of a person do not
    assert finder.read("tool:hog") == 0 and "Type:" not in capsys.readouterr().out     # Fieldkit answers it itself


def test_a_command_typed_in_the_menu_runs_after_one_yes():
    ran = []
    for typed in ("fieldkit web search panda -n 300", "fk web search panda", "cd D:/work; fieldkit web search panda"):
        assert finder.run_command(typed, ask=lambda q: "", run=lambda a: ran.append(a) or 0) == 0
    assert len(ran) == 3 and all({"web", "search", "panda"} <= set(a) for a in ran)
    ran.clear()
    assert finder.run_command("fk web search panda", ask=lambda q: "n", run=ran.append) == 0 and not ran    # no yes, no run
    assert finder.run_command("sync my computers", ask=lambda q: "y", run=ran.append) == finder.NOT_A_COMMAND
    assert finder.run_command("fieldkit web serch panda", ask=lambda q: "y", run=ran.append) == finder.NOT_A_COMMAND
    assert not ran


def test_reading_never_starts_what_was_found(monkeypatch, capsys):
    started = []
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: started.append(cmd) or 0)
    rows = {f"k:{i}": ["", "", "", "", set(), ref] for i, ref in enumerate(
        ("fieldkit emerge plan a", "fieldkit ship push", "fk man a", "fieldkit size find --help"))}
    monkeypatch.setattr(finder.findlist, "export", lambda: rows)
    assert [finder.read(k) for k in rows] == [0, 0, 0, 0] and finder.read("k:none") == 3
    assert [c[1:] for c in started] == [["-m", "fieldkit", "size", "find", "--help"]]
    said = capsys.readouterr().out
    assert "no written steps" not in said and "Type:  fieldkit ship push" in said and "fk man ship" in said
    assert "Its page" not in said


def test_every_other_search_puts_the_one_search_first(monkeypatch, capsys):
    from fieldkit import agent, cli
    from fieldkit.skills import ondemand
    cat = {"b-skill": (None, "zebra"), "a-skill": (None, "x")}
    asked = []
    found = {"tool": ["tool:models-menu", "tool:no-such"], "skill": ["skill:a-skill", "skill:no-such"]}
    monkeypatch.setattr(finder, "search", lambda words, kind=None: asked.append(kind) or found[kind])
    assert cli.main(["tools", "find", "lmstudoi"]) == 0
    assert "NEXT: fieldkit cards show models-menu" in capsys.readouterr().out
    assert agent.discover("is this docx safe to send", include_drafts=True)[0]["tool"] == "models-menu"
    assert [n for n, _ in ondemand.find(["zebra"], cat)] == ["a-skill", "b-skill"]
    assert asked == ["tool", "tool", "skill"]
    monkeypatch.setattr(finder, "search", lambda words, kind=None: None)          # not built here
    assert cli.main(["tools", "find", "lmstudoi"]) == 3
    assert agent.discover("is this docx safe to send", include_drafts=True)[0]["tool"] != "models-menu"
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
    monkeypatch.setattr(finder.findstart, "person", lambda: False)
    monkeypatch.setattr(finder, "find_binary", lambda: tmp_path / "f")
    monkeypatch.setattr(finder.findlist, "fresh", lambda out: tmp_path / "l.tsv")
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: seen.append(cmd[3:]) or 0)
    monkeypatch.setattr(finder.fkproc, "run",               # a text answer is read first: it names the command to type
                        lambda cmd, **kw: seen.append(cmd[3:]) or finder.subprocess.CompletedProcess(cmd, 0, "", ""))
    for argv in ([], ["list", "--all"], ["--json", "a", "b"], ["--show", "tool:a"], ["--", "--json"]):
        assert finder.main(argv) == 0
    assert seen[0][:2] == ["--python", finder.sys.executable] and seen[0][2] == "--lang" and len(seen[0]) == 6
    assert [s[6:] for s in seen[1:]] == [["--words", "list", "--all"], ["--compact", "a", "b"], ["--inspect", "tool:a"], ["--words", "--json"]]
    monkeypatch.setattr(finder.findstart, "person", lambda: True)          # goes on by number instead of copying a command
    assert finder.main(["a", "b"]) == 0 and seen[-1][6:] == ["--guided", "a", "b"]


def test_every_language_says_everything_and_names_only_what_exists(monkeypatch):
    spoken = findlist.languages()
    said = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")
    shelved = {name for names in said["topics"].values() for name in names}
    assert {"ro", "es", "pt", "it"} == set(spoken)
    for code, doc in spoken.items():
        assert doc["say"].keys() == spoken["ro"]["say"].keys(), code
        assert all(("{typed}" in doc["say"][k]) and ("{found}" in doc["say"][k]) for k in ("corrected", "maybe")), code
        assert doc["topics"].keys() == said["topics"].keys() and shelved <= doc["goals"].keys(), code
        assert not any(c in p for p in [*doc["say"].values(), *sum(doc["goals"].values(), [])] for c in "|\t"), code
        assert not any(";" in p for p in sum(doc["goals"].values(), [])), code
    rows = {r.split("\t")[0]: r.split("\t") for r in findlist.text(findlist.export()).splitlines()[1:]}
    assert rows["lang:ro"][2] == "Romanian (Română)" and "back=Înapoi" in rows["lang:ro"][4].split("|")
    assert "es=mi ordenador va lento;" in rows["tool:hog"][6]
    with pytest.raises(ValueError, match="no-such-tool"):
        findlist.speak(findlist.export(), {"xx": {"name": "X", "say": {}, "goals": {"no-such-tool": ["x"]}}})


def test_the_language_is_chosen_else_english_never_the_systems(monkeypatch, tmp_path):
    monkeypatch.setattr(finder, "home", lambda: tmp_path)
    monkeypatch.setattr(finder.sys, "platform", "linux")
    monkeypatch.delenv("FIELDKIT_LANG", raising=False)
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.setenv("LANG", "it_IT.UTF-8")
    assert finder.language() == "en"                          # the computer says Italian: English still (G17.50)
    (tmp_path / "find-language").write_text("es", encoding="utf-8")
    assert finder.language() == "es"
    monkeypatch.setenv("FIELDKIT_LANG", "ro")
    assert finder.language() == "ro"


def test_a_host_default_comes_after_the_choice_and_the_first_line_says_where_from(monkeypatch, tmp_path):
    monkeypatch.setattr(finder, "home", lambda: tmp_path)
    monkeypatch.setattr(finder.sys, "platform", "linux")
    for name in ("FIELDKIT_LANG", "LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LANG", "ro_RO.UTF-8")
    monkeypatch.setenv("FIELDKIT_LANG_DEFAULT", "en")
    assert finder.language_and_source() == ("en", "the program that opened Find")
    (tmp_path / "find-language").write_text("ro", encoding="utf-8")
    code, source = finder.language_and_source()
    assert code == "ro" and str(tmp_path) in source
    assert finder.where_from(code, source).startswith("Language: Romanian (Română), from your choice")
    assert finder.where_from("en_US.UTF-8", "x").startswith("Language: English, from x.")


def test_every_language_has_an_english_name_and_the_menu_shows_it_first():
    for code, doc in findlist.languages().items():
        assert doc.get("english_name"), f"find_languages/{code}.yaml has no english_name"
        shown = findlist.shown_name(doc)
        assert shown == doc["english_name"] if doc["english_name"] == doc["name"] else shown.startswith(doc["english_name"] + " (")


def test_every_language_says_every_screen_word():
    """/find works in every language it offers (owner, 2026-12-09): no screen word falls back to another language."""
    said = findlist.languages()
    every = set().union(*(set(doc["say"]) for doc in said.values()))
    gaps = {code: sorted(every - set(doc["say"])) for code, doc in said.items() if every - set(doc["say"])}
    assert not gaps, f"screen words missing: {gaps}"


def test_a_page_in_another_language_says_what_is_still_english(monkeypatch):
    monkeypatch.setattr(finder.findstart, "starts", lambda: {})    # the page of a tool Fieldkit does not answer itself
    card = {"id": "hog", "title": "Does x", "safety": "read-only", "inputs": [{"name": "deep"}]}
    said = finder.page(card, findlist.languages()["ro"], "Plain.")
    assert said.startswith("Calculatorul merge greu\n\nArată ce") and "în engleză" in said and said.endswith("Doar citește.")
    de = findlist.languages()["es"]
    assert "Does x" not in said and finder.page(card, de, "Plain.").split("\n")[2] == de["does"]["hog"]
    assert finder.page(card, dict(de, does={}), "Plain.").split("\n")[2] == "Plain."     # not explained yet: English


def test_everything_on_a_shelf_is_explained_in_short_plain_sentences():
    said = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")
    shelved = {name for names in said["topics"].values() for name in names}
    for does in (said["does"], findlist.languages()["ro"]["does"]):
        assert shelved <= does.keys()
        assert all(len(s.split()) <= 20 for text in does.values() for s in text.split(". "))
    with pytest.raises(ValueError, match="no-such"):
        findlist.explain({}, "en", {"tool:no-such": "x"})


def test_a_sentence_for_a_command_this_install_lacks_is_skipped_in_the_menu(monkeypatch, tmp_path):
    """Emergency 2026-12-12: the wheel's tree lacked `icons build`, and the menu showed a traceback."""
    records = {"command:a": ["command:a", "command", "a", "", set(), ""]}
    findlist.explain(records, "en", {"command:icons build": "Makes icons.", "command:a": "Does a."}, strict=False)
    assert records["command:a"][6]["does.en"] == ["Does a."] and "command:icons build" not in records
    with pytest.raises(ValueError, match="icons build"):
        findlist.explain(records, "en", {"command:icons build": "Makes icons."})
    findlist.explain(records, "en", {"command:a": "x; y"}, strict=False)          # skipped, no traceback
    with pytest.raises(ValueError, match="command:a"):
        findlist.explain(records, "en", {"command:a": "x; y"})                    # CI still fails on a ;
    # the whole path: a tree without a command that find_plain.txt names, and `fresh` still writes the list
    tree = findlist.ROOT / "fieldkit" / "core" / "cmdtree.json"
    import json
    data = json.loads(tree.read_text(encoding="utf-8-sig"))
    data["v"].pop("icons", None)
    root = tmp_path / "root"
    (root / "fieldkit" / "core").mkdir(parents=True)
    (root / "fieldkit" / "core" / "cmdtree.json").write_text(json.dumps(data), encoding="utf-8")
    import shutil
    for sub in ("desk", "build/pipelines", "emerge/recipes"):
        shutil.copytree(findlist.ROOT / "fieldkit" / sub, root / "fieldkit" / sub)
    shutil.copytree(findlist.ROOT / "skills", root / "skills")
    out = findlist.fresh(tmp_path / "find.tsv", root)
    assert out.is_file() and "command:icons build" not in out.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="icons build"):
        findlist.export(root, strict=True)


def test_the_command_tree_is_built_without_pillow(monkeypatch):
    """The wheel install has no Pillow: `icons` must still import, so its subcommands are in the generated tree."""
    import builtins
    import importlib
    import sys
    real = builtins.__import__

    def no_pil(name, *a, **k):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_pil)
    monkeypatch.delitem(sys.modules, "fieldkit.icons.iconkit", raising=False)
    mod = importlib.import_module("fieldkit.icons.iconkit")
    assert mod.Image is None and "build" in mod.build_parser()._subparsers._group_actions[0].choices
    assert mod.main(["frames", "x.ico"]) == 2                 # needs Pillow: refused in words, no traceback
    monkeypatch.delitem(sys.modules, "fieldkit.icons.iconkit", raising=False)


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


def test_a_sentence_after_fieldkit_or_fk_is_searched_for_a_person_only(monkeypatch, capsys, tmp_path):
    from fieldkit import aliases, cli
    asked = []
    here = [True]
    monkeypatch.setattr(finder, "find_binary", lambda: tmp_path / "f")
    monkeypatch.setattr(finder.findstart, "person", lambda: here[0])
    monkeypatch.setattr(finder, "main", lambda argv: asked.append(argv) or 0)
    assert cli.main(["my", "computer", "is", "hot"]) == 0 and cli.main([]) == 0
    assert aliases.main(["calculatorul", "e", "cald"]) == 0 and aliases.main(["find", "my", "lost", "thing"]) == 0
    assert asked == [["--", "my", "computer", "is", "hot"], [], ["--", "calculatorul", "e", "cald"], ["--", "my", "lost", "thing"]]
    here[0] = False                                          # a script or an agent still gets the error and its code
    assert cli.main(["my", "computer", "is", "hot"]) == 2 and aliases.main(["calculatorul"]) == 2
    assert len(asked) == 4 and "fieldkit find WORDS" in capsys.readouterr().err


def test_a_change_needs_a_person_who_writes_yes(monkeypatch, tmp_path, capsys):
    from fieldkit import agent
    note = tmp_path / "a note.txt"
    note.write_text("x", encoding="utf-8")
    ran = []
    monkeypatch.setattr(agent, "_find_card", lambda name: {"id": name, "entry": ["x", "--json"], "safety": "reversible", "modes": {"preview": ["+", "--plan"]}})
    monkeypatch.setattr(agent, "run", lambda name, inputs, mode="apply", approve=False, cards=None: ran.append((mode, approve, inputs, cards[0]["entry"])) or {"ok": True, "output": "text"})

    def go(*typed, person=True):
        typed = iter(typed)
        return finder.findstart.start("tool:gorilla-size-recycle", "ro", ask=lambda question: next(typed), at_keyboard=lambda: person)
    for typed in (("",), (f'"{note}"', ""), (str(note), "yes"), (str(note), "nu")):
        assert go(*typed) == 0
    assert go(str(note), "da", person=False) == 0 and ran == []
    assert go("no such file", str(note), " DA ") == 0
    assert ran == [("apply", True, {"paths": str(note)}, ["x"])]
    said = capsys.readouterr().out
    assert "Nu s-a schimbat nimic." in said and "Nu găsesc" in said and "Gata." in said


def test_only_what_is_declared_can_be_started_and_it_only_looks_or_has_a_preview(capsys):
    from fieldkit import agent
    assert finder.findstart.start("tool:ship") == 3 and finder.findstart.start("command:ship push") == 3
    words = finder.findstart.SAY
    for code, doc in findlist.languages().items():
        assert words.keys() <= doc["say"].keys(), code
    for name, how in finder.findstart.starts().items():
        card = agent._find_card(name)
        inputs = {i["name"] for i in card.get("inputs") or []}
        assert {*(how.get("inputs") or {}), *(how.get("ask") or {})} <= inputs, name
        assert set((how.get("ask") or {}).values()) <= words.keys(), name
        # "reversible" without system effects is what agent.run starts without an approval: these look things up.
        safe = card["safety"] == "read-only" or how.get("looks") or how.get("answer") or (card.get("modes") or {}).get("preview")
        assert safe or name in {"update-check", "web-search", "web-fetch", "orchestrate-load"}, name


def test_do_it_now_is_offered_only_where_the_tool_runs(monkeypatch):
    from fieldkit import agent
    monkeypatch.setattr(agent, "platform_ok", lambda platforms: not platforms or "windows" in platforms)
    from fieldkit.desk import findstart

    def offered(system):
        monkeypatch.setattr(findstart, "system", lambda: system)
        return {k for k, row in findlist.export().items() if len(row) > 6 and "start" in row[6]}

    here = offered("windows")
    assert "tool:wifi-channels" in here and "tool:update-check" not in here
    # Linux-only, offered on Windows only because Fieldkit answers it there itself (goals.yaml start).
    assert "tool:wifi-doctor" in here and "tool:wifi-doctor" not in offered("darwin")


def test_the_heat_is_said_in_one_plain_sentence(monkeypatch, capsys):
    from fieldkit import admission
    for degrees, want in ((50.4, ("The processor is at 50 degrees.", "That is normal.")), (91, ("That is hot.",)), (None, ("It did not work.",))):
        monkeypatch.setattr(admission, "temperature", lambda d=degrees: d)
        finder.findstart.start("tool:thermal-monitor")
        said = capsys.readouterr().out
        assert all(part in said for part in want), said


def test_what_is_found_is_said_in_everyday_english_and_romanian():
    """Commands have no description anywhere yet; everything else that is new needs a line in find_plain.txt or goals."""
    records = findlist.export()
    lines = findlist.plain_lines()
    assert set(lines["en"]) <= set(records) and set(lines["en"]) == set(lines["ro"]) and len(lines["en"]) > 500
    assert all(0 < len(text.split()) <= 20 for said in lines.values() for text in said.values())
    for code in ("en", "ro"):
        assert records["tool:network"][6][f"does.{code}"] == [lines[code]["tool:network"]]


def test_an_adopted_capture_is_found_through_its_reviewed_card(monkeypatch, tmp_path):
    """Adoption writes a card into tools.yaml (fieldkit/capture/autoadopt.py), so the one list holds it. The captured
    history itself is never a source."""
    from fieldkit.capture import autoadopt
    cdir = tmp_path / "rotate-the-logs"
    cdir.mkdir()
    (cdir / "card.yaml").write_text("- id: rotate-the-logs\n  title: Moves old log files aside\n", encoding="utf-8")
    import yaml
    cards = yaml.safe_load(autoadopt._card_text(cdir, "rotate-the-logs"))
    real = findlist.read_yaml

    def with_the_card(path):
        said = real(path)
        if path.name == "tools.yaml":
            said["tools"] += cards
        return said

    monkeypatch.setattr(findlist, "read_yaml", with_the_card)
    row = findlist.export()["tool:rotate-the-logs"]
    assert row[3] == "Moves old log files aside" and "capture adopted rotate-the-logs" in row[4]
    assert not any("capture" in p.parts and "state" in p.parts for p in findlist.sources())


def test_a_new_command_needs_a_sentence_for_people_and_the_list_of_those_without_only_shrinks():
    listed = (findlist.ROOT / "fieldkit" / "desk" / "find_plain_missing.txt").read_text(encoding="utf-8").splitlines()
    listed = {line for line in listed if line and not line.startswith("#")}
    without = {k for k, row in findlist.export().items() if row[1] == "command" and not (len(row) > 6 and "does.ro" in row[6])}
    assert not without - listed, f"write a line in find_plain.txt for: {sorted(without - listed)}"
    assert not listed - without, f"take these out of find_plain_missing.txt: {sorted(listed - without)}"


def test_a_sentence_that_starts_with_a_command_name_is_still_a_sentence():
    from fieldkit.desk import finder
    assert finder.not_a_subcommand(["wifi", "merge", "prost"])
    for words in (["wifi", "scan"], ["wifi", "help"], ["size", "is", "big"], ["wifi"], ["my", "wifi"]):
        assert not finder.not_a_subcommand(words), words


def test_what_cannot_run_here_gives_no_command_and_a_narrow_window_keeps_words_whole(monkeypatch):
    import sys

    from fieldkit.desk import finder, findstart
    other = "darwin" if sys.platform != "darwin" else "linux"
    said = finder.page({"id": "x", "entry": ["fieldkit", "x"], "platforms": [other]})
    assert "does not work on this computer" in said and "Type:" not in said, said
    monkeypatch.setenv("FIELDKIT_WIDTH", "20")
    assert findstart.fit("1. one two three four five six") == "1. one two three\n   four five six"
    monkeypatch.delenv("FIELDKIT_WIDTH")
    assert findstart.fit("a " * 80) == "a " * 80


def test_the_plain_wifi_check_says_what_it_sees_and_changes_nothing(capsys):
    from types import SimpleNamespace as N

    from fieldkit.desk import findstart
    card = N(name="Wi-Fi", status="Up", connected_ssid="Casa", link="Casa, 5 GHz channel 36, signal 40%, tx 100")
    link = N(alias="Wi-Fi", status="Up", ipv4="192.168.1.2", internet=False)
    findstart.wifi(findstart.SAY, [card], [link])
    said = capsys.readouterr().out
    assert "connected to: Casa" in said and "weak: 40%" in said and "does not answer" in said, said
    assert "No password was read." in said
    findstart.wifi(findstart.SAY, [N(name="Wi-Fi", status="Software off", connected_ssid="", link="")], [])
    assert "switched off" in capsys.readouterr().out
    findstart.wifi(findstart.SAY, [], [])
    assert "could not find a Wi-Fi card" in capsys.readouterr().out


def test_on_windows_the_wifi_row_is_offered_and_its_page_gives_no_command(monkeypatch):
    from fieldkit.desk import finder, findstart
    monkeypatch.setattr(findstart, "system", lambda: "windows")
    monkeypatch.setenv("FIELDKIT_PLAIN_PAGE", "1")
    assert findstart.starts()["wifi-doctor"]["windows"] == "wifi"
    said = finder.page({"id": "wifi-doctor", "entry": ["fieldkit", "wifi", "doctor"], "platforms": ["plan9"]})
    assert "It only reads." in said and "Type:" not in said, said
    monkeypatch.delenv("FIELDKIT_PLAIN_PAGE")        # a model or a script gets the command that works on this system
    full = finder.page({"id": "wifi-doctor", "entry": ["fieldkit", "wifi", "doctor"], "platforms": ["plan9"]})
    assert "Type:  fieldkit find --start tool:wifi-doctor" in full and full.endswith("It only reads."), full


def test_a_tool_fieldkit_answers_itself_shows_no_command_to_type(monkeypatch):
    from fieldkit.desk import finder
    monkeypatch.setenv("FIELDKIT_PLAIN_PAGE", "1")
    card = {"id": "thermal-monitor", "entry": ["fieldkit", "thermal", "monitor"], "safety": "changes",
            "inputs": [{"name": "until_pid", "flag": "--until-pid", "help": "stop when this process ends"}]}
    said = finder.page(card)
    assert "It only reads." in said and "Type:" not in said and "until-pid" not in said, said
    monkeypatch.delenv("FIELDKIT_PLAIN_PAGE")                    # asked by a model or a script: the command and the effect
    full = finder.page(card)
    assert "Type:  fieldkit thermal monitor" in full and full.endswith("It can change things on this computer."), full



def test_the_index_is_built_only_when_the_list_is_newer_than_it(tmp_path, monkeypatch):
    import os

    from fieldkit.desk import finder
    asked = []
    monkeypatch.setattr(finder.fkproc, "run", lambda args, **kw: asked.append(args))
    listed = tmp_path / "list.tsv"
    listed.write_text("x", encoding="utf-8")
    finder.prepared(listed, tmp_path / "exe")
    assert asked == [[str(tmp_path / "exe"), "--snapshot", str(listed), "--prepare"]]
    index = tmp_path / "list.tsv.1-1.idx"
    index.write_bytes(b"x")
    finder.prepared(listed, tmp_path / "exe")
    assert len(asked) == 1
    os.utime(index, (0, 0))                                      # the list is newer than its index again
    finder.prepared(listed, tmp_path / "exe")
    assert len(asked) == 2


def test_a_hint_for_a_model_never_has_an_empty_line_about_the_thing():
    rows = {"command:x": ("command:x", "command", "x", "", [], "fieldkit x", {"does.en": ["Does x."]}),
            "command:y": ("command:y", "command", "y", "Has one", [], "fieldkit y", {"does.en": ["Other."]})}
    kept = finder.carried(rows, {"tools": []})
    assert [kept[key][3] for key in ("command:x", "command:y")] == ["Does x.", "Has one"]


def test_recipe_and_skill_pages_wrap_in_a_narrow_window(monkeypatch, capsys):
    from types import SimpleNamespace

    long_line = "one two three four five six seven eight nine ten eleven twelve"
    rows = {
        "build-recipe:demo": ["build-recipe:demo", "build-recipe", "demo", "x", set(), "fieldkit recipes show demo"],
        "skill:demo": ["skill:demo", "skill", "demo", "x", set(), "fieldkit skills load demo"],
    }
    monkeypatch.setattr(finder.findlist, "export", lambda: rows)
    monkeypatch.setattr(finder.fkproc, "run", lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=long_line + "\n", stderr=""))
    monkeypatch.setenv("FIELDKIT_WIDTH", "40")
    for rid in ("build-recipe:demo", "skill:demo"):
        assert finder.read(rid) == 0
        lines = capsys.readouterr().out.splitlines()
        assert len(lines) >= 2 and all(len(line) <= 40 for line in lines), (rid, lines)


def test_no_menu_entry_is_a_dead_end(monkeypatch, capsys):
    """Walk every entry the list can show for common words, choose "Read how to use it": never "no written steps", never empty."""
    rows = finder.findlist.export()
    monkeypatch.setattr(finder.fkproc, "call", lambda cmd, **kw: 0)
    walked, tools = 0, []
    for word in ("fieldkit", "slow", "wifi", "build", "undo"):
        for rid, row in rows.items():
            if word not in (" ".join(str(x) for x in row[:4]) + rid).lower() or rid.startswith(("skill:", "topic:")):
                continue
            if rid.startswith("tool:"):                    # a tool page is a card read, seconds each; three are walked
                if sum(1 for t in tools if t == rid) or len(tools) >= 3:
                    continue
                tools.append(rid)
            walked += 1
            assert finder.read(rid) in (0, 3)
            said = capsys.readouterr().out
            assert said.strip(), rid
            assert "no written steps" not in said, rid
    assert walked > 20


def test_a_build_recipe_is_shown_in_plain_words():
    row = finder.findlist.export()["build-recipe:fieldkit-find-opencode"]
    said = finder.recipe_page("fieldkit-find-opencode", row)
    assert "Steps (" in said and "How long" in said and "What it changes" in said
    assert "fieldkit emerge run fieldkit-find-opencode" in said
