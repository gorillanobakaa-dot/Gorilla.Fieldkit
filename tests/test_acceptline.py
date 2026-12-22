"""G15.4: a job needs a deterministic acceptance command; done is recorded only when it passes."""
import pytest

from fieldkit.lifecycle import acceptline, tasks

BRIEF = "# Check that a job cannot start without a way to prove it is finished\nTHE REAL QUESTION: does it work?\nPLAN ITEM: G15.4\n"


def test_accept_required_accept_line_is_found_last_one_wins():
    assert acceptline.find("a\nACCEPT: x --y\nb\nACCEPT: z") == "z"
    assert acceptline.find("no line here") == ""
    assert acceptline.find("ACCEPT: `python -m pytest -q tests/test_x.py`") == "python -m pytest -q tests/test_x.py"


def test_accept_required_markdown_backticks_are_not_part_of_the_command():
    assert acceptline.find("ACCEPT: `python -m pytest -q tests/test_x.py`") == "python -m pytest -q tests/test_x.py"
    assert acceptline.plain("``file a.md exists``") == "file a.md exists"
    assert acceptline.plain("echo `date`") == "echo `date`"
    assert acceptline.plain(None) == ""

def test_accept_required_a_stored_command_with_backticks_really_runs(tmp_path):
    from fieldkit.lifecycle import roles
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    assert acceptline.run("`file a.md exists`", cwd=str(tmp_path))[0] is True
    assert roles.run_acceptance('`python -c "raise SystemExit(0)"`', cwd=str(tmp_path))[0] is True
    ok, text = roles.run_acceptance('`python -c "raise SystemExit(3)"`', cwd=str(tmp_path))
    assert ok is False and "exit 3" in text

def test_accept_required_refusal_says_what_why_and_an_example():
    r = acceptline.refusal()
    assert "no acceptance command" in r and "suggestion" in r and "ACCEPT:" in r


def test_accept_required_file_exists_check(tmp_path):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    assert acceptline.run("file a.md exists", cwd=str(tmp_path))[0] is True
    assert acceptline.run("file b.md exists", cwd=str(tmp_path))[0] is False


def test_accept_required_command_exit_code_decides(tmp_path):
    assert acceptline.run('python -c "raise SystemExit(0)"', cwd=str(tmp_path))[0] is True
    ok, text = acceptline.run('python -c "raise SystemExit(3)"', cwd=str(tmp_path))
    assert ok is False and "exit 3" in text


def test_accept_required_start_refuses_a_brief_without_acceptance(tmp_path):
    b = tmp_path / "b.md"
    b.write_text(BRIEF, encoding="utf-8")
    with pytest.raises(tasks.BriefRefused) as e:
        tasks._start(str(b), need_accept=True, cwd=str(tmp_path))
    assert "no acceptance command" in str(e.value)


def test_accept_required_failed_acceptance_means_not_done(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(tasks, "ledger", lambda: {"T1": {"accept": "python -c \"raise SystemExit(1)\"",
                                                          "accept_cwd": str(tmp_path)}})
    monkeypatch.setattr(tasks, "e2e_refusal", lambda *a, **k: "")
    monkeypatch.setattr(tasks, "_append", seen.append)
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    rec = tasks.report("T1", "done", note="all done")
    assert rec["status"] == "failed" and rec["accept_failed"] and "NOT DONE" in rec["note"] and seen


def test_accept_required_cookbook_job_start_passes_accept():
    import yaml
    d = yaml.safe_load(open("projects/fieldkit/cookbook.yaml", encoding="utf-8"))
    job = next(p for p in d["procedures"] if p["id"] == "job")
    j1 = next(s for s in job["steps"] if s["id"] == "J1")
    assert "--accept" in j1["run"] and "acceptline.py" in j1["does"]


def test_accept_required_mistake_entry_is_barrier_built():
    import yaml
    d = yaml.safe_load(open("fieldkit/method/mistakes.yaml", encoding="utf-8"))
    rows = d["entries"]
    m = next(x for x in rows if x.get("id") == "job.brief-without-acceptance")
    assert m["status"] == "barrier-built" and all(m["barriers"].values())


def test_accept_required_keeper_restarts_a_failed_acceptance():
    src = open("fieldkit/lifecycle/keeper.py", encoding="utf-8").read()
    assert 't.get("accept_failed")' in src and "FAILED its acceptance command" in src
