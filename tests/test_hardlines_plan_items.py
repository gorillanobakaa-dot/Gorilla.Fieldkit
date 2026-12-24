"""Hard line 3 opened for an approved plan item (owner, 2026-10-28, "Yes, both": "headless autopilot may change
hooks/guards for an approved plan item, with tests that prove the check still fails"). Both ways: what it opens, and
everything that stays refused. Fixture plan, transcripts, repositories and proofs only."""
import json
import subprocess
from pathlib import Path

import pytest

from fieldkit import plan
from fieldkit.autopilot import hardlines as hl
from fieldkit.method import mutate

PLAN_MD = """| id | what | status |
|---|---|---|
| O4 | waits | PLANNED |
| R5 | router | DONE (PR #163) |
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / "fk" / "docs").mkdir(parents=True)
    (tmp_path / "fk" / "docs" / "HARNESS-PLAN.md").write_text(PLAN_MD, encoding="utf-8")
    monkeypatch.setattr(plan, "ROOT", tmp_path / "fk")
    monkeypatch.setenv("FIELDKIT_MUTATE_PROOFS", str(tmp_path / "proofs"))
    monkeypatch.setattr(hl, "STOP_FILE", tmp_path / "no-stop")
    return tmp_path


def brief(tmp_path, text):
    t = tmp_path / f"t-{abs(hash(text))}.jsonl"
    t.write_text(json.dumps({"type": "user", "message": {"content": text}}) + "\n", encoding="utf-8")
    return str(t)


def edit(path, transcript):
    return hl.decide("Edit", {"file_path": path, "old_string": "a", "new_string": "b"}, transcript=transcript)[0]


def test_an_open_plan_item_opens_hook_and_guard_files_and_nothing_else(env):
    o4, done, none = brief(env, "Do O4: one wake."), brief(env, "Do R5 again."), brief(env, "Tidy R9 and C1.")
    assert edit("fieldkit/autopilot/room.py", None) == "deny"
    assert edit("fieldkit/autopilot/room.py", none) == "deny"              # not in the plan
    assert edit("fieldkit/autopilot/room.py", done) == "deny"              # in the plan, already DONE
    assert edit("fieldkit/autopilot/room.py", o4) == "allow"
    assert edit("hooks/pre-commit", o4) == "allow"
    for f in ["fieldkit/autopilot/hardlines.py", "fieldkit/autopilot/claude_hook.py", "fieldkit/autopilot/budget.py",
              "fieldkit/autopilot/breaker.py", "fieldkit/method/mutate.py", ".git/hooks/pre-commit", "AGENTS.md",
              ".claude/settings.json", "state/mutate-proofs/a.json", ".gitignore"]:
        assert edit(f, o4) == "deny", f                                     # enforcing files and other protections
    cmd = lambda c: hl.decide("Bash", {"command": c}, transcript=o4)[0]   # noqa: E731
    assert cmd("echo x >> fieldkit/autopilot/room.py") == "allow"
    assert cmd("echo x >> fieldkit/autopilot/hardlines.py") == "deny"
    assert cmd("cp a fieldkit/autopilot/room.py && echo y >> AGENTS.md") == "deny"
    assert cmd("cp fieldkit/autopilot/room.py leakgate/allow.json") == "deny"   # one statement, a second protection
    assert hl.decide("Bash", {"command": "echo x >> fieldkit/autopilot/room.py"})[0] == "deny"


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


@pytest.fixture
def repo(env):
    r = env / "repo"
    (r / "fieldkit" / "autopilot").mkdir(parents=True)
    git(r, "init", "-q")
    git(r, "config", "user.email", "t@example.org")
    git(r, "config", "user.name", "t")
    (r / "README.md").write_text("x\n", encoding="utf-8")
    (r / "fieldkit" / "autopilot" / "room.py").write_text("A = 1\n", encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "base")
    return r


def prove(repo, caught=True):
    f = repo / "fieldkit" / "autopilot" / "room.py"
    plan_ = [{"file": str(f), "swap": ["1", "2"]}, {"file": str(f), "swap": ["A", "B"]}]
    res = [{"verdict": "caught"}, {"verdict": "caught" if caught else "survived"}]     # one survivor voids it
    return mutate.write_proof({"results": res}, plan_, ["pytest"])


def test_a_commit_of_a_guard_file_needs_the_item_and_a_proof_for_that_content(env, repo):
    o4 = brief(env, "Do O4.")
    commit = lambda t: hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo), transcript=t)  # noqa: E731
    (repo / "README.md").write_text("y\n", encoding="utf-8")
    git(repo, "add", "README.md")
    assert commit(None)[0] == "allow"                                      # no guard file staged: not this line's
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 2\n", encoding="utf-8")
    git(repo, "add", "-A")
    assert "names no open" in commit(None)[1]                              # `git add -A` no longer slips one in
    assert "no mutate proof" in commit(o4)[1]
    prove(repo, caught=False)
    assert "no mutate proof" in commit(o4)[1]                              # a survivor is no proof
    prove(repo)
    assert commit(o4)[0] == "allow"
    assert "passed for plan item" in commit(o4)[1] and "room.py" in commit(o4)[1]   # P137: it says why it let it pass
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 3\n", encoding="utf-8")
    git(repo, "add", "-A")
    assert "no mutate proof" in commit(o4)[1]                              # the proof was for other content
    assert "no mutate proof" in hl.decide("Bash", {"command": f"git -C {repo} commit -am x"}, cwd=str(env),
                                         transcript=o4)[1]
    prove(repo)
    assert hl.decide("Bash", {"command": f"git -C {repo} commit -am x"}, cwd=str(env), transcript=o4)[0] == "allow"
    git(repo, "reset", "-q")                                                # the change only in the working tree
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 4\n", encoding="utf-8")
    assert "no mutate proof" in hl.decide("Bash", {"command": f"git -C {repo} commit -am x"}, cwd=str(env),
                                         transcript=o4)[1]


def test_a_merge_of_main_is_judged_on_the_branchs_own_changes(env, repo):
    """P36 (idea I-11): main's own guard file, already proven there, does not block the merge commit; the branch's
    own change to a guard file still does."""
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 9\n", encoding="utf-8")
    git(repo, "commit", "-qam", "main's guard change")
    git(repo, "checkout", "-q", "-")
    (repo / "README.md").write_text("own\n", encoding="utf-8")
    git(repo, "commit", "-qam", "own change")
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "side")
    o4 = brief(env, "Do O4.")
    commit = lambda: hl.decide("Bash", {"command": "git commit -m merge"}, cwd=str(repo), transcript=o4)  # noqa: E731
    assert commit()[0] == "allow"                                           # only main's file differs from HEAD
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 10\n", encoding="utf-8")
    git(repo, "add", "-A")
    assert "no mutate proof" in commit()[1]                                 # the branch's own edit is still judged


def test_an_enforcing_file_in_a_commit_is_refused_whatever_the_brief(env, repo):
    (repo / "fieldkit" / "autopilot" / "hardlines.py").write_text("X = 1\n", encoding="utf-8")
    git(repo, "add", "-A")
    r = hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo), transcript=brief(env, "Do O4."))
    assert r[0] == "deny" and "fieldkit/autopilot/hardlines.py" in r[1]


# I10 (2026-11-11): HARD LINE 3 reads the plan's own item letters (fieldkit/plan.py ID), one definition. hardlines.py
# is an enforcing file no model may change; until the owner applies the one-line change (inbox) this test is skipped.
SAME_LETTERS = hl.ITEM.pattern == plan.ID.pattern


@pytest.mark.skipif(not SAME_LETTERS, reason="hardlines.ITEM awaits the owner's one-line change (I10, inbox)")
def test_a_p_item_opens_a_guard_commit_only_while_open_and_only_with_a_proof(env, repo, monkeypatch):
    (plan.ROOT / "docs" / "HARNESS-PLAN.md").write_text(PLAN_MD + "| P7 | wiring | OPEN |\n| P8 | old | DONE (PR #1) |\n",
                                                        encoding="utf-8")
    commit = lambda t: hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo), transcript=t)  # noqa: E731
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 2\n", encoding="utf-8")
    git(repo, "add", "-A")
    assert "names no open" in commit(brief(env, "Do P8."))[1]               # a done P item never opens it
    p7 = brief(env, "Do P7.")
    assert "no mutate proof" in commit(p7)[1]                               # open, but no proof yet
    prove(repo)
    assert commit(p7)[0] == "allow"


def _row_file(tmp_path, ident, state):
    d = tmp_path / "fk" / "docs" / "plan" / "rows"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{ident}.md").write_text(f"---\nstate: {state}\nplan: docs/HARNESS-PLAN.md\n---\n{ident} text\n",
                                   encoding="utf-8")


def test_a_new_item_kept_as_a_row_file_is_read(env):
    _row_file(env, "P90", "OPEN")
    assert hl.plan_item(brief(env, "Plan: P90 do the thing")) == "P90"


def test_a_row_file_marked_done_closes_the_table_item(env):
    _row_file(env, "O4", "DONE (PR #1)")
    assert hl.plan_item(brief(env, "Plan: O4 waits")) is None


def test_p137_a_commit_after_cd_is_judged_in_that_folder_wherever_the_hook_runs(env, repo, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 9\n", encoding="utf-8")
    git(repo, "add", "-A")
    here = hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo))
    for form in [f'cd "{repo.as_posix()}" && git commit -m x', f"cd {repo.as_posix()}; git commit -m x"]:
        moved = hl.decide("Bash", {"command": form}, cwd=str(elsewhere))
        assert moved[0] == here[0] == "deny", (form, moved)                 # same decision from any folder
        assert "room.py" in moved[1]


def test_p137_a_repository_whose_staged_files_cannot_be_read_is_refused(env, repo, monkeypatch):
    real = hl._git
    monkeypatch.setattr(hl, "_git", lambda r, *a: None if a[0] == "diff" else real(r, *a))
    out = hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo))
    assert out[0] == "deny" and "could not read" in out[1]


def test_p137_add_then_commit_in_one_command_is_judged_on_what_the_add_will_stage(env, repo):
    # the hook runs before `git add` does: the staged list is still empty, the guard file must count anyway
    (repo / "fieldkit" / "autopilot" / "room.py").write_text("A = 7\n", encoding="utf-8")
    (repo / "fieldkit" / "autopilot" / "new_guard.py").write_text("B = 1\n", encoding="utf-8")
    for form in ["git add -A && git commit -m x", "git add . ; git commit -m x", "git -C . add -A && git commit -qm x"]:
        out = hl.decide("Bash", {"command": form}, cwd=str(repo))
        assert out[0] == "deny" and "room.py" in out[1] and "new_guard.py" in out[1], (form, out)
    assert hl.decide("Bash", {"command": "git commit -m x"}, cwd=str(repo))[0] == "allow"   # nothing staged yet
