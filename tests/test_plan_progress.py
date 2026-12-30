"""fieldkit plan progress: the burndown read from git history (2026-12-10: 57 rows became 188 and nobody saw it)."""
import json
import os
import subprocess

import pytest

from fieldkit import plan, plan_progress as pp
from fieldkit.lifecycle import keeper

DAY = 86400
T0 = 1_796_700_000                                        # a fixed start, UTC
NAMES = {"PLAN": pp.PLAN}


def doc(*rows):
    return ("# Plan\n\n| Stage | Row |\n|---|---|\n| A1 | P53 |\n\n| Step | What | State |\n|---|---|---|\n"
            + "".join(f"| {i} | a `x|y` thing | {s} |\n" for i, s in rows) + "\nText.\n")


def commit(repo, text, at, name=pp.PLAN):
    f = repo / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="\n")
    env = dict(os.environ, GIT_AUTHOR_DATE=f"{at} +0000", GIT_COMMITTER_DATE=f"{at} +0000")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                  "commit.gpgsign=false", "commit", "-q", "--no-verify", "-m", "x"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_PLAN_STATE", str(tmp_path / "state" / "plan-next.json"))
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", str(r)], check=True)
    commit(r, doc(("A1.1", "DONE: PR 1"), ("A1.2", "TODO")), T0)
    commit(r, doc(("A1.1", "DONE: PR 1"), ("A1.2", "DONE: PR 2"), ("G1.2b", "TODO"), ("G2", "OWNER"),
                  ("G3", "STARTED: not DONE yet")), T0 + 2 * DAY)
    return r


def test_rows_come_only_from_state_tables():
    found = pp.rows(doc(("A1.1", "DONE: PR 1"), ("**G1.2b**", "TODO"), ("Step", "TODO"), ("text", "DONE")))
    assert found == {"A1.1": "DONE: PR 1", "G1.2b": "TODO"}      # not the Stage table's A1, not a non-id
    assert pp.rows("| id | what | status |\n|---|---|---|\n| P59 | x | PLANNED |\n") == {"P59": "PLANNED"}


def test_only_a_cell_that_starts_with_done_is_done():
    assert [pp.kind(s) for s in ("DONE: PR 1", "**DONE** (x)", "STARTED: not DONE", "TODO", "DROPPED (why)")] == \
        ["done", "done", "open", "open", "dropped"]


def test_report_counts_original_and_added(repo):
    r = pp.report(repo, now=T0 + 2 * DAY + 3600)
    assert (r["started_rows"], r["started_done"]) == (2, 1)
    c = r["now"]
    assert (c["total"], c["done"], c["open"], c["added"], c["done_original"], c["done_added"]) == (5, 2, 3, 3, 2, 0)
    assert r["window"] == {"hours": 24, "added": 3, "done": 1, "open_change": 2, "per_day": 2.0}
    assert r["line"].startswith("PROGRESS: started 2 rows, done 2, added 3, left 3; GROWING 2/day")
    assert [(t["total"], t["added"]) for t in r["table"]] == [(2, 0), (5, 3)]
    assert r["stages"] == [{"stage": "A", "open": 0, "done": 2, "dropped": 0},
                           {"stage": "G", "open": 3, "done": 0, "dropped": 0}]


def test_since_limits_the_table_and_the_trend(repo):
    r = pp.report(repo, since="7d", now=T0 + 4 * DAY)
    assert len(r["table"]) == 2 and r["window"]["per_day"] == 0.5      # 2 more open over the plan's 4 days
    r = pp.report(repo, since="1h", now=T0 + 4 * DAY)
    assert r["table"] == [] and r["window"]["per_day"] == 0
    assert pp.parse_since("2026-12-09", 0) == pp.parse_since("2026-12-09T00:00", 0)
    with pytest.raises(pp.ProgressError):
        pp.parse_since("yesterday", T0)


def test_a_shrinking_plan_says_so(repo):
    commit(repo, doc(("A1.1", "DONE"), ("A1.2", "DONE"), ("G1.2b", "DONE"), ("G2", "DONE"), ("G3", "DONE")), T0 + 3 * DAY)
    r = pp.report(repo, now=T0 + 3 * DAY + 60)
    assert "shrinking 3/day" in r["line"]
    assert pp.next_line(r) == "NEXT: nothing left in this plan"


