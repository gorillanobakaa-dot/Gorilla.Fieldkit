"""fieldkit many: the parts that decide (parsing, grouping, workers, ceilings, guards) with made-up numbers, and small real
runs. The run with 600 commands and 300 files, counted from outside, is .github/e2e/many.py."""
import json
import os
import subprocess
import sys

import pytest

from fieldkit import many

PY = sys.executable
GB = 2 ** 30


def test_two_output_folders_in_one_second_never_collide(monkeypatch):
    """CI main red 2026-12-19: many-<second>-<pid> was made twice by one process in one second (scratch.Refused)."""
    from fieldkit import scratch
    names = []
    monkeypatch.setattr(scratch, "new", lambda job, **k: (names.append(job) or job, None))
    monkeypatch.setattr(many.time, "strftime", lambda fmt, *a: "20261219-095940")
    many.new_out()
    many.new_out()
    assert len(set(names)) == 2, names


def test_a_caller_that_read_the_answers_leaves_no_folder(tmp_path, monkeypatch):
    """2026-12-30: two checks of every push left a folder each: 7,509 of them in a week."""
    from fieldkit import scratch
    monkeypatch.setattr(scratch, "root", lambda: tmp_path)
    monkeypatch.setattr(scratch, "state_dir", lambda: tmp_path.parent)
    rep, other = many.run([[PY, "-c", "print(1)"]]), many.new_out()
    assert not rep["failed"] and len(list(tmp_path.iterdir())) == 2
    many.read_out(rep)
    assert [p.name for p in tmp_path.iterdir()] == [other.name]


# ---- the list
def test_windows_path_keeps_its_backslashes():
    assert many.parse_line(r'C:\t\a.exe "C:\my files\x.txt"', "win32") == [r"C:\t\a.exe", r"C:\my files\x.txt"]
    assert many.parse_line(r"cat my\ file", "linux") == ["cat", "my file"]


def test_json_line_is_taken_word_for_word():
    assert many.parse_line('["a", "b | c", ""]') == ["a", "b | c", ""]
    for bad in ("[1]", "[]", "[oops"):
        with pytest.raises(many.Usage):
            many.parse_line(bad)


@pytest.mark.parametrize("line", ["a | b", "a > out", "a && b", "a; b", "a $(b)", "a `b`", "a & b"])
def test_shell_syntax_is_refused_not_passed_as_words(line):
    with pytest.raises(many.Usage, match="shell syntax"):
        many.parse_line(line, "linux")


def test_quoted_shell_syntax_is_a_word():
    assert many.parse_line('bash -c "a | b"', "linux") == ["bash", "-c", "a | b"]


def test_list_skips_comments_and_names_the_bad_line():
    assert many.parse_commands("﻿a 1\n\n# no\n b 2 \n") == [["a", "1"], ["b", "2"]]
    with pytest.raises(many.Usage, match="line 3"):
        many.parse_commands("a\nb\nc | d\n")


def test_file_list():
    assert many.parse_files("a b.txt\r\n\n-rf\n") == ["a b.txt", "./-rf"]
    assert many.parse_files("a\nb\0c\0") == ["a\nb", "c"]


# ---- grouping
def test_300_files_are_one_call():
    files = [f"f{i}.py" for i in range(300)]
    assert many.group_files(["lint", "-q", "{}", "--end"], files) == [["lint", "-q", *files, "--end"]]


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_groups_stay_under_the_limit_and_lose_nothing(platform):
    files = [f"folder with space/file {i}.py" for i in range(500)]
    calls = many.group_files(["lint", "{}"], files, limit=2000, platform=platform)
    assert [f for c in calls for f in c[1:]] == files
    assert 1 < len(calls) < 20
    line = subprocess.list2cmdline if platform == "win32" else " ".join
    assert all(len(line(c)) <= 2000 for c in calls)


def test_group_size_and_one_file_per_call():
    assert [len(c) - 1 for c in many.group_files(["x"], list("abcde"), group=2)] == [2, 2, 1]
    assert many.group_files(["x", "--in={}"], ["a", "b"], one=True) == [["x", "--in=a"], ["x", "--in=b"]]
    assert many.group_files(["x"], ["a"], one=True) == [["x", "a"]]
    for template in (["x", "--in={}"], ["x", "{}", "{}"], []):
        with pytest.raises(many.Usage):
            many.group_files(template, ["a"])


def test_batch_file_limit_is_the_one_of_cmd():
    assert many.line_limit("npm.CMD", "win32") < 8191 < many.line_limit("x.exe", "win32") < 32767
    assert many.line_limit("npm.cmd", "linux") == many.LINE_LIMIT["other"]


def test_batch_program_refuses_characters_cmd_would_act_on(monkeypatch):
    monkeypatch.setattr(many.sys, "platform", "win32")
    which = {"npm": r"C:\n\npm.cmd"}.get
    assert many.resolve(["npm", "run"], which) == [r"C:\n\npm.cmd", "run"]
    with pytest.raises(many.Usage, match="batch file"):
        many.resolve(["npm", "a&calc"], which)
    assert many.resolve(["tool", "a&b"], which) == ["tool", "a&b"]


