"""G12.2: the KPIs of the 2000-merges goal. Fake ports only: no network, no real Zero."""
import os
import json

import pytest

from fieldkit.github import kpi

NOW = 1_800_000_000.0
CFG = kpi.config()


def speed(today=10, last=(30, 40, 50), red=3, queue=20 * 60):
    days = {f"d{i}": n for i, n in enumerate(last)}
    days["d9"] = today
    return {"today": "d9", "merged_today": today, "repos": [{
        "repo": "o/r", "per_day": days, "green_known": 5, "green_to_merge_median_s": queue,
        "events": {"pull_request": {"runs": 20, "causes": {"own": red, "flaky": 0}}}}]}


class Ports:
    def __init__(self, **over):
        self.v = {"speed": speed(), "live": {"busy": 30, "waiting": 0, "prs_waiting": 0, "red_main": [], "owner": "o"},
                  "batches": 0, "main_red": 0, "blocked": [], "free_slots": 0, "idle": 0, "model_budget": 0.9, "findings": [], **over}

    def __getattr__(self, name):
        def read(now):
            v = self.v[name]
            if isinstance(v, BaseException):
                raise v
            return v
        return read


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KPI_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_TRAFFIC_DIR", str(tmp_path / "traffic"))   # never this computer's own numbers
    return tmp_path


def by_id(res):
    return {r["id"]: r for r in res["kpis"]}


def run(ports, now=NOW, sent=None):
    return kpi.run(ports, CFG, now, send=(sent if sent is not None else []).append)


def test_ten_kpis_each_with_one_actor():
    res = run(Ports())
    assert len(res["kpis"]) == 10 and all(r["actor"] for r in res["kpis"])
    assert set(CFG["blocker_order"]) == set(CFG["kpis"])


def test_an_alarm_goes_to_zero_once_per_episode_and_names_the_actor():
    sent = []
    run(Ports(main_red=20), sent=sent)
    run(Ports(main_red=35), NOW + 900, sent)
    assert len(sent) == 1 and "main-red fix job" in sent[0]
    run(Ports(main_red=0), NOW + 1800, sent)
    run(Ports(main_red=40), NOW + 2700, sent)
    assert len(sent) == 2


def test_g19_478_a_standing_alarm_whose_new_episode_has_no_note_is_sent_again(home):
    from fieldkit.github import alarmladder
    sent = []
    run(Ports(main_red=20), sent=sent)
    assert len(sent) == 1 and not alarmladder.untold("main_red", home)
    alarmladder.cleared("main_red", NOW + 60, home)                    # the ladder ends its episode ...
    alarmladder.opened("main_red", "20 min", NOW + 120, home)          # ... and opens a new one with no note in it
    assert alarmladder.untold("main_red", home)
    run(Ports(main_red=35), NOW + 900, sent)
    assert len(sent) == 2 and not alarmladder.untold("main_red", home)
    run(Ports(main_red=40), NOW + 1800, sent)
    assert len(sent) == 2                                              # told once in this episode, not at every pass


def test_an_unreadable_source_is_unknown_never_green_and_keeps_the_episode():
    sent = []
    run(Ports(main_red=20), sent=sent)
    res = run(Ports(main_red=ValueError("rate limit")), NOW + 900, sent)
    assert by_id(res)["main_red"]["status"] == "unknown" and "rate limit" in by_id(res)["main_red"]["text"]
    run(Ports(main_red=50), NOW + 1800, sent)
    assert len(sent) == 1


def test_an_alarm_that_could_not_be_sent_is_sent_at_the_next_pass():
    def down(_text):
        raise ValueError("no Zero on the net")
    res = kpi.run(Ports(blocked=["o/r#1"]), CFG, NOW, send=down)
    assert res["not_sent"] == []                                      # blocked needs 15 min first
    res = kpi.run(Ports(blocked=["o/r#1"]), CFG, NOW + 900, send=down)
    assert res["not_sent"]
    sent = []
    run(Ports(blocked=["o/r#1"]), NOW + 1800, sent)
    assert len(sent) == 1


def test_thresholds():
    bad = by_id(run(Ports(speed=speed(last=(30, 20, 10), red=6, queue=90 * 60), model_budget=0.1)))
    assert [bad[i]["status"] for i in ("merges", "red_share", "queue_time", "model_budget")] == ["alarm"] * 4
    good = by_id(run(Ports(), NOW + 900))
    assert all(r["status"] == "green" for r in good.values())


def test_machines_idle_with_work_waiting_after_ten_minutes():
    live = {"busy": 2, "waiting": 9, "prs_waiting": 3, "red_main": [], "owner": "o"}
    assert by_id(run(Ports(live=live)))["slots"]["status"] == "watch"
    assert by_id(run(Ports(live=live), NOW + 600))["slots"]["status"] == "alarm"


