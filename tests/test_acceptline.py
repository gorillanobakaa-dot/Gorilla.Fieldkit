"""G15.4: a job needs a deterministic acceptance command; done is recorded only when it passes."""
import pytest

from fieldkit.lifecycle import acceptline, tasks

BRIEF = "# Do a thing\nTHE REAL QUESTION: does it work?\nPLAN ITEM: G15.4\n"


def test_accept_line_is_found_last_one_wins():
    assert acceptline.find("a\nACCEPT: x --y\nb\nACCEPT: z") == "z"
    assert acceptline.find("no line here") == ""


def test_refusal_says_what_why_and_an_example():
    r = acceptline.refusal()
    assert "no acceptance command" in r and "suggestion" in r and "ACCEPT:" in r


def test_file_exists_check(tmp_path):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    assert acceptline.run("file a.md exists", cwd=str(tmp_path))[0] is True
    assert acceptline.run("file b.md exists", cwd=str(tmp_path))[0] is False


def test_command_exit_code_decides(tmp_path):
    assert acceptline.run('python -c "raise SystemExit(0)"', cwd=str(tmp_path))[0] is True
    ok, text = acceptline.run('python -c "raise SystemExit(3)"', cwd=str(tmp_path))
    assert ok is False and "exit 3" in text


def test_start_refuses_a_brief_without_acceptance(tmp_path):
    b = tmp_path / "b.md"
    b.write_text(BRIEF, encoding="utf-8")
    with pytest.raises(tasks.BriefRefused) as e:
        tasks._start(str(b), need_accept=True, cwd=str(tmp_path))
    assert "no acceptance command" in str(e.value)


def test_failed_acceptance_means_not_done(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(tasks, "ledger", lambda: {"T1": {"accept": "python -c \"raise SystemExit(1)\"",
                                                          "accept_cwd": str(tmp_path)}})
    monkeypatch.setattr(tasks, "e2e_refusal", lambda *a, **k: "")
    monkeypatch.setattr(tasks, "_append", seen.append)
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    rec = tasks.report("T1", "done", note="all done")
    assert rec["status"] == "failed" and rec["accept_failed"] and "NOT DONE" in rec["note"] and seen
