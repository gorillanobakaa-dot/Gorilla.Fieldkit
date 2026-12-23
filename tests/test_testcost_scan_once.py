"""G18.99: the commit hook's test list parses a test file once per content, not on every commit.

Found 2026-12-23: `fieldkit testcost staged` (the commit hook prints its answer) parsed and walked all 1,098 test files
on every commit, 2.7 to 5.5 s, a tenth of every job's commit. The answer per file is now kept by the hash of the
file's bytes and the scanner's version: shared by every worktree. Windows and Linux alike."""
import json

import pytest

from fieldkit import testcost


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_TESTCOST_DIR", str(tmp_path / "state"))
    a, b = tmp_path / "test_a.py", tmp_path / "test_b.py"
    a.write_text("from fieldkit.a import b\n", encoding="utf-8")
    b.write_text("import fieldkit.c\n", encoding="utf-8")
    seen = []

    def scan(t):
        seen.append(t.name)
        return testcost._imports(t)
    return a, b, seen, scan


def test_a_file_is_parsed_once_and_the_answer_is_the_same(files):
    a, b, seen, scan = files
    first = testcost.imports_of([a, b], scan=scan)
    assert first == {a: {"fieldkit.a", "fieldkit.a.b"}, b: {"fieldkit.c"}} and seen == ["test_a.py", "test_b.py"]
    assert testcost.imports_of([a, b], scan=scan) == first
    assert seen == ["test_a.py", "test_b.py"]                # nothing parsed again


def test_a_changed_file_is_parsed_again_and_only_that_one(files):
    a, b, seen, scan = files
    testcost.imports_of([a, b], scan=scan)
    b.write_text("import fieldkit.d\n", encoding="utf-8")
    assert testcost.imports_of([a, b], scan=scan)[b] == {"fieldkit.d"}
    assert seen == ["test_a.py", "test_b.py", "test_b.py"]


def test_the_same_content_in_another_folder_is_not_parsed_again(files, tmp_path):
    a, b, seen, scan = files
    testcost.imports_of([a], scan=scan)
    other = tmp_path / "worktree"
    other.mkdir()
    twin = other / "test_a.py"
    twin.write_bytes(a.read_bytes())
    assert testcost.imports_of([twin], scan=scan) == {twin: {"fieldkit.a", "fieldkit.a.b"}}
    assert seen == ["test_a.py"]


def test_a_broken_or_missing_cache_is_only_a_slower_run(files, tmp_path):
    a, b, seen, scan = files
    cache = tmp_path / "state" / testcost.SCAN_FILE
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text("{not json", encoding="utf-8")
    assert testcost.imports_of([a], scan=scan)[a] == {"fieldkit.a", "fieldkit.a.b"}
    cache.write_text(json.dumps(["a list, not a table"]), encoding="utf-8")
    assert testcost.imports_of([b], scan=scan)[b] == {"fieldkit.c"}
    cache.write_text(json.dumps({"x": "not a list"}), encoding="utf-8")
    assert testcost.imports_of([a], scan=scan)[a] == {"fieldkit.a", "fieldkit.a.b"}


def test_a_file_that_cannot_be_read_is_asked_the_old_way(files, tmp_path):
    a, b, seen, scan = files
    gone = tmp_path / "test_gone.py"
    assert testcost.imports_of([gone], scan=lambda t: {"fieldkit.z"}) == {gone: {"fieldkit.z"}}


def test_the_cache_keeps_other_worktrees_answers_until_it_is_far_too_big(files, tmp_path):
    a, b, seen, scan = files
    cache = tmp_path / "state" / testcost.SCAN_FILE
    testcost.imports_of([a], scan=scan)
    testcost.imports_of([b], scan=scan)
    assert len(json.loads(cache.read_text(encoding="utf-8"))) == 2          # a's answer was kept beside b's
    stale = {f"{i:040d}": ["fieldkit.old"] for i in range(testcost.SCAN_KEEP + 1)}
    cache.write_text(json.dumps(stale), encoding="utf-8")
    testcost.imports_of([a], scan=scan)
    assert len(json.loads(cache.read_text(encoding="utf-8"))) == 1          # thinned to what is in use


def test_nothing_new_writes_nothing(files, tmp_path):
    a, b, seen, scan = files
    cache = tmp_path / "state" / testcost.SCAN_FILE
    testcost.imports_of([a], scan=scan)
    before = cache.stat().st_mtime_ns
    cache.write_text(cache.read_text(encoding="utf-8") + " ", encoding="utf-8")   # a marker a rewrite would remove
    testcost.imports_of([a], scan=scan)
    assert cache.read_text(encoding="utf-8").endswith(" ") and before


def test_an_answer_kept_by_an_older_scanner_is_parsed_again(files, monkeypatch):
    a, b, seen, scan = files
    testcost.imports_of([a, b], scan=scan)
    monkeypatch.setattr(testcost, "SCAN_V", b"next")
    testcost.imports_of([a, b], scan=scan)
    assert seen == ["test_a.py", "test_b.py"] * 2

def test_a_changed_scanner_must_raise_its_version():
    """_imports changed and SCAN_V did not: every computer would keep the old scanner's answers for ever."""
    import hashlib
    import inspect
    src = "".join(l.strip() for l in inspect.getsource(testcost._imports).splitlines())
    assert (testcost.SCAN_V, hashlib.sha1(src.encode()).hexdigest()[:12]) == (b"1", "ecf6be01bcf5"), \
        "_imports changed: raise SCAN_V in fieldkit/testcost.py, then put the new pair here"

def test_the_plan_uses_the_kept_scan(files, monkeypatch):
    import inspect
    assert "imports = imports_of(test_files)" in inspect.getsource(testcost.plan)
