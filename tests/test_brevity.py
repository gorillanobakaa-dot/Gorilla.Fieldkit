"""G11.34 brevity codes: a session's status and end are read from disk, never by waking it."""
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import brevity, permanence
from fieldkit.lifecycle import sitrepgate as gate
from fieldkit.sitrep import gather

T0 = 1_800_000_000.0
ME, OTHER = "aaaaaaaa-1111", "bbbbbbbb-2222"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(brevity, "_state", lambda: tmp_path / "state")
    monkeypatch.setattr(gate, "_dir", lambda: tmp_path / "sitrep")


def transcript(tmp_path, at=T0, sid=OTHER, text="Done the first half; the tests are left."):
    f = tmp_path / (sid + ".jsonl")
    iso = datetime.fromtimestamp(at, timezone.utc).isoformat()
    f.write_text(json.dumps({"type": "assistant", "timestamp": iso,
                             "message": {"content": [{"type": "text", "text": text}]}}) + "\n", encoding="utf-8")
    return f


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def worktree(tmp_path, dirty=False):
    """A linked worktree whose one commit is on a remote: nothing to lose unless dirty."""
    repo, wt = tmp_path / "repo", tmp_path / "wt"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "a").write_text("a")
    git(repo, "add", "a")
    git(repo, "commit", "-qm", "a")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "worktree", "add", "-q", "-b", "job", str(wt))
    if dirty:
        (wt / "b").write_text("lost with the session")
    return wt


def row(tmp_path, wt, **kw):
    return dict({"id": "local_bbbbbbbb-2222", "cli": OTHER, "provider": "claude-code", "title": "Job B",
                 "cwd": str(wt), "last": T0, "prs": [], "transcript": str(transcript(tmp_path))}, **kw)


def end(tmp_path, wt, **kw):
    return brevity.endex("all", rows=[row(tmp_path, wt, **kw)], jobs=[], now=T0 + 3600, recs={}, board={},
                         parked=lambda b: False)[0]


# ------------------------------------------------------------------ SITREP

def test_sitrep_reads_disk_and_says_one_state(tmp_path):
    wt = worktree(tmp_path, dirty=True)
    log = tmp_path / "ROOM.log"
    log.write_text(f"2026-12-10 13:00:00\tx\t{OTHER}\tcommit\twt\n", encoding="utf-8")
    r = brevity.sitrep("Job B", rows=[row(tmp_path, wt)], jobs=[], now=T0 + 8 * 3600, board={}, log=log)[0]
    assert r["state"] == "stale" and r["uncommitted"] == 1 and r["branch"] == "job"
    assert "tests are left" in r["said"] and r["room"] == "13:00 commit wt"


@pytest.mark.parametrize("pr_state,age,dirty,want", [
    ("red", 3600, 0, "idle-pr-red"), ("pending", 3600, 0, "waiting-on-pr"), ("merged", 3600, 0, "done"),
    ("merged", 3600, 1, "idle"), ("", 60, 0, "working"), ("", 24 * 3600, 0, "stale")])
def test_state_of(pr_state, age, dirty, want):
    assert brevity.state_of({"pr_state": pr_state, "last": T0 - age, "uncommitted": dirty}, T0) == want


def test_a_name_that_matches_two_sessions_is_refused():
    rows = [{"id": "local_1", "title": "fix a"}, {"id": "local_2", "title": "fix b"}]
    with pytest.raises(ValueError, match="2 sessions"):
        brevity.rows_for("fix", rows=rows, jobs=[])


def test_a_local_name_finds_a_row_known_only_by_its_cli_id():
    rows = [{"id": "claude:abcd1234-0000", "cli": "abcd1234-0000-1111", "title": "Job"}]
    assert brevity.rows_for("local_abcd1234", rows=rows, jobs=[]) == rows


def test_only_the_tail_of_a_big_transcript_is_read(tmp_path):
    f = tmp_path / "big.jsonl"
    f.write_text("x" * 1000 + "\n" + json.dumps({"type": "user"}) + "\n", encoding="utf-8")
    assert brevity.tail_entries(f, size=40) == [{"type": "user"}]


# ------------------------------------------------------------------ ENDEX

def test_a_clean_session_is_archived_without_a_wake(tmp_path):
    r = end(tmp_path, worktree(tmp_path))
    assert r["decision"] == "ARCHIVE" and "archive_session" in r["do"]
    assert json.loads(brevity.record_file(OTHER).read_text())["clean"] is True


