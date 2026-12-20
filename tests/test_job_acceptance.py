"""G15.4: a job carries an acceptance command; done is recorded only when it exits 0 (tests/job_acceptance_mutations.yaml)."""
import subprocess
import sys

import pytest

from fieldkit.lifecycle import brieflint, tasks


def test_accept_line_is_read():
    assert brieflint.accept_of("x\nACCEPT: python -m pytest -q\n") == "python -m pytest -q"
    assert brieflint.accept_of("no line here") == ""


def test_file_exists_form_becomes_a_checked_command(tmp_path):
    f = tmp_path / "r.md"
    cmd = brieflint.accept_of(f"ACCEPT: file {f} exists")
    assert subprocess.run(cmd, shell=True).returncode == 1
    f.write_text("x")
    assert subprocess.run(cmd, shell=True).returncode == 0


def test_task_start_refuses_a_brief_without_acceptance(tmp_path):
    b = tmp_path / "b.md"
    b.write_text("THE REAL QUESTION: why?\nDo it. PLAN ITEM: G15.4\n")
    with pytest.raises(tasks.BriefRefused) as e:
        tasks.start(str(b), need_question=True, plan="G15.4", cwd=str(tmp_path), title="t")
    assert "--accept" in str(e.value) and "ACCEPT:" in str(e.value)


def _task(tmp_path, accept):
    return {"id": "T-1", "accept": accept, "accept_cwd": str(tmp_path), "failures": 0}


def _quiet(monkeypatch, tmp_path, accept):
    rows = []
    monkeypatch.setattr(tasks, "ledger", lambda: {"T-1": _task(tmp_path, accept)})
    monkeypatch.setattr(tasks, "_append", rows.append)
    monkeypatch.setattr(tasks, "_room", lambda *a: None)
    monkeypatch.setattr(tasks, "board", lambda *a: None)
    return rows


def test_done_is_not_recorded_when_the_command_fails(tmp_path, monkeypatch):
    rows = _quiet(monkeypatch, tmp_path, f'"{sys.executable}" -c "import sys; print(7); sys.exit(1)"')
    rec = tasks.report("T-1", "done", note="all done", reviewer=lambda *a, **k: {"kind": "pass", "why": ""})
    assert rec["status"] == "failed" and "NOT DONE" in rec["note"] and rec["accept_output"] and rows[-1]["status"] == "failed"


def test_done_is_recorded_when_the_command_passes(tmp_path, monkeypatch):
    _quiet(monkeypatch, tmp_path, f'"{sys.executable}" -c "pass"')
    rec = tasks.report("T-1", "done", note="ok", reviewer=lambda *a, **k: {"kind": "pass", "why": "ok"})
    assert rec["status"] == "done"
