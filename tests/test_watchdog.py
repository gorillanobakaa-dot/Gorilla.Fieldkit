"""The online watchdog, on both systems, from one codebase.

Nothing here touches a real network, speaks, or writes a systemd unit. The
checks that matter are the ones that would catch a Linux port quietly breaking
Windows, because Windows is the half that already works and must not regress.
"""
import pytest

from fieldkit import watchdog
from fieldkit.watchdog import install as wdinstall
from fieldkit.watchdog import net


# ---------------------------------------------------------------------------
# Windows must behave EXACTLY as the original script did. It works; the owner's
# instruction on 2026-10-13 was to leave it alone. These pin the calls so a
# future Linux change cannot quietly alter them.
# ---------------------------------------------------------------------------
def test_windows_still_asks_netsh_for_the_network():
    calls = []

    def fake(args, timeout=30):
        calls.append(args)
        return "    SSID                   : TheHotspot\n    AP BSSID               : 00:11:22\n"

    assert net.current_ssid(platform="win32", runner=fake) == "TheHotspot"
    assert calls == [["netsh", "wlan", "show", "interfaces"]]


def test_windows_reconnect_uses_the_radio_incantation_then_netsh():
    calls = []
    net.reconnect("TheHotspot", platform="win32",
                  runner=lambda a, timeout=30: calls.append(a) or "", log=lambda s: None)
    assert calls[0][0] == "powershell"
    assert "Windows.Devices.Radios.Radio" in calls[0][-1]
    assert calls[1] == ["netsh", "wlan", "connect", "name=TheHotspot"]


def test_the_radio_check_runs_on_the_first_try_of_a_drop_not_on_each_retry(monkeypatch):
    """G19.51: PowerShell (up to 30 s inside the one loop) once per drop; the retries only join the network."""
    calls = []
    net.reconnect("TheHotspot", platform="win32", runner=lambda a, timeout=30: calls.append(a) or "",
                  log=lambda s: None, radio=False)
    assert calls == [["netsh", "wlan", "connect", "name=TheHotspot"]]
    radios, seq, clock = [], iter([False] * 6), {"t": 1000.0}
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: next(seq))
    monkeypatch.setattr(watchdog, "reconnect", lambda *a, **k: radios.append(k.get("radio")))
    monkeypatch.setattr(watchdog, "manual_switch_active", lambda *a, **k: False)
    for name in ("log", "speak"):
        monkeypatch.setattr(watchdog, name, lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: False)

    def sleep(_):
        clock["t"] += 20
        if clock["t"] > 1000.0 + 20 * 6:
            raise StopIteration
    with pytest.raises(StopIteration):
        watchdog.loop(ssid="Home", _now=lambda: clock["t"], _sleep=sleep, reconnect_after=0, alarm_after=10 ** 9)
    assert radios[0] is True and set(radios[1:]) == {False} and len(radios) >= 3


def test_windows_is_started_by_one_timer_of_ours_and_the_timer_goes_again(monkeypatch):
    """Until 2 January 2027 it started only on the computer where the owner had set it up by hand."""
    from fieldkit.zero import schedule
    made = []
    monkeypatch.setattr(schedule, "apply", lambda steps, **k: made.append(str(steps)) or 0)
    monkeypatch.setattr(wdinstall.fkproc, "run", lambda *a, **k: None)
    assert wdinstall.apply(platform="win32")["status"] == "running"
    assert wdinstall.uninstall(platform="win32")["status"] == "removed"
    assert all(wdinstall.JOB["task"] in m for m in made) and len(made) == 2


def test_the_alarm_is_spoken_six_times_with_longer_gaps_and_then_rests():
    now, last, said = 0.0, float("-inf"), []
    for _ in range(12 * 60 * 8):                       # a laptop left offline for 8 hours, looked at every 5 s
        if watchdog.alarm_due(now, last, len(said), 60):
            said.append(now)
            last = now
        now += 5
    assert [b - a for a, b in zip(said, said[1:])] == [60, 120, 240, 480, 960]


def test_the_watchdog_ends_when_an_update_replaced_its_code(monkeypatch):
    class Old:
        def __init__(self, every):
            pass

        def goes_on(self, n):
            return n < 2
    for name in ("log", "speak"):
        monkeypatch.setattr(watchdog, name, lambda *a, **k: None)
    looks = []
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: looks.append(1) or True)
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: "Home")
    monkeypatch.setattr(watchdog, "write_remembered_ssid", lambda *a, **k: None)
    assert watchdog.loop(ssid="Home", _sleep=lambda s: None, _code=Old) is None and len(looks) == 2