def test_a_dirty_session_gets_one_wake_line_and_a_dirty_record(tmp_path):
    r = end(tmp_path, worktree(tmp_path, dirty=True))
    assert r["decision"] == "WAKE" and brevity.WAKE_LINE in r["do"]
    assert json.loads(brevity.record_file(OTHER).read_text())["clean"] is False


def test_what_cannot_be_read_is_not_clean(tmp_path):
    assert end(tmp_path, worktree(tmp_path), transcript=str(tmp_path / "gone.jsonl"))["decision"] == "WAKE"


def test_a_pr_that_merges_itself_waits_instead_of_waking():
    f = [{"kind": "UNMERGED", "branch": "job"}]
    assert brevity.decide({}, f, {"job": {"auto": True, "state": "pending"}}, []) == "WAIT"
    assert brevity.decide({}, f, {"job": {"auto": True, "state": "failure"}}, []) == "WAKE"
    assert brevity.decide({}, f, {}, []) == "WAKE"
    assert brevity.decide({}, [], {}, ["ZERO"]) == "KEEP"


def test_a_clean_running_headless_job_is_stopped_by_its_record(tmp_path):
    stopped = []
    job = {"id": "T-1", "provider": "headless", "title": "job", "cwd": str(worktree(tmp_path)), "last": T0,
           "prs": [], "task": {"status": "started", "pid": 4242}}
    r = brevity.endex("T-1", rows=[], jobs=[job], board={}, stopper=stopped.append, parked=lambda b: False)[0]
    assert r["decision"] == "STOPPED" and stopped == [job["task"]]


def test_endex_all_never_stops_a_running_job_that_is_not_named(tmp_path):
    """G14.47: `fk endex all` used to stop every running headless job with a clean worktree."""
    stopped = []
    job = {"id": "T-1", "provider": "headless", "title": "job", "cwd": str(worktree(tmp_path)), "last": T0,
           "prs": [], "task": {"status": "started", "pid": 4242}}
    r = brevity.endex("all", rows=[], jobs=[job], board={}, stopper=stopped.append, parked=lambda b: False)[0]
    assert r["decision"] == "KEEP" and stopped == [] and "fk endex T-1" in r["do"]


# ------------------------------------------------------------------ the archive gate

def refusal(tmp_path, monkeypatch, at=T0):
    other, mine = transcript(tmp_path, at), transcript(tmp_path, sid=ME)
    monkeypatch.setattr(permanence, "transcript_for", lambda s: other)
    monkeypatch.setattr(brevity.time, "time", lambda: T0 + 120)
    call = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "session_id": ME, "transcript_path": str(mine),
            "tool_input": {"session_id": "local_x"}}
    return gate.archive_refusal(call, records={"local_x": {"cliSessionId": OTHER}})


def test_another_session_is_refused_without_a_record(tmp_path, monkeypatch):
    why = refusal(tmp_path, monkeypatch)
    assert "ARCHIVE REFUSED" in why and "fk endex local_x" in why


def test_another_session_is_refused_with_a_dirty_record(tmp_path, monkeypatch):
    brevity.write_record(OTHER, False, [], [], now=T0 + 60)
    assert "NOT clean" in refusal(tmp_path, monkeypatch)


def test_another_session_is_allowed_with_a_clean_record(tmp_path, monkeypatch):
    brevity.write_record(OTHER, True, [], [], now=T0 + 60)
    assert refusal(tmp_path, monkeypatch) is None


def test_an_old_record_or_a_later_turn_is_refused(tmp_path, monkeypatch):
    brevity.write_record(OTHER, True, [], [], now=T0 - brevity.FRESH_MIN * 60)
    assert "older than" in refusal(tmp_path, monkeypatch, at=T0 - 7200)
    brevity.write_record(OTHER, True, [], [], now=T0 + 60)
    assert "had a turn" in refusal(tmp_path, monkeypatch, at=T0 + 90)


def test_self_archive_does_not_take_the_record(tmp_path):
    mine = transcript(tmp_path, sid=ME)
    brevity.write_record(ME, True, [], [], now=T0 + 60)
    call = {"tool_name": "x__archive_session", "session_id": ME, "tool_input": {"session_id": "self"},
            "transcript_path": str(mine)}
    assert "no checked sitrep" in gate.archive_refusal(call)


@pytest.mark.parametrize("tool,ti", [("Write", {"file_path": "C:\\r\\state\\lifecycle\\endex\\b.json"}),
                                     ("Bash", {"command": "rm state/coordination/HOLD.json"})])
