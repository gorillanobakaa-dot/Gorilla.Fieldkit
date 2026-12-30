"""The two 5-minute watchers (hog watch, keeper tick) stay cheap: each has a fixture that fails when a run goes over
its budget (owner 2026-12-17: 175 and 214 CPU-seconds, 602 MB). Run: python -m pytest -q tests/test_watcher_budget.py"""
import json
import os
import sys
import time
from types import SimpleNamespace

import psutil
import pytest

from fieldkit import hog
from fieldkit.hog import probe, registry, rules
from fieldkit.lifecycle import keeper
from fieldkit.zero import net

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOG_DIR", str(tmp_path / "hog"))
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "coord").mkdir()


def _log(n, now):
    """n one-day-old-or-older notes, then 50 fresh ones, oldest first (the log only grows)."""
    lines = [json.dumps({"id": f"o{i}", "ts": now - 30 * 86400 + i, "kind": "msg", "to": "x"}) for i in range(n)]
    lines += [json.dumps({"id": f"n{i}", "ts": now - 60 + i, "kind": "msg", "to": "x"}) for i in range(50)]
    net.log_path().write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_ear_scan_skips_the_history_by_offset(monkeypatch):
    now = time.time()
    _log(60000, now)
    off = net.offset_since(now - 86400)
    assert 0 < off < net.log_size()
    parsed = sum(1 for _ in net.iter_entries(off))
    assert parsed < 2500, f"read {parsed} entries; the budget reads only the last day"   # fails if the whole log is read
    fresh = [e["id"] for _, e in net.iter_entries(off) if float(e["ts"]) >= now - 86400]
    assert len(fresh) == 50                                # nothing newer than the window was skipped


def test_offset_since_is_zero_for_a_small_or_missing_log():
    assert net.offset_since(time.time()) == 0
    net.log_path().write_text('{"ts": 1}\n', encoding="utf-8")
    assert net.offset_since(time.time()) == 0


def test_one_process_scan_serves_the_whole_watch_pass(monkeypatch):
    calls = []
    real = probe.psutil.process_iter
    monkeypatch.setattr(probe.psutil, "process_iter", lambda attrs=None, *a, **k: calls.append(1) or real(attrs, *a, **k))
    probe.share(True)
    try:
        for _ in range(7):
            assert probe.table_iter(["pid", "name"])
    finally:
        probe.share(False)
    assert len(calls) == 1, "the watch pass scans the process table once, not once per check"
    probe.table_iter(["pid"]), probe.table_iter(["pid"])
    assert len(calls) == 3, "outside the watch every ask is a fresh scan"


@pytest.mark.skipif(sys.platform != "win32", reason="the kernel table is asked on Windows")
def test_the_kernel_table_says_what_psutil_says_and_no_process_is_asked_for_it(monkeypatch):
    """2026-12-24: 236 reads of the whole table in one look, two for each of 118 protected processes."""
    me, mine = psutil.Process(), probe.kernel_table()[os.getpid()]
    assert mine["name"].lower() == me.name().lower() and mine["create_time"] == me.create_time()
    assert abs(mine["memory_info"].rss - me.memory_info().rss) < 64 << 20 and mine["num_handles"] > 10
    assert abs(mine["cpu_times"].user - me.cpu_times().user) < 5
    real, asked = psutil.process_iter, []
    monkeypatch.setattr(probe.psutil, "process_iter", lambda attrs=None, *a, **k: asked.append(sorted(attrs)) or real(attrs, *a, **k))
    monkeypatch.setattr(probe.psutil.Process, "num_handles", lambda self: asked.append("one process"))
    rows = probe.processes()[2]
    assert next(r for r in rows if r["pid"] == os.getpid())["handles"] > 10
    assert probe.limits(rows)["handles"][0][2] > 10 and asked == [["cmdline", "pid"]]


def test_without_the_kernel_table_psutil_is_asked_as_before(monkeypatch):
    monkeypatch.setattr(probe, "kernel_table", lambda: None)
    row = next(r for r in probe.processes()[2] if r["pid"] == os.getpid())
    assert row["rss"] > 1 << 20 and row["handles"] is None


def test_a_program_that_starts_during_the_look_waits_for_the_next_one(monkeypatch):
    monkeypatch.setattr(probe, "kernel_table", lambda: {1: {}})
    monkeypatch.setattr(probe.psutil, "process_iter", lambda attrs: [SimpleNamespace(info={"pid": n}) for n in (1, 2)])
    monkeypatch.setattr(probe.contain, "parents", lambda ps: {1: 0, 2: 0})
    assert [p.pid for p in probe.table_iter(["pid"])] == [1]