def test_the_line_and_the_saved_answer():
    res = run(Ports(main_red=20))
    text = kpi.line(res)
    for part in ("merges today 10 / 2000", "machines 30/", "main red 20 min", "top blocker: main red minutes"):
        assert part in text
    saved = kpi.saved_line(NOW + 60)                         # a blocker line carries its finding id and is at most 25 words
    assert saved.startswith("KPI: merges today 10 / 2000") and "(finding R-" in saved and len(saved.split()) <= 25
    assert "read 60 min ago" in kpi.saved_line(NOW + 3600)
    assert kpi.main(["--line"]) == 3


def test_the_keeper_starts_one_detached_pass_when_the_answer_is_old(home):
    started = []
    ctx = {"dry": False, "now": NOW}

    class P:
        repo = "."

    kpi.rule_kpi(P(), {}, {}, ctx, start=started.append)
    (home / "kpi.json").write_text(json.dumps({"at": NOW}), encoding="utf-8")   # mtime is the real clock
    import time
    kpi.rule_kpi(P(), {}, {}, {"dry": False, "now": time.time()}, start=started.append)
    kpi.rule_kpi(P(), {}, {}, {"dry": True, "now": NOW * 2}, start=started.append)
    assert started == ["."]


def test_jobstate_carries_the_line():
    from fieldkit.reports import jobstate
    text = jobstate.render(".", {"items": []}, [], NOW, "KPI: merges today 1 / 2000")
    assert "- KPI: merges today 1 / 2000" in text


def waiting(**over):
    return {"busy": 2, "waiting": 9, "prs_waiting": 3, "red_main": [], "owner": "o", "pending_runs": 0,
            "held_by_our_cap": 0, **over}


@pytest.mark.parametrize("live, cause", [
    (waiting(), "stall at GitHub"),
    (waiting(held_by_our_cap=9), "our concurrency"),
    (waiting(waiting=0, pending_runs=4), "our concurrency"),
    (waiting(waiting=0), "our budget")])
def test_an_idle_machine_alarm_names_the_cause(live, cause):
    run(Ports(live=live))
    r = by_id(run(Ports(live=live), NOW + 600))["slots"]
    assert r["status"] == "alarm" and cause in r["text"]


def test_below_85_percent_with_a_batch_waiting_is_an_alarm_and_nothing_waiting_is_not():
    live = waiting(busy=20, waiting=0, prs_waiting=0)
    assert by_id(run(Ports(live=live, batches=0)))["slots"]["status"] == "green"
    assert by_id(run(Ports(live=live, batches=5)))["slots"]["status"] == "watch"


def test_held_by_our_cap_counts_only_queued_jobs_of_a_run_that_is_running():
    jobs = [{"status": "in_progress", "run_id": 1}, {"status": "queued", "run_id": 1}, {"status": "queued", "run_id": 2}]
    assert kpi.held_by_cap(jobs) == 1


def test_the_real_readers_use_names_that_exist(monkeypatch, tmp_path):
    from fieldkit.lifecycle import idle, keeper, tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(idle, "_room_lines", lambda: iter([]))
    monkeypatch.setattr(keeper.Ports, "plan_rows", lambda self: [])
    monkeypatch.setattr(keeper.Ports, "admit", lambda self, led, on=None: (True, ""))
    ports = kpi.Ports(kpi.config(), str(tmp_path))
    assert ports.free_slots(0) == 0 and ports.idle(1_800_000_000) == 0


def test_a_free_place_is_counted_only_for_a_row_that_can_start_today():
    """2026-12-30: "16 open rows wait for a free slot" rang four times; 15 of them waited for the release or a day."""
    from types import SimpleNamespace as NS
    now = 1_800_000_000                                                       # 15 January 2027
    rows = [{"row": "G1.1", "state": "TODO", "what": "build it"},
            {"row": "G1.2", "state": "TODO", "what": "build it", "waits": "release"},
            {"row": "G1.3", "state": "TODO", "what": "build it", "waits": "2027-02-01"},
            {"row": "G1.4", "state": "TODO", "what": "build it", "waits": "2027-01-02"}]
    port = NS(ledger=lambda: {}, admit=lambda led, on=None: (True, ""), plan_rows=lambda: rows)
    assert kpi.read_free_slots(port, now) == 2                                # G1.1, and G1.4 whose day has come
    port.plan_rows = lambda: rows[1:3]
    assert kpi.read_free_slots(port, now) == 0


