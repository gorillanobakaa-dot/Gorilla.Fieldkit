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


WORK = {"period": {"from": "2026-12-10T00:34Z", "to": "2026-12-20T10:53Z"}, "events": 49048, "errors": 637,
        "failures": [], "worklist_items": 2,
        "sources": [{"n": 0, "name": "a/zero.jsonl"}],
        "worklist": [
            {"kind": "ci-test-fail", "kinds": ["ci-test-fail"], "area": "ci", "look_first_at": "harness",
             "what": "test tests/test_a.py::test_one", "times": 3, "days": 2,
             "first": "2026-12-18T10:00Z", "first_at": "0:12", "first_words": "FAILED tests/test_a.py::test_one",
             "last": "2026-12-19T12:00Z", "last_at": "0:90", "last_words": "FAILED tests/test_a.py::test_one 7 != 8",
             "promises": 0, "came_back_after_a_promise": 0, "called_fixed": 1, "came_back_after_fixed": 2,
             "promises_for_the_kind": 0, "came_back_after_a_promise_for_the_kind": 0,
             "said": [{"kind": "Done", "time": "2026-12-18T10:01Z", "at": "0:20", "words": "test_one is fixed and merged."}]},
            {"kind": "router-push-by-hand", "kinds": ["router-push-by-hand"], "area": "router", "look_first_at": "model",
             "what": "router-push-by-hand: git push", "times": 6, "days": 3, "first": "2026-12-18T20:47Z", "first_at": "0:30",
             "first_words": "refused", "last": "2026-12-20T10:09Z", "last_at": "0:99", "last_words": "refused",
             "promises": 0, "came_back_after_a_promise": 0, "called_fixed": 0, "came_back_after_fixed": 0,
             "promises_for_the_kind": 0, "came_back_after_a_promise_for_the_kind": 0, "said": []}]}


def test_the_screen_says_each_count_in_a_sentence_and_shows_concrete_failures(where, capsys):
    # owner, 2026-12-20: "47 kinds; 5 came back" on one line and "7 kinds came back" on the screen, and a table of ids
    (where / "relapse.json").write_text(json.dumps(WORK), encoding="utf-8")
    assert relapse.main([], run=none) == 3
    out = capsys.readouterr().out
    assert "2 failures happened more than once" in out and "1 came back after someone wrote, by name" in out
    assert "test_a.py::test_one" in out and "fk relapse todo" in out and "kinds of failure came back" not in out


def test_the_work_list_gives_a_model_the_proof_the_barrier_and_the_next_step(where, capsys):
    (where / "relapse.json").write_text(json.dumps(WORK), encoding="utf-8")
    assert relapse.main(["todo", "--json"], run=none) == 3
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert rows[0]["what"] == "test tests/test_a.py::test_one" and "did not hold" in rows[0]["next"]
    assert rows[1]["barrier"].startswith("yes") and "kept typing" in rows[1]["next"]


def test_the_work_list_is_saved_for_a_person_with_file_and_line(where, capsys):
    (where / "relapse.json").write_text(json.dumps(WORK), encoding="utf-8")
    assert relapse.main(["TODO"], run=none) == 3                 # Caps Lock on is the same command
    doc = (where / "WORKLIST.md").read_text(encoding="utf-8")
    assert "zero.jsonl, line 90" in doc and "test_one is fixed and merged." in doc and "How to read a row" in doc


def test_a_result_without_a_work_list_says_to_read_the_log_again(where, capsys):
    (where / "relapse.json").write_text(json.dumps(RESULT), encoding="utf-8")
    assert relapse.main(["todo"], run=none) == 1
    assert "NEXT: fk relapse FILE" in capsys.readouterr().err


def test_export_writes_tables_a_spreadsheet_and_a_model_can_read(where, capsys):
    # owner, 2026-12-21: "export things that can be processed like a CSV ... pivot tables ... both humans and models"
    import csv
    (where / "relapse.json").write_text(json.dumps(WORK), encoding="utf-8")
    (where / "failures.tsv").write_text(
        "time\tsource:line\trule\tnew\ttext\twhat\n"
        "2026-12-18T10:00Z\t0:12\tci-test-fail\tnew\tFAILED tests/test_a.py::test_one\ttest tests/test_a.py::test_one\n"
        "2026-12-19T12:00Z\t0:90\tci-test-fail\tseen before\t=HYPERLINK(\"x\")\ttest tests/test_a.py::test_one\n",
        encoding="utf-8")
    (where / "promises.tsv").write_text(
        "time\tsource:line\tkind\tabout\thow_linked\tfailures_of_that_rule_after_it\ttext\n"
        "2026-12-18T10:01Z\t0:20\tDone\tci-test-fail\tits words\t1\ttest_one is fixed and merged.\n", encoding="utf-8")
    assert relapse.main(["EXPORT"], run=none) == 0
    out = where / "export"
    assert "failures.csv" in capsys.readouterr().out
    raw = (out / "occurrences.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "the BOM tells Excel the file is UTF-8"
    occ = list(csv.DictReader((out / "occurrences.csv").open(encoding="utf-8-sig")))
    assert [o["what"] for o in occ] == ["test tests/test_a.py::test_one"] * 2
    assert (occ[1]["date"], occ[1]["time"], occ[1]["weekday"], occ[1]["file"], occ[1]["line"]) == (
        "2026-12-19", "12:00", "Sat", "zero.jsonl", "90")
    assert occ[1]["text"].startswith("'="), "a cell that looks like a formula is never run by the spreadsheet"
    fails = list(csv.DictReader((out / "failures.csv").open(encoding="utf-8-sig")))
    assert fails[0]["kind_plain"] == "a test failed on GitHub" and fails[0]["came_back_after_fixed"] == "2"
    assert fails[0]["last_file"] == "zero.jsonl" and fails[0]["last_line"] == "90" and fails[1]["barrier"].startswith("yes")
    prom = list(csv.DictReader((out / "promises.csv").open(encoding="utf-8-sig")))
    assert prom[0]["said_plain"] == "said it was fixed" and prom[0]["file"] == "zero.jsonl"
    day = list(csv.DictReader((out / "by_day.csv").open(encoding="utf-8-sig")))
    assert [(d["date"], d["times"]) for d in day] == [("2026-12-18", "1"), ("2026-12-19", "1")]
    assert json.loads((out / "worklist.json").read_text(encoding="utf-8"))["rows"][0]["what"] == fails[0]["what"]
    guide = (out / "README.md").read_text(encoding="utf-8")
    for name, cols in (("failures.csv", relapse_cols("failures")), ("occurrences.csv", relapse_cols("occurrences"))):
        assert name in guide and all(f"`{c}`" in guide for c in cols), "every column is explained"


def relapse_cols(table):
    from fieldkit.desk import worklist
    return {"failures": worklist.FAILURE_COLS, "occurrences": worklist.OCCURRENCE_COLS}[table]
