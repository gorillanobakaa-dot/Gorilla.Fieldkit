"""G17.29 wave 3: `fk relapse` (screen, todo, export, week, open, --json) and `fk relapse verify` run from the Rust program
with the same answers as the old Python readers (fieldkit/desk/relapse.py, worklist.py, forensic.py), field by field,
on a fixture log (tests/fixtures/relapse_w3, no owner data). The old readers stay; nothing here deletes or shrinks them.

Known, written differences: the Rust screens are plain text (the framed terminal screen is the TUI wave); VERIFY.md says
"gorilla-audit relapse verify" where the Python one says "a second reader in Python"; Python writes CRLF on Windows."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "relapse_w3"
CRATE = ROOT / "rust" / "gorilla-audit"
PRICES = FIX / "prices.json"
MISTAKES = FIX / "mistakes.yaml"
WEEK = ROOT / "fieldkit" / "desk" / "relapse_week.yaml"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and subprocess.run([str(c), "help", "relapse"], capture_output=True, text=True).stdout.count("verify DIR"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-3 verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args):
    r = subprocess.run([str(EXE), "relapse", *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


def py(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    d = tmp_path_factory.mktemp("w3") / "result"
    code, out, err = rust("scan", FIX / "session.jsonl", "--out", d, "--prices", PRICES)
    assert code in (0, 3), out + err
    (d / "inputs.json").write_text(json.dumps([str(FIX / "session.jsonl")]), encoding="utf-8")
    return d


@pytest.fixture
def two(scanned, tmp_path):
    """The same result folder twice: one for the old reader, one for the Rust one."""
    a, b = tmp_path / "py", tmp_path / "rs"
    shutil.copytree(scanned, a)
    shutil.copytree(scanned, b)
    return a, b


@pytest.fixture(autouse=True)
def fixture_register(monkeypatch):
    from fieldkit.desk import worklist
    orig = worklist.known_mistakes
    monkeypatch.setattr(worklist, "known_mistakes", lambda path=MISTAKES: orig(MISTAKES))
    monkeypatch.delenv("FK_ECHO", raising=False)
    return worklist


COLS = ["kind", "area", "look_first_at", "what", "times", "days", "files_count", "first", "first_at", "last", "last_at", "promises",
        "came_back_after_a_promise", "called_fixed", "came_back_after_fixed", "promises_for_the_kind",
        "came_back_after_a_promise_for_the_kind", "first_words", "last_words", "kinds"]


def _row(kind, what, times, last_words, **more):
    row = {"kind": kind, "kinds": [kind], "area": "ci", "look_first_at": "model", "what": what, "times": times, "days": 2, "files_count": 1,
           "first": "2026-12-10T09:30Z", "first_at": "0:7", "first_words": last_words, "last": "2026-12-12T10:02Z", "last_at": "0:90",
           "last_words": last_words, "promises": 0, "came_back_after_a_promise": 0, "called_fixed": 0, "came_back_after_fixed": 0,
           "promises_for_the_kind": 0, "came_back_after_a_promise_for_the_kind": 0, "files": [{"source": 0, "name": "zero.jsonl", "times": times}]}
    row.update(more)
    return row


@pytest.fixture
def handmade(tmp_path):
    """A result written by hand: every branch of the work list (fixed and back, promised, guard, register match, the kind only,
    never promised), and rows only the .tsv file has (the Python reader sees them as text)."""
    d = tmp_path / "hand"
    d.mkdir()
    rows = [
        _row("ci-test-fail", "test tests/test_one.py::test_one", 5, "first error: tests/test_one.py::test_one AssertionError expected 3", called_fixed=1, came_back_after_fixed=3,
             said=[{"kind": "Done", "time": "2026-12-11T08:00Z", "at": "0:50", "words": "test_one is fixed and merged."}]),
        _row("tool-timeout", "tool-timeout: fieldkit guard build", 4, "Command timed out after 120s", promises=1, came_back_after_a_promise=2,
             said=[{"kind": "Promise", "time": "2026-12-11T08:00Z", "at": "0:51", "words": "I will fix the timeout, \"quoted\", =danger"}]),
        _row("router-unknown-command", "router-unknown-command: fieldkit nosuchverb", 3, "error: unknown-fieldkit-command nosuchverb", kinds=["gate-x", "router-unknown-command"]),
        _row("ci-timeout", "a check ran out of time somewhere", 2, "the build shard took far too long", promises_for_the_kind=2, came_back_after_a_promise_for_the_kind=1),
        _row("tool-traceback", "traceback in nowhere_special.py", 2, "Traceback (most recent call last) nowhere_special"),
    ]
    res = {"period": {"from": "2026-12-10T09:30Z", "to": "2026-12-12T10:02Z"}, "events": 1234, "errors": 9, "calls": 50, "worklist": rows, "worklist_items": 6,
           "sources": [{"n": 0, "name": "C:\\logs\\zero.jsonl"}, {"n": 1, "name": "other-computer/other.jsonl", "note": "READ IN PART"}], "failures": [{"rule": "ci-test-fail", "area": "ci"}],
           "ledger": {"outcomes": {"ok": 40, "failed": 5, "refused by a guard": 3, "timed out": 2}}, "usage": {"usd_at_list_price": 12.5},
           "same_command_again_after_it_failed": [{"times": 3}, {"times": 1}], "jobs": {"extra_starts": 12000, "started_again": [{"starts": 7}]}}
    (d / "relapse.json").write_text(json.dumps(res), encoding="utf-8")
    third = _row("tool-missing-path", "a sixth failure only the table has", 2, "no such file")
    third["kinds"] = "tool-missing-path tool-x"
    with (d / "worklist.tsv").open("w", encoding="utf-8", newline="") as f:
        f.write("\t".join(COLS) + "\n")
        for r in [*rows[:2], third]:
            f.write("\t".join(" ".join(r[c]) if isinstance(r[c], list) else str(r[c]) for c in COLS) + "\n")
    (d / "failures.tsv").write_text("time\tsource:line\trule\tnew\ttext\twhat\n"
        "2026-12-10T09:30Z\t0:7\tci-test-fail\tnew\t=HYPERLINK(\"x\"), a \"quote\"\ttest tests/test_one.py::test_one\n"
        "2026-12-11T09:31Z\t1:8\ttool-timeout\tseen before\t-minus words\ttool-timeout: fieldkit guard build\n"
        "bad-time\t\ttool-timeout\tnew\t\t\n", encoding="utf-8")
    (d / "promises.tsv").write_text("time\tsource:line\tkind\tabout\thow_linked\tfailures_of_that_rule_after_it\ttext\n"
        "2026-12-11T08:00Z\t0:50\tDone\tci-test-fail\tnamed\t3\ttest_one is fixed, and merged\n"
        "2026-12-11T08:01Z\t0:51\tNever\tzz-unknown\tkind\t0\t@later\n", encoding="utf-8")
    return d


def same_text(a, b, folders):
    for f, tag in folders:
        a, b = a.replace(str(f), tag), b.replace(str(f), tag)
    assert a.strip() == b.strip()


def test_the_scan_of_the_fixture_has_work_to_compare(scanned):
    r = json.loads((scanned / "relapse.json").read_text(encoding="utf-8"))
    assert r["events"] > 10 and r["worklist"], "the fixture must give the screens something to say"
    assert any(w.get("said") for w in r["worklist"]) or r["worklist_items"] >= 1


def test_the_screen_is_the_same(two, monkeypatch):
    from fieldkit.desk import relapse
    a, b = two
    pc, pout, _ = py(relapse.screen, a)
    rc, rout, _ = rust("show", b)
    assert (pc, pout.strip()) == (rc, rout.strip()) and "WHAT TO TYPE NEXT" in rout


def test_the_screen_of_nothing_and_of_a_log_without_a_session_is_the_same(tmp_path):
    from fieldkit.desk import relapse
    empty = tmp_path / "empty"
    empty.mkdir()
    assert py(relapse.screen, empty)[:2] == (rust("show", empty)[0], rust("show", empty)[1].rstrip("\n") + "\n") or \
        py(relapse.screen, empty)[1].strip() == rust("show", empty)[1].strip()
    (empty / "relapse.json").write_text(json.dumps({"period": {}, "events": 0, "errors": 0, "failures": []}), encoding="utf-8")
    p, r = py(relapse.screen, empty), rust("show", empty)
    assert (p[0], p[1].strip()) == (r[0], r[1].strip()) and r[0] == 3


def test_the_old_shaped_result_without_a_work_list_is_the_same(tmp_path):
    from fieldkit.desk import relapse
    d = tmp_path / "old"
    d.mkdir()
    res = {"period": {"from": "2026-12-01T00:00Z", "to": "2026-12-09T00:00Z"}, "events": 12345, "errors": 7,
           "failures": [{"rule": f"r{i}", "after_first_promise": i, "after_called_fixed": 20 - i} for i in range(12)] + [{"rule": "tool-timeout"}],
           "jobs": {"extra_starts": 9, "started_again": [{"starts": 4}]}, "sources": [{"n": 0, "name": "C:\\x\\log.jsonl", "note": "READ IN PART"}, {"n": 1, "name": "p.png", "note": "not text"}]}
    (d / "relapse.json").write_text(json.dumps(res), encoding="utf-8")
    p, r = py(relapse.screen, d), rust("show", d)
    assert (p[0], p[1].strip()) == (r[0], r[1].strip())
    assert "and 4 more kinds" in r[1] and "Not read whole" .upper() in r[1]


def test_json_and_open_are_the_same(two):
    from fieldkit.desk import relapse
    a, b = two
    os.environ["FIELDKIT_RELAPSE_DIR"] = str(a)
    try:
        pj = py(relapse.main, ["--json"], lambda a: 0)
        po = py(relapse.main, ["open"], lambda a: 0)
    finally:
        del os.environ["FIELDKIT_RELAPSE_DIR"]
    assert json.loads(pj[1]) == json.loads(rust("json", b)[1])
    assert po[1].strip() == rust("open", b)[1].strip() and po[0] == 0
    empty = b.parent / "none"
    empty.mkdir()
    assert json.loads(rust("json", empty)[1]) == {"read": False}


def test_the_work_list_for_a_model_is_the_same_field_by_field(two):
    from fieldkit.desk import relapse
    a, b = two
    pc, pout, _ = py(relapse.todo, a, ["--json"])
    rc, rout, _ = rust("todo", b, "--format", "json", "--mistakes", MISTAKES)
    assert pc == rc == 3
    assert json.loads(pout) == json.loads(rout)
    assert any(x["barrier"] != "no" for x in json.loads(rout)["rows"]), "the fixture must exercise the barrier"


def test_the_work_list_for_a_person_is_the_same(two):
    from fieldkit.desk import relapse
    a, b = two
    pc, pout, _ = py(relapse.todo, a, [])
    rc, rout, _ = rust("todo", b, "--mistakes", MISTAKES)
    assert pc == rc
    same_text(pout, rout, [(a, "DIR"), (b, "DIR")])
    assert (a / "WORKLIST.md").read_text(encoding="utf-8") == (b / "WORKLIST.md").read_text(encoding="utf-8")


def test_the_barrier_of_the_real_register_is_the_same(two, monkeypatch, fixture_register):
    """The real fieldkit/method/mistakes.yaml goes through the Rust YAML reader and the Python one: same barrier of every row."""
    from fieldkit.desk import relapse
    monkeypatch.undo()
    a, b = two
    real = ROOT / "fieldkit" / "method" / "mistakes.yaml"
    pc, pout, _ = py(relapse.todo, a, ["--json"])
    rc, rout, _ = rust("todo", b, "--format", "json", "--mistakes", real)
    assert json.loads(pout) == json.loads(rout)


def test_the_tables_are_the_same_byte_for_byte(two, tmp_path):
    from fieldkit.desk import relapse
    a, b = two
    pd, rd = tmp_path / "pyx", tmp_path / "rsx"
    pc, pout, _ = py(relapse.export, a, [str(pd), "--json"])
    rc, rout, _ = rust("export", b, "--dest", rd, "--format", "json", "--mistakes", MISTAKES)
    assert pc == rc == 0
    pj, rj = json.loads(pout), json.loads(rout)
    assert pj["files"] == rj["files"] and rj["files"]["failures.csv"] >= 1 and rj["files"]["calls.csv"] >= 10
    assert sorted(p.name for p in pd.iterdir()) == sorted(p.name for p in rd.iterdir())
    for p in pd.iterdir():
        if p.suffix == ".csv":
            assert p.read_bytes() == (rd / p.name).read_bytes(), p.name
        elif p.suffix == ".json":
            assert json.loads(p.read_text(encoding="utf-8")) == json.loads((rd / p.name).read_text(encoding="utf-8")), p.name
        else:
            assert p.read_text(encoding="utf-8") == (rd / p.name).read_text(encoding="utf-8"), p.name
    assert (rd / "failures.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_the_tables_say_the_same_in_words(two, tmp_path):
    from fieldkit.desk import relapse
    a, b = two
    pd, rd = tmp_path / "pyx", tmp_path / "rsx"
    _, pout, _ = py(relapse.export, a, [str(pd)])
    _, rout, _ = rust("export", b, "--dest", rd, "--mistakes", MISTAKES)
    same_text(pout, rout, [(pd, "OUT"), (rd, "OUT")])


def test_a_result_without_a_work_list_is_sent_back_to_the_log_the_same_way(tmp_path):
    from fieldkit.desk import relapse
    d = tmp_path / "nolist"
    d.mkdir()
    (d / "relapse.json").write_text(json.dumps({"period": {}, "events": 5, "errors": 0, "failures": []}), encoding="utf-8")
    os.environ["FIELDKIT_RELAPSE_DIR"] = str(d)
    try:
        p = py(relapse.todo, d, [])
    finally:
        del os.environ["FIELDKIT_RELAPSE_DIR"]
    r = rust("todo", d)
    assert (p[0], p[2].strip()) == (r[0], r[2].strip()) == (1, p[2].strip())


def test_the_week_against_the_audited_week_is_the_same(two):
    from fieldkit.desk import relapse
    a, b = two
    pc, pout, _ = py(relapse.week, a, [])
    rc, rout, _ = rust("week", b, "--baseline", WEEK)
    assert pc == rc and pout.strip() == rout.strip()
    pc, pout, _ = py(relapse.week, a, ["--json"])
    rc, rout, _ = rust("week", b, "--baseline", WEEK, "--format", "json")
    assert pc == rc and json.loads(pout) == json.loads(rout)


def test_week_with_no_result_says_the_same(tmp_path):
    from fieldkit.desk import relapse
    p, r = py(relapse.week, tmp_path, []), rust("week", tmp_path, "--baseline", WEEK)
    assert (p[0], p[1].strip()) == (r[0], r[1].strip())


def _inputs(tmp_path):
    z = tmp_path / "export.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.write(FIX / "session.jsonl", "conversations/session.jsonl")
        f.writestr("pic.png", b"\x89PNG")
        f.writestr("notes.txt", "not a log")
    md = tmp_path / "note.md"
    md.write_text("a written note, not a log\n", encoding="utf-8")
    return [FIX / "session.jsonl", z, md]


def test_counting_again_gives_the_same_numbers_and_the_same_hashes(two, tmp_path):
    from fieldkit.desk import forensic
    a, b = two
    files = _inputs(tmp_path)
    pc, pout, _ = py(forensic.main, a, [*map(str, files), "--json"], PRICES)
    rc, rout, rerr = rust("verify", b, *files, "--prices", PRICES, "--format", "json")
    assert pc == rc and pc in (0, 3), rerr
    pj, rj = json.loads(pout), json.loads(rout)
    assert pj == rj and pj["second_reader"]["calls"] >= 10 and pj["verdict"] in ("PASS", "PARTLY")
    pm = json.loads((a / "MANIFEST.json").read_text(encoding="utf-8"))
    rm = json.loads((b / "MANIFEST.json").read_text(encoding="utf-8"))
    assert pm == rm and pm["written"], "the SHA-256 of every file read and written is the same"
    pv, rv = (a / "VERIFY.md").read_text(encoding="utf-8"), (b / "VERIFY.md").read_text(encoding="utf-8")
    assert pv.replace("A second reader in Python, with its own parser and its own price arithmetic,", "X") .split("X")[1] == \
        rv.replace("A second reader (gorilla-audit relapse verify), counting by itself and with its own price arithmetic,", "X").split("X")[1]


def test_a_ledger_that_does_not_match_the_log_is_caught_by_both(two):
    from fieldkit.desk import forensic
    a, b = two
    for d in (a, b):                     # the ledger forgets one call
        rows = (d / "calls.tsv").read_text(encoding="utf-8").split("\n")
        (d / "calls.tsv").write_text("\n".join(rows[:2] + rows[3:]), encoding="utf-8")
    pc, pout, _ = py(forensic.main, a, [str(FIX / "session.jsonl"), "--json"], PRICES)
    rc, rout, _ = rust("verify", b, FIX / "session.jsonl", "--prices", PRICES, "--format", "json")
    assert pc == rc == 3 and json.loads(pout) == json.loads(rout) and json.loads(rout)["verdict"] == "FAIL"


def test_verify_refuses_the_same_things(two, tmp_path):
    from fieldkit.desk import forensic
    a, b = two
    gone = tmp_path / "gone.jsonl"
    p = py(forensic.main, a, [str(gone)], PRICES)
    r = rust("verify", b, gone, "--prices", PRICES)
    assert (p[0], p[2].strip().split("\n")[0].replace(str(gone), "F")) == (r[0], r[2].strip().split("\n")[0].replace(str(gone), "F").replace("gorilla-audit: ", ""))
    (b / "calls.tsv").unlink()
    assert rust("verify", b, FIX / "session.jsonl", "--prices", PRICES)[0] == 1


def test_every_word_table_of_the_python_readers_is_in_the_rust_file():
    from fieldkit.desk import relapse, worklist
    src = (CRATE / "src" / "relapse_w3.rs").read_text(encoding="utf-8")
    pairs = [*relapse.PLAIN.items(), *worklist.WHO.items(), *worklist.SAID.items()]
    pairs += [(c, m) for _, (_, cols) in worklist.GUIDE.items() for c, m in cols.items()]
    missing = [p for p in pairs if f'(r#"{p[0]}"#, r#"{p[1]}"#)' not in src]
    assert missing == []
    for name, (what, _) in worklist.GUIDE.items():
        assert f'r#"{what}"#' in src
    for n in ("FAILURE_COLS", "OCCURRENCE_COLS", "PROMISE_COLS", "DAY_COLS", "CALL_COLS", "MESSAGE_COLS"):
        cols = ", ".join(f'r#"{c}"#' for c in getattr(worklist, n))
        assert f"const {n}: &[&str] = &[{cols}];" in src


def test_the_week_baseline_file_is_valid_for_the_rust_reader():
    assert yaml.safe_load(WEEK.read_text(encoding="utf-8"))["rows"]


def test_every_branch_of_the_work_list_and_the_tables_is_the_same_on_a_hand_made_result(handmade, tmp_path):
    from fieldkit.desk import relapse
    a, b = tmp_path / "ha", tmp_path / "hb"
    shutil.copytree(handmade, a)
    shutil.copytree(handmade, b)
    pc, pout, _ = py(relapse.todo, a, ["--json"])
    rc, rout, _ = rust("todo", b, "--format", "json", "--mistakes", MISTAKES)
    pj, rj = json.loads(pout), json.loads(rout)
    assert pc == rc == 3 and pj == rj
    barriers = [x["barrier"] for x in rj["rows"]]
    assert any(x.startswith("yes") for x in barriers) and any(x.startswith("maybe") for x in barriers) and "no" in barriers
    py(relapse.todo, a, [])
    rust("todo", b, "--mistakes", MISTAKES)
    assert (a / "WORKLIST.md").read_text(encoding="utf-8") == (b / "WORKLIST.md").read_text(encoding="utf-8")
    pd, rd = tmp_path / "px", tmp_path / "rx"
    py(relapse.export, a, [str(pd)])
    rc, rout, rerr = rust("export", b, "--dest", rd, "--mistakes", MISTAKES)
    assert rc == 0, rerr
    assert sorted(p.name for p in pd.iterdir()) == sorted(p.name for p in rd.iterdir())
    for p in pd.iterdir():
        same = p.read_bytes() == (rd / p.name).read_bytes() if p.suffix == ".csv" else (
            json.loads(p.read_text(encoding="utf-8")) == json.loads((rd / p.name).read_text(encoding="utf-8")) if p.suffix == ".json" else
            p.read_text(encoding="utf-8") == (rd / p.name).read_text(encoding="utf-8"))
        assert same, p.name
    assert b"'=HYPERLINK" in (rd / "occurrences.csv").read_bytes() and b"'-minus words" in (rd / "occurrences.csv").read_bytes()
    pc, pout, _ = py(relapse.screen, a)
    rc, rout, _ = rust("show", b)
    assert (pc, pout.strip()) == (rc, rout.strip()) and "starts of one single job" in rout



def test_with_no_rust_program_the_old_reader_answers_and_one_line_says_so(two, monkeypatch):
    from fieldkit.desk import audit, relapse
    a, _ = two
    monkeypatch.setenv("FIELDKIT_RELAPSE_DIR", str(a))
    monkeypatch.setattr(audit, "binaries", lambda: [])
    code, out, err = py(relapse.main, ["week"])
    assert code in (0, 3) and "calls this week" in out and "Rust reader for `week` is not installed here" in err


def test_with_the_rust_program_the_same_command_is_answered_by_it(two, monkeypatch):
    from fieldkit.desk import audit, relapse
    a, b = two
    monkeypatch.setenv("FIELDKIT_RELAPSE_DIR", str(b))
    monkeypatch.setattr(audit, "binaries", lambda: [EXE])
    sent = []
    monkeypatch.setattr(audit.fkproc, "run", lambda cmd, **kw: (sent.append(cmd), subprocess.run(cmd, **kw))[1])
    relapse.main(["week"])
    assert sent and sent[-1][:3] == [str(EXE), "relapse", "week"] and "--baseline" in sent[-1]


def test_the_scan_of_a_log_counts_what_the_old_reader_counts(scanned):
    """`relapse PATH`: the old reader of forensic.py counts the calls, the results and the errors of the same log with its own
    code; the Rust scan must give the same numbers and the same call ids, one by one."""
    forensic = importlib.import_module("fieldkit.desk.forensic")
    seen = {"calls": set(), "results": set(), "errors": set(), "messages": {}, "unreadable": 0}
    with (FIX / "session.jsonl").open(encoding="utf-8") as f:
        forensic.read_lines(f, seen)
    r = json.loads((scanned / "relapse.json").read_text(encoding="utf-8"))
    assert r["calls"] == len(seen["calls"]) and r["errors"] == len(seen["errors"])
    rows = [ln.split("\t") for ln in (scanned / "calls.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    assert {x[0] for x in rows} == seen["calls"]
    res = {ln.split("\t")[0] for ln in (scanned / "results.tsv").read_text(encoding="utf-8").splitlines()[1:]}
    assert seen["results"] <= res


def test_the_debts_are_the_failures_seen_twice(scanned, tmp_path):
    """`relapse debts DIR --ledger FILE`: each rule that failed in two or more separate episodes (counted here from failures.tsv)
    is owed once, with its count; the same scan twice changes nothing; exit 3 while something is owed."""
    rules = {}
    for ln in (scanned / "failures.tsv").read_text(encoding="utf-8").splitlines()[1:]:
        rule = ln.split("\t")[2]          # time, source:line, rule, ...
        rules[rule] = rules.get(rule, 0) + 1
    owed = {k: n for k, n in rules.items() if n >= 2}
    assert owed, "the fixture must have a rule seen twice"
    led = tmp_path / "debts.tsv"
    code, out, err = rust("debts", scanned, "--ledger", led)
    assert code == 3, out + err
    book = [ln.split("\t") for ln in led.read_text(encoding="utf-8").splitlines()[1:]]
    assert {b[0]: int(b[3]) for b in book if b[1] == "open"} == owed
    assert f"{len(owed)} repairs owed, 0 paid and watched, 0 closed" in out
    first = led.read_text(encoding="utf-8")
    code2, out2, _ = rust("debts", scanned, "--ledger", led)
    assert code2 == 3 and led.read_text(encoding="utf-8") == first