# ---- the guards
def test_hard_line_and_router_judge_every_command(tmp_path, monkeypatch):
    from fieldkit import admission
    monkeypatch.delenv(admission.NESTED, raising=False)
    assert many.refusal(["git", "push", "origin", "main"], str(tmp_path))
    assert many.refusal([r"C:\Program Files\Git\cmd\git.exe", "push", "origin", "main"], str(tmp_path))
    assert not many.refusal([PY, "-c", "print(1)"], str(tmp_path))


def test_refused_list_starts_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(many, "Run", lambda *a, **k: pytest.fail("a run was made"))
    lst = tmp_path / "l.txt"
    lst.write_text("git status\ngit push origin main\n")
    assert many.main([str(lst), "--json"]) == 2
    assert "nothing was started" in json.loads(capsys.readouterr().out)["error"]


# ---- how many at once
def test_workers():
    def w(**k):
        return many.plan_workers(**{"cores": 8, "free": 20 * GB, "floor": 2 * GB, **k})
    assert w() == 8
    assert w(cores=64) == many.MAX_WORKERS
    assert w(free=3 * GB) == 2                      # memory carries two
    assert w(free=1 * GB) == 1
    assert w(heavy=1) == 4
    assert w(temp_c=96, hot=95) == 1
    assert w(temp_c=94, hot=95) == 8
    assert w(asked=3) == 3 and w(asked=30) == 8     # a request only lowers


# ---- what is alive
ROWS = [{"pid": 1, "ppid": 0, "name": "python.exe"}, {"pid": 2, "ppid": 1, "name": "conhost.exe"},
        {"pid": 10, "ppid": 1, "name": "a.exe"}, {"pid": 11, "ppid": 10, "name": "b.exe"},
        {"pid": 12, "ppid": 11, "name": "conhost.exe"}, {"pid": 90, "ppid": 0, "name": "other.exe"},
        {"pid": 91, "ppid": 90, "name": "conhost.exe"}]


def test_census_counts_our_own_and_nothing_else():
    c = many.census(ROWS, {0: {10}}, {1}, {11: 1, 90: 5})
    assert (c["procs"], c["consoles"], c["windows"]) == (2, 2, 1)
    assert c["by"][0] == {"pids": {10, 11}, "hosts": {12}, "windows": 1}


def test_census_never_adopts_older_orphans_through_a_recycled_pid():
    """e2e-many, PR 1009 (2026-12-10): a new command got pid 760, a pid that old orphans still named as ppid; their
    windows stopped the innocent command and 131 processes were counted under 2 workers."""
    rows = [{"pid": 760, "ppid": 1, "name": "python.exe", "created": 500.0},             # our command, new
            {"pid": 800, "ppid": 760, "name": "svc.exe", "created": 10.0},                # orphan of the old 760
            {"pid": 801, "ppid": 800, "name": "ui.exe", "created": 11.0},
            {"pid": 900, "ppid": 760, "name": "child.exe", "created": 500.2},             # its real child
            {"pid": 901, "ppid": 760, "name": "conhost.exe", "created": 500.001}]         # same tick: still a child
    c = many.census(rows, {0: {760}}, set(), {801: 1, 800: 2})
    assert c["by"][0] == {"pids": {760, 900}, "hosts": {901}, "windows": 0}
    assert c["windows"] == 0 and c["procs"] == 2


def test_process_rows_carry_the_start_time():
    rows = many.process_rows()
    me = next(r for r in rows if r["pid"] == os.getpid())
    assert isinstance(me["created"], float) and me["created"] > 0


class Box:
    job = None

    def __init__(self, *pids):
        self.tracked, self.root, self.killed = dict.fromkeys(pids, 0), pids[0], None

    def kill(self, why):
        self.killed = why


def fake(tmp_path, rows, boxes, free=20 * GB, wins=None, now=None, **kw):
    now = now or [0.0]
    r = many.Run([["x"]] * 9, tmp_path, say=lambda s: None, rows=lambda: rows, windows=lambda: wins or {},
                 mem=lambda: (free, 32 * GB), clock=lambda: now[0],
                 load=lambda: {"cores": 8, "temp_c": None, "hot": None, "heavy": 0}, **kw)
    r.mine = lambda: {1}
    r.adapt()
    r.active = dict(enumerate(boxes))
    return r


def storm(n, root=10):
    return [{"pid": root, "ppid": 1, "name": "a"}] + [{"pid": 1000 + i, "ppid": root, "name": "b"} for i in range(n)]


def test_process_ceiling_waits_then_stops_the_cause(tmp_path):
    now = [0.0]
    small = {"pid": 20, "ppid": 1, "name": "c"}
    r = fake(tmp_path, [*storm(12), small], [Box(10), Box(20)], now=now, max_procs=10)
    assert r.look() is False and r.active[0].killed is None and r.allowed == 1
    now[0] = many.GRACE_S
    r.look()
    assert "processes" in r.active[0].killed and r.active[1].killed is None


