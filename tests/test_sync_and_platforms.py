# Version: 1.1.0 · updated 26-10-28-20-50
"""2026-10-16, owner: the Windows and Linux machines in sync, every tool working on both. fieldkit sync takes only
fast-forwards CI proved on both systems; platformcheck holds every card's `platforms` to its tests."""
import json
import subprocess

import pytest

from fieldkit.core import sync
from fieldkit.desk import platformcheck as pc


def _g(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(d), *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def _machines(tmp_path):
    hub = tmp_path / "hub.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(hub)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(hub), str(seed)], check=True, capture_output=True)
    (seed / "a.txt").write_text("1\n")
    _g(seed, "add", "-A")
    _g(seed, "commit", "-qm", "one")
    _g(seed, "push", "-q", "origin", "HEAD:main")
    win, lin = tmp_path / "win", tmp_path / "lin"
    for m in (win, lin):
        subprocess.run(["git", "clone", "-q", str(hub), str(m)], check=True, capture_output=True)
    (lin / "tool.py").write_text("print('new linux tool')\n")
    _g(lin, "add", "-A")
    _g(lin, "commit", "-qm", "linux adds a tool")
    _g(lin, "push", "-q", "origin", "HEAD:main")
    return win, lin


def test_a_commit_from_the_other_machine_is_taken_only_when_ci_proved_it(tmp_path, monkeypatch):
    win, _ = _machines(tmp_path)
    row = sync.state(win)
    assert row["verdict"] == "BEHIND" and row["behind"] == 1 and not row["ok"]
    no = sync.apply(dict(row), ci=lambda slug, sha: (False, "CI not green"))
    assert no["verdict"] == "BEHIND" and "refused: CI not green" in no["why"] and not (win / "tool.py").exists()
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")      # a local hub has no GitHub slug
    yes = sync.apply(sync.state(win), ci=lambda slug, sha: (True, "CI green on windows, ubuntu"))
    assert yes["verdict"] == "TAKEN" and (win / "tool.py").exists()


def test_a_pending_tip_takes_the_newest_green_commit_below_it(tmp_path, monkeypatch):
    """2026-10-28, plan item 30: main's tip is always mid-CI while PRs merge; the tip-only rule never took anything."""
    win, lin = _machines(tmp_path)
    green = _g(lin, "rev-parse", "HEAD")
    (lin / "late.py").write_text("print('merged a minute ago')\n")
    _g(lin, "add", "-A")
    _g(lin, "commit", "-qm", "still in CI")
    _g(lin, "push", "-q", "origin", "HEAD:main")
    tip = _g(lin, "rev-parse", "HEAD")
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    seen = []

    def ci(slug, sha):
        seen.append(sha)
        return (True, f"CI green for {sha[:10]}") if sha == green else (False, f"CI not green for {sha[:10]}: test (pending)")
    r = sync.apply(sync.state(win), ci=ci)
    assert seen == [tip, green]
    assert r["verdict"] == "TAKEN-PART" and not r["ok"] and r["behind"] == 1 and r["taken_sha"] == green
    assert _g(win, "rev-parse", "HEAD") == green and (win / "tool.py").exists() and not (win / "late.py").exists()
    assert f"to {green[:10]}" in r["why"] and "stayed 1 commit(s) behind the tip" in r["why"] and "pending" in r["why"]
    # nothing green at all: refused, the tree stays where it was
    r = sync.apply(sync.state(win), ci=lambda s, h: (False, "CI not green: red"))
    assert r["verdict"] == "BEHIND" and "refused: CI not green: red" in r["why"] and not (win / "late.py").exists()


def test_dirty_or_diverged_is_never_taken(tmp_path):
    win, lin = _machines(tmp_path)
    (lin / "a.txt").write_text("linux edit\n")                        # the commit to take changes a.txt ...
    _g(lin, "commit", "-qam", "linux edits a.txt")
    _g(lin, "push", "-q", "origin", "HEAD:main")
    (win / "a.txt").write_text("half-done\n")                          # ... and a.txt is half-done here
    r = sync.apply(sync.state(win), ci=lambda s, h: (True, "green"))
    assert r["verdict"] == "BEHIND" and "uncommitted a.txt" in r["why"]
    assert (win / "a.txt").read_text() == "half-done\n"
    _g(win, "commit", "-qam", "local work")
    r = sync.state(win)
    assert r["verdict"] == "DIVERGED" and not r["ok"]


def test_ci_must_cover_both_systems():
    class R:
        returncode, stderr = 0, ""
        stdout = '[{"name": "test (ubuntu-latest)", "status": "completed", "conclusion": "success"}]'
    ok, ev = sync.ci_green("o/r", "abc", run=lambda *a, **k: R())
    assert not ok and "no windows job" in ev


def _pages(*sizes, red=None):
    """What `gh api --paginate --jq '[...]'` prints: one JSON array per page, one after the other."""
    rows = [{"name": f"test (ubuntu-latest) {i}", "status": "completed", "conclusion": "success"} for i in range(sum(sizes))]
    rows[1]["name"] = "test (windows-latest)"
    if red is not None:
        rows[red]["conclusion"] = "failure"
    out, at = [], 0
    for n in sizes:
        out.append(json.dumps(rows[at:at + n]))
        at += n
    return "\n".join(out)


@pytest.mark.parametrize("red", [None, 150, 291])
def test_a_red_check_on_a_later_page_is_seen(red):
    """2026-12-20: 292 check runs, 6 red; only the first 30 were read and the commit was called green."""
    from fieldkit.emerge import trustci
    asked = []

    def run(cmd, **k):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, _pages(100, 100, 92, red=red), "")
    ok, ev = sync.ci_green("o/r", "a" * 40, run=run)
    state, text, _ = trustci.ci_state("o/r", "a" * 40, run=run)
    assert (ok, state) == ((True, "green") if red is None else (False, "red")), (ev, text)
    assert all("--paginate" in c for c in asked)


