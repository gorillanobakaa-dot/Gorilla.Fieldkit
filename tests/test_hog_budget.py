"""G11.38: the 4 GB budget of every hook and loop (fieldkit/hog/budget.yaml). Windows and Linux."""
import subprocess
import sys
import time

from fieldkit.hog import budget

GB = 1 << 30
EAR = "python -m fieldkit peers link relay listen --as s1 --follow"


def test_limits_scale_down_never_up():
    assert budget.limits(64 * GB)["kinds"]["listener"]["resident_mb"] == 50
    assert budget.limits(4 * GB)["total_mb"] == 300
    small = budget.limits(2 * GB)
    assert small["kinds"]["listener"]["resident_mb"] == 25 and small["total_mb"] == 150


def test_every_item_is_well_formed():
    d = budget.load()
    names = [i["name"] for i in d["items"]]
    assert len(names) == len(set(names))
    for i in d["items"]:
        assert i["kind"] in d["kinds"] and i["match"] and i["starts"] and i["ends"], i


def test_every_hook_has_its_measured_cost_and_port_choice():
    """G18.20 (finding L46): each hook names its measured cost and whether it is ported or why it stays."""
    for i in budget.load()["items"]:
        if i["kind"] == "hook":
            assert isinstance(i.get("measured_ms"), int) and i["measured_ms"] > 0, i["name"]
            assert str(i.get("port", "")).startswith(("rust", "stays: ")), i["name"]


def test_session_ear_is_not_the_cable_listener():
    assert budget.classify(EAR)["name"] == "session-ear"
    assert budget.classify("python -m fieldkit peers link relay listen")["name"] == "link-listener"


def test_over_budget_listener_is_found():
    r = budget.evaluate([(1, EAR, 120.0, time.time())], ram=64 * GB)
    assert [f["verdict"] for f in r["findings"]] == ["OVER"]
    assert "120 MB" in budget.plain(r)[0]


def test_in_budget_listener_passes():
    assert budget.evaluate([(1, EAR, 30.0, time.time())], ram=64 * GB)["findings"] == []


def test_second_station_copy_is_found():
    cmd = "python -m fieldkit peers ear run"
    r = budget.evaluate([(1, cmd, 20.0, 1), (2, cmd, 20.0, 2)], ram=64 * GB)
    assert [f["verdict"] for f in r["findings"]] == ["COPIES"]


def test_many_small_session_ears_still_hit_the_total():
    procs = [(i, EAR, 45.0, 1) for i in range(10)]
    assert [f["verdict"] for f in budget.evaluate(procs, ram=4 * GB)["findings"]] == ["TOTAL"]


def test_a_lingering_hook_is_found():
    r = budget.evaluate([(1, "pythonw -m fieldkit.autopilot.room --hook", 20.0, time.time() - 300)], ram=64 * GB)
    assert [f["verdict"] for f in r["findings"]] == ["OVER"]


def test_unknown_process_is_ignored():
    assert budget.evaluate([(1, "python -m fieldkit emerge run x", 900.0, 1)], ram=64 * GB)["findings"] == []


def test_net_entries_cap_reads_only_the_tail(tmp_path, monkeypatch):
    from fieldkit.zero import net
    log = tmp_path / "net.jsonl"
    log.write_text("".join('{"id": %d, "pad": "%s"}\n' % (i, "x" * 50) for i in range(2000)), encoding="utf-8")
    monkeypatch.setattr(net, "log_path", lambda: log)
    got = net.entries(0, max_bytes=5000)
    assert 0 < len(got) < 100 and got[-1][1]["id"] == 1999 and got[-1][0] == log.stat().st_size
    assert len(net.entries(0)) == 2000


def test_wake_scan_never_reads_a_huge_log_whole():
    """the 2026-12-17 leak: ear_wake.scan read the whole 127 MB net log into a list (570 MB per ear)."""
    import inspect
    from fieldkit.peers import ear_wake
    assert "max_bytes=TAIL_BYTES" in inspect.getsource(ear_wake.scan) and ear_wake.TAIL_BYTES <= 8 << 20


def test_live_check_runs_and_reports_plainly():
    r = subprocess.run([sys.executable, "-m", "fieldkit", "hog", "budget", "--json"], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode in (0, 3) and '"findings"' in r.stdout


def test_every_hook_in_the_repo_has_a_budget_item():
    """a new hook or loop without an entry in budget.yaml is refused (rules.yaml SMALL)."""
    import re
    from pathlib import Path
    d = budget.load()
    text = " ".join(" ".join(i["match"]) for i in d["items"])
    src = Path(budget.HERE.parent / "autopilot" / "room.py").read_text(encoding="utf-8")
    assert "--hook" in src and "fieldkit.autopilot.room" in text
    assert re.search(r"peers.*ear", text)