def test_far_past_the_ceiling_is_stopped_at_once(tmp_path):
    r = fake(tmp_path, storm(40), [Box(10)], max_procs=10)
    r.look()
    assert r.active[0].killed


def test_under_the_ceilings_there_is_room(tmp_path):
    r = fake(tmp_path, storm(3), [Box(10)])
    assert r.look() is True and r.active[0].killed is None and not r.notes


def test_console_ceiling(tmp_path):
    rows = [{"pid": 10, "ppid": 1, "name": "a"}] + [{"pid": 50 + i, "ppid": 10, "name": "conhost.exe"} for i in range(9)]
    r = fake(tmp_path, rows, [Box(10)])
    assert r.look() is False and "consoles" in r.active[0].killed


def test_low_memory_starts_nothing_and_stops_only_when_almost_gone(tmp_path):
    r = fake(tmp_path, storm(1), [Box(10), Box(20)], free=3 * GB, min_free_pct=10)
    assert r.look() is False and not any(b.killed for b in r.active.values())
    r = fake(tmp_path, storm(1), [Box(10), Box(20)], free=1 * GB, min_free_pct=10)
    r.look()
    assert r.active[1].killed and not r.active[0].killed        # the newest one


def test_visible_window_stops_the_command_that_opened_it(tmp_path):
    rows = [{"pid": 10, "ppid": 1, "name": "a"}, {"pid": 20, "ppid": 1, "name": "b"}]
    r = fake(tmp_path, rows, [Box(10), Box(20)], wins={20: 1, 999: 4})
    r.look()
    assert "window" in r.active[1].killed and r.active[0].killed is None


def test_limits_can_be_tightened_never_loosened(tmp_path):
    r = many.Run([], tmp_path, max_procs=5000, max_consoles=500, min_free_pct=0.1)
    assert (r.max_procs, r.max_consoles, r.pct) == (many.MAX_PROCS, many.MAX_CONSOLES, many.floor_pct())


def test_no_shared_console_is_a_refusal(monkeypatch):
    from fieldkit import proc
    monkeypatch.setattr(many.sys, "platform", "win32")
    monkeypatch.setattr(proc, "_shared_console", lambda: False, raising=False)
    with pytest.raises(many.Usage, match="nothing was started"):
        many.console()


# ---- small real runs
def test_one_failure_hides_nothing(tmp_path):
    calls = [[PY, "-c", f"print({i}); raise SystemExit({i == 1})"] for i in range(4)] + [["no-such-program-fk"]]
    rep = many.run(calls, workers=2, out=tmp_path / "o")
    assert (rep["commands"], rep["ok"], many.code(rep)) == (5, 3, 3)
    assert [(r["n"], r["status"]) for r in rep["failed"]] == [(2, "fail"), (5, "error")]
    assert [(tmp_path / "o" / f"{i + 1:05d}.txt").read_text().strip() for i in range(4)] == list("0123")
    assert rep["peak"]["running"] <= 2
    text = "\n".join(many.summary(rep))
    assert "3 ok, 2 not ok" in text and "exit 1" in text


SLOW_START = 25   # the one allowance (tests/test_start_waits.py)


def test_timeout_is_per_command(tmp_path):
    rep = many.run([[PY, "-c", "import time; time.sleep(300)"], [PY, "-c", "print(1)"]], timeout=SLOW_START, out=tmp_path / "o")
    assert [r["status"] for r in rep["failed"]] == ["timeout"] and rep["seconds"] < 120


def test_interrupt_stops_everything_started(tmp_path):
    r = many.Run([[PY, "-c", "import time; time.sleep(60)"]] * 3, tmp_path / "o", workers=2, say=lambda s: None)
    look, seen = r.look, []

    def then_interrupt():
        seen.append(1)
        if len(seen) == 3:
            raise KeyboardInterrupt
        return look()
    r.look = then_interrupt
    rep = r.go()
    assert rep["interrupted"] and rep["clean"] and many.code(rep) == 130 and not r.active
    assert {x["status"] for x in rep["failed"]} == {"stopped", "not-started"}


def test_plan_starts_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(many.Run, "start", lambda *a: pytest.fail("started"))
    files = tmp_path / "f.txt"
    files.write_text("a.txt\nb.txt\n")
    assert many.main(["--files", str(files), "--plan", "--", PY, "x.py", "{}"]) == 0
    out = capsys.readouterr().out
    assert "1 calls" in out and "nothing was started" in out and "0 visible windows" in out


def test_many_e2e_one_run_is_small():
    """G19.58: the --one run started 300 programs on top of 600 commands."""
    import pathlib
    script = (pathlib.Path(__file__).resolve().parents[1] / ".github" / "e2e" / "many.py").read_text(encoding="utf-8")
    assert '"--files", few, "--one"' in script and '"--files", names, "--one"' not in script