def _loop_facts(cpu, mb, n=6):
    return {"loops": [{"t": i, "name": "hog watch", "cpu_s": cpu, "mb": mb} for i in range(n)]}


def test_hog_check_counts_the_loops_like_any_process():
    cfg = hog.config()
    assert [f["check"] for f in rules.loop_cost(_loop_facts(175, 602), cfg)] == ["loop_cost"]
    assert rules.loop_cost(_loop_facts(3, 50), cfg) == []
    assert rules.loop_cost(_loop_facts(175, 602, n=2), cfg) == []        # too few runs to judge


def test_note_loop_records_this_run():
    registry.note_loop("hog watch")
    rows = registry.loops()
    assert rows and rows[-1]["name"] == "hog watch" and rows[-1]["cpu_s"] >= 0


def test_g19_491_a_look_pays_only_what_it_cost_itself(monkeypatch):
    """2026-12-28 03:17: the look for merged rows cost 51 CPU-seconds in 274 programs; the look for free job places ran
    next in the same process, started nothing and was billed the same 51: it rested 7 minutes instead of 1."""
    kids = iter(({"kids_cpu_s": 50.0, "starts": 200, "procs": 270}, {"kids_cpu_s": 56.0, "starts": 210, "procs": 280},
                 {"kids_cpu_s": 60.0, "starts": 220, "procs": 290}))
    monkeypatch.setattr(registry, "children_cost", lambda own: next(kids))
    registry.note_loop("keeper flip look", part=True)
    registry.note_loop("keeper slot look", part=True)
    registry.note_loop("keeper tick")
    flip, slot, whole = registry.loops()[-3:]
    assert (flip["kids_cpu_s"], flip["procs"]) == (50.0, 270), "the first look pays for all it started"
    assert (slot["kids_cpu_s"], slot["starts"], slot["procs"]) == (6.0, 10, 10), "the next look pays only its own"
    assert slot["cpu_s"] == round(slot["own_cpu_s"] + slot["kids_cpu_s"], 2) and slot["cpu_s"] < 16, "the rest rule reads cpu_s"
    assert whole["kids_cpu_s"] == 60.0, "a whole round is one run of one process: it pays for all of it"


def test_a_costly_look_names_its_costly_part(monkeypatch):
    clock = iter((2.0, 9.0, 9.5))
    monkeypatch.setattr(time, "process_time", lambda: next(clock))
    assert registry.mark("look", "the answer") == "the answer"
    registry.mark("scratch")
    registry.mark("look")
    registry.note_loop("hog watch")
    assert registry.loops()[-1]["parts"] == {"look": 2.5, "scratch": 7.0}


def test_a_round_names_the_part_that_raised_its_memory(monkeypatch):
    """2026-12-30: a round peaked at 94 MB of 80 for days; no line said which of its forty steps filled the memory."""
    peaks = iter((55.0, 55.0, 64.5, 65.0, 65.0))
    monkeypatch.setattr(registry, "_peak_mb", lambda: next(peaks))
    for part in ("look", "refill", "milestone_aar", "held_ci"):
        registry.mark(part)
    registry.note_loop("keeper tick")
    row = registry.loops()[-1]
    assert row["mb_parts"] == {"look": 55.0, "milestone_aar": 9.5} and row["mb"] == 65.0
    assert registry.most_memory(row) == ". Memory raised most by look 55 MB, milestone_aar 10 MB"
    assert registry.most_memory({}) == ""


def test_scratch_finding_is_cached(monkeypatch):
    from fieldkit import scratch
    n = []
    monkeypatch.setattr(scratch, "preflight_check", lambda *a, **k: n.append(1) or ("ok", ""))
    scratch.hog_findings()
    assert scratch.kept_check({"label": "a guarded command"}) == ("ok", "")       # the run guard asks the same answer
    assert len(n) == 1
    monkeypatch.setattr(scratch, "root", lambda: "another root")                  # an answer about another folder
    scratch.kept_check()
    assert len(n) == 2
    monkeypatch.setattr(scratch.time, "time", lambda t=time.time(): t + scratch.KEPT_S + 60)
    scratch.kept_check()
    assert len(n) == 3


def test_second_keeper_tick_exits_at_once_while_the_first_lives(capsys):
    lock = keeper.state_dir() / "keeper.lock"
    lock.write_text(str(os.getpid()), encoding="utf-8")                  # a live owner: this very process
    t0 = time.time()
    rc = keeper.main(["tick", "--scheduled"])
    out = capsys.readouterr().out
    assert rc == 0 and "still running" in out
    assert time.time() - t0 < 5
    assert lock.read_text(encoding="utf-8") == str(os.getpid())          # never taken over, never removed


