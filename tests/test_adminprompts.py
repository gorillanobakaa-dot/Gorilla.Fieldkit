from fieldkit.method import adminprompts


def _tree(tmp_path, listed, code):
    (tmp_path / "fieldkit" / "method").mkdir(parents=True, exist_ok=True)
    (tmp_path / "fieldkit" / "method" / "admin_prompts.yaml").write_text(
        "places:\n" + "".join("  %s: {door: none}\n" % f for f in listed), encoding="utf-8")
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
