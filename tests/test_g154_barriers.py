"""G15.4: the barriers for report.said-done-unpushed, zero.ended-turn-without-watcher, report.count-without-list and
fix.old-rows-forgotten. Each test fails when its barrier is taken out (tests/g154_barriers_mutations.yaml)."""
import json

from fieldkit.core import scanlist
from fieldkit.lifecycle import donegate, watchguard


def fake(answers):
    """run(argv, cwd) -> (rc, out, err); `answers` maps the first two argv words to a reply."""
    def run(argv, cwd=None):
        return answers.get(" ".join(argv[:2]), (0, "", ""))
    return run


def pr(state="OPEN", checks=()):
    return (0, json.dumps({"state": state, "url": "https://g/pull/9", "statusCheckRollup": list(checks)}), "")


# ---- 1. task report --status done ----
def test_a_row_job_cannot_say_done_while_the_plan_calls_the_row_open():
    """G14.101: 59 reports of done with no pull request, the row stayed open, the keeper started it again."""
    from pathlib import Path
    job = {"brief": "C:/x/state/briefs/row-G14.101.md"}
    texts = {"open": "---\nstate: TODO\n---\nfix it\n", "done": "---\nstate: DONE: abc1234\n---\nfix it\n"}
    say = lambda t, **k: donegate.open_row_refusal(job, repo=Path("."), main_text=lambda repo, path: t, **k)   # noqa: E731
    why = say(texts["open"])
    assert "G14.101" in why and "docs/plan/rows/G14.101.md" in why and "--status blocked" in why
    assert say(texts["open"], pr="https://g/pull/9") == "" and say(texts["open"], branch="fix/x") == ""
    assert say(texts["done"]) == "" and say(None) == ""
    assert donegate.open_row_refusal({"brief": "state/briefs/other.md"}, main_text=lambda *_: texts["open"]) == ""


def test_done_without_a_branch_claims_no_code_and_passes():
    assert donegate.refusal("", run=fake({})) == ""


def test_done_with_unpushed_commits_is_refused_with_the_next_command():
    why = donegate.refusal("feat/x", run=fake({"git rev-list": (0, "3\n", "")}))
    assert "3 commit(s) not on GitHub" in why and "fieldkit ship push --auto" in why


def test_done_on_a_branch_never_pushed_is_refused():
    why = donegate.refusal("feat/x", run=fake({"git rev-list": (128, "", "unknown revision"), "git rev-parse": (0, "abc", "")}))
    assert "never pushed" in why and "fieldkit ship push --auto" in why


def test_done_with_no_pull_request_is_refused():
    why = donegate.refusal("feat/x", run=fake({"git rev-list": (0, "0\n", ""),
                                               "gh pr": (1, "", 'no pull requests found for branch "feat/x"')}))
    assert "no pull request" in why and "fieldkit ship push --auto" in why


def test_done_with_a_red_pull_request_is_refused_and_names_the_check():
    red = [{"name": "tests-linux", "conclusion": "FAILURE"}, {"name": "lint", "conclusion": "SUCCESS"}]
    why = donegate.refusal("feat/x", run=fake({"git rev-list": (0, "0\n", ""), "gh pr": pr(checks=red)}))
    assert "is red" in why and "tests-linux" in why and "lint" not in why and "ci-wait" in why


def test_done_with_pending_or_green_or_merged_passes():
    ok = {"git rev-list": (0, "0\n", "")}
    assert donegate.refusal("b", run=fake({**ok, "gh pr": pr(checks=[{"name": "t", "status": "IN_PROGRESS"}])})) == ""
    assert donegate.refusal("b", run=fake({**ok, "gh pr": pr(checks=[{"name": "t", "conclusion": "SUCCESS"}])})) == ""
    assert donegate.refusal("b", run=fake({**ok, "gh pr": pr("MERGED", [{"name": "t", "conclusion": "FAILURE"}])})) == ""


def test_github_unreachable_is_refused_as_not_verified_never_passed():
    why = donegate.refusal("b", run=fake({"git rev-list": (0, "0\n", ""), "gh pr": (1, "", "dial tcp: no such host")}))
    assert "NOT verified" in why


def _env_seen(monkeypatch, argv, autopilot):
    """The env given to the child for argv, inside or outside an autopilot run (None = inherited)."""
    from fieldkit.method import ship
    seen = {}

    class R:
        returncode, stdout, stderr = 0, "", ""

    def run(a, **kw):
        seen["env"] = kw.get("env")
        return R()
    monkeypatch.setattr(donegate.fkproc, "run", run)
    monkeypatch.setattr(ship, "_real_gh_config", lambda env: "REAL-GH")
    if autopilot:
        monkeypatch.setenv("FIELDKIT_AUTOPILOT", "1")
    else:
        monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    monkeypatch.setenv("GH_CONFIG_DIR", "no-credentials")
    donegate._run(argv)
    return seen["env"]


def test_inside_a_job_the_pull_request_is_read_with_ships_login(monkeypatch):
    env = _env_seen(monkeypatch, ["gh", "pr", "view", "b", "--json", "state"], autopilot=True)
    assert env["GH_CONFIG_DIR"] == "REAL-GH"
    assert "FIELDKIT_SHIP_PUSH" not in env and "FIELDKIT_SHIP_PYTHON" not in env