def test_the_proof_and_the_flag_are_not_written_by_hand(tool, ti):
    assert "written only by their commands" in toolrouter._proof_tamper({"tool_name": tool, "tool_input": ti})


# ------------------------------------------------------------------ HOLD / RESUME

def sh(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}}


@pytest.mark.parametrize("cmd", ["fieldkit ship push --auto", "fk push", "python -m fieldkit ship batch run",
                                 "gh pr merge 7 --squash", "gh run rerun 1 --failed", "git push origin x",
                                 "fieldkit ship ci-wait --merge 7"])
def test_hold_refuses_push_merge_and_rerun_and_resume_lifts_it(cmd):
    assert brevity.hold_refusal(sh(cmd)) is None
    brevity.hold("main is being fixed")
    assert "main is being fixed" in toolrouter._hold(sh(cmd))
    assert "main is being fixed" in brevity.hold_gate()
    assert brevity.resume() and brevity.hold_refusal(sh(cmd)) is None


def test_hold_leaves_local_work_alone():
    brevity.hold()
    for cmd in ("git commit -m x", "git status", "fk resume", "fieldkit ship ci-wait"):
        assert brevity.hold_refusal(sh(cmd)) is None, cmd


def test_hold_stops_the_batch_merge_and_is_a_preflight_gate():
    from fieldkit.method import batch
    brevity.hold()
    assert batch.run(gh=object())["state"] == "held"
    spec = Path(batch.__file__).with_name("preflight.yaml").read_text(encoding="utf-8")
    assert "fieldkit.lifecycle.brevity:hold_gate" in spec


# ------------------------------------------------------------------ sitrep gather

def test_gather_reports_merged_prs_and_visible_sessions():
    sess = [{"id": "local_1", "title": "Job A", "archived": False, "last": T0 - 300},
            {"id": "local_2", "title": "Gone", "archived": True, "last": T0}]
    f = {k: [] for k in ("prs", "builds", "inbox", "ideas", "watchers")}
    f.update(hours=24, defects={}, net={}, tidy={}, sessions=gather.sessions(T0, 24, sess),
             tasks={k: [] for k in ("running", "blocked", "died", "done", "failed", "not-started")},
             merged=[{"number": 1014, "title": "board"}])
    text, chk = gather.render(f, "en")
    assert chk["ok"], chk["problems"]
    assert "Merged: board" in text and "1014" not in text and "Job A" in text and "Gone" not in text
    assert [s["id"] for s in gather.sessions(T0, 24, sess)] == ["local_1"]


# ------------------------------------------------------------------ ENDEX archive workflow (owner order 2026-12-11)

def plan(tmp_path, unread=None, now=T0 + 3600, wt=None, **kw):
    return brevity.endex(kw.pop("target", "bbbbbbbb"), rows=[row(tmp_path, wt or worktree(tmp_path), **kw)], jobs=[], now=now, recs={}, board={},
                         parked=lambda b: False, unread=unread or (lambda r: ("claude:bbbbbbbb@H", [], [])))[0]


def test_archive_line_unpins_then_archives(tmp_path):
    r = plan(tmp_path)
    assert r["do"] == ('set_pinned session_id="local_bbbbbbbb-2222" pinned=false -> '
                       'archive_session session_id="local_bbbbbbbb-2222"')


def test_endex_all_leaves_a_pin_alone_only_a_named_session_is_unpinned(tmp_path):
    r = plan(tmp_path, target="all")
    assert r["do"] == 'archive_session session_id="local_bbbbbbbb-2222"' and "set_pinned" not in r["do"]


def test_stale_notes_are_acked_between_unpin_and_archive(tmp_path):
    r = plan(tmp_path, unread=lambda r: ("claude:bbbbbbbb@H", [{"id": "M-1"}, {"id": "#7"}], []))
    steps = r["do"].split(" -> ")
    assert steps[1] == "fieldkit peers unread ack M-1 #7 --as claude:bbbbbbbb@H" and steps[2].startswith("archive_session")


def test_a_direct_note_after_its_last_turn_is_listed_not_acked(tmp_path):
    r = plan(tmp_path, unread=lambda r: ("s", [], [{"id": "M-9", "from": "zero"}]))
    assert r["decision"] == "KEEP" and "M-9 from zero" in r["do"] and "archive_session" not in r["do"]


