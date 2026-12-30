"""G17.53: a keeper round stays cheap. The task ledger (thousands of lines, only ever appended to) is parsed once per
round, only its new tail is read again, and the cache never changes what a rule decides."""
import json
import os
import time

import pytest

from fieldkit.lifecycle import keeper, tasks
from tests.test_lifecycle_keeper import CFG, NOW, Fake

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

LINES = 7200


def _reference(path):
    """The old reader: every line, in order, merged."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        out.setdefault(r["id"], {}).update({k: v for k, v in r.items() if v not in (None, "")})
    return out


def _write(path, n, start=0):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for i in range(start, start + n):
            f.write(json.dumps({"id": f"T-{i % 1500:04d}", "status": "done" if i % 3 else "started", "n": i,
                                "at": "2026-11-12 11:00:00"}) + "\n")


@pytest.fixture
def life(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "life"))
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    (tmp_path / "life").mkdir()
    tasks._CACHE.clear()
    yield tasks.ledger_path()
    tasks._CACHE.clear()


def test_cached_ledger_equals_a_full_read_after_growth_cut_and_rewrite(life):
    _write(life, 400)
    assert tasks.ledger() == _reference(life)
    _write(life, 50, 400)                                   # grew: only the tail is read
    before = tasks.PARSED[0]
    assert tasks.ledger() == _reference(life)
    assert tasks.PARSED[0] - before == 50
    life.write_text(life.read_text(encoding="utf-8")[:2000].rsplit("\n", 1)[0] + "\n", encoding="utf-8")   # cut shorter
    assert tasks.ledger() == _reference(life)
    life.write_text(life.read_text(encoding="utf-8").replace("done", "dead"), encoding="utf-8")            # rewritten
    st = life.stat()                        # same size inside one clock tick (Windows, ~16 ms): the time is what tells
    os.utime(life, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    assert tasks.ledger() == _reference(life)


def test_an_ended_job_is_held_once_and_a_running_one_is_the_callers_own(life):
    """2026-12-30: a round held three copies of 2,263 job records; one of them was running."""
    _write(life, 6)                                         # 0 and 3 run, the others are done
    old = time.time() - 60
    os.utime(life, (old, old))
    one, two = tasks.ledger(), tasks.ledger()
    assert [k for k in one if one[k] is two[k]] == ["T-0001", "T-0002", "T-0004", "T-0005"]
    one["T-0000"]["status"] = "died"                        # settle writes in place
    assert tasks.ledger()["T-0000"]["status"] == "started"
    with open(life, "a", encoding="utf-8") as f:
        f.write('{"id": "T-0001", "status": "started"}\n')  # started again: the list read before says what it said
    assert tasks.ledger()["T-0001"]["status"] == "started" and one["T-0001"]["status"] == "done"


def test_a_half_written_last_line_waits_for_its_end(life):
    _write(life, 5)
    with open(life, "a", encoding="utf-8") as f:
        f.write('{"id": "T-9999", "status": "sta')
    assert "T-9999" not in tasks.ledger()
    with open(life, "a", encoding="utf-8") as f:
        f.write('rted"}\n')
    assert tasks.ledger()["T-9999"]["status"] == "started"


def test_the_caller_may_change_what_it_gets(life):
    _write(life, 10)
    tasks.ledger()["T-0001"]["status"] = "changed"
    assert tasks.ledger()["T-0001"]["status"] != "changed"


class Real(Fake):
    """Fake ports whose ledger is read the way keeper.Ports.ledger reads it (ingest, collect, settle)."""

    def ledger(self):
        tasks.ingest([])
        tasks.collect_jobs(tasks.ledger(), result_of=lambda *a: None, check=lambda r: [])
        led = tasks.ledger()
        tasks.settle(led, alive=lambda pid: True, gate_fn=lambda *a: {})
        return led


def test_a_round_over_7000_lines_parses_the_ledger_once(life, tmp_path):
    _write(life, LINES)
    tasks._CACHE.clear()
    p = Real(tmp_path)
    before = tasks.PARSED[0]
    keeper.tick(p, CFG, NOW)
    first = tasks.PARSED[0] - before
    assert first <= LINES + 50, f"the round parsed {first} lines of a {LINES}-line ledger: more than once"
    before = tasks.PARSED[0]
    keeper.tick(p, CFG, NOW + 300)
    assert tasks.PARSED[0] - before < 100, "a later round parsed the ledger again instead of its new tail"


def test_the_round_decides_the_same_with_and_without_the_cache(life, tmp_path, monkeypatch):
    _write(life, 600)
    with open(life, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"id": "T-died", "status": "died", "at": "2026-11-12 10:00:00", "on": "here",
                            "title": "a dead job", "brief": "b.md", "worktree": ""}) + "\n")

    def decide(use_cache):
        tasks._CACHE.clear()
        if not use_cache:
            monkeypatch.setattr(tasks, "ledger", lambda: _reference(life))
        k = tmp_path / ("k1" if use_cache else "k2")
        monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(k))
        p = Real(tmp_path)
        out = []
        for i in range(2):
            r = keeper.tick(p, CFG, NOW + 300 * i)
            out.append([(a["rule"], a["key"], a["ok"]) for a in r["actions"]])
        monkeypatch.undo()
        monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "life"))
        monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
        return out

    assert decide(True) == decide(False)


def test_a_rewrite_with_the_same_size_and_the_same_file_time_is_seen(life):
    """Windows keeps one file time for about 16 ms: a second write inside it looked unchanged and old news was served."""
    _write(life, 26)
    stamp = life.stat().st_mtime_ns
    tasks.ledger()
    life.write_bytes(life.read_bytes().replace(b"done", b"dead"))
    os.utime(life, ns=(stamp, stamp))
    assert tasks.ledger() == _reference(life)


def test_git_is_asked_each_question_once_per_round(monkeypatch):
    from fieldkit.lifecycle import slotfill
    calls = []
    monkeypatch.setattr(slotfill, "_git_row_hits", lambda repo, row, limit=5: calls.append(row) or ["abc"])
    slotfill.round_begin()
    try:
        assert slotfill.git_row_hits(".", "G1.1") == slotfill.git_row_hits(".", "G1.1") == ["abc"]
        slotfill.git_row_hits(".", "G1.2")
    finally:
        slotfill.round_end()
    assert calls == ["G1.1", "G1.2"]
    slotfill.git_row_hits(".", "G1.1")                       # outside a round nothing is remembered
    slotfill.git_row_hits(".", "G1.1")
    assert calls.count("G1.1") == 3


def test_git_text_tolerates_a_stand_in_that_returns_text(monkeypatch, tmp_path):
    """The 'str has no attribute decode' of plan_flip came from a profile stand-in for git that returned text."""
    import types
    from fieldkit.lifecycle import slotfill
    f = tmp_path / "a.txt"
    f.write_text("x", encoding="utf-8")
    def fake(argv, **kw):
        return types.SimpleNamespace(returncode=0, stdout=str(tmp_path) if "rev-parse" in argv else "hello")
    monkeypatch.setattr("fieldkit.proc.run", fake)
    assert slotfill.git_main_text(tmp_path, f) == "hello"


def test_last_merge_rereads_the_journal_only_when_it_changed(monkeypatch, tmp_path):
    from fieldkit.lifecycle import prwake
    monkeypatch.setattr(prwake, "_ledger_dir", lambda: tmp_path)
    (tmp_path / "r").mkdir()
    j = tmp_path / "r" / "journal.jsonl"
    j.write_text(json.dumps({"kind": "merged", "at": "2026-12-22T10:00:00Z"}) + "\n", encoding="utf-8")
    ports, reads = prwake.Ports(), []
    orig = prwake.Ports._last_merge
    monkeypatch.setattr(prwake.Ports, "_last_merge", lambda self, slug: reads.append(slug) or orig(self, slug))
    a = ports.last_merge("r")
    assert a > 0 and ports.last_merge("r") == a and len(reads) == 1
    with open(j, "a", encoding="utf-8") as f:
        f.write(json.dumps({"kind": "merged", "at": "2026-12-22T11:00:00Z"}) + "\n")
    assert ports.last_merge("r") > a and len(reads) == 2


def test_strikes_file_is_read_once_per_round_and_again_after_a_write(monkeypatch, tmp_path):
    from fieldkit.lifecycle import slotfill
    from fieldkit.method import strikes
    monkeypatch.setenv(strikes.ENV, str(tmp_path / "parked.json"))
    strikes.save({"strikes": {}, "parked": {"b1": {"x": 1}}})
    reads, orig = [], strikes.load
    monkeypatch.setattr(strikes, "load", lambda p=None: reads.append(1) or orig(p))
    ports = keeper.Ports()
    slotfill.round_begin()
    try:
        for _ in range(20):
            assert ports.parked("b1") and ports.parked("b2") is None and ports.own_red_heads("b1") == []
        assert len(reads) == 1
        strikes.save({"strikes": {"b1": {"rounds": [{"head": "h" * 40}]}}, "parked": {}})
        assert ports.own_red_heads("b1") == ["h" * 40] and ports.parked("b1") is None
        assert len(reads) == 2
    finally:
        slotfill.round_end()


def test_a_pull_request_is_asked_about_once_in_a_round_and_again_in_the_next(monkeypatch, tmp_path):
    """2026-12-23: 149 rows asked about 31 pull requests, one `gh pr view` a row, 158 s of the pass."""
    from fieldkit.lifecycle import slotfill
    asked = []

    class GH:
        slug = "o/r"

        def _json(self, *a):
            if a[:2] == ("pr", "list"):
                return []                # the round's one list of finished requests: none of ours is in it
            asked.append(a[2])
            return {"state": "OPEN", "mergeCommit": None, "title": "G1.1"}   # open: can change, so asked every round
    monkeypatch.setattr(keeper, "state_dir", lambda: tmp_path)
    p = keeper.Ports.__new__(keeper.Ports)
    monkeypatch.setattr(p, "gh", GH, raising=False)
    slotfill.round_begin()
    try:
        assert not any(p.pr_merged(n)["merged"] for n in (7, 7, 8, "7"))
        assert asked == ["7", "8"]
    finally:
        slotfill.round_end()
    p.pr_merged(7)
    assert asked == ["7", "8", "7"], "the next round asks again"


class _ListGh:
    """GitHub with `n` green requests; answers the lists, counts every question."""
    slug = "o/r"

    def __init__(self, n, runs=(), broken=False):
        self.n, self.runs, self.broken, self.asked = n, list(runs), broken, []

    def _json(self, *a):
        self.asked.append(a)
        if a[:2] == ("run", "list"):
            if self.broken:
                raise RuntimeError("gh down")
            return [r for r in self.runs if r["status"] == a[a.index("--status") + 1]]
        checks = [{"name": f"test ({x}-latest)", "status": "COMPLETED", "conclusion": "SUCCESS"} for x in ("ubuntu", "windows")]
        return [{"number": i, "state": "OPEN", "url": f"https://github.com/o/r/pull/{i}", "headRefName": f"b{i}",
                 "headRefOid": f"h{i}", "statusCheckRollup": checks, "updatedAt": "2026-12-28T10:00:00Z",
                 "baseRefName": "main", "isCrossRepository": False} for i in range(self.n)]

    def ci_state(self, sha):
        self.asked.append(("alone", sha))
        return "green", "asked alone"


def _list_ports(monkeypatch, *a, **k):
    from fieldkit.lifecycle import keeper
    p, g = keeper.Ports(), _ListGh(*a, **k)
    monkeypatch.setattr(p, "gh", lambda: g)
    p.prs()
    g.asked.clear()
    return p, g


def test_the_same_few_questions_for_ten_green_requests_and_for_a_hundred(monkeypatch):
    """2026-12-24: 48 of the 181 programs of one round were two questions for each green request."""
    for n in (10, 100):
        p, g = _list_ports(monkeypatch, n, runs=[{"headSha": "h1", "status": "queued", "name": "tests"},
                                                 {"headSha": "h2", "status": "in_progress", "name": "tests"}])
        got = [p.ci_state(f"h{i}")[0] for i in range(n)]
        assert got == ["green", "pending", "pending"] + ["green"] * (n - 3)      # a re-run under way is not green
        assert len(g.asked) == 5 and g.asked[-1][g.asked[-1].index("--status") + 1] == "in_progress"


def test_a_list_that_fails_or_is_cut_proves_no_green_and_few_requests_are_asked_alone(monkeypatch):
    p, g = _list_ports(monkeypatch, 10, broken=True)
    assert [p.ci_state(f"h{i}")[1] for i in range(10)] == ["asked alone"] * 10
    assert len([a for a in g.asked if a[0] == "run"]) == 1                       # the broken list is not asked ten times
    p, g = _list_ports(monkeypatch, 10, runs=[{"headSha": "x", "status": "queued", "name": "t"}] * 3)
    p.RUNS_MAX = 3
    assert p.ci_state("h1")[1] == "asked alone"
    p, g = _list_ports(monkeypatch, 2)
    assert p.ci_state("h1")[1] == "asked alone" and len(g.asked) == 1


def test_forty_jobs_are_answered_by_one_list(monkeypatch, tmp_path):
    """2026-12-24: 61 programs of one round asked about jobs whose request had been closed days ago."""
    from fieldkit.lifecycle import jobtruth, prmirror
    monkeypatch.setattr(prmirror, "path", lambda: tmp_path / "pr-lines.json")
    p, g = _list_ports(monkeypatch, 40)
    alone, tables = [], []
    monkeypatch.setattr(prmirror.Copy, "rows", lambda self: tables.append(1) or [])
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: alone.append(argv) or [])
    brief = tmp_path / "b.md"
    brief.write_text("https://github.com/o/r\n", encoding="utf-8")
    jobs = [{"id": f"T{i}", "brief": str(brief), "branch": f"b{i}", "pr": f"https://github.com/o/r/pull/{i}"} for i in range(40)]
    assert [[x["number"] for x in p.truth_lookup(t)] for t in jobs] == [[i] for i in range(40)]
    assert len(g.asked) == 1 and alone == []
    assert not tables, "a job finds its line in the text; no table of 4,700 rows is built for it (2026-12-30)"
    # 2026-12-28: the list is the whole repository, so a branch not in it has no request and nobody is asked
    assert p.truth_lookup({"id": "T", "brief": str(brief), "branch": "older"}) == [] and alone == []
    other = tmp_path / "c.md"
    other.write_text("https://github.com/o/other\n", encoding="utf-8")
    assert p.truth_lookup({"id": "T", "brief": str(other), "branch": "b1"}) == [] and len(alone) == 1      # another repository
    p.newest_prs().whole = False                                # a copy that lost its oldest rows: the branch is asked alone
    assert p.truth_lookup({"id": "T", "brief": str(brief), "branch": "older"}) == [] and len(alone) == 2


# -- the plan rows and the owner's copy (2026-12-24: 850 files read four times a round, to write nothing) ------------------
def _plan(tmp_path, monkeypatch):
    from fieldkit import masterplan, planrows
    monkeypatch.setattr(planrows, "private_dir", lambda root=None: tmp_path / "private")
    monkeypatch.setattr(masterplan, "_base_path", lambda root, path: tmp_path / "seen" / "copy.base.md")
    planrows._READ.clear()
    folder = tmp_path / planrows.FOLDER
    folder.mkdir(parents=True)
    for i in range(1, 4):
        _row(folder / f"G1.{i}.md", "OPEN", old=100)
    return masterplan, planrows, folder


def _row(path, state, old=0):
    path.write_text(f"---\nstate: {state}\nplan: docs/P53-ACTION-PLAN.md\n---\nRow {path.stem}\n", encoding="utf-8")
    if old:
        os.utime(path, (time.time() - old, time.time() - old))


def _opened(monkeypatch):
    from pathlib import Path
    names, real = [], Path.read_text

    def read(self, *a, **k):
        names.append(self.name)
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read)
    return names


def test_a_table_of_requests_answers_only_for_the_asked_repository(monkeypatch, tmp_path):
    """A caller with a plain table (not the kept copy): the same branch name in another repository is another request."""
    from fieldkit.lifecycle import jobtruth
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: [])
    brief = tmp_path / "b.md"
    brief.write_text("https://github.com/o/r\n", encoding="utf-8")
    row = {"number": 7, "state": "OPEN", "url": "https://github.com/o/other/pull/7", "headRefName": "b1"}
    assert jobtruth.lookup({"id": "T", "brief": str(brief), "branch": "b1"}, {row["url"]: row}) == []


def test_a_row_file_is_read_again_only_when_it_changed(tmp_path, monkeypatch):
    _, planrows, folder = _plan(tmp_path, monkeypatch)
    first, names = planrows.load(tmp_path), _opened(monkeypatch)
    assert planrows.load(tmp_path) == first and names == []
    _row(folder / "G1.2.md", "DONE", old=50)              # same length, another time
    assert planrows.load(tmp_path)["G1.2"]["state"] == "DONE" and names == ["G1.2.md"]
    (folder / "G1.3.md").unlink()
    assert sorted(planrows.load(tmp_path)) == ["G1.1", "G1.2"]


def test_two_writes_of_one_length_in_one_clock_tick_are_both_seen(tmp_path, monkeypatch):
    _, planrows, folder = _plan(tmp_path, monkeypatch)
    row, tick = folder / "G1.1.md", time.time_ns() + 60_000_000_000      # a time that is still young when it is read
    _row(row, "OPEN")
    os.utime(row, ns=(tick, tick))
    assert planrows.load(tmp_path)["G1.1"]["state"] == "OPEN"
    _row(row, "DONE")
    os.utime(row, ns=(tick, tick))
    assert planrows.load(tmp_path)["G1.1"]["state"] == "DONE"


def test_the_caller_may_change_a_plan_row_it_gets(tmp_path, monkeypatch):
    _, planrows, _ = _plan(tmp_path, monkeypatch)
    planrows.load(tmp_path)["G1.1"]["state"] = "changed"
    assert planrows.load(tmp_path)["G1.1"]["state"] == "OPEN"


def test_the_copy_reads_no_row_when_nothing_changed_and_follows_each_change(tmp_path, monkeypatch):
    masterplan, planrows, folder = _plan(tmp_path, monkeypatch)
    copy = tmp_path / "copy.md"
    from fieldkit.core import privacy
    monkeypatch.setattr(privacy, "private_terms", lambda *a, **k: [])

    then = time.time() - 40

    def look():
        if copy.is_file():
            os.utime(copy, (then, then))
        planrows._READ.clear()                             # every round is a new process
        return masterplan.refresh_copy(tmp_path, copy)
    assert look()["written"] is True
    same = look()
    assert same["written"] is False
    names = _opened(monkeypatch)
    assert look() == same and [n for n in names if n.startswith("G1.")] == []
    _row(folder / "G1.2.md", "DONE", old=50)
    assert look()["written"] is True and "G1.2" not in copy.read_text(encoding="utf-8")
    look()
    copy.write_text(copy.read_text(encoding="utf-8").replace("Row G1.1", "Row G1.9"), encoding="utf-8")      # a hand edit
    os.utime(copy, (time.time() - 30, time.time() - 30))
    planrows._READ.clear()
    assert masterplan.refresh_copy(tmp_path, copy)["written"] is True


# -- the search for a later job, and the train's journal --------------------------------------------------------------------
def test_a_later_job_is_found_and_the_older_jobs_are_not_compared(monkeypatch):
    from fieldkit.lifecycle import watch
    asked, real = [], watch._same_work
    monkeypatch.setattr(watch, "_same_work", lambda o, t, pid: asked.append(o["id"]) or real(o, t, pid))
    led = {f"T-{i}": {"id": f"T-{i}", "title": f"job {i}", "status": "done", "at": f"2026-11-12 10:{i:02d}:00"} for i in range(50)}
    led["T-49"]["title"] = "job 45"
    assert watch._followed(led["T-45"], led) is True
    assert watch._followed(led["T-47"], led) is False
    assert not {"T-1", "T-30"} & set(asked)


def test_a_job_answered_before_is_not_looked_for_again(monkeypatch):
    from fieldkit.lifecycle import watch
    t = {"id": "T-1", "status": "died", "on": "here", "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - 60))}
    asked = []
    monkeypatch.setattr(watch, "_followed", lambda t, led: asked.append(t["id"]) or True)
    ctx = {"led": {"T-1": t}, "now": NOW, "hours": 48, "stamp": "now"}
    assert keeper.rule_died_restart(None, {}, {"done": {"restart:T-1": "before"}}, ctx) == [] and asked == []
    assert keeper.rule_died_restart(None, {}, {"done": {}}, ctx) == [] and asked == ["T-1"]


def test_the_end_of_the_train_journal_is_read_without_the_rest(tmp_path, monkeypatch):
    from fieldkit.method import batch
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    assert batch.read_journal("x", last=5) == []
    for i in range(30):
        batch.journal("x", "built", n=i)
    assert [r["n"] for r in batch.read_journal("x")] == list(range(30))
    assert [r["n"] for r in batch.read_journal("x", last=5)] == [25, 26, 27, 28, 29]


def test_g19_462_one_rev_parse_a_round_for_many_files(monkeypatch, tmp_path):
    import types
    from fieldkit.lifecycle import slotfill
    argvs = []
    def fake(argv, **kw):
        argvs.append(argv)
        return types.SimpleNamespace(returncode=0, stdout=str(tmp_path) if "rev-parse" in argv else "t")
    monkeypatch.setattr("fieldkit.proc.run", fake)
    slotfill.round_begin()
    try:
        for n in "abc":
            (tmp_path / n).write_text("x", encoding="utf-8")
            assert slotfill.git_main_text(tmp_path, tmp_path / n) == "t"
    finally:
        slotfill.round_end()
    assert sum("rev-parse" in a for a in argvs) == 1 and sum("show" in a for a in argvs) == 3


def test_g19_552_the_finished_list_fits_githubs_size_limit():
    """50 in one call was refused on 2026-12-29: "requests up to 505,050 possible nodes ... limit of 500,000"."""
    p = keeper.Ports
    assert p.CLOSED_LIST * p.GH_NODES_A_REQUEST <= p.GH_NODES_MAX
    assert 50 * p.GH_NODES_A_REQUEST > p.GH_NODES_MAX, "the numbers are the ones GitHub answered with"


def test_g19_552_a_refused_finished_list_never_fails_the_look(monkeypatch, tmp_path):
    from fieldkit.lifecycle import slotfill
    asked = []

    class GH:
        slug = "o/r"

        def _json(self, *a):
            if a[:2] == ("pr", "list"):
                asked.append(a[a.index("--limit") + 1])
                raise RuntimeError("gh pr list -R: GraphQL: requests up to 1,000,000 possible nodes")
            return {"state": "MERGED", "mergeCommit": {"oid": "c" * 40}, "title": "G1.1"}
    monkeypatch.setattr(keeper, "state_dir", lambda: tmp_path)
    p = keeper.Ports.__new__(keeper.Ports)
    monkeypatch.setattr(p, "gh", GH, raising=False)
    slotfill.round_begin()
    try:
        assert p.pr_merged(7)["merged"] and p.pr_merged(8)["merged"], "each number is asked alone"
        assert asked == [str(keeper.Ports.CLOSED_LIST)], "the list is asked once a round, at its own size"
    finally:
        slotfill.round_end()