def test_ci_without_a_gh_login_reads_the_public_api_and_fails_closed():
    class R:
        returncode, stdout, stderr = 1, "", "gh: To get started with GitHub CLI, please run:  gh auth login"
    both = [{"name": "test (ubuntu-latest)", "status": "completed", "conclusion": "success"},
            {"name": "test (windows-latest)", "status": "completed", "conclusion": "success"}]
    ok, ev = sync.ci_green("o/r", "abc", run=lambda *a, **k: R(), public=lambda s, h: both)
    assert ok, ev

    def down(s, h):
        raise OSError("no network")
    ok, ev = sync.ci_green("o/r", "abc", run=lambda *a, **k: R(), public=down)
    assert not ok and "CI unreadable" in ev and "gh auth login" in ev and "no network" in ev

    def no_gh(*a, **k):
        raise FileNotFoundError("gh")
    red = [dict(both[0]), dict(both[1], conclusion="failure")]
    ok, ev = sync.ci_green("o/r", "abc", run=no_gh, public=lambda s, h: red)
    assert not ok and "not green" in ev


def test_a_repository_whose_jobs_do_not_name_the_system_is_mapped():
    runs = [{"name": n, "status": "completed", "conclusion": "success"} for n in ("build-test", "build")]
    ok, ev = sync.ci_green("gorillanobakaa-dot/Gorilla.Opencode", "abc", run=lambda *a, **k: (_ for _ in ()).throw(
        FileNotFoundError("gh")), public=lambda s, h: runs)
    assert not ok and "no windows job" in ev
    runs.append({"name": "build-test-windows", "status": "completed", "conclusion": "success"})
    ok, ev = sync.ci_green("gorillanobakaa-dot/Gorilla.Opencode", "abc", run=lambda *a, **k: (_ for _ in ()).throw(
        FileNotFoundError("gh")), public=lambda s, h: runs)
    assert ok, ev
    ok, ev = sync.ci_green("o/r", "abc", run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("gh")),
                           public=lambda s, h: runs)
    assert not ok      # the map is per repository: elsewhere "build-test" proves nothing


