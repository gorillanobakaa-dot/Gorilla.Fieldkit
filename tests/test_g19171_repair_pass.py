"""G19.171: a pass after the reviewer's own repair is committed, pushed and answered point by point. The folders are real git
repositories with a real origin; only the model and `ship push` (here a plain git push) are stand-ins."""
import functools
import subprocess
import sys
import types
from pathlib import Path

import pytest

from fieldkit.lifecycle import acceptline, roles, tasks

REVIEW = "wrong file\n\nTHE WHOLE REVIEW:\nMISTAKE 1: add the test\nMISTAKE 2: fix the name\nMISTAKE 3: update the row"
ALL = "POINT 1: REPAIRED test added\nPOINT 2: REPAIRED renamed\nPOINT 3: REASON the row is closed by Zero"
OK = f"{sys.executable} -c \"print(1)\""


def git(at, *a):
    return subprocess.run(["git", "-C", str(at), *a], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A job's work folder on its pull request's branch, in step with origin."""
    git(tmp_path, "init", "-q", "--bare", "origin.git")
    git(tmp_path, "init", "-q", "-b", "fix/job", "work")
    w = tmp_path / "work"
    for k, v in (("user.name", "t"), ("user.email", "none"), ("core.hooksPath", "no-hooks"),
                 ("commit.gpgsign", "false"), ("core.autocrlf", "false")):
        git(w, "config", k, v)
    git(w, "remote", "add", "origin", str(tmp_path / "origin.git"))
    (w / "a.py").write_text("one\n", encoding="utf-8")
    git(w, "add", "-A")
    git(w, "commit", "-qm", "first")
    git(w, "push", "-q", "-u", "origin", "fix/job")
    return w


def shell(cmd, push=0, **kw):
    """The real git; `ship push` is a plain push, or fails with `push`."""
    if "ship" in cmd:
        at = cmd[cmd.index("--repo") + 1]
        return types.SimpleNamespace(returncode=push, stdout="", stderr="no network") if push else \
            subprocess.run(["git", "-C", at, "push", "-q", "origin", "HEAD"], capture_output=True, text=True)
    return subprocess.run(cmd, capture_output=True, text=True, env=kw.get("env"))


def fix(repo, work=lambda: None, said=ALL, why=REVIEW, accept=OK, run=shell):
    """fix_itself with a reviewer that does `work` in the folder and answers `said`."""
    prompts = []

    def claude(prompt, **kw):
        prompts.append(prompt)
        work()
        return {"ok": True, "result": {"result": said, "total_cost_usd": 1.0}}
    v = roles.fix_itself("t", "r", why, accept, cwd=str(repo), claude=claude, commit=functools.partial(roles.commit_repair, run=run))
    return dict(v, prompt=prompts[0])


def edit(repo, text="two\n"):
    return lambda: (repo / "a.py").write_text(text, encoding="utf-8")


def on_origin(repo):
    return git(repo.parent / "origin.git", "rev-parse", "fix/job")


# ---- point 1: committed, pushed, named --------------------------------------------------------------------------------

def test_a_pass_names_the_pushed_commit(repo):
    f = fix(repo, edit(repo))
    assert f["kind"] == "pass" and f["commit"] == on_origin(repo) and f["commit"][:9] in f["why"]
    assert git(repo, "show", "origin/fix/job:a.py") == "two" and not git(repo, "status", "--porcelain")


@pytest.mark.parametrize("pushed", [False, True])
def test_a_repair_the_reviewer_committed_itself_is_pushed_and_named(repo, pushed):
    def work():
        edit(repo)()
        git(repo, "commit", "-qam", "my own repair")
        if pushed:
            git(repo, "push", "-q")
    f = fix(repo, work)
    assert f["kind"] == "pass" and f["commit"] == on_origin(repo) == git(repo, "rev-parse", "HEAD")
    assert git(repo, "log", "-1", "--format=%s") == "my own repair"


def test_a_failed_push_is_not_a_pass(repo):
    f = fix(repo, edit(repo), run=functools.partial(shell, push=1))
    assert f["kind"] == "fix_itself" and "committed but not pushed: no network" in f["why"]


def test_a_gate_refusal_names_the_gate_and_the_command_that_pushes(repo):
    f = fix(repo, edit(repo), run=functools.partial(shell, push=3))
    assert f["kind"] == "fix_itself" and "committed but not pushed" in f["why"]
    assert "the push check refused it" in f["why"] and "fieldkit ship push --auto --repo" in f["why"]


# ---- point 2: no file changed is no pass ------------------------------------------------------------------------------

def test_no_changed_file_is_not_a_pass(repo):
    head = on_origin(repo)
    f = fix(repo)
    assert f["kind"] == "fix_itself" and "nothing was changed" in f["why"] and on_origin(repo) == head


@pytest.mark.parametrize("name", ["a.py", "new.py"])
@pytest.mark.parametrize("commits", [False, True])
def test_what_the_worker_left_is_saved_and_never_called_a_repair(repo, name, commits):
    (repo / name).write_text("left by the worker\n", encoding="utf-8")

    def work():
        if commits:                                        # the reviewer only commits it: still no repair
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "looks fine")
    f = fix(repo, work)
    assert f["kind"] == "fix_itself" and "nothing was changed" in f["why"] and not f["commit"]
    assert git(repo, "show", f"origin/fix/job:{name}") == "left by the worker"        # saved on the pull request


def test_a_repair_in_a_file_the_worker_left_is_seen(repo):
    (repo / "new.py").write_text("left\n", encoding="utf-8")
    f = fix(repo, lambda: (repo / "new.py").write_text("good\n", encoding="utf-8"))
    assert f["kind"] == "pass" and git(repo, "show", "origin/fix/job:new.py") == "good"


def test_a_file_the_acceptance_command_writes_is_no_repair(repo):
    out = repo / "made.txt"
    f = fix(repo, accept=f"{sys.executable} -c \"open(r'{out}', 'w').write('x')\"")
    assert out.exists() and f["kind"] == "fix_itself" and "nothing was changed" in f["why"]


def test_a_folder_git_does_not_know_is_not_a_pass(tmp_path):
    f = fix(tmp_path)
    assert f["kind"] == "fix_itself" and "NOT CHECKED" in f["why"]


@pytest.mark.parametrize("which", [0, 1])
def test_a_state_that_was_not_read_is_never_a_repair(repo, which):
    """A look that failed once (a locked file) and worked the other time: the two differ, and that proves nothing."""
    edit(repo)()
    states = [roles.folder_state(repo), roles.folder_state(repo)]
    states[which] = ("", "", "NOT CHECKED: a file was locked")
    assert roles.commit_repair(repo, *states, run=shell) == ("", "NOT CHECKED: a file was locked")


def test_looking_at_the_folder_leaves_its_index_alone(repo):
    (repo / "new.py").write_text("x\n", encoding="utf-8")
    first = roles.folder_state(repo)
    assert first == roles.folder_state(repo) and not first[2] and git(repo, "status", "--porcelain") == "?? new.py"


def test_a_job_with_no_folder_of_its_own_is_sent_back_unrepaired(tmp_path):
    asks = lambda *a, **k: {"kind": "fix_itself", "why": "one line is missing"}         # noqa: E731
    v = tasks.gate("T1", {"accept": "x", "accept_cwd": str(tmp_path), "failures": 2}, "r", reviewer=asks,
                   fixer=lambda *a, **k: pytest.fail("repaired in a shared folder"))
    assert v["kind"] == "send_back" and "one line is missing" in v["why"] and "no work folder of its own" in v["why"]


# ---- point 3: each point answered -------------------------------------------------------------------------------------

@pytest.mark.parametrize("third", ["", "POINT 3: REASON\n", "POINT 3: REPAIRED\n"])      # no line, or a word with nothing said
def test_an_unanswered_point_is_not_a_pass(repo, third):
    f = fix(repo, edit(repo), f"POINT 1: REPAIRED a\n{third}POINT 2: REPAIRED b")
    assert f["kind"] == "fix_itself" and "point(s) 3" in f["why"] and f["commit"] == on_origin(repo)
    assert "POINT 3: NO ANSWER" in f["points"]


@pytest.mark.parametrize("why", ["- no test\n- the row is old", "| what | state |\n|---|---|\n| the test | not done |", "sent back"])
def test_a_review_without_numbers_is_one_point_that_needs_an_answer(repo, why):
    f = fix(repo, edit(repo), "all good now", why)
    assert f["kind"] == "fix_itself" and "point(s) 1" in f["why"] and "the whole review is point 1" in f["prompt"]
    assert fix(repo, edit(repo, "three\n"), "**POINT 1: REPAIRED the test is there**", why)["kind"] == "pass"


def test_the_points_are_read_from_the_form_the_reviewer_is_asked_for():
    assert "`MISTAKE 1:`" in roles.reviewer_prompt("t", "r", "ok")
    assert roles.review_points("1. the row: done\n5. the test: not done\n\n**MISTAKE 1: no test**\n- MISTAKE 2: no row")[0] == [1, 2]
    assert roles.review_points("- **1.** no test\n2) no row\nsee 3. below")[0] == [1, 2]


# ---- point 4: the report file -----------------------------------------------------------------------------------------

@pytest.fixture
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    return tmp_path


def started(tmp_path, accept, folder=None):
    b = tmp_path / "brief.md"
    b.write_text("# Alpha bravo Plan item G15.4.\n\nPlan item G15.4.\nFix the thing.\nmore", encoding="utf-8")
    return tasks._start(b, cwd=tmp_path, launch=lambda a: {"pid": 2 ** 22 + 1, "log": "L"}, accept=accept,
                        worktree=lambda repo, tid: (folder, "its own" if folder else "none"))


LONG_REVIEW = "MISTAKE 1: " + "review " * 900 + "end of the review"
LONG_REPORT = "start of the repair " + "report " * 900 + "\nPOINT 1: REPAIRED the test"


@pytest.mark.parametrize("road", ["report", "close"])
@pytest.mark.parametrize("said, kind", [(LONG_REPORT, "pass"), ("report " * 900, "fix_itself")])
def test_the_report_file_holds_the_verdict_and_both_texts_whole(iso, repo, road, said, kind):
    t = started(iso, OK, repo)
    rev = lambda *a, **k: {"kind": "fix_itself", "why": LONG_REVIEW}                      # noqa: E731
    fixer = lambda task, result, why, accept, cwd: fix(Path(cwd), edit(repo), said, why)  # noqa: E731
    if road == "report":
        tasks.report(t["id"], "done", note="claim", reviewer=rev, fixer=fixer)
    else:
        tasks._close(t, "done", "claim", "", "test", functools.partial(tasks.gate, reviewer=rev, fixer=fixer))
    rec = tasks.ledger()[t["id"]]                                       # what `task status` shows
    text = Path(rec["note_file"]).read_text(encoding="utf-8")
    assert rec["verdict"] == kind and f"\nVERDICT: {kind}: " in text and text.count("VERDICT:") == 1
    assert LONG_REVIEW in text and said.strip() in text and "claim" in text
    assert rec["commit"] == on_origin(repo) and f"REPAIR COMMIT: {rec['commit']}" in text
    assert (f"POINT 1: repaired in commit {rec['commit'][:9]}: the test" if kind == "pass" else "POINT 1: NO ANSWER") in text
    assert "review review" not in str(rec) and "report report" not in str(rec)      # the ledger line stays short


def test_a_later_verdict_replaces_the_one_in_the_file(iso):
    t = started(iso, OK)
    for kind in ("send_back", "pass"):
        verdict = {"kind": kind, "why": "w"}
        tasks.report(t["id"], "done", note="ok", reviewer=lambda *a, verdict=verdict, **k: dict(verdict))
        rec = tasks.ledger()[t["id"]]
        text = Path(rec["note_file"]).read_text(encoding="utf-8")
        assert rec["verdict"] == kind and f"VERDICT: {kind}: w" in text and text.count("VERDICT:") == 1


# ---- point 5: `task start` says it ------------------------------------------------------------------------------------

@pytest.mark.parametrize("cmd", ["fieldkit integration check --repo . --changed origin/main", "fk integration check",
                                 "python -m fieldkit integration check --repo .", "py -3 -m fieldkit integration check",
                                 r'"C:\Program Files\Python\python.exe" -m fieldkit integration check',
                                 "/opt/bin/fieldkit integration check"])
def test_the_general_check_is_known_in_every_form(cmd):
    assert "proves nothing about this row" in acceptline.general_warning(cmd)


@pytest.mark.parametrize("cmd", ["python -m pytest tests/test_x.py", "fieldkit integration list", "", None,
                                 "python -m pytest tests/test_fieldkit.py -k integration"])
def test_a_command_of_the_rows_own_is_not_named(cmd):
    assert acceptline.general_warning(cmd) == ""


@pytest.mark.parametrize("cmd, times", [("python -m fieldkit integration check --repo .", 1), (OK, 0)])
def test_task_start_prints_the_warning_once(iso, monkeypatch, capsys, cmd, times):
    from fieldkit import lifecycle
    from fieldkit.core import prepare
    from fieldkit.lifecycle import onestart
    monkeypatch.setattr(onestart, "at_start", lambda *a, **k: None)
    monkeypatch.setattr(prepare, "gate", lambda *a, **k: True)
    monkeypatch.setenv("FIELDKIT_AUTOWATCH", "off")
    monkeypatch.setattr(tasks, "start", lambda *a, **k: started(iso, k["accept"]))        # the real start, with no process
    assert lifecycle.cmd_task(["start", "brief.md", "--accept", cmd]) == 0
    said = capsys.readouterr().out
    assert said.count("proves nothing about this row") == times and "TASK " in said
