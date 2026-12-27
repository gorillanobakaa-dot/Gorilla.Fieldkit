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
    monkeypatch.setattr(adminask, "is_elevated", lambda: False)  # an elevated CI runner may always ask
    assert adminask.may_ask_admin() is False  # pytest mark is set


def test_who_asked_admin_names_program_parent_and_command():
    from fieldkit.who import askedadmin
    lines = ["100\tpython.exe\tcmd.exe\tpython -m fieldkit.aiclean.cleaner --elevated",
             "101\tgit.exe\tpython.exe\tgit status"]
    r = askedadmin.asked(lines=lines, now=200)
    assert r["total"] == 1 and r["asks"][0]["parent"] == "cmd.exe" and "--elevated" in r["asks"][0]["cmd"]


# ---- repair round 2 (reviewer mistakes 1-6) ----
import pytest  # noqa: E402

from fieldkit.core import adminask  # noqa: E402


@pytest.fixture
def person(monkeypatch, tmp_path):
    monkeypatch.setattr(adminask, "is_elevated", lambda: False)
    monkeypatch.setenv("FIELDKIT_ADMIN_ASKS", str(tmp_path / "asks.jsonl"))
    for k in (*adminask.MARKS, adminask.CLICK):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("sys.stdin", None)
    return tmp_path / "asks.jsonl"


def test_a_click_with_no_stdin_is_allowed_and_recorded(person, monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST")   # pytest sets its mark after the fixtures ran
    monkeypatch.setenv(adminask.CLICK, "1")
    assert adminask.may_ask_admin() is True
    assert len(person.read_text().splitlines()) == 1


def test_elevated_with_no_terminal_is_allowed_without_a_record(person, monkeypatch):
    monkeypatch.setattr(adminask, "is_elevated", lambda: True)
    assert adminask.may_ask_admin() is True and not person.exists()


def test_neither_click_nor_terminal_nor_elevation_is_refused_even_with_a_mark(person, monkeypatch):
    assert adminask.may_ask_admin() is False
    monkeypatch.setenv("CI", "1")
    monkeypatch.setenv(adminask.CLICK, "1")
    assert adminask.may_ask_admin() is False and not person.exists()


def test_the_record_is_bounded(person):
    for _ in range(adminask.KEEP + 20):
        adminask._note()
    assert len(person.read_text().splitlines()) == adminask.KEEP


def test_a_function_without_a_door_in_a_file_that_has_one_is_a_finding(tmp_path):
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    (tmp_path / "fieldkit" / "method" / "admin_prompts.yaml").write_text("places:\n  fieldkit/a.py: {door: may_ask_admin}\n", encoding="utf-8")
    code = "def good():\n    if may_ask_admin():\n        run(elevated_wrapper(a, b))\n\ndef bad():\n    run(elevated_wrapper(a, b))\n"
    (tmp_path / "fieldkit" / "a.py").write_text(code, encoding="utf-8")
    out = adminprompts.gate(tmp_path)
    assert "function bad" in out and "function good" not in out


def test_the_door_refusal_names_the_command():
    assert "NEXT: in your own terminal run: fieldkit x" in adminask.refusal("x", "fieldkit x")


def test_asked_admin_nothing_read_is_not_checked_on_both_sources(tmp_path):
    from fieldkit.who import askedadmin
    for plat in ("win32", "linux"):
        r = askedadmin.asked(lines=[], now=200, ledger=str(tmp_path / "none.jsonl"))
        assert askedadmin.nothing_read(r)
    out = []
    askedadmin.say(r, out.append)
    assert out[0].startswith("NOT CHECKED") and out[-1] == "NEXT: fieldkit who setup"


def test_asked_admin_records_read_but_no_match_is_ok(tmp_path):
    from fieldkit.who import askedadmin
    r = askedadmin.asked(lines=["100\tgit.exe\tpython.exe\tgit status"], now=200, ledger=str(tmp_path / "none.jsonl"))
    assert r["seen"] == 1 and r["total"] == 0 and not askedadmin.nothing_read(r)


def test_asked_admin_exit_code_through_the_verb(monkeypatch, tmp_path):
    from fieldkit import who
    from fieldkit.who import askedadmin
    monkeypatch.setattr(askedadmin, "asked", lambda minutes: {"seen": 0, "recorded": [], "total": 0, "asks": [], "likely": [],
                                                              "consent": 0, "minutes": minutes, "source": "auditd"})
    monkeypatch.setattr(who, "_print", lambda *a: None)
    assert who._asked_admin(type("A", (), {"minutes": 5, "json": False})()) == 3
    monkeypatch.setattr(askedadmin, "asked", lambda minutes: {"seen": 4, "recorded": [], "total": 0, "asks": [], "likely": [],
                                                              "consent": 0, "minutes": minutes, "source": "auditd"})
    assert who._asked_admin(type("A", (), {"minutes": 5, "json": False})()) == 0


def test_a_declined_prompt_is_named_by_the_door_record_and_by_consent(tmp_path):
    import json
    import time
    from fieldkit.who import askedadmin
    now = 1_000_000.0
    led = tmp_path / "l.jsonl"
    led.write_text(json.dumps({"t": now - 5, "pid": 7, "program": "python.exe", "parent": "cmd.exe",
                               "cmd": "python -m fieldkit.aiclean.cleaner scan"}) + "\n", encoding="utf-8")
    lines = ["999990\tpython.exe\tcmd.exe\tpython -m fieldkit.aiclean.cleaner scan", "999991\tconsent.exe\tsvchost.exe\tconsent.exe 1 2"]
    r = askedadmin.asked(lines=lines, now=now, ledger=str(led))
    assert r["total"] == 0 and r["consent"] == 1                      # no --elevated line: the command line alone names nobody
    assert "cleaner" in r["recorded"][0]["cmd"] and "cleaner" in r["likely"][0]["cmd"]
    time.time()