def test_cards_hold_their_platform_promise(tmp_path):
    t = tmp_path / "test_x.py"
    t.write_text("import pytest\npytestmark = pytest.mark.windows_only\n")
    cards = [{"id": "both", "platforms": ["windows", "linux"], "test": ["python", "-m", "pytest", str(t)]},
             {"id": "old", "platforms": ["windows"]},
             {"id": "new", "platforms": ["linux"]},
             {"id": "why", "platforms": ["linux"], "platforms_why": "reads /proc"},
             {"id": "odd", "platforms": ["amiga"]}]
    r = pc.check(cards, frozen={"old"})
    assert r["backlog"] == ["old"]
    joined = "\n".join(r["problems"])
    assert "both: promises ['linux']" in joined and "new: linux only" in joined and "odd: platforms" in joined
    # "why" says why in platforms_why, so the old rule passes it; the OS parity inventory (desk/os_parity.yaml) is the
    # new rule and wants a row for every single-system card (tests/test_osparity.py)
    assert not [p for p in r["problems"] if p.startswith("why:") and "platforms_why" in p]


def test_the_real_registry_has_no_platform_problem():
    """The backlog may only shrink: a new single-system card needs a port or a platforms_why."""
    assert pc.check()["problems"] == []


def test_the_newest_green_commit_is_taken_however_deep(tmp_path, monkeypatch):
    """I-76 (2026-12-12): ~70 merges a day; a 40-commit window held no green commit and main stayed 92 behind."""
    win, lin = _machines(tmp_path)
    shas = []
    for i in range(45):
        (lin / "n.txt").write_text(f"{i}\n")
        _g(lin, "add", "-A")
        _g(lin, "commit", "-qm", f"merge {i}")
        shas.append(_g(lin, "rev-parse", "HEAD"))
    _g(lin, "push", "-q", "origin", "HEAD:main")
    deep = shas[2]                                     # 42 below the tip: past the old 40-commit window
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    r = sync.apply(sync.state(win), ci=lambda s, h: (h == deep, "green" if h == deep else f"e2e queued on {h[:10]}"))
    assert r["verdict"] == "TAKEN-PART" and r["taken_sha"] == deep and _g(win, "rev-parse", "HEAD") == deep
    assert f"to {deep[:10]}" in r["why"] and "stayed 42 commit(s) behind the tip" in r["why"]


def test_a_walk_stopped_by_an_unreadable_ci_says_why(tmp_path, monkeypatch):
    """G15.15 (2026-12-14): sync named only the tip's reason; a read that failed 4 commits down hid a green commit."""
    win, lin = _machines(tmp_path)
    for i in range(5):
        (lin / "n.txt").write_text(f"{i}\n")
        _g(lin, "add", "-A")
        _g(lin, "commit", "-qm", f"merge {i}")
    _g(lin, "push", "-q", "origin", "HEAD:main")
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    seen = []

    def ci(s, h):
        seen.append(h)
        return (False, "CI unreadable (rate limit low)") if len(seen) == 3 else (False, f"not run on {h[:10]}")
    r = sync.apply(sync.state(win), ci=ci)
    assert len(seen) == 3 and r["verdict"] == "BEHIND" and _g(win, "rev-parse", "HEAD") != seen[0]
    assert "the walk stopped 3 commit(s) down: CI unreadable (rate limit low)" in r["why"]
    assert r["ci"].startswith("CI unreadable")


class _FakeGH:
    """fk gh's reader shape: json(*args) -> (data, why)."""
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def json(self, *a):
        self.asked.append(a[-1])
        for key, val in self.answers.items():
            if key in a[-1]:
                return val, ""
        return None, "HTTP 404"


