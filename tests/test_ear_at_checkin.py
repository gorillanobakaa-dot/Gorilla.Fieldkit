"""G14.27: every check-in says whether this station's ear runs and gives the exact background line when it does not."""
from fieldkit.zero import net


def test_deaf_station_gets_the_start_line():
    r = net.ear_at_checkin("gemini:x@L15", state=lambda me: {"state": "never"},
                           line=lambda me: f"fk peers link relay listen --as {me} --since 0 --follow",
                           start=lambda me: None)
    assert r == {"state": "never", "start": "fk peers link relay listen --as gemini:x@L15 --since 0 --follow"}


def test_running_ear_or_sign_off_says_nothing():
    assert net.ear_at_checkin("a", state=lambda me: {"state": "running"}, line=lambda me: "x") is None
    assert net.ear_at_checkin("a", off=True, state=lambda me: {"state": "never"}, line=lambda me: "x") is None


def test_a_broken_reader_never_fails_the_checkin():
    def boom(me):
        raise OSError("no link home")
    assert net.ear_at_checkin("a", state=boom) is None


def test_checkin_result_and_cli_carry_the_ear():
    import inspect
    src = inspect.getsource(net)
    assert 'start=True if start_ear and os.environ.get("FIELDKIT_EAR_START") != "off" else None)' in src and "start_ear=True)" in src and "EAR NOT RUNNING (" in src


def test_deaf_station_gets_its_ear_started_in_the_background():
    started = []
    r = net.ear_at_checkin("claude:x@L15", state=lambda me: {"state": "stopped"}, line=lambda me: "L",
                           start=lambda me: started.append(me) or {"pid": 4242, "log": "/ears/x.log"})
    assert started == ["claude:x@L15"]
    assert r["state"] == "started" and r["pid"] == 4242 and r["log"] == "/ears/x.log" and r["start"] == "L"


def test_a_failed_start_still_gives_the_line():
    def boom(me):
        raise OSError("no python")
    r = net.ear_at_checkin("a", state=lambda me: {"state": "never"}, line=lambda me: "L", start=boom)
    assert r == {"state": "never", "start": "L"}


def test_start_ear_runs_a_bounded_hidden_follow_and_writes_a_log(tmp_path, monkeypatch):
    from fieldkit.peers import link, link_relay
    monkeypatch.setattr(link, "home", lambda: tmp_path)
    monkeypatch.setattr(net, "log_size", lambda: 7)
    seen = {}

    class P:
        pid = 2_000_000_001

    def spawn(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return P()
    monkeypatch.setattr("fieldkit.core.procs.record", lambda *a, **k: None)
    got = link_relay.start_ear("claude:x@L15", spawn=spawn)
    assert got["pid"] == 2_000_000_001 and got["log"].endswith(".log")
    cmd = seen["cmd"]
    assert cmd[cmd.index("--as") + 1] == "claude:x@L15" and cmd[cmd.index("--since") + 1] == "7"
    assert "--follow" in cmd and float(cmd[cmd.index("--seconds") + 1]) == link_relay.EAR_LIFE_S
    assert seen["kw"]["stdin"] is not None and seen["kw"]["stdout"] is not None


def test_library_checkin_never_spawns_without_the_cli_asking():
    r = net.ear_at_checkin("a", state=lambda me: {"state": "never"}, line=lambda me: "L")
    assert r == {"state": "never", "start": "L"}
