"""A check that could not look says so; it never says that all is well (audit 2026-12-24, second group)."""
import json
from types import SimpleNamespace

import pytest

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


def ran(out="", rc=0, err=""):
    return lambda *a, **k: SimpleNamespace(returncode=rc, stdout=out, stderr=err)


# -- guards ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("cmd", ["cd x && gh release create v1", "true; rm -rf /", "python a.py | gh pr merge 1",
                                 "python -m fieldkit ship push", "git -C x tag -d v1", "cd x; gh api repos", "true | reboot"])
def test_a_grant_is_refused_wherever_the_hard_line_stands(cmd):
    from fieldkit.autopilot import preapprove
    with pytest.raises(ValueError):
        preapprove.claude_settings({"job": "J", "bash": [cmd]})
    preapprove.claude_settings({"job": "J", "bash": ["git status && git diff", "python -m fieldkit size find"]})


def test_a_hash_in_a_text_hides_no_limit_and_a_waiter_needs_its_reason():
    from fieldkit import limit_gate
    assert limit_gate.scan_lines([(1, 'run("#1", timeout=30)')])
    assert limit_gate.scan_lines([(1, "p.wait(timeout=30)  # waiter")])
    assert not limit_gate.scan_lines([(1, 'run("a\\"#", x)  # timeout=30 in a comment')])


def test_popen_and_spawn_open_a_window_too():
    from fieldkit import no_console
    for call in ("os.popen('x')", "os.spawnv(0, 'x', [])"):
        assert no_console.scan_python_source(f"import os\n{call}\n", "fieldkit/x.py"), call


def test_the_memory_budget_without_its_reader_is_not_ok(monkeypatch, capsys):
    from fieldkit.hog import budget
    monkeypatch.setattr(budget, "psutil", None)
    assert budget.main(["check"]) == 3 and "NOT CHECKED" in capsys.readouterr().out


def test_an_audit_that_broke_fails():
    from fieldkit.hog import consoles
    res = {"fieldkit_owned": [], "terminal_windows": 0}
    assert consoles.failures(res) == [] and "OSError" in consoles.failures({**res, "error": "OSError: x"})[0]


def test_the_hook_proof_needs_every_call_at_the_server(capsys):
    from fieldkit.hookd import rustproof
    rep = {"calls": 3, "warm": 3, "differing": [], "fallback_differing": [], "fallback_calls": 0}
    assert rustproof.verdict(rep) == 0 and "PASS" in capsys.readouterr().out
    assert rustproof.verdict({**rep, "warm": 2}) == 3
    out = capsys.readouterr().out
    assert "NOT PROVEN" in out and "PASS" not in out


@pytest.mark.parametrize("out, ok", [
    ("Leap Indicator: 0(no warning)\nSource: time.windows.com,0x9\n", True),
    ("Leap Indicator: 0(no warning)\nSource: Local CMOS Clock\n", False),
    ("Leap Indicator: 3(not synchronized)\nSource: time.windows.com\n", False),
    ("Sprungindikator: 0\nQuelle: time.windows.com\n", None)])
def test_a_clock_that_follows_nobody_is_not_right(monkeypatch, out, ok):
    from fieldkit.mandate import health
    monkeypatch.setattr(health.sys, "platform", "win32")
    assert health.clock(run=ran(out))[0] is ok


# -- nothing was read ------------------------------------------------------------------------------------------------
def test_no_reference_found_is_not_all_references_exist(tmp_path):
    from fieldkit.build import refcheck
    (tmp_path / "a.html").write_text("nothing here", encoding="utf-8")
    r = refcheck.check_regex(tmp_path, 'src="([^"]+)"', "*.html")
    assert not r["ok"] and "nothing was checked" in refcheck.lines(r)[0]
    assert refcheck.check_markdown(tmp_path)["ok"]                  # a folder without links is fine


def test_a_stray_backslash_in_an_f_string_is_found(tmp_path):
    from fieldkit.build import pyliterals
    f = tmp_path / "x.py"
    f.write_text('a = f"x\\d{1}"\nb = r"\\d"\n', encoding="utf-8")
    assert [(x["line"], x["fixable"]) for x in pyliterals.check_file(f)["findings"]] == [(1, False)]


def test_one_size_draws_no_line_and_the_last_line_counts(tmp_path):
    from fieldkit.flow import bench
    assert "NOT CHECKED" in bench.verdict([{"mb": 1}])[0]
    log = tmp_path / "a.jsonl"
    log.write_bytes(b"error: 1\nerror: 2")
    assert bench.read_once(log)[0] == 2