def test_only_the_required_checks_decide_and_their_newest_run_counts():
    req = [{"type": "required_status_checks", "parameters": {"required_status_checks": [
        {"context": "test (ubuntu-latest)"}, {"context": "test (windows-latest)"}]}}, {"type": "deletion"}]
    gh = _FakeGH({"rules/branches/main": req})
    assert sync.required_checks("acme/App", gh=gh) == ("test (ubuntu-latest)", "test (windows-latest)")
    ok_run = {"check_runs": [{"id": 1, "status": "completed", "conclusion": "failure"},
                             {"id": 2, "status": "completed", "conclusion": "success"}]}     # a re-run passed
    gh = _FakeGH({"ubuntu": ok_run, "windows": ok_run})
    ok, ev = sync.required_green("acme/App", "abc123", ("test (ubuntu-latest)", "test (windows-latest)"), gh=gh)
    assert ok, ev
    gh = _FakeGH({"ubuntu": ok_run, "windows": {"check_runs": [{"id": 3, "status": "in_progress"}]}})
    ok, ev = sync.required_green("acme/App", "abc123", ("test (ubuntu-latest)", "test (windows-latest)"), gh=gh)
    assert not ok and "test (windows-latest) is in_progress" in ev
    gh = _FakeGH({"ubuntu": {"check_runs": []}})
    ok, ev = sync.required_green("acme/App", "abc123", ("test (ubuntu-latest)",), gh=gh)
    assert not ok and "has not run" in ev
    ok, ev = sync.required_green("acme/App", "abc123", ("test (ubuntu-latest)",), gh=_FakeGH({}))
    assert not ok and ev.startswith("CI unreadable")


def test_one_question_answers_for_every_commit_without_a_result(monkeypatch):
    """2026-12-24: 16 cancelled commits of a merge wave were 16 questions in every round of the keeper."""
    from fieldkit.github import ghcore
    req = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "test"}]}}]
    runs = [{"head_sha": "new", "status": "pending", "conclusion": None},
            {"head_sha": "mid", "status": "completed", "conclusion": "cancelled"},
            {"head_sha": "red", "status": "completed", "conclusion": "failure"},       # another check may have failed
            {"head_sha": "old", "status": "completed", "conclusion": "cancelled"},     # cancelled once, then run again
            {"head_sha": "old", "status": "completed", "conclusion": "success"}]
    green = {"check_runs": [{"id": 1, "status": "completed", "conclusion": "success"}]}
    gh = _FakeGH({"rules/branches/main": req, "actions/runs?branch=main": {"workflow_runs": runs}, "check-runs": green})
    readers = []
    monkeypatch.setattr(ghcore, "reader", lambda: readers.append(1) or gh)
    monkeypatch.delenv("FIELDKIT_SYNC_ALL_CHECKS", raising=False)
    ci = sync.default_ci("acme/App")
    said = {sha: ci("acme/App", sha) for sha in ("new", "mid", "red", "old", "not-listed")}
    assert [sha for sha, (ok, _) in said.items() if ok] == ["red", "old", "not-listed"]
    assert "no result (pending)" in said["new"][1] and "no result (cancelled)" in said["mid"][1]
    assert [a for a in gh.asked if "actions/runs?" in a][0].endswith("per_page=30"), "100 runs are 1.5 MB in every round"
    assert len(readers) == 1 and len([a for a in gh.asked if "check-runs" in a]) == 3


def test_an_unread_list_of_runs_asks_for_each_commit_as_before():
    assert sync.unproven_heads("acme/App", _FakeGH({})) == {}


def test_no_required_checks_keeps_the_both_systems_rule():
    gh = _FakeGH({"protection/required_status_checks": {"contexts": []}})
    assert sync.required_checks("acme/App", gh=gh) is None
    gh = _FakeGH({"protection/required_status_checks": {"contexts": ["build"]}})
    assert sync.required_checks("acme/App", gh=gh) == ("build",)


def test_g18_23_an_unrelated_dirty_file_does_not_freeze_the_updates(tmp_path):
    """L35: one uncommitted file the new commits do not touch kept the computer 231 commits behind for hours."""
    win, _ = _machines(tmp_path)
    (win / "a.txt").write_text("half-done\n")                          # the only upstream commit adds tool.py
    r = sync.apply(sync.state(win), ci=lambda s, h: (True, "green"))
    assert r["verdict"] in ("TAKEN", "IN-SYNC") and (win / "tool.py").exists()
    assert (win / "a.txt").read_text() == "half-done\n"                # the person's work is where it was