def test_progress_rule_does_not_read_the_plan_inside_its_hour():
    class P:
        def progress(self):
            raise AssertionError("read the plan again inside every_h")
    st = {"progress": {"line": "x", "at": 1000.0}}
    assert keeper.rule_progress(P(), {"every_h": 1}, st, {"now": 1000.0 + 60}) == []


def test_an_unchanged_plan_is_read_once_an_hour_not_every_round():
    """2026-12-24: the numbers had not changed, so nothing was written down and every round read the plan again, 45 s."""
    reads = []

    class P:
        def progress(self):
            reads.append(1)
            return "x"
    st = {"progress": {"line": "x", "at": 1000.0}}
    for minute in (61, 66, 71):
        assert keeper.rule_progress(P(), {"every_h": 1}, st, {"now": 1000.0 + minute * 60}) == []
    assert len(reads) == 1


BURN = "import time\ns = time.process_time()\nwhile time.process_time() - s < 0.4: pass"


def test_a_loop_pays_for_the_programs_it_starts():
    """2026-12-25: one keeper round started 2,400 git processes in five minutes and recorded 6 CPU-seconds, because a
    loop counted only its own process. Fails when the children's CPU time or their number is left out again."""
    from fieldkit import proc
    assert registry.count_children() is True
    before = registry.children_cost(sum(psutil.Process().cpu_times()[:2]))
    for _ in range(2):
        assert proc.run([sys.executable, "-c", BURN]).returncode == 0
    registry.note_loop("keeper tick")
    row = registry.loops()[-1]
    assert row["starts"] == before["starts"] + 2
    assert row["kids_cpu_s"] >= before["kids_cpu_s"] + 0.6, "two children worked 0.4 s each: the loop must say so"
    assert row["cpu_s"] == round(row["own_cpu_s"] + row["kids_cpu_s"], 2), "the rest rule reads cpu_s: it holds both"
    if os.name == "nt":
        assert row["procs"] >= 2


def test_a_daemon_a_loop_starts_is_no_cost_of_the_loop():
    """G19.157, 2026-12-25: a keeper round that started two jobs and a merge queue run recorded 562 CPU-seconds, 557 of
    them the programs', and rested the full hour; the next such round did the same. A daemon leaves the count; a child
    the loop waits for stays in it. Fails when a daemon is billed to the loop again."""
    from fieldkit import proc
    kw = {"creationflags": proc.BACKGROUND, "env": {"A": "1"}}
    assert proc._leaves(kw, low=False, counted=True) == {"creationflags": proc.BACKGROUND | proc.BREAKAWAY, "env": {"A": "1"}}
    assert proc._leaves(kw, low=False, counted=False) == kw, "nothing to leave: the start is unchanged"
    assert proc._leaves(kw, low=True, counted=False)["creationflags"] & proc.BREAKAWAY, "the kill-on-close job is left as before"
    if os.name != "nt":
        assert proc._counted() is False
        return                      # elsewhere the system counts only a child the loop waited for: a daemon never was
    assert registry.count_children() is True and proc._counted() is True
    own = lambda: sum(psutil.Process().cpu_times()[:2])  # noqa: E731
    before = registry.children_cost(own())["procs"]
    nul = __import__("subprocess").DEVNULL
    d = proc.Popen([sys.executable, "-c", BURN], creationflags=proc.BACKGROUND, stdin=nul, stdout=nul, stderr=nul)
    assert d.wait(60) == 0
    assert registry.children_cost(own())["procs"] == before, "the daemon was counted as the loop's own program"
    assert proc.run([sys.executable, "-c", "pass"]).returncode == 0
    assert registry.children_cost(own())["procs"] == before + 1, "a child the loop waits for is still counted"


def test_a_costly_round_names_the_part_whose_programs_cost_it(monkeypatch):
    """2026-12-25: 557 CPU-seconds of started programs and no part of the round named (parts held only the loop's own
    seconds). Fails when the row leaves out what each part's programs cost."""
    from fieldkit import proc
    assert registry.count_children() is True
    registry.mark("before")          # what this test process started before now is not the round's
    registry.mark("look")
    for _ in range(3):
        assert proc.run([sys.executable, "-c", BURN]).returncode == 0
    registry.mark("job_start")
    registry.note_loop("keeper tick")
    parts = registry.loops()[-1].get("kids_parts") or {}
    assert parts.get("job_start", 0) >= 1.0 and "look" not in parts, parts


