"""A hand-over brief starts as a job the first time, and a refused brief hears every reason at once.

2026-12-22: the successor of a long session met four refusals in a row (no THE REAL QUESTION line, no plan id, no plain
title, no ACCEPT line), each naming one missing line, and the automatic note held no state of the work.
"""
import json
import subprocess
import time

import pytest

from fieldkit.lifecycle import brieflint, tasks
from fieldkit.tokens import budget, rotate

NOTHING = "Some words with no title, no question, no plan item and no proof.\n"


def test_every_missing_line_is_named_in_one_message(tmp_path):
    missing = brieflint.start_refusals(NOTHING, tmp_path, need_question=True, need_accept=True)
    text = brieflint.refusal_text(missing)
    assert len(missing) == 4 and text.startswith("4 things to repair, this is the whole list:")
    for word in ("THE REAL QUESTION", "no plan id", "no plain title", "no acceptance command"):
        assert word in text, word


def test_one_missing_line_is_said_without_a_list():
    assert brieflint.refusal_text(["add a title"]) == "add a title"
    assert brieflint.refusal_text([]) == ""


def test_the_start_itself_raises_the_whole_list(tmp_path):
    b = tmp_path / "b.md"
    b.write_text(NOTHING, encoding="utf-8")
    with pytest.raises(tasks.BriefRefused) as e:
        tasks._start(b, cwd=str(tmp_path), need_question=True, need_accept=True, accept="a | b")
    text = str(e.value)
    assert "THE REAL QUESTION" in text and "no plan id" in text and "no plain title" in text and "--accept uses |" in text


def _handover(tmp_path, monkeypatch, task, **kw):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setenv("FIELDKIT_NET_DIR", str(tmp_path / "net"))
    for k in ("FIELDKIT_WORK_ID", "FIELDKIT_WORK_PLAN"):
        monkeypatch.delenv(k, raising=False)
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "G15.4.md").write_text("x", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    t = tmp_path / "sess-1.jsonl"
    t.write_text("\n".join(json.dumps(d) for d in (
        {"type": "user", "timestamp": "2026-12-22T10:00:00Z", "cwd": str(tmp_path), "sessionId": "sess-1",
         "message": {"role": "user", "content": task}},
        {"type": "assistant", "timestamp": "2026-12-22T10:01:00Z", "cwd": str(tmp_path), "sessionId": "sess-1",
         "message": {"id": "m1", "role": "assistant", "model": "claude-sonnet-5-6", "content": [{"type": "text", "text": "ok"}],
                     "usage": {"input_tokens": 10, "output_tokens": 5}}})) + "\n", encoding="utf-8")
    r = rotate.handover(str(t), "Repair the reader of long reports", "finish the reader", done="half of it", **kw)
    return {**r, "missing": rotate.start_missing(r, tmp_path)}


def test_a_hand_over_brief_can_start_as_it_is(tmp_path, monkeypatch):
    r = _handover(tmp_path, monkeypatch, "THE REAL QUESTION: why is the report cut short?\nPLAN ITEM: G15.4\n"
                                         "ACCEPT: python -m pytest -q tests/test_x.py\n")
    assert r["missing"] == []
    assert brieflint.start_refusals(r["brief"], tmp_path, need_question=True, need_accept=True) == []
    top = r["brief"].splitlines()[:4]
    assert top[1] == "THE REAL QUESTION: why is the report cut short?" and top[2] == "PLAN ITEM: G15.4"
    assert top[3] == "ACCEPT: python -m pytest -q tests/test_x.py"


def test_a_hand_over_says_at_once_what_only_its_writer_knows(tmp_path, monkeypatch):
    r = _handover(tmp_path, monkeypatch, "Please look at the long reports")
    text = brieflint.refusal_text(r["missing"])
    assert "THE REAL QUESTION: Please look at the long reports" in r["brief"]
    assert "no plan id" in text and "no acceptance command" in text and "THE REAL QUESTION" not in text


def test_the_plan_item_and_the_proof_can_be_given_by_hand(tmp_path, monkeypatch):
    r = _handover(tmp_path, monkeypatch, "Please look at the long reports", plan="G15.4", accept="python -m x")
    assert r["missing"] == [] and "\nPLAN ITEM: G15.4\nACCEPT: python -m x\n" in r["brief"]


def test_the_automatic_note_holds_the_last_reply_the_commits_and_the_open_files(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t", *a],
                       check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "a.txt").write_text("1", encoding="utf-8")
    git("add", "a.txt")
    git("commit", "-qm", "read the whole report")
    (tmp_path / "a.txt").write_text("2", encoding="utf-8")
    t = tmp_path / "s.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "The reader works; the printer is left to do."}]}}) + "\n", encoding="utf-8")
    text = ". ".join(budget.state_facts({"cwd": str(tmp_path), "first": time.time() - 3600}, str(t)))
    assert "The reader works; the printer is left to do." in text
    assert "read the whole report" in text and "files not committed: a.txt" in text


def test_a_fact_that_cannot_be_read_is_said_as_not_read(tmp_path):
    text = ". ".join(budget.state_facts({"cwd": str(tmp_path / "gone")}, str(tmp_path / "none.jsonl")))
    assert "last reply: not read" in text and "git: no working folder on record" in text