def test_missing_history_is_said_never_counted_as_zero(repo, capsys):
    assert pp.main(["--repo", str(repo), "--plan", "docs/NONE.md"]) == 1
    out = capsys.readouterr().out
    assert "no history" in out and "NEXT:" in out
    commit(repo, "# no table here\n", T0, name="docs/EMPTY.md")
    assert pp.main(["--repo", str(repo), "--plan", "docs/EMPTY.md"]) == 1


def test_command_json_and_write(repo, tmp_path, capsys):
    folder = tmp_path / "desktop-plan"
    folder.mkdir()
    (repo / "fieldkit.local.json").write_text(json.dumps({"plan": {"progress_dir": str(folder)}}), encoding="utf-8")
    assert plan.main(["progress", "--repo", str(repo), "--write", "--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["now"]["open"] == 3 and r["next"].startswith("NEXT:") and len(r["written"]) == 2
    for f in (repo / "state" / "coordination" / "PROGRESS.md", folder / "PROGRESS.md"):
        text = f.read_text(encoding="utf-8")
        assert "left 3" in text and "stage  left  done" in text
        assert str(tmp_path) not in text                  # no path of this computer goes into the report
    assert plan.main(["progress", "--repo", str(repo), "--by", "stage"]) == 0
    assert "G         3     0" in capsys.readouterr().out


def test_the_line_rides_the_plan_line_without_git(repo):
    now = T0 + 2 * DAY + 3600
    line = pp.refresh(repo, now=now)
    assert line.startswith("PROGRESS:") and pp.saved(repo)["line"] == line

    def no_git(*a, **k):
        raise AssertionError("the hook reads the file only")

    plan.state_file(repo).write_text(json.dumps({"line": "PLAN: x"}), encoding="utf-8")
    assert plan.line(repo, live=False).split("\n")[:2] == ["PLAN: x", line]
    assert line not in plan.line(repo, live=False, progress=False)      # a capped brief leaves it out
    assert pp.refresh(repo, now=now + 60) == line
    assert pp.refresh(repo.parent / "nothing", run=no_git) == ""


def test_keeper_says_the_line_when_it_changes():
    class P:
        line = "PROGRESS: one"

        def progress(self):
            return self.line

    p, st = P(), {}
    said = lambda now: [a["what"] for a in keeper.rule_progress(p, {"every_h": 1}, st, {"now": now})]
    assert said(10_000) == ["PROGRESS: one"]
    p.line = "PROGRESS: two"
    assert said(10_060) == []                             # at most hourly
    assert said(14_000) == ["PROGRESS: two"]
    assert said(20_000) == []                             # unchanged: not said again
    assert keeper.RULES["progress"] is keeper.rule_progress and keeper.load()["rules"]["progress"]["enabled"]


def test_row_files_and_the_master_plan_count_as_done_today(repo):
    """P59: a row file marked DONE today (even one naming the master plan) and a master-plan table are counted."""
    commit(repo, doc(("H1", "TODO")), T0 + 3 * DAY, name="docs/HARNESS-PLAN.md")
    commit(repo, "---\nstate: DONE (PR 9)\nplan: docs/HARNESS-PLAN.md\n---\nA new row.\n", T0 + 4 * DAY,
           name="docs/plan/rows/P900.md")
    commit(repo, "---\nstate: DONE (PR 10)\nplan: docs/P53-ACTION-PLAN.md\n---\nOverride.\n", T0 + 4 * DAY + 60,
           name="docs/plan/rows/A1.2.md")
    r = pp.report(repo, now=T0 + 4 * DAY + 3600)
    assert (r["started_rows"], r["now"]["total"]) == (2, 7)
    assert r["window"]["done"] == 1 and r["now"]["done"] == 3      # P900 finished in the last 24 h


def test_the_history_is_read_in_portions_and_gives_the_same_count(repo, monkeypatch):
    """2026-12-24: every version of the plan was held at once, 300 MB; a laptop with 4 GB cannot."""
    commit(repo, "---\nstate: DONE: PR 9\nplan: " + pp.PLAN + "\n---\nprose\n", T0 + 3 * DAY, "docs/plan/rows/G3.md")
    commit(repo, "no state here", T0 + 4 * DAY, "docs/plan/rows/G2.md")
    whole = pp.history(repo)
    asked = []

    def run(cmd, **k):
        if "cat-file" in cmd:
            asked.append(len((k.get("input") or b"").split()))
        return subprocess.run(cmd, **k)
    monkeypatch.setattr(pp, "CHUNK", 1)
    assert pp.history(repo, run=run) == whole and max(asked) == 1 and len(asked) == len(whole) == 4
    assert whole[2][2]["G3"].startswith("DONE")
    (repo / "docs" / "plan" / "rows" / "G3.md").unlink()
    commit(repo, "x", T0 + 5 * DAY, "other.txt")
    asked.clear()
    assert pp.history(repo, run=run)[-1][2]["G3"] == whole[1][2]["G3"] and 0 not in asked     # the row file is gone: the table counts again


def test_the_hourly_line_reads_three_moments_and_says_what_a_full_count_says(repo, monkeypatch):
    """2026-12-24: 931 old versions were read again every hour for one line, and one more with each commit."""
    states = ("TODO", "STARTED", "DONE: PR 1", "PARKED: later", "DROPPED (why)")
    for k in range(10):
        commit(repo, f"---\nstate: \"{states[k % 5]}\"\nplan: {pp.PLAN}\n---\nprose\n", T0 + 3 * DAY + k * 7200,
               f"docs/plan/rows/G{3 + k % 4}.md")
    monkeypatch.setattr(pp, "saved", lambda root: {})     # never the line of an earlier look
    whole = pp.history(repo)
    for hours in (0, 1, 47, 48, 73, 80, 95, 200):
        since = T0 + hours * 3600
        some = pp.history(repo, since=since)
        assert len(some) <= 3 and (some[0], some[-1]) == (whole[0], whole[-1])
        assert pp._at(some, since) == pp._at(whole, since), hours
        assert pp.refresh(repo, now=since + DAY) == pp.report(repo, now=since + DAY)["line"], hours


def test_the_numbers_without_the_table_read_three_moments_and_say_the_same(repo, monkeypatch):
    """2026-12-30: one line of a status report read every old version of the plan: 79 MB inside the keeper."""
    for k in range(10):
        commit(repo, f"---\nstate: \"{('TODO', 'DONE: PR 1')[k % 2]}\"\nplan: {pp.PLAN}\n---\nprose {k}\n", T0 + 3 * DAY + k * 7200,
               f"docs/plan/rows/G{3 + k % 4}.md")
    now, seen, real = T0 + 4 * DAY, [], pp.history
    monkeypatch.setattr(pp, "history", lambda *a: seen.append(real(*a)) or seen[-1])
    whole, short = pp.report(repo, now=now), pp.report(repo, now=now, every=None)
    assert len(seen[0]) > 3 >= len(seen[1]), "the short report never replays the whole history"
    assert pp.percent_lines(short) == pp.percent_lines(whole) and short["line"] == whole["line"]
    assert short["table"] == [] and whole["table"]


def test_the_status_report_asks_for_the_numbers_only(monkeypatch):
    from fieldkit.sitrep import gather
    asked = []
    monkeypatch.setattr(pp, "report", lambda root, **kw: asked.append(kw) or {})
    monkeypatch.setattr(pp, "percent_lines", lambda r: r)
    gather.progress("x")
    assert asked == [{"every": None}]


def test_the_last_lines_of_a_job_log_are_read_from_its_end(tmp_path, monkeypatch):
    from fieldkit.core import filecache
    from fieldkit.sitrep import gather
    log, asked, real = tmp_path / "job.log", [], filecache.tail_text
    log.write_text("old line\n" * 50000 + "one\n\ntwo\nthree\n", encoding="utf-8")
    monkeypatch.setattr(filecache, "tail_text", lambda p, n, **k: asked.append(n) or real(p, n, **k))
    assert gather.log_tail(log) == ["one", "two", "three"]
    assert asked and asked[0] < log.stat().st_size
    assert gather.log_tail(tmp_path / "none.log") == [] and gather.log_tail(None) == []