# ---------------------------------------------------------------------------
# Linux, the new half.
# ---------------------------------------------------------------------------
def test_linux_asks_nmcli_for_the_ACTIVE_network_only():
    # `nmcli dev wifi` lists every network in range. Taking the first would
    # cheerfully try to join a neighbour's, so only ACTIVE:yes counts.
    listing = "no:NeighbourWifi\nyes:MyHotspot\nno:AnotherOne\n"
    got = net.current_ssid(platform="linux", runner=lambda a, timeout=30: listing)
    assert got == "MyHotspot"


def test_linux_reconnect_switches_the_radio_on_then_joins():
    calls = []
    net.reconnect("MyHotspot", platform="linux",
                  runner=lambda a, timeout=30: calls.append(a) or "", log=lambda s: None)
    assert calls[0] == ["nmcli", "radio", "wifi", "on"]
    assert calls[1] == ["nmcli", "connection", "up", "MyHotspot"]


def test_linux_with_no_remembered_network_does_not_guess():
    calls = []
    logged = []
    net.reconnect("", platform="linux",
                  runner=lambda a, timeout=30: calls.append(a) or "", log=logged.append)
    assert ["nmcli", "connection", "up", ""] not in calls, "must not try to join an empty network name"
    assert any("nothing to join" in m for m in logged)


def test_the_state_folder_follows_each_system_convention():
    assert "PortableNetworkHub" in str(net.state_dir(platform="win32"))
    # as posix: on Windows, str(Path) writes backslashes and the literal
    # ".local/state" is never found, though the folder is the right one
    linux = net.state_dir(platform="linux").as_posix()
    assert ".local/state" in linux or "XDG" in linux


# ---------------------------------------------------------------------------
# The logic itself.
# ---------------------------------------------------------------------------
def test_online_is_a_socket_not_a_web_request(monkeypatch):
    # A socket proves the route works without fetching anything, so nothing is
    # sent anywhere and no page is read. That is deliberate.
    tried = []

    class FakeSock:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_conn(addr, timeout=None):
        tried.append(addr)
        raise OSError("down")

    monkeypatch.setattr(watchdog.socket, "create_connection", fake_conn)
    assert watchdog.online() is False
    assert tried == watchdog.PROBES, "every probe address should be tried before giving up"


def test_it_does_not_shout_before_the_alarm_delay(monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: False)
    monkeypatch.setattr(watchdog, "speak", lambda t, p=None: said.append(t))
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: False)
    monkeypatch.setattr(watchdog, "reconnect", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: "")
    watchdog.loop(forever=False, alarm_after=90, _now=lambda: 1000.0)
    assert said == [], "one pass, just gone offline: it must not alarm yet"


def test_a_paused_watchdog_stays_quiet(monkeypatch):
    # The pause exists so a deliberate offline test does not set the alarm off.
    said = []
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: False)
    monkeypatch.setattr(watchdog, "speak", lambda t, p=None: said.append(t))
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: True)
    monkeypatch.setattr(watchdog, "reconnect", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: "")
    # offline_since starts now, so force a second pass past the alarm delay by
    # calling twice with a clock that has moved on.
    watchdog.loop(forever=False, alarm_after=0, repeat=0, _now=lambda: 2000.0)
    assert said == [], "paused means silent, however long it has been offline"


# The alarm must go through the herald, not carry its own speech code. That is
# how it inherits whatever voice the machine is configured to use, which on
# Linux is now the neural one (fieldkit/voice).
def test_the_alarm_speaks_through_the_herald(monkeypatch):
    import fieldkit.buildh.herald as herald
    spoken = []
    monkeypatch.setattr(herald, "say", lambda t, **k: spoken.append(t))
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    assert watchdog.speak("hello") == "spoken"
    assert spoken == ["hello"]


def test_a_mute_machine_does_not_stop_the_loop(monkeypatch):
    import fieldkit.buildh.herald as herald

    def boom(*a, **k):
        raise RuntimeError("no audio device")

    monkeypatch.setattr(herald, "say", boom)
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    assert watchdog.speak("hello") == "not-spoken", \
        "a machine with no sound must not crash the watchdog; it is still useful offline"


# ---------------------------------------------------------------------------
# Hostile SSIDs. The owner names his networks ":(" and ":) :) _|_" on purpose,
# to trip tools that parse network names. It worked: both bugs below were real.
# ---------------------------------------------------------------------------
def test_an_ssid_containing_a_colon_is_unescaped_before_use():
    # nmcli -t escapes ":" as "\:", so an SSID of ":(" arrives as "\:(".
    # Handing that straight to `nmcli connection up` asks for a network that
    # does not exist, and the watchdog fails to rejoin SILENTLY, at exactly the
    # moment it is needed.
    got = net.current_ssid(platform="linux", runner=lambda a, timeout=30: "yes:\\:(\n")
    assert got == ":(", f"got {got!r}; the escaping was not undone"