def test_an_optional_step_that_failed_is_said(tmp_path):
    from fieldkit.flow import runner
    me = SimpleNamespace(out=tmp_path, wf={"name": "w"})
    assert runner.Run._next_line(me, None, [])[1].endswith(str(tmp_path))
    code, said = runner.Run._next_line(me, None, ["lint"])
    assert code == 0 and "lint" in said and "failed" in said
    me = SimpleNamespace(wf={"steps": [{"id": "lint", "optional": True}]}, again=True, checkpoint={}, progress=SimpleNamespace(update=lambda *a, **k: None),
                         _step=lambda s: (1, "failed", ""), _next_line=lambda failed, left_out: (failed, left_out))
    assert runner.Run.run(me) == (None, ["lint"])


def test_ideas_that_cannot_be_read_are_not_zero(monkeypatch):
    from fieldkit import ideas
    monkeypatch.setattr(ideas, "listing", lambda *a: 1 / 0)
    assert ideas.parked_count() is None and "could not be read" in ideas.line()


def test_a_folder_git_cannot_list_has_no_clean_answer(monkeypatch, tmp_path):
    from fieldkit import one_list_check
    monkeypatch.setattr(one_list_check.subprocess, "run", ran(rc=128, err="not a repository"))
    with pytest.raises(SystemExit, match="NOT CHECKED"):
        one_list_check.second_lists(tmp_path)


def test_a_philosophy_that_points_at_an_empty_page_has_no_core(tmp_path):
    from fieldkit import philosophy_check as pc
    (tmp_path / "docs").mkdir()
    (tmp_path / "PHILOSOPHY.md").write_text("The core is in docs/VISION.md.\n", encoding="utf-8")
    page = tmp_path / "docs/VISION.md"
    page.write_text("later\n", encoding="utf-8")
    assert pc.check(tmp_path, "x")
    page.write_text("\n".join((pc.BEGIN, *pc.KEY, pc.END)), encoding="utf-8")
    assert pc.check(tmp_path, "x") == []


def test_a_full_list_from_github_is_named_as_cut_off():
    from datetime import datetime, timedelta, timezone
    from fieldkit import metrics
    now = datetime.now(timezone.utc)
    rows = [{"createdAt": now.isoformat()}] * 1000
    assert metrics._cap_hit(rows, now - timedelta(days=1), now + timedelta(days=1))
    assert not metrics._cap_hit(rows[:999], now - timedelta(days=1), now + timedelta(days=1))
    assert [x[0] for x in metrics._cut_off({"prs_cap_hit": True, "runs_cap_hit": False})] == ["PRs before the newest 1000"]


# -- is it built in --------------------------------------------------------------------------------------------------
def test_a_test_file_that_never_names_the_card_is_no_test_of_it(tmp_path):
    from fieldkit.integration import core
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_a.py").write_text("def test_other():\n    assert 1\n", encoding="utf-8")
    card = {"id": "wifi-channel", "path": "fieldkit/wifi.py", "test": ["tests/test_a.py"], "entry": ["python", "-m", "fieldkit"]}
    assert "never names wifi-channel" in core.test_gap(core.Repo(tmp_path), card, "a test")
    (tmp_path / "tests/test_a.py").write_text("import wifi_channel\n", encoding="utf-8")
    assert core.test_gap(core.Repo(tmp_path), card, "a test") is None
    assert core.test_gap(core.Repo(tmp_path), {**card, "test": ["tests/none.py"]}, "a test") == "a test"


def test_the_systems_of_a_matrix_job_are_read(tmp_path):
    from fieldkit.integration import core
    d = tmp_path / ".github/workflows"
    d.mkdir(parents=True)
    (d / "e.yml").write_text("jobs:\n  e2e:\n    runs-on: ${{ matrix.os }}\n    strategy:\n      matrix:\n"
                             "        os: [ubuntu-latest]\n", encoding="utf-8")
    card = {"id": "x", "platforms": ["linux", "windows"], "e2e": {"linux": "e2e", "windows": "e2e"}}
    said = core.check_e2e(core.Repo(tmp_path), {}, card)
    assert "windows: job 'e2e'" in said and "linux" not in said.split(":", 1)[1].split("runs on")[0]


def test_a_full_check_says_what_it_did_not_ask(tmp_path):
    from fieldkit.integration import core, selftest
    selftest.build(tmp_path, "fieldkit")
    assert core.run_check(tmp_path)["e2e_not_asked"]
    assert "NOT CHECKED" in core.not_asked({"e2e_not_asked": ["a"]})[0] and core.not_asked({}) == []