def test_an_unreadable_ledger_blocks(tmp_path, monkeypatch):
    from fieldkit.peers import unread_ledger as ul
    monkeypatch.setattr(ul, "sync_if_due", lambda now=None: 1 / 0)
    r = brevity.endex("all", rows=[row(tmp_path, worktree(tmp_path))], jobs=[], now=T0 + 3600, recs={}, board={},
                      parked=lambda b: False)[0]
    assert r["decision"] == "KEEP"


def test_a_session_active_in_the_last_ten_minutes_waits_with_a_time(tmp_path):
    wt = worktree(tmp_path)
    r = plan(tmp_path, now=T0 + 300, wt=wt)
    assert r["decision"] == "WAIT" and " until " in r["do"] and "archive_session" not in r["do"]
    assert plan(tmp_path, now=T0 + 601, wt=wt)["decision"] == "ARCHIVE"


@pytest.mark.parametrize("name", ["local_bbbbbbbb-2222", "local_bbbbbbbb", "bbbbbbbb", "bbbbbbbb-2222", "job b",
                                  "local_bbbbbbbb-2222-0000-4000-000000000000"])
def test_every_form_of_a_session_name_matches(name):
    rows = [{"id": "local_bbbbbbbb-2222", "cli": OTHER, "title": "Job B"}, {"id": "local_cccccccc", "title": "C"}]
    assert brevity.rows_for(name, rows=rows, jobs=[])[0]["id"] == "local_bbbbbbbb-2222"


def test_full_local_uuid_matches_a_short_row_id():
    rows = [{"id": "local_bbbbbbbb", "title": "B"}, {"id": "local_cccccccc", "title": "C"}]
    assert brevity.rows_for("local_bbbbbbbb-2222-3333-4444-555555555555", rows=rows, jobs=[])[0]["id"] == "local_bbbbbbbb"


def test_a_record_filed_under_the_local_id_also_allows_the_archive(tmp_path, monkeypatch):
    brevity.write_record("local_x", True, [], [], now=T0 + 60)
    assert refusal(tmp_path, monkeypatch) is None


def test_old_silent_sessions_are_folded_into_one_count():
    rows = [{"state": "working", "age_min": 5000}, {"state": "waiting-on-pr", "age_min": 50000},
            {"state": "idle", "age_min": 10}]
    live, n = brevity.fold_old(rows)
    assert len(live) == 2 and n == 1


def _row(i, state, age_min):
    return {"id": f"local_{i}", "title": i, "state": state, "age_min": age_min}


def test_the_session_list_shows_who_works_first_and_counts_the_silent(monkeypatch, capsys):
    rows = [_row("idle", "idle", 10), _row("ancient", "waiting-on-pr", 50000), _row("young", "idle", 5),
            _row("busy", "working", 5000)]
    text = brevity.sitrep_text(rows, "all", False)
    assert [next(n for n in ("busy", "young", "idle ", "1 more silent") if n in x) for x in text] == \
        ["busy", "young", "idle ", "1 more silent"]
    assert "fk sitrep-of all --all" in text[-1] and not any("ancient" in x for x in text)
    every = brevity.sitrep_text(rows, "all", True)
    assert len(every) == 4 and "busy" in every[0] and "ancient" in every[-1]
    monkeypatch.setattr(brevity, "sitrep", lambda target: rows)
    monkeypatch.setattr(brevity, "hold_text", lambda: "")
    brevity.main(["sitrep", "all"])
    assert "(4 read from disk" in capsys.readouterr().out      # endex all acts on the folded ones too


def test_g19_290_a_hold_whose_writer_is_gone_lets_the_push_go(monkeypatch):
    from fieldkit.core import proc
    monkeypatch.setattr(proc, "create_time", lambda pid, how=None: 1000.0)
    brevity.hold("stop", pid=2_000_000_001)
    assert "stop" in brevity.hold_gate() and "fk resume" in brevity.hold_gate()   # writer lives: refuses
    monkeypatch.setattr(proc, "create_time", lambda pid, how=None: None)         # writer gone
    assert brevity.hold_gate() is None and brevity.hold_state() is None


def test_g19_290_a_live_hold_names_who_lifts_it_and_the_exact_command():
    brevity.hold("main is being fixed")
    text = brevity.hold_gate()
    assert text and "main is being fixed" in text
    assert "fieldkit brevity resume" in text and "fk resume" in text and "Zero or the owner" in text
    assert brevity.resume() and brevity.hold_gate() is None
