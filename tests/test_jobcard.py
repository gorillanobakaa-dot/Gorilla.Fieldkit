"""G11.39: every job window says in plain words what it is (owner, 2026-12-11)."""
import shutil
import time

import pytest

from fieldkit.buildh import window
from fieldkit.lifecycle import jobcard, tasks

NOW = time.mktime(time.strptime("2026-12-11 10:00:00", "%Y-%m-%d %H:%M:%S"))
TID = "T-20261210-230449-e60a94"
PLAN = "| G11 | Local tools | x |\n| G11.36 | turn the local tools into Fieldkit experience: all of them | x |\n"


@pytest.fixture(autouse=True)
def _here(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path / "state")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    (tmp_path / "state").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text(PLAN, encoding="utf-8")


def card(tmp_path):
    rb = tmp_path / f"{TID}.md"
    jobcard.write(rb, jobcard.build(TID, "Publish the owner’s local tools", "G11.36: experience", "Zero (abc)",
                                    "2026-12-11 10:00:00", "so nobody has to search"))
    return ["runbook", "run", str(rb)]


@pytest.mark.parametrize("title", ["claude", f"task {TID}", "gh-lessons 1a2b3c4d", "Fieldkit task work", ""])
def test_a_title_that_says_nothing_is_not_plain(title):
    assert jobcard.plain_title("no heading here", title)[0] == ""


def test_the_title_is_the_given_one_else_the_first_heading():
    text = "intro\n# Publish 19 local tools as public cards (owner, 2026-12-11)\n"
    assert jobcard.plain_title(text)[0] == "Publish 19 local tools as public cards"
    assert jobcard.plain_title(text, "[L15-WIN] Mend the broken build")[0] == "Mend the broken build"
    assert jobcard.plain_title("Do the whole thing now.")[0] == ""                  # a first line is not a heading


def test_a_brief_without_a_plain_title_is_refused_with_the_fix(tmp_path):
    p = tmp_path / "b.md"
    p.write_text("Do it.\nPLAN ITEM: G11\n", encoding="utf-8")
    with pytest.raises(tasks.BriefRefused) as e:
        tasks.start(p, cwd=tmp_path, launch=lambda a: pytest.fail("launched"))
    assert str(p) in str(e.value) and "first line" in str(e.value) and "--title" in str(e.value)


def test_a_start_writes_the_card_the_window_reads(tmp_path):
    p = tmp_path / "b.md"
    p.write_text("# Publish local tools as cards\n\nSo nobody searches the disk. More.\nPLAN ITEM: G11.36\n",
                 encoding="utf-8")
    seen = []
    rec = tasks.start(p, cwd=tmp_path, now=NOW, by="the keeper (automatic timer)",
                      worktree=lambda r, t: (None, "test"), launch=lambda a: seen.append(a) or {"pid": 7, "log": "L"})
    c = jobcard.of_args(seen[0])
    assert c["title"] == f"Fieldkit job: Publish local tools as cards - {rec['id'][-6:]}"
    assert c["header"][1:7] == [
        "WHAT:         Publish local tools as cards",
        "PART OF:      G11.36: turn the local tools into Fieldkit experience",
        "STARTED BY:   the keeper (automatic timer), 2026-12-11 10:00:00",
        "WHY:          So nobody searches the disk.",
        f"STOP IT:      fk task stop {rec['id']}",
        "SEE ALL JOBS: fk task status"]
    assert "title: Publish local tools as cards" in (tmp_path / "state" / "tasks" / rec["id"] / f"{rec['id']}.md"
                                                     ).read_text(encoding="utf-8")


def test_who_started_it():
    assert jobcard.started_by(env={}) == "a person or a script at a terminal"
    env = {"CLAUDE_CODE_SESSION_ID": "abcdef123456"}
    assert jobcard.started_by(env=env, zero=lambda s: True) == "Zero (abcdef12)"
    assert jobcard.started_by(env=env, zero=lambda s: False) == "a session (abcdef12)"


def test_the_windows_window_has_the_title_and_prints_the_header_first(tmp_path):
    s = window.script(card(tmp_path), tmp_path / "x.log", python="p")
    assert "WindowTitle = 'Fieldkit job: Publish the owner''s local tools - e60a94'" in s
    assert s.index("Write-Host 'WHAT:") < s.index("-m fieldkit build-harness")
    assert "’" not in s                                  # PowerShell would end the string at a curly quote