def test_only_the_pull_request_read_gets_the_login(monkeypatch):
    assert _env_seen(monkeypatch, ["gh", "pr", "merge", "b"], autopilot=True) is None
    assert _env_seen(monkeypatch, ["git", "push"], autopilot=True) is None
    assert _env_seen(monkeypatch, ["gh", "pr", "view", "b"], autopilot=False) is None


def test_the_report_command_is_wired_to_the_gate():
    import inspect

    from fieldkit import lifecycle
    src = inspect.getsource(lifecycle.cmd_task)
    assert "donegate.refusal(a.branch, a.pr)" in src and "NOT REPORTED" in src


# ---- 2. task start starts its own watcher ----
def test_start_watcher_runs_task_watch_for_the_job_detached(monkeypatch):
    seen = {}

    class P:
        pid = 2_000_000_001

    def popen(argv, **kw):
        seen.update(argv=argv, kw=kw)
        return P()
    monkeypatch.setattr("fieldkit.proc.Popen", popen)
    assert watchguard.start_watcher("T-9") == 2_000_000_001
    assert seen["argv"][-3:] == ["task", "watch", "T-9"]
    assert seen["kw"]["env"]["FIELDKIT_AUTOWATCH"] == "off"          # the watcher never starts a watcher


def test_a_watcher_that_cannot_start_is_zero_not_a_crash(monkeypatch):
    def boom(argv, **kw):
        raise OSError("no")
    monkeypatch.setattr("fieldkit.proc.Popen", boom)
    assert watchguard.start_watcher("T-9") == 0


def test_task_start_calls_start_watcher_after_noting_the_start():
    import inspect

    from fieldkit import lifecycle
    src = inspect.getsource(lifecycle.cmd_task)
    assert src.index("watchguard.note_start") < src.index("watchguard.start_watcher")


# ---- 4. a count has its list ----
def test_the_full_list_is_written_not_the_first_twenty(tmp_path, monkeypatch):
    monkeypatch.setattr(scanlist, "folder", lambda: tmp_path)
    rep = {"a.py": [{"line": i, "kind": "email", "excerpt": f"x{i}"} for i in range(1, 46)]}
    line = scanlist.count_line("privacy-scan", 45, "45 finding(s) in 1 file(s)", scanlist.findings_rows(rep))
    path = line.splitlines()[-1].split(": ", 1)[1]
    body = open(path, encoding="utf-8").read().splitlines()
    assert body[0] == "45 finding(s)" and len(body) == 46 and "a.py:45  email  x45" in body
    assert (tmp_path / "privacy-scan-latest.txt").is_file()


def test_privacy_scan_prints_the_list_path_next_to_its_count(tmp_path, monkeypatch, capsys):
    from fieldkit import cli
    monkeypatch.setattr(scanlist, "folder", lambda: tmp_path / "scans")
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "n.txt").write_text(("mail person@" + "realdomain.co.uk\n") * 3, encoding="utf-8")
    code = cli.main(["privacy", "scan", str(tmp_path / "w")])
    out = capsys.readouterr().out
    assert code == 3 and "Full list of 3 finding(s):" in out
    listed = (tmp_path / "scans" / "privacy-scan-latest.txt").read_text(encoding="utf-8").splitlines()
    assert listed[0] == "3 finding(s)" and len(listed) == 4


# ---- 5. old open plan rows ----
def test_old_open_rows_that_name_a_touched_file_are_listed(tmp_path):
    rows = tmp_path / "rows"
    rows.mkdir()
    (rows / "G9.1.md").write_text("---\nstate: TODO\n---\nMake watchguard start itself\n", encoding="utf-8")
    (rows / "G9.2.md").write_text("---\nstate: DONE\n---\nwatchguard done\n", encoding="utf-8")
    (rows / "G9.3.md").write_text("---\nstate: TODO\n---\nNothing about it\n", encoding="utf-8")
    (rows / "G9.4.md").write_text("---\nstate: TODO\n---\nwatchguard new row\n", encoding="utf-8")
    born = {"G9.1.md": 1000, "G9.4.md": 1000 + 9 * 86400}
    got = donegate.old_rows(["fieldkit/lifecycle/watchguard.py"], rows_dir=str(rows), now=1000 + 10 * 86400,
                            first_seen=lambda p: born.get(p.name, 0))
    assert [g[0] for g in got] == ["G9.1"] and got[0][1] == 10        # DONE, unrelated and under-7-day rows stay out


def test_old_rows_lines_name_the_next_command(monkeypatch):
    monkeypatch.setattr(donegate, "_run", lambda argv, cwd=None: (0, "fieldkit/lifecycle/watchguard.py\n", ""))
    monkeypatch.setattr(donegate, "old_rows", lambda changed, **kw: [("G9.1", 10, "Make it")])
    lines = donegate.old_rows_lines("feat/x")
    assert "G9.1" in lines[1] and lines[-1].startswith("NEXT: fk master")
    assert donegate.old_rows_lines("") == []
