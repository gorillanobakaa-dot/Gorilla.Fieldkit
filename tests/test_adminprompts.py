from fieldkit.method import adminprompts


def _tree(tmp_path, listed, code):
    (tmp_path / "fieldkit" / "method").mkdir(parents=True, exist_ok=True)
    (tmp_path / "fieldkit" / "method" / "admin_prompts.yaml").write_text(
        "places:\n" + "".join("  %s: {door: text}\n" % f for f in listed), encoding="utf-8")
    for name, text in code.items():
        (tmp_path / "fieldkit" / name).write_text(text, encoding="utf-8")


def test_repository_list_matches_the_code():
    assert adminprompts.gate(".") is None


def test_planted_unlisted_runas_is_a_finding(tmp_path):
    _tree(tmp_path, [], {"a.py": 'ShellExecuteW(None, "runas", exe, p, None, 1)\n'})
    assert adminprompts.found(tmp_path) == {"fieldkit/a.py"}
    assert "fieldkit/a.py can raise" in adminprompts.gate(tmp_path)


def test_listed_place_passes_and_stale_line_is_a_finding(tmp_path):
    _tree(tmp_path, ["fieldkit/a.py"], {"a.py": "Start-Process x -Verb RunAs\n"})
    assert adminprompts.gate(tmp_path) is None
    _tree(tmp_path, ["fieldkit/a.py"], {"a.py": "x = 1\n"})
    assert "no administrator-prompt call" in adminprompts.gate(tmp_path)


def test_door_none_is_a_finding_and_a_claimed_door_must_be_called(tmp_path):
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "fieldkit" / "method" / "admin_prompts.yaml").write_text(
        "places:\n  fieldkit/a.py: {door: none}\n  fieldkit/b.py: {door: may_ask_admin}\n", encoding="utf-8")
    (tmp_path / "fieldkit" / "a.py").write_text('x("runas")\n', encoding="utf-8")
    (tmp_path / "fieldkit" / "b.py").write_text('x("runas")\n', encoding="utf-8")
    out = adminprompts.gate(tmp_path)
    assert "fieldkit/a.py can raise an administrator prompt and has no door" in out
    assert "fieldkit/b.py lists door" in out
    (tmp_path / "fieldkit" / "b.py").write_text('if may_ask_admin(): x("runas")\n', encoding="utf-8")
    assert "fieldkit/b.py" not in adminprompts.gate(tmp_path)


def test_no_terminal_no_prompt(monkeypatch):
    from fieldkit.core import adminask
    assert adminask.may_ask_admin() is False  # pytest mark is set


def test_who_asked_admin_names_program_parent_and_command():
    from fieldkit.who import askedadmin
    lines = ["100\tpython.exe\tcmd.exe\tpython -m fieldkit.aiclean.cleaner --elevated",
             "101\tgit.exe\tpython.exe\tgit status"]
    r = askedadmin.asked(lines=lines, now=200)
    assert r["total"] == 1 and r["asks"][0]["parent"] == "cmd.exe" and "--elevated" in r["asks"][0]["cmd"]