def test_a_built_row_that_waits_for_its_merge_is_not_a_free_place(monkeypatch, tmp_path):
    """2026-12-30 17:21: "1 open rows wait for a free slot" while the starter had found nothing to start."""
    from fieldkit.lifecycle import keeper, slotfill, tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {})
    monkeypatch.setattr(keeper.Ports, "plan_rows", lambda self: [{"row": "G1.1", "state": "TODO", "what": "build it"}])
    monkeypatch.setattr(keeper.Ports, "admit", lambda self, led, on=None: (True, ""))
    said = {"slots_next": slotfill.next_words(True, "", [], 0)}
    monkeypatch.setattr(keeper, "load_state", lambda: said)
    ports = kpi.Ports(kpi.config(), str(tmp_path))
    assert ports.free_slots(1_800_000_000) == 0
    said["slots_next"] = slotfill.next_words(True, "", [], 1)                   # one row is open and stuck: still said
    assert ports.free_slots(1_800_000_000) == 1
    said.clear()                                                               # no look yet: the rows are counted
    assert ports.free_slots(1_800_000_000) == 1


def test_a_finding_open_over_a_day_is_an_alarm_that_names_it_and_a_real_one_is_read(monkeypatch):
    bad = by_id(run(Ports(findings=["F40"])))["findings"]
    assert bad["status"] == "alarm" and "F40" in bad["text"]
    assert by_id(run(Ports()))["findings"]["status"] != "alarm"
    from fieldkit.github import findings
    monkeypatch.setattr(findings, "load", lambda: [{"id": "F9", "status": "open", "date": "2020-01-01"}])
    assert kpi.read_findings(1_800_000_000) == ["F9"]


# ---- G16.8: weekly GitHub traffic in the sitrep KPI line ------------------------------------------------------------
class FakeGh:
    def json(self, *args):
        path = args[1]
        if path.endswith("/traffic/views"):
            return {"views": [{"timestamp": "2027-01-14T00:00:00Z", "count": 9, "uniques": 4}]}, ""
        if path.endswith("/traffic/clones"):
            return {"clones": [{"timestamp": "2027-01-14T00:00:00Z", "count": 3, "uniques": 2}]}, ""
        if path.endswith("/referrers"):
            return [{"referrer": "news.example.org", "count": 5, "uniques": 3}], ""
        return {"stargazers_count": 12}, ""

def test_traffic_is_saved_by_day_and_shows_in_the_kpi_line(tmp_path, monkeypatch):
    from fieldkit.github import traffic
    monkeypatch.setenv("FIELDKIT_TRAFFIC_DIR", str(tmp_path / "t"))
    now = 1_799_000_000.0                                   # 2027-01-14
    saved, err = traffic.compute(gh=FakeGh(), repo="o/r", now=now)
    assert not err and saved["days"]["2027-01-14"]["views"] == 9
    ln = traffic.line(saved, now)
    assert "9 views (4 visitors), 3 clones, 12 stars, top site: news.example.org" in ln
    kpi.run(Ports(), CFG, now=now, send=lambda t: None)
    assert "TRAFFIC 7d: 9 views" in kpi.saved_line(now)

def test_a_failed_traffic_read_keeps_the_saved_days(tmp_path, monkeypatch):
    from fieldkit.github import traffic
    monkeypatch.setenv("FIELDKIT_TRAFFIC_DIR", str(tmp_path / "t"))
    traffic.compute(gh=FakeGh(), repo="o/r", now=1_799_000_000.0)
    class Down:
        def json(self, *a):
            return None, "no access"
    saved, err = traffic.compute(gh=Down(), repo="o/r", now=1_799_100_000.0)
    assert err == "no access" and saved["days"]["2027-01-14"]["views"] == 9


def test_main_red_reuses_the_runs_speed_listed():
    from fieldkit.github import kpi
    asked = []
    speed = {"repos": [{"repo": "o/a", "main_red_open_min": 42}]}
    assert kpi.main_red_from_speed(speed, ["o/a"], lambda rest: asked.append(rest) or 0) == 42
    assert asked == []                                     # the old pass listed o/a's runs a second time
    assert kpi.main_red_from_speed(speed, ["o/a", "o/b"], lambda rest: asked.append(rest) or 99) == 99
    assert asked == [["o/b"]]
    assert kpi.main_red_from_speed(None, ["o/c"], lambda rest: 7) == 7


def test_g11_45_the_pass_lock_is_let_go(tmp_path, monkeypatch):
    monkeypatch.setattr(kpi, "home", lambda: tmp_path)
    lock = tmp_path / "pass.lock"
    lock.write_text("99999999", encoding="ascii")             # another program's lock is not ours to remove
    kpi.let_go()
    assert lock.exists()
    assert kpi.keeper_due({"every_min": 15}, NOW * 10) and not lock.exists()      # proven gone: removed
    for pid in (os.getpid(), os.getppid()):
        lock.write_text(str(pid), encoding="ascii")
        kpi.let_go()
        assert not lock.exists()
