"""G18.98: the hook server must stay up between calls, and say so when it does not.

Found 2026-12-23: the server ended itself after EVERY call (61 MB after the first call against its 50 MB budget), so
every tool call of every session paid a cold start and started one more server, while `hookd status` said GO. What made
it big and slow: a folder walk on every call (5,087 project folders), and an unread ledger of 20,536 notes owned by
stations nobody could ever prove gone (no process recorded). Windows and Linux alike."""
import json
import os
import socket
import sys
import threading
import time
import types

import pytest

from fieldkit.hookd import server
from fieldkit.hookd import switch as hookd_switch
from fieldkit.peers import unread_ledger as ul
from fieldkit.zero import alive, net
from fieldkit.zero import switch as zero_switch

NOW = 2_000_000.0
HERE = "L15"


# ---------------------------------------------------------------- the seat check: no folder walk on every hook call

@pytest.fixture
def seat(tmp_path, monkeypatch):
    home = tmp_path / "home"
    proj = home / ".claude" / "projects"
    (proj / "p").mkdir(parents=True)
    perm = tmp_path / "perm.json"
    perm.write_text(json.dumps({"transcripts": ["abc"]}), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(perm))
    monkeypatch.setenv("FIELDKIT_ZERO_SWITCH", str(tmp_path / "zero" / "switch.json"))
    monkeypatch.setattr(zero_switch.Path, "home", classmethod(lambda cls: home))
    walks = []

    def walk(stems, folder):
        walks.append(list(stems))
        return zero_switch.transcript_on_disk(stems, folder)
    return types.SimpleNamespace(proj=proj, perm=perm, walks=walks, walk=walk)


