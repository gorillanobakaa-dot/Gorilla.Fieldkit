"""fk relapse: the screen a person sees (fieldkit/desk/relapse.py). The counting itself is tested in rust/gorilla-audit."""
import json

import pytest

from fieldkit.desk import audit, relapse

RESULT = {"period": {"from": "2026-12-10T00:34Z", "to": "2026-12-20T10:53Z"}, "events": 47908, "errors": 637,
          "failures": [{"rule": "tool-usage", "after_first_promise": 0, "after_called_fixed": 0},
                       {"rule": "main-red", "after_first_promise": 34, "after_called_fixed": 43},
                       {"rule": "a-new-rule", "after_first_promise": 2, "after_called_fixed": 0}],
          "jobs": {"extra_starts": 293, "started_again": [{"brief": "x", "starts": 82}]},
          "sources": [{"name": "shot.png", "note": "not text"}, {"name": "big/old.db", "note": "stopped early"}]}


@pytest.fixture
def where(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_RELAPSE_DIR", str(tmp_path))
    return tmp_path


def none(args):
    raise AssertionError(f"the program must not run: {args}")


def test_the_screen_names_what_came_back_worst_first(where, capsys):
    (where / "relapse.json").write_text(json.dumps(RESULT), encoding="utf-8")
    assert relapse.main([], run=none) == 3
    out = capsys.readouterr().out
    assert "2 kinds of failure came back" in out and "a command typed wrongly" not in out
    assert out.index("the main branch was broken") < out.index("a-new-rule")     # an unknown rule is shown, not hidden
    assert "293" in out and "82" in out
    assert "old.db: stopped early" in out and "shot.png" not in out


def test_nothing_read_yet_says_what_to_type(where, capsys):
    assert relapse.main([], run=none) == 0
    assert "fk relapse FILE" in capsys.readouterr().out


def test_a_wrong_name_never_starts_the_program(where, capsys):
    assert relapse.main(["nope.md"], run=none) == 2
    assert "NEXT: fk relapse" in capsys.readouterr().err


def test_a_path_is_scanned_into_the_state_folder_and_shown(where, tmp_path, capsys):
    log, seen = tmp_path / "s.md", []
    log.write_text("x", encoding="utf-8")

    def run(args):
        seen.append(args)
        (where / "relapse.json").write_text(json.dumps(RESULT), encoding="utf-8")
        return 3
    assert relapse.main([str(log)], run=run) == 3
    assert seen == [["relapse", "scan", str(log), "--out", str(where)]] and "main branch" in capsys.readouterr().out


def test_a_failed_scan_shows_no_old_result(where, tmp_path, capsys):
    log = tmp_path / "s.md"
    log.write_text("x", encoding="utf-8")
    (where / "relapse.json").write_text(json.dumps(RESULT), encoding="utf-8")
    assert relapse.main([str(log)], run=lambda a: 1) == 1
    assert "came back" not in capsys.readouterr().out


def test_the_programs_own_verbs_pass_unchanged(where, monkeypatch):
    seen = []
    monkeypatch.setattr(audit, "engine", lambda a: seen.append(a) or 0)
    assert audit.main(["relapse", "scan", "a.md", "--out", "d"]) == 0
    assert seen == [["relapse", "scan", "a.md", "--out", "d"]]


def test_undo_knows_the_debt_book():
    assert audit.written_paths(["relapse", "pay", "x", "--ledger", "book.tsv", "--repo", "."]) == ["book.tsv"]


def test_an_installed_copy_without_the_command_is_passed_over(monkeypatch, tmp_path, capsys):
    old, new, seen = tmp_path / "old", tmp_path / "new", []
    monkeypatch.setattr(audit, "binaries", lambda: [old, new])
    monkeypatch.setattr(audit, "knows", lambda exe, command: exe == new)
    monkeypatch.setattr(audit.fkproc, "call", lambda cmd, **kw: seen.append(cmd) or 0)
    assert audit.engine(["relapse", "rules"]) == 0 and seen == [[str(new), "relapse", "rules"]]
    monkeypatch.setattr(audit, "binaries", lambda: [old])
    monkeypatch.setattr(audit, "update_itself", lambda command: None)    # a test never builds the real program
    assert audit.engine(["relapse", "rules"]) == 1 and "older than this command" in capsys.readouterr().err


def test_a_file_with_no_session_in_it_is_never_shown_as_all_clear(where, capsys):
    # owner, 2026-12-20: a written report (not a session log) read as "0 kinds of failure; 0 events"
    (where / "relapse.json").write_text(json.dumps({"period": {}, "events": 0, "errors": 0, "failures": []}),
                                        encoding="utf-8")
    assert relapse.screen(where) == 3
    out = capsys.readouterr().out
    assert "No session was found" in out and "0 kinds of failure" not in out