# -- the cable -------------------------------------------------------------------------------------------------------
def test_a_linux_firewall_that_is_on_is_not_called_fine(tmp_path):
    from fieldkit.peers import link_checks as c
    r = c.firewall("linux", active_fn=lambda: "ufw")
    assert r["verdict"] == "PROBLEM" and "NOT checked" in r["detail"]
    assert c.firewall("linux", active_fn=lambda: "")["verdict"] == "OK"
    conf = tmp_path / "ufw.conf"
    conf.write_text("ENABLED=yes\n", encoding="utf-8")
    assert c._linux_firewall(run=ran(rc=1), conf=conf) == "ufw"
    conf.write_text("ENABLED=no\n", encoding="utf-8")
    assert c._linux_firewall(run=ran(rc=1), conf=conf) == "" and c._linux_firewall(run=ran("running"), conf=conf) == "firewalld"


def test_an_owner_of_the_port_nobody_could_read_is_said():
    from fieldkit.peers import link_ops
    assert "could not be read" in link_ops._who_listens(5, None, True, "10.0.0.1", "log")[1]
    assert "could not be read" not in link_ops._who_listens(5, 5, True, "10.0.0.1", "log")[1]
    assert link_ops._who_listens(5, 6, True, "10.0.0.1", "log")[0] == 3


def test_a_remote_answer_that_cannot_be_read_is_no_success(monkeypatch):
    from fieldkit.agents import ssh
    monkeypatch.setattr(ssh, "resolve_ssh_host", lambda *a, **k: {})
    monkeypatch.setattr(ssh, "ssh_argv", lambda *a, **k: ["ssh"])
    assert ssh.run_ssh_ask(host="h", brief="b", to_agent="claude", run=ran("welcome to the machine"))["ok"] is False
    assert ssh.run_ssh_ask(host="h", brief="b", to_agent="claude", run=ran('{"ok": true}'))["ok"] is True


# -- reports ---------------------------------------------------------------------------------------------------------
def test_missing_claim_rules_are_a_finding():
    from fieldkit import sitrep
    assert "not checked" in sitrep.conduct_claim_problems({"What happened": ["x"]}, claims={})[0]


def test_a_running_job_needs_its_pull_request_on_its_own_line():
    from fieldkit.sitrep import hidden
    job = {"id": "T-20261216-045300-0b442c"}
    assert hidden.hidden_problems({hidden.SECTION: ["Job 0b442c", "another one, PR 12"]}, [job])
    assert not hidden.hidden_problems({hidden.SECTION: ["Job 0b442c, started, PR none."]}, [job])


