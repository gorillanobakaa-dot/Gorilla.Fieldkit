"""G15.4: a job needs a deterministic acceptance command; done is recorded only when it passes."""
import pytest

from fieldkit.lifecycle import acceptline, tasks

BRIEF = "# Check that a job cannot start without a way to prove it is finished\nTHE REAL QUESTION: does it work?\nPLAN ITEM: G15.4\n"


def test_accept_required_accept_line_is_found_last_one_wins():
    assert acceptline.find("a\nACCEPT: x --y\nb\nACCEPT: z") == "z"
    assert acceptline.find("no line here") == ""
    assert acceptline.find("ACCEPT: `python -m pytest -q tests/test_x.py`") == "python -m pytest -q tests/test_x.py"


def test_accept_required_refusal_says_what_why_and_an_example():
    r = acceptline.refusal()
    assert "no acceptance command" in r and "suggestion" in r and "ACCEPT:" in r


def test_accept_required_file_exists_check(tmp_path):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    assert acceptline.run("file a.md exists", cwd=str(tmp_path))[0] is True
    assert acceptline.run("file b.md exists", cwd=str(tmp_path))[0] is False


def test_the_reviewers_run_reads_the_file_form_too(tmp_path):
    """2026-12-30 07:47: a job written as the refusal text shows was failed at its last check: no program is called file."""
    from fieldkit.lifecycle import roles
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    assert roles.run_acceptance("file a.md exists", cwd=str(tmp_path))[0] is True
    assert roles.run_acceptance("file b.md exists", cwd=str(tmp_path))[0] is False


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
    from fieldkit.cookbook import schema
    d = schema.load("projects/fieldkit/cookbook.yaml")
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

def test_check_folder_is_the_jobs_own_while_it_exists(tmp_path):
    work, start = tmp_path / "work", tmp_path / "start"
    work.mkdir(), start.mkdir()
    assert tasks.check_folder({"worktree": str(work), "accept_cwd": str(start)}) == str(work)
    assert tasks.check_folder({"accept_cwd": str(start)}) == str(start)

def test_check_folder_of_a_merged_job_is_the_merged_code(tmp_path, monkeypatch):
    start, merged = tmp_path / "start", tmp_path / "merged"
    (start / "fieldkit" / "lifecycle").mkdir(parents=True)
    (merged / "fieldkit").mkdir(parents=True)
    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(merged))
    gone = {"worktree": str(tmp_path / "gone"), "accept_cwd": str(start)}
    assert tasks.check_folder(gone) == str(merged)
    other = tmp_path / "other"                        # another project: the folder it was started from
    other.mkdir()
    assert tasks.check_folder(dict(gone, accept_cwd=str(other))) == str(other)

def test_check_folder_a_removed_work_folder_does_not_fail_the_job(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(tasks, "ledger", lambda: {"T1": {"accept": "python -c \"raise SystemExit(0)\"",
                                                          "worktree": str(tmp_path / "gone"), "accept_cwd": str(tmp_path)}})
    monkeypatch.setattr(tasks, "e2e_refusal", lambda *a, **k: "")
    monkeypatch.setattr(tasks, "gate", lambda *a, **k: {"kind": "pass", "why": "ok"})
    monkeypatch.setattr(tasks, "_append", seen.append)
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    rec = tasks.report("T1", "done", note="merged")
    assert not rec.get("accept_failed") and rec["status"] == "done"

def test_check_folder_a_repair_never_writes_in_the_shared_tree(tmp_path):
    task = {"accept": "x", "worktree": str(tmp_path / "gone"), "accept_cwd": str(tmp_path), "failures": 2}
    asks = lambda *a, **k: {"kind": "fix_itself", "why": "one line is missing"}
    v = tasks.gate("T1", task, "r", reviewer=asks, fixer=lambda *a, **k: pytest.fail("repaired in the shared tree"))
    assert v["kind"] == "send_back" and v["why"].startswith("one line is missing\n") and "gone is gone" in v["why"]
