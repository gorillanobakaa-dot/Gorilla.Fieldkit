"""G19.521: a reader of the merge journal loads only the rows it uses."""
import ast
from pathlib import Path

import memhelp
import pytest

from fieldkit.method import batch

ROOT = Path(__file__).resolve().parents[1]
KINDS = ("opened", "ci", "built", "merged", "dropped", "searching", "stopped", "closed-batch", "not-collected", "joined")
# a person's command that shows the whole journal, and a question asked once per push: they read it whole on purpose
WHOLE = {"status", "in_open_batch", "stall_brief"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    monkeypatch.setattr("fieldkit.lifecycle.keeper.merge_done", lambda: None)
    return tmp_path


def test_only_the_asked_kinds_come_back_in_their_order(repo):
    for i in range(20):
        batch.journal("x", KINDS[i % len(KINDS)], n=i, pr=i)
    whole = batch.read_journal("x")
    assert len(whole) == 20
    for kinds in (batch.HELD_KINDS, batch.UNSETTLED_KINDS, ("built",)):
        assert batch.read_journal("x", kinds=kinds) == [r for r in whole if r["kind"] in kinds] != []
    assert batch.read_journal("x", last=10, kinds=("built",)) == [r for r in whole[-10:] if r["kind"] == "built"]


def test_the_words_of_a_kind_inside_another_value_are_not_a_row_of_it(repo):
    batch.journal("x", "left-out", inner={"kind": "built"})
    assert batch.read_journal("x", kinds=("built",)) == []
    assert batch.read_journal("x", kinds=("left-out",))[0]["inner"] == {"kind": "built"}


def test_a_line_of_another_kind_is_not_parsed(repo):
    (repo / batch.JOURNAL).write_text('{"kind": "joined", cut\n{"kind": "built", "pr": 1}\n', encoding="utf-8")
    assert batch.read_journal("x", kinds=("built",)) == [{"kind": "built", "pr": 1}]


def test_the_rows_of_other_kinds_take_no_memory(repo):
    line = '{"kind": "joined", "why": "' + "w" * 150 + '"}\n'
    (repo / batch.JOURNAL).write_text(line * 10000 + '{"kind": "built", "pr": 1}\n', encoding="utf-8")
    assert memhelp.peak(lambda: batch.read_journal("x", kinds=("built",)), 400_000) < 400_000


def _whole_reads(tree):
    """-> the names of the functions that call `read_journal` with neither `last` nor `kinds`."""
    out = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef):
            for c in ast.walk(fn):
                if isinstance(c, ast.Call) and "read_journal" in (getattr(c.func, "id", ""), getattr(c.func, "attr", "")) \
                        and len(c.args) < 2 and not c.keywords:
                    out.add(fn.name)
    return out


def test_no_new_reader_takes_the_whole_merge_journal():
    found = set()
    for p in (ROOT / "fieldkit").rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        if "read_journal(" in text:
            found |= _whole_reads(ast.parse(text))
    assert found <= WHOLE, f"name the kinds it reads: read_journal(repo, kinds=(...)): {sorted(found - WHOLE)}"


def test_the_scan_sees_a_whole_read():
    assert _whole_reads(ast.parse("def f(r):\n    return batch.read_journal(r)\n")) == {"f"}
    assert not _whole_reads(ast.parse("def f(r):\n    return read_journal(r, kinds=('a',)) + read_journal(r, last=5)\n"))