def test_a_resting_loop_says_so_and_why():
    """2026-12-25: "timer ACTIVE but silent" for 62 minutes, and `keeper status` said nothing about the rest."""
    f = registry.state_dir()
    f.mkdir(parents=True, exist_ok=True)
    row = {"t": 1000.0, "name": "keeper tick", "cpu_s": 562.0, "kids_cpu_s": 557.0, "procs": 3607}
    (f / "loops.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    line = registry.rest_line("keeper tick", now=1000.0 + 600, cores=12)
    assert "resting 50 min 0 s more" in line and "562 CPU-seconds" in line and "557 of them by 3607 programs" in line, line
    assert registry.rest_line("keeper tick", now=1000.0 + 3600, cores=12) == ""
    assert registry.rest_line("no such loop") == ""


def test_a_loop_warning_names_the_command_that_finds_the_starter():
    """A warning with no next step is lost, and so is a command no warning names (owner, 2026-12-25): both loop findings
    end with `fieldkit who storm`, in every language, and that verb exists."""
    from fieldkit import who
    cfg = hog.config()
    many = {"loops": [{"t": i, "name": "keeper tick", "cpu_s": 1, "mb": 1, "starts": 300} for i in range(6)]}
    found = [rules.loop_starts(many, cfg)[0], rules.loop_cost(_loop_facts(175, 602), cfg)[0]]
    assert rules.WHO_STARTS == "fieldkit who storm" and rules.WHO_STARTS.split()[-1] in who.VERBS
    for f in found:
        assert f["line"].endswith(": " + rules.WHO_STARTS), f["line"]
        for lang in ("es", "it", "pt", "ro"):
            assert rules._words(f, lang).endswith(": " + rules.WHO_STARTS), (lang, f["check"])


def test_a_loop_that_starts_many_programs_is_reported():
    cfg = hog.config()
    many = {"loops": [{"t": i, "name": "keeper tick", "cpu_s": 1, "mb": 1, "starts": 300} for i in range(6)]}
    few = {"loops": [{"t": i, "name": "keeper tick", "cpu_s": 1, "mb": 1, "starts": cfg["loop_starts"]} for i in range(6)]}
    assert [f["check"] for f in rules.loop_starts(many, cfg)] == ["loop_starts"]
    assert rules.loop_starts(few, cfg) == []
    assert rules.loop_starts(_loop_facts(3, 50), cfg) == []               # rows written before starts were counted
    whole = {"t": 0, "ram": {"total": 64 * 2**30, "used": 2**30}, "commit": {"used": 2**30, "limit": 64 * 2**30},
             "procs": [], "alive": [], "lms": {}, "ollama": {}, "disks": [], "temp": {"c": None}, **many}
    assert "loop_starts" in [f["check"] for f in rules.evaluate(whole, [], [], cfg)], "`hog check` must say it"
    assert rules._words(rules.loop_starts(many, cfg)[0], "ro") == "keeper tick: pornește 300 programe pe rulare (limită 25): fieldkit who storm"


def _ran(name, cpu_s, at):
    (registry.state_dir() / "loops.jsonl").write_text(json.dumps({"t": at, "name": name, "cpu_s": cpu_s, "mb": 1}) + "\n",
                                                      encoding="utf-8")


def test_a_loop_rests_as_long_as_it_cost():
    _ran("keeper tick", 113, 1000.0)
    assert registry.rest_left("keeper tick", 1000.0, cores=12) == round(113 / 0.12)      # the L15: 16 minutes
    assert registry.rest_left("keeper tick", 1000.0 + 942, cores=12) == 0                # paid back: it runs
    assert registry.rest_left("keeper tick", 1000.0, cores=2) == 3600                    # an old laptop: once an hour, never less
    assert registry.rest_left("hog watch", 1000.0, cores=2) == 0                         # each loop pays for itself
    assert registry.rest_left("keeper tick", 900.0, cores=2) == 0                        # a clock set back holds nothing


def test_the_timer_starts_no_round_while_the_loop_rests(monkeypatch, capsys):
    monkeypatch.setattr(registry, "LOOP_SHARE", 1e-9)
    monkeypatch.setattr(keeper, "tick", lambda **k: pytest.fail("a round ran while the loop rests"))
    looked = []                                      # the real looks read GitHub and speak alarms: never from a test
    monkeypatch.setattr(keeper, "_resting_look", lambda: looked.append(1))
    _ran("keeper tick", 50, time.time())
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert "resting" in capsys.readouterr().out
    assert looked == [1], "a resting keeper still takes its short looks, once"
    monkeypatch.setattr(hog, "check", lambda *a, **k: pytest.fail("a look ran while the watch rests"))
    _ran("hog watch", 50, time.time())
    assert hog.main(["watch"]) == 0
    assert "resting" in capsys.readouterr().out


def test_a_resting_loop_is_not_a_dead_loop(monkeypatch):
    monkeypatch.setattr(registry, "LOOP_SHARE", 1e-9)
    monkeypatch.setattr(keeper, "hook_off", lambda env: False)
    monkeypatch.setattr(keeper, "load_state", lambda: {"ticked": 1, "open": True})
    started = []
    _ran("keeper tick", 50, time.time())
    assert keeper.hook_tick(spawn=started.append) == "" and started == []


def test_a_job_card_reads_the_one_row_it_names(tmp_path, monkeypatch):
    from fieldkit.lifecycle import jobcard, slotfill
    from fieldkit.zero import anchor
    d = tmp_path / slotfill.ROWS_REL
    d.mkdir(parents=True)
    for i in range(30):
        (d / f"G1.{i}.md").write_text(f"---\nstate: OPEN\n---\nrow number {i} does a thing\n", encoding="utf-8")
    monkeypatch.setattr(anchor, "load", lambda: {})
    read = []
    real = slotfill.row_of_text
    monkeypatch.setattr(slotfill, "row_of_text", lambda i, t: read.append(i) or real(i, t))
    assert jobcard._master_row_name("G1.7", [tmp_path]) == "row number 7 does a thing"
    assert read == ["G1.7"]


def test_a_dead_job_is_examined_once_per_round(tmp_path, monkeypatch):
    from fieldkit.lifecycle import slotfill, tasks
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    looks = []
    monkeypatch.setattr(tasks, "merged_pr", lambda *a: looks.append(1) or "")
    monkeypatch.setattr(tasks, "_agent_quota", lambda t: None)

    def led():
        return {"T1": {"id": "T1", "status": "started", "on": "here", "pid": 41, "log": ""}}
    slotfill.round_begin()
    try:
        for _ in range(5):
            now = led()
            assert tasks.settle(now, alive=lambda pid: False) == ["T1"]
            assert now["T1"]["status"] == "died" and "ended with no report" in now["T1"]["answer"]
        assert len(looks) == 1
    finally:
        slotfill.round_end()
    tasks.settle(led(), alive=lambda pid: False)
    assert len(looks) == 2                                 # the next round looks again: its PR may have merged


def test_the_live_session_look_is_asked_once_per_round(monkeypatch):
    from fieldkit.lifecycle import models, slotfill
    looks = []
    monkeypatch.setattr(models, "live_session_ok", lambda *a: looks.append(1) or 0.0)
    monkeypatch.setattr(models, "_read_agent_avail", lambda d: {"claude": {"until": 2e9, "reason": "limit"}})
    slotfill.round_begin()
    try:
        for _ in range(4):
            assert "claude" in models.unavailable_agents(1.8e9, {})
    finally:
        slotfill.round_end()
    assert len(looks) == 1


def test_a_worktree_finds_its_main_checkout_with_one_read(tmp_path):
    from fieldkit.core import settings
    main, wt = tmp_path / "main", tmp_path / "wt"
    (main / "fieldkit").mkdir(parents=True)
    gd = main / ".git" / "worktrees" / "wt"
    gd.mkdir(parents=True)
    (gd / "commondir").write_text("../..", encoding="utf-8")
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {gd}\n", encoding="utf-8")
    settings._main_checkout.cache_clear()
    for _ in range(5):
        assert settings.state_root(wt).resolve() == main.resolve()
    assert settings._main_checkout.cache_info().misses == 1
    assert settings.state_root(main) == main               # a main checkout is itself


def test_programs_piling_up_after_a_logon_name_who_startup():
    """G19.136: `fieldkit hog check` names `who startup` itself when a loop starts many programs soon after boot."""
    from fieldkit import who
    cfg = hog.config()
    many = {"loops": [{"t": i, "name": "keeper tick", "cpu_s": 1, "mb": 1, "starts": 300} for i in range(6)], "t": 10_000.0}
    assert rules.logon_pile({**many, "boot_t": 9_000.0}, cfg)[0]["line"].endswith(": " + rules.WHO_STARTUP)
    assert rules.WHO_STARTUP.split()[-1] in who.VERBS
    assert rules.logon_pile({**many, "boot_t": 1_000.0}, cfg) == []     # long after the start
    assert rules.logon_pile(many, cfg) == []                            # boot time unknown
    f = rules.logon_pile({**many, "boot_t": 9_000.0}, cfg)[0]
    for lang in ("es", "it", "pt", "ro"):
        assert rules._words(f, lang).endswith(": " + rules.WHO_STARTUP), lang