def test_the_linux_run_puts_the_header_in_the_log_first(tmp_path):
    s = window.sh_script(card(tmp_path), tmp_path / "x.log", python="p", herald=False, which=lambda n: None)
    assert s.index("WHAT:") < s.index("-m fieldkit build-harness")
    if shutil.which("bash") and window.sys.platform != "win32":
        from fieldkit import proc as fkproc
        head = s[:s.index("| tee -a \"$log\"") + len("| tee -a \"$log\"")]
        r = fkproc.run(["bash", "-c", head], capture_output=True, text=True, timeout=60)
        assert "STOP IT:      fk task stop " + TID in r.stdout


def test_a_runbook_without_a_card_keeps_the_old_title(tmp_path):
    s = window.script(["runbook", "run", str(tmp_path / "hand.md")], tmp_path / "x.log", python="p")
    assert "Gorilla build-harness: runbook run" in s


def test_the_title_is_put_back_while_the_job_runs(tmp_path):
    said = []

    def sleep(_):
        if len(said) >= 3:
            raise SystemExit                                  # ends the thread

    t = jobcard.hold_title(card(tmp_path)[2], platform="win32", setter=said.append, sleep=sleep)
    t.join(10)
    assert said == [said[0]] * 3 and said[0].startswith("Fieldkit job: ")
    assert jobcard.hold_title(card(tmp_path)[2], platform="linux") is None


def test_status_lists_live_jobs_first_then_newest_with_part_of(tmp_path):
    led = {f"T-{i}": {"id": f"T-{i}", "status": "done", "at": f"2026-11-{i:02d} 00:00:00", "title": f"[X] # Old {i}"}
           for i in range(1, 21)}
    led["T-live"] = {"id": "T-live", "status": "started", "at": "2026-10-01 00:00:00", "title": "Running now",
                     "plan": "G11.36", "on": "here", "pid": 7}
    led["T-lost"] = {"id": "T-lost", "status": "started", "at": "2026-10-02 00:00:00", "title": "Lost long ago"}
    out = tasks.lines(led, everything=False, roots=[tmp_path], now=NOW, alive=lambda pid: True)
    assert out[0].startswith("T-live") and "PART OF: G11.36: turn the local tools" in out[0]
    assert out[1].startswith("T-20 ") and "Old 20" in out[1] and "[X]" not in out[1] and "# Old" not in out[1]
    assert len(out) == 1 + tasks.ENDED_SHOWN + 1 and "6 older" in out[-1] and "--all" in out[-1]
    full = tasks.lines(led, roots=[tmp_path], now=NOW, alive=lambda pid: True)
    assert len(full) == 22 and full[-1].startswith("T-lost  no report")


def test_a_row_in_the_master_plan_or_the_row_files_has_a_name(tmp_path, monkeypatch):
    """G11.45: row_name read only docs/*PLAN.md; rows of master plan 1 and docs/plan/rows said 'no row with this id'."""
    from fieldkit.zero import anchor
    master = tmp_path / "master.md"
    master.write_text("| Row | What | Status |\n|---|---|---|\n| G11.45 | Repair the harness faults: five of them | open |\n",
                      encoding="utf-8")
    monkeypatch.setattr(anchor, "load", lambda *a, **k: {"plan": [str(master)]})
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "G9.9.md").write_text("---\nstate: open\n---\nA row kept as a file\n", encoding="utf-8")
    assert jobcard.row_name("G11.45", [tmp_path]) == "Repair the harness faults"
    assert jobcard.row_name("G9.9", [tmp_path]) == "A row kept as a file"
    assert jobcard.row_name("G0.0", [tmp_path]) == ""


def test_a_running_job_shows_minutes_ran_of_its_limit():
    """G14.103: the status line paces against the wall budget."""
    import time
    from fieldkit.lifecycle import tasks
    now = time.time()
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - 12 * 60))
    t = {"id": "T-1", "status": "started", "on": "here", "pid": 1, "at": at, "wall": 120, "title": "x"}
    out = tasks.lines({"T-1": t}, now=now, alive=lambda p: True, roots=[])
    assert "ran 12 of 120 min" in out[0]