def bump(folder):
    """A folder added or removed moves its parent's modified time; a coarse clock could hide it inside one test."""
    st = os.stat(folder)
    os.utime(folder, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


def test_an_open_net_is_a_seat_and_no_folder_is_read(monkeypatch):
    monkeypatch.setattr(net, "load_net", lambda: {"open": True})
    monkeypatch.setattr(net, "is_open", lambda n: True)
    monkeypatch.setattr(zero_switch, "seat_on_disk", lambda: pytest.fail("the folders must not be read when the net is open"))
    assert zero_switch.has_seat() is True


def test_a_closed_net_falls_back_to_the_transcripts(seat, monkeypatch):
    monkeypatch.setattr(net, "load_net", lambda: {})
    monkeypatch.setattr(net, "is_open", lambda n: False)
    assert zero_switch.has_seat() is False
    (seat.proj / "p" / "abc.jsonl").write_text("{}", encoding="utf-8")
    (seat.proj / "q").mkdir()
    bump(seat.proj)
    assert zero_switch.has_seat() is True


def test_a_found_transcript_is_remembered_not_walked_again(seat):
    (seat.proj / "p" / "abc.jsonl").write_text("{}", encoding="utf-8")
    assert zero_switch.seat_on_disk(walk=seat.walk) is True
    assert zero_switch.seat_on_disk(walk=seat.walk) is True
    assert zero_switch.seat_on_disk(walk=seat.walk) is True
    assert len(seat.walks) == 1
    (seat.proj / "p" / "abc.jsonl").unlink()                 # the remembered file is gone: walked again, now "none"
    assert zero_switch.seat_on_disk(walk=seat.walk) is False
    assert len(seat.walks) == 2


def test_none_is_remembered_until_a_folder_appears_or_the_names_change(seat):
    assert zero_switch.seat_on_disk(walk=seat.walk) is False
    assert zero_switch.seat_on_disk(walk=seat.walk) is False
    assert len(seat.walks) == 1                              # 5,087 folders were walked on every tool call
    (seat.proj / "q").mkdir()
    (seat.proj / "q" / "abc.jsonl").write_text("{}", encoding="utf-8")
    bump(seat.proj)
    assert zero_switch.seat_on_disk(walk=seat.walk) is True
    assert len(seat.walks) == 2


def test_other_listed_names_are_walked_again(seat):
    assert zero_switch.seat_on_disk(walk=seat.walk) is False
    (seat.proj / "p" / "xyz.jsonl").write_text("{}", encoding="utf-8")     # inside an old folder: the folder time holds
    seat.perm.write_text(json.dumps({"transcripts": ["xyz"]}), encoding="utf-8")
    assert zero_switch.seat_on_disk(walk=seat.walk) is True
    assert seat.walks == [["abc"], ["xyz"]]
    seat.perm.write_text(json.dumps({"transcripts": ["abc"]}), encoding="utf-8")
    assert zero_switch.seat_on_disk(walk=seat.walk) is False    # a remembered file that is no longer listed is no seat


def test_no_listed_names_means_no_walk(seat):
    seat.perm.write_text(json.dumps({"transcripts": []}), encoding="utf-8")
    assert zero_switch.seat_on_disk(walk=seat.walk) is False and seat.walks == []


# ---------------------------------------------------------------- a restart is proof of death

@pytest.fixture
def no_process(monkeypatch):
    monkeypatch.setattr(alive, "archived", lambda kind, session: False)
    monkeypatch.setattr(alive, "registered", lambda kind, session, home=None: None)

    def boot(at):
        monkeypatch.setattr(alive.contain, "psutil", types.SimpleNamespace(boot_time=lambda: at))
    return boot


def test_no_recorded_process_and_a_restart_since_is_dead(no_process):
    no_process(NOW - 3600)
    dead, why = alive.proof(f"claude:old00001@{HERE}", {"session": "s", "last": NOW - 9 * 3600}, HERE)
    assert dead is True and "restarted" in why


def test_no_recorded_process_and_no_restart_stays_unknown(no_process):
    no_process(NOW - 20 * 3600)                              # the computer has been up since before the check-in
    dead, why = alive.proof(f"claude:old00001@{HERE}", {"session": "s", "last": NOW - 9 * 3600}, HERE)
    assert dead is None and "no process was recorded" in why


def test_a_check_in_during_the_start_of_the_computer_is_not_dead(no_process):
    no_process(NOW)
    rec = {"session": "s", "last": NOW - alive.START_SLACK_S + 1}
    assert alive.proof(f"claude:old00001@{HERE}", rec, HERE)[0] is None
    rec = {"session": "s", "last": NOW - alive.START_SLACK_S - 1}
    assert alive.proof(f"claude:old00001@{HERE}", rec, HERE)[0] is True


def test_a_record_with_no_last_check_in_is_unknown(no_process):
    no_process(NOW)
    assert alive.proof(f"claude:old00001@{HERE}", {"session": "s"}, HERE)[0] is None


def test_a_live_registered_process_wins_over_the_restart(no_process, monkeypatch):
    no_process(NOW - 3600)
    monkeypatch.setattr(alive, "registered", lambda kind, session, home=None: 4242)
    assert alive.proof(f"claude:old00001@{HERE}", {"session": "s", "last": NOW - 9 * 3600}, HERE)[0] is False


def test_another_computer_stays_unknown_whatever_this_one_did(no_process):
    no_process(NOW - 3600)
    assert alive.proof("claude:old00001@VAIO", {"session": "s", "last": NOW - 9 * 3600}, HERE)[0] is None


def test_an_unreadable_start_time_proves_nothing(monkeypatch):
    def broken():
        raise OSError("no uptime")
    monkeypatch.setattr(alive.contain, "psutil", types.SimpleNamespace(boot_time=broken))
    assert alive.restarted_since(NOW - 9 * 3600) is False


# ---------------------------------------------------------------- the unread ledger: retired rows leave

@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setattr(ul, "current_zero", lambda: f"claude:zzzz9999@{HERE}")
    monkeypatch.setattr(net, "machine", lambda: HERE)


def test_notes_of_a_station_from_before_the_restart_are_retired_and_dropped(ledger, no_process, monkeypatch):
    """The whole chain on the real proof: no pid in the record, lease lapsed, the computer restarted since."""
    no_process(NOW - 3600)
    old, live = f"claude:old00001@{HERE}", f"claude:live0001@{HERE}"
    ul.register("net", "M-1", old, "zero", "x", ts=NOW - 100 * 3600, now=NOW - 100 * 3600)
    ul.register("net", "M-2", live, "zero", "x", ts=NOW - 100 * 3600, now=NOW - 100 * 3600)
    lapsed = {"lease_until": NOW - 90 * 3600, "ttl": 1800, "session": "s"}
    monkeypatch.setattr(net, "load_stations", lambda: {"meta": {}, "stations": {
        old: dict(lapsed, last=NOW - 91 * 3600),
        live: dict(lapsed, last=NOW - 60)}})                # checked in after the restart: still unknown, stays
    rows = ul.sync(NOW, net_on=False, cable_on=False)
    assert [r["owner"] for r in rows] == [live]
    d = ul.load()
    assert set(d["notes"]) == {f"net|M-2|{live}"} and d["meta"]["retired_last"] == 1


def test_a_retired_row_is_kept_only_while_the_note_could_come_back():
    row = {"state": ul.RETIRED, "ts": NOW - ul.WINDOW_S + 5, "closed_at": NOW}
    assert ul._kept(row, NOW) is True
    assert ul._kept(dict(row, ts=NOW - ul.WINDOW_S - 5), NOW) is False


def test_an_acked_row_is_still_kept_its_two_days_and_an_open_row_for_ever():
    old = NOW - 100 * 24 * 3600
    assert ul._kept({"state": "acked", "ts": old, "closed_at": NOW - ul.KEEP_CLOSED_S + 5}, NOW) is True
    assert ul._kept({"state": "acked", "ts": old, "closed_at": NOW - ul.KEEP_CLOSED_S - 5}, NOW) is False
    assert ul._kept({"state": ul.OPEN, "ts": old}, NOW) is True


# ---------------------------------------------------------------- owner 2026-12-23: old notes do not stay

def test_a_note_unread_for_a_week_is_closed_and_dropped_whoever_owns_it(ledger, monkeypatch):
    monkeypatch.setattr(net, "load_stations", lambda: {"meta": {}, "stations": {}})
    away = "claude:away0001@another-computer"                # no proof can ever come for it: only its age speaks
    ul.register("net", "M-old", away, "zero", "x", ts=NOW - ul.STALE_S - 5, now=NOW - ul.STALE_S - 5)
    ul.register("net", "M-new", away, "zero", "x", ts=NOW - ul.STALE_S + 5, now=NOW - ul.STALE_S + 5)
    rows = ul.sync(NOW, net_on=False, cable_on=False)
    assert [r["id"] for r in rows] == ["M-new"]
    d = ul.load()
    assert set(d["notes"]) == {f"net|M-new|{away}"} and d["meta"]["expired_last"] == 1


def test_only_an_open_note_expires_and_the_row_says_why():
    d = {"notes": {"a": {"state": ul.OPEN, "ts": NOW - ul.STALE_S},
                   "b": {"state": "acked", "ts": NOW - 2 * ul.STALE_S, "closed_at": NOW - 5, "closed_by": "its owner"},
                   "c": {"state": ul.OPEN, "ts": NOW - ul.STALE_S + 1}}}
    assert ul._expire_old(d, NOW) == 1
    assert d["notes"]["a"] == {"state": ul.EXPIRED, "ts": NOW - ul.STALE_S, "closed_at": NOW, "closed_by": "unread for a week"}
    assert d["notes"]["b"]["closed_by"] == "its owner" and d["notes"]["c"]["state"] == ul.OPEN


def test_an_expired_row_leaves_the_ledger_at_once_and_a_week_is_a_week():
    assert ul._kept({"state": ul.EXPIRED, "ts": NOW - ul.STALE_S, "closed_at": NOW}, NOW) is False
    assert ul.STALE_S == 7 * 24 * 3600 > ul.owner_after_s()   # never before Zero and the owner were told


def test_the_clean_verb_says_how_many_old_notes_it_closed(ledger, monkeypatch):
    monkeypatch.setattr(net, "load_stations", lambda: {"meta": {}, "stations": {}})
    monkeypatch.setattr(ul, "_sync_net", lambda d, now: None)
    monkeypatch.setattr(ul, "_sync_cable", lambda d, now: None)
    t = time.time() - ul.STALE_S - 60
    ul.register("net", "M-old", "claude:away0001@another-computer", "zero", "x", ts=t, now=t)
    monkeypatch.setenv("FIELDKIT_LANG", "en")
    said = []
    assert ul.main(["clean"], out=said.append) == 0
    assert said == ["0 note(s) unread; closed in this pass: 1 unread for over 7 days, 0 of stations that are gone"]
    assert ul.load()["notes"] == {}


# ---------------------------------------------------------------- the server says how long it lived and why it ended

def stats_file(tmp_path, past):
    path = tmp_path / "stats.json"
    path.write_text(json.dumps({"calls": 1, "cpu_s": 0.5, "started": NOW, "past": past}), encoding="utf-8")
    return str(path)


def test_the_end_is_written_at_once_and_the_next_server_reads_it(tmp_path):
    path = str(tmp_path / "stats.json")
    first = server.Stats(now=lambda: NOW)
    first.add("fieldkit.autopilot.toolrouter", 0.5, 0.5)
    first.write(path=path)
    assert first.end("61 MB resident, over its 50 MB budget", path=path) is True      # inside the 30 s of the last write
    past = server.past_lives(path)
    assert past == [[1, "61 MB resident, over its 50 MB budget"]]
    second = server.Stats(now=lambda: NOW, past=past)
    second.end("idle", path=path)
    assert server.past_lives(path) == [[1, "61 MB resident, over its 50 MB budget"], [0, "idle"]]


def test_only_the_last_lives_are_remembered(tmp_path):
    path = stats_file(tmp_path, [[i, "x"] for i in range(40)])
    past = server.past_lives(path)
    assert len(past) == server.LIVES and past[-1] == [1, ""] and past[0][0] == 40 - server.LIVES + 1
    assert server.past_lives(str(tmp_path / "missing.json")) == []
    assert len(server.Stats(past=[[i, "x"] for i in range(40)]).past) == server.LIVES


OVER = "61 MB resident, over its 50 MB budget"


def test_servers_that_keep_ending_after_a_call_are_no_go(tmp_path):
    path = stats_file(tmp_path, [[1, OVER], [2, OVER], [1, OVER]])
    assert hookd_switch.short_lives(path) == (3, OVER)
    line = hookd_switch.lives_line(path)
    assert "NO-GO" in line and OVER in line and "cold start" in line
    found = hookd_switch.hog_findings(path)
    assert [f["severity"] for f in found] == ["warn"] and found[0]["check"] == "hookd" and "NO-GO" in found[0]["line"]


@pytest.mark.parametrize("past", [
    [[1, OVER], [1, OVER]],                                  # two servers are not a pattern yet
    [[1, OVER], [3, OVER], [1, OVER]],                       # one of the last three answered more than two calls
    [[1, OVER], [1, "idle"], [1, OVER]],                     # ended because nobody called: a quiet computer
    [[1, OVER], [1, ""], [1, OVER]],                         # no reason recorded (stopped from outside)
    [[1, OVER], [1, OVER], [1, OVER], [900, OVER]],          # the newest one lived
])
def test_a_server_that_stays_up_is_go(tmp_path, past):
    path = stats_file(tmp_path, past)
    assert hookd_switch.short_lives(path) == (0, "")
    assert "GO" in hookd_switch.lives_line(path) and "NO-GO" not in hookd_switch.lives_line(path)
    assert hookd_switch.hog_findings(path) == []


def test_no_figures_is_not_a_finding(tmp_path):
    assert hookd_switch.short_lives(str(tmp_path / "missing.json")) == (0, "")
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert hookd_switch.short_lives(str(tmp_path / "bad.json")) == (0, "")


def test_status_ends_with_3_when_no_server_stays_up(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_HOOKD_DIR", str(tmp_path))
    settings = tmp_path / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    stats_file(tmp_path, [[1, OVER], [1, OVER], [1, OVER]])
    assert hookd_switch.main(["--settings", str(settings), "status"]) == 3
    assert "hookd lives: NO-GO" in capsys.readouterr().out
    stats_file(tmp_path, [[1, OVER], [1, OVER], [700, "idle"]])
    assert hookd_switch.main(["--settings", str(settings), "status"]) == 0
    assert "hookd lives: GO" in capsys.readouterr().out


def test_the_hog_live_pass_asks_the_hook_server():
    import inspect

    import fieldkit.hog as hog
    assert "hookd_switch.hog_findings()" in inspect.getsource(hog)


def test_ctypes_is_never_dropped_and_imported_again():
    """Each new import of ctypes leaves its old type objects behind: the server grew 0.3 MB on every call."""
    import sys

    import ctypes                                            # noqa: F401 - the module under test
    sys.modules.pop("colorsys", None)                        # an earlier test of this worker may have loaded it
    base = {n for n in sys.modules if n.split(".")[0] != "ctypes"}
    import colorsys                                          # noqa: F401 - a plain stranger: still dropped
    try:
        server.drop_strangers(base)
        assert "ctypes" in sys.modules and "colorsys" not in sys.modules
    finally:
        sys.modules.setdefault("ctypes", ctypes)


def run_server_once(monkeypatch, tmp_path, mb):
    """The real main loop for one (broken) call, inside this process: nothing is dropped or imported again."""
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    monkeypatch.setenv("FIELDKIT_HOOKD_DIR", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_HOOKD_PORT", str(port))
    monkeypatch.setattr(server, "preload", lambda names: None)
    monkeypatch.setattr(server, "drop", lambda: [])
    monkeypatch.setattr(server, "drop_strangers", lambda baseline: None)
    monkeypatch.setattr(server, "resident_mb", lambda: mb.pop(0) if len(mb) > 1 else mb[0])
    monkeypatch.setattr("sys.meta_path", list(sys.meta_path))      # the server puts its own finder in front
    from fieldkit.core import nowindow
    monkeypatch.setattr(nowindow, "prepare", lambda: None)
    here = os.getcwd()
    done = []
    t = threading.Thread(target=lambda: done.append(server.main()), daemon=True)
    t.start()
    calls = 0
    end = time.monotonic() + 300                         # the WAITER's limit on a loaded machine; the sign is `done`
    while not done and time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=30):
                calls += 1                                   # a caller that hangs up: the server counts it and goes on
        except OSError:
            pass
        t.join(0.05)
    os.chdir(here)
    assert done == [0]
    return json.loads((tmp_path / "stats.json").read_text(encoding="utf-8"))


def test_a_server_over_its_budget_ends_and_leaves_the_reason(tmp_path, monkeypatch):
    d = run_server_once(monkeypatch, tmp_path, [91.2])
    assert d["calls"] == 1 and d["ended"] == f"91 MB resident, over its {server.CEILING_MB} MB budget" and d["past"] == []
    d = run_server_once(monkeypatch, tmp_path, [91.2])
    assert d["past"] == [[1, f"91 MB resident, over its {server.CEILING_MB} MB budget"]]


def test_a_server_under_its_budget_goes_on_answering(tmp_path, monkeypatch):
    d = run_server_once(monkeypatch, tmp_path, [20, server.CEILING_MB - 1, server.CEILING_MB, server.CEILING_MB + 1])
    assert d["calls"] == 3 and d["by_module"]["?"]["grew_mb"] == server.CEILING_MB + 1 - 20 and d["ended"].startswith(f"{server.CEILING_MB + 1} MB")


def test_a_module_one_call_needed_is_not_loaded_again_after_every_call():
    """2026-12-24: the modules of the prompt hook were imported again after every later tool call: 100 ms each time."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import sys\nfrom fieldkit.hookd import server as S\nmods = ['fieldkit.autopilot.toolrouter']\nS.preload(mods)\n"
            "base = set(sys.modules)\nimport fieldkit.zero.net\nS.tidy(base, mods)\n"
            "print('fieldkit.zero.net' in sys.modules, 'fieldkit.autopilot.toolrouter' in sys.modules)\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
    assert r.stdout.split() == ["False", "True"], (r.stdout, r.stderr[-500:])


def test_a_live_look_of_the_hog_asks_the_hook_server(monkeypatch):
    from fieldkit import hog, scratch
    from fieldkit.hog import leaks, probe, registry, rules
    from fieldkit.lifecycle import sweep
    from fieldkit.peers import ear_wake
    monkeypatch.setattr(probe, "gather", lambda *a, **k: {"t": NOW, "alive": set()})
    monkeypatch.setattr(registry, "mark", lambda name, value: value)
    monkeypatch.setattr(registry, "loops", lambda: [])
    for mod, name in ((scratch, "hog_findings"), (sweep, "hog_findings"), (ear_wake, "hog_findings")):
        monkeypatch.setattr(mod, name, lambda *a, **k: [])
    monkeypatch.setattr(leaks, "sweep", lambda **k: {"findings": []})
    monkeypatch.setattr(ear_wake, "scan", lambda *a, **k: (None, []))
    monkeypatch.setattr(rules, "evaluate", lambda *a, **k: [])
    monkeypatch.setattr(hog, "_helpers_told", lambda: [])        # G19.135: the helper look is one more look, not this one
    monkeypatch.setattr(rules, "worst", lambda found: "")
    monkeypatch.setattr(rules, "summary", lambda found: "")
    monkeypatch.setattr(hog, "_hook_server_lives", lambda: [{"rule": "hook-server"}])
    assert hog.check({}, hist=[], reg=[])[1] == [{"rule": "hook-server"}]