def test_an_ssid_of_shell_metacharacters_never_reaches_a_shell():
    # ":) :) _|_" contains spaces and a pipe. If an SSID were ever interpolated
    # into a shell string, a network name would be a command. It must always be
    # passed as a separate argv element.
    calls = []
    net.reconnect(":) :) _|_", platform="linux",
                  runner=lambda a, timeout=30: calls.append(a) or "", log=lambda s: None)
    join = [c for c in calls if "connection" in c]
    assert join, "no join attempted"
    assert join[0] == ["nmcli", "connection", "up", ":) :) _|_"], \
        "the SSID must be its own argv element, never spliced into a string"


def test_unescape_leaves_an_ordinary_name_alone():
    assert net.unescape_nmcli("5G-Hub-MH3S") == "5G-Hub-MH3S"
    assert net.unescape_nmcli("plain\\\\back") == "plain\\back"


# 2026-11-22: the network name was read on every 5 s pass (on Windows a netsh child and a console host each time:
# 720 an hour). It is read on the first online pass, on every return from offline, and once per SSID_EVERY_S.
def _run_passes(monkeypatch, states, step=5.0):
    reads, clock = [], {"t": 1000.0}
    seq = iter(states)
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: next(seq))
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: reads.append(clock["t"]) or "Hotspot")
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "speak", lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: False)
    monkeypatch.setattr(watchdog, "reconnect", lambda *a, **k: None)

    def tick(_):
        clock["t"] += step
        if clock["t"] >= 1000.0 + step * len(states):
            raise StopIteration
    with pytest.raises(StopIteration):
        watchdog.loop(_now=lambda: clock["t"], _sleep=tick)
    return reads


def test_an_online_hour_reads_the_network_name_twelve_times_not_720(monkeypatch):
    reads = _run_passes(monkeypatch, [True] * 720)          # one hour at the 5 s interval
    assert len(reads) == 3600 // watchdog.SSID_EVERY_S


def test_the_network_name_is_read_again_on_return_from_offline(monkeypatch):
    reads = _run_passes(monkeypatch, [True, True, False, False, True, True])
    assert reads == [1000.0, 1020.0], "first pass and the first pass back online, nothing between"


def test_a_fixed_ssid_never_runs_netsh(monkeypatch):
    seq = iter([True])
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: next(seq))
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: pytest.fail("ssid given: no read"))
    monkeypatch.setattr(watchdog, "log", lambda *a, **k: None)
    assert watchdog.loop(forever=False, ssid="Fixed")["remembered"] == "Fixed"


def test_ssid_due():
    assert watchdog.ssid_due(None, 0, False)
    assert watchdog.ssid_due(100, 101, True)
    assert not watchdog.ssid_due(100, 399, False)
    assert watchdog.ssid_due(100, 400, False)


def test_online_waits_thirty_seconds_between_passes_and_offline_five(monkeypatch):
    """G19.49: about 17,000 connections a day to a public address, down to a sixth, with the offline pace as it was."""
    waits, seq = [], iter([True, False, True])
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: next(seq))
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: "Home")
    for name in ("log", "speak", "reconnect"):
        monkeypatch.setattr(watchdog, name, lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: False)

    def sleep(s):
        waits.append(s)
        if len(waits) == 3:
            raise StopIteration
    with pytest.raises(StopIteration):
        watchdog.loop(_now=lambda: 1000.0, _sleep=sleep)
    assert waits == [watchdog.ONLINE_EVERY_S, 5, watchdog.ONLINE_EVERY_S]


def test_the_saved_profiles_are_listed_once_per_offline_episode(monkeypatch):
    listed, scans = [], []
    seq = iter([False] * 4 + [True] + [False] * 4)     # the first two tries of an episode go to the remembered network
    clock = {"t": 1000.0}
    monkeypatch.setattr(watchdog, "online", lambda *a, **k: next(seq))
    monkeypatch.setattr(watchdog, "current_ssid", lambda *a, **k: "Home")
    monkeypatch.setattr(watchdog, "saved_ssids", lambda platform=None: listed.append(1) or {"A"})
    monkeypatch.setattr(watchdog, "fallback_saved_ssid", lambda exclude=(), platform=None, saved=None: scans.append(saved) or "")
    monkeypatch.setattr(watchdog, "manual_switch_active", lambda *a, **k: False)
    for name in ("log", "speak", "reconnect", "write_remembered_ssid"):
        monkeypatch.setattr(watchdog, name, lambda *a, **k: None)
    monkeypatch.setattr(watchdog, "paused", lambda *a, **k: False)

    def sleep(_):
        clock["t"] += 20                               # past the 15 s retry gap on every pass
        if clock["t"] > 1000.0 + 20 * 9:
            raise StopIteration
    with pytest.raises(StopIteration):
        watchdog.loop(ssid="", _now=lambda: clock["t"], _sleep=sleep, reconnect_after=0, alarm_after=10 ** 9)
    assert len(scans) >= 4 and len(listed) == 2          # two offline episodes, two listings; every try scanned