def test_a_way_back_that_was_not_written_is_in_the_journal(monkeypatch, tmp_path):
    from fieldkit.method import undo
    from fieldkit.tidy import actions
    monkeypatch.setattr(undo, "record_command", lambda *a, **k: 1 / 0)
    actions._journal_undo(tmp_path, {"op": "recycle-branch", "name": "b", "tip": "abc"}, tmp_path, None)
    line = json.loads((tmp_path / "state/tidy/journal.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert "ZeroDivisionError" in line["undo_not_recorded"] and line["tip"] == "abc"


# -- a student's work ------------------------------------------------------------------------------------------------
def test_a_skipped_gate_is_never_ready_to_submit():
    from fieldkit.academic import check as ck
    assert ck._verdict([], [], []) == "READY TO SUBMIT"
    assert ck._verdict([], [], ["identifiers online"]) == "NOT FULLY CHECKED: identifiers online"
    assert ck._verdict(["x"], [], ["y"]) == "NOT READY"


def test_a_header_that_could_not_be_read_is_not_clean(tmp_path):
    from fieldkit.academic import check as ck
    broken = tmp_path / "a.docx"
    broken.write_bytes(b"not a word file")
    assert ck._header_text(str(broken)) is None and ck._header_text("a.md") == ""
    assert ck._name_gate("Sam Example", [], None)[0] == "WARN" and ck._name_gate("Sam Example", [], "")[0] == "PASS"


def test_the_message_of_a_reader_is_no_feedback_sheet(monkeypatch):
    from fieldkit.academic import read_sources, record
    monkeypatch.setattr(read_sources, "read_file", lambda p: read_sources.ERROR_PREFIX + " no reader for pdf")
    with pytest.raises(ValueError, match="no reader for pdf"):
        record.read_text("sheet.pdf")


# -- programs and GitHub ---------------------------------------------------------------------------------------------
def test_a_place_that_could_not_be_searched_is_named(monkeypatch):
    from fieldkit.app import find as F

    def src_path(query, env):
        raise OSError("disk gone")
    monkeypatch.setattr(F, "sources_for", lambda osname: [src_path])
    unread = []
    assert F.find("x", env={"osname": "linux", "procs": []}, unread=unread) == []
    assert unread == ["path (OSError: disk gone)"]


def test_a_refused_read_keeps_the_run_and_a_deleted_run_goes():
    from fieldkit.analytics import collect
    client = SimpleNamespace(get=lambda *a, **k: (502, None, {}))
    with pytest.raises(collect.Paused, match="502"):
        collect.check_runs_rest(client, "o/r", {"id": 1})
    client.get = lambda *a, **k: (404, None, {})
    assert collect.check_runs_rest(client, "o/r", {"id": 1}) == []


# -- the browser -----------------------------------------------------------------------------------------------------
def test_looking_at_a_diff_proves_no_claim():
    from fieldkit.buildh import claude_watch as w
    look, test = [("t" * 20, "tool", "Bash", c, False) for c in ("git diff", "python -m pytest -q")]
    claim = ("t" * 20, "text", "", "x" * 3000 + " all tests pass", False)
    assert any(f["category"] == "premature confidence" for f in w.detect([look, claim]))
    assert not any(f["category"] == "premature confidence" for f in w.detect([test, claim]))


def test_no_dialog_measured_is_no_clean_dialog():
    from fieldkit.buildh import clipcheck
    assert clipcheck._verdict([])[0] is False and "nothing is proven" in clipcheck._verdict([])[1]
    assert clipcheck._verdict([{"verdict": "CLEAN"}])[0] and not clipcheck._verdict([{"verdict": "OURS"}])[0]


def test_two_silent_probes_are_not_the_same_profile(tmp_path):
    from fieldkit.buildh import profilediff
    r = profilediff.diff("inst", "p", tmp_path, run=lambda *a, **k: {"done": True, "lines": []})
    assert not r["ok"] and "UNKNOWN" in profilediff.lines(r, "p", tmp_path)[0]


class _Browser:
    """A stand-in for a started browser: it writes what a real one would, then runs until it is stopped."""

    def __init__(self, argv, files):
        from pathlib import Path
        for name, text in files.items():
            (Path(argv[argv.index("-profile") + 1]) / name).write_text(text, encoding="utf-8")

    def wait(self, timeout=None):
        return 0


@pytest.mark.parametrize("row, files, ok", [
    ("startup_row", {}, False), ("startup_row", {"compatibility.ini": "x"}, True),
    ("egress_row", {}, False), ("egress_row", {"http.log": "uri=https://page.example/a\n"}, True),
    ("egress_row", {"http.log": "uri=https://page.example/a\nuri=https://push.services.mozilla.com/x\n"}, False)])
def test_a_browser_that_never_ran_proves_nothing(monkeypatch, tmp_path, row, files, ok):
    from fieldkit.buildh import layout, proof, throwaway
    monkeypatch.setattr(throwaway, "root", lambda: tmp_path)
    monkeypatch.setattr(layout, "exe", lambda d: "firefox")
    monkeypatch.setattr(layout, "start", lambda argv, **k: _Browser(argv, files))
    monkeypatch.setattr(layout, "stop", lambda p: None)
    kw = {"url": "https://page.example/a"} if row == "egress_row" else {}
    r = getattr(proof, row)(tmp_path, **kw)
    assert r["ok"] is ok, r


def test_a_listener_on_another_known_port_is_an_open_door(monkeypatch, tmp_path):
    from fieldkit.buildh import doors, layout, throwaway
    proc = SimpleNamespace(pid=1, poll=lambda: None)
    monkeypatch.setattr(throwaway, "root", lambda: tmp_path)
    monkeypatch.setattr(layout, "exe", lambda d: "firefox")
    monkeypatch.setattr(layout, "start", lambda *a, **k: proc)
    monkeypatch.setattr(layout, "stop", lambda p: None)
    monkeypatch.setattr(doors, "answers", lambda *a, **k: False)
    monkeypatch.setattr(doors, "listening", lambda pid: {2828, 50000})
    r = doors.try_door("d3", tmp_path, wait=1.5)
    assert not r["ok"] and "2828" in r["evidence"] and "50000" not in r["evidence"]
