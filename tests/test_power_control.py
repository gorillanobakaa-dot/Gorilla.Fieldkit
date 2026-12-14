"""G14.36: power control: fixed command table, dry run by default, magic packet, honest not-this-platform."""
from fieldkit.power import control


def test_every_action_has_a_linux_command():
    for a in control.ACTIONS:
        argv, _ = control.command(a, "linux")
        assert argv and argv[0] == "systemctl"


def test_windows_has_no_faked_hybrid_sleep():
    argv, why = control.command("hybrid-sleep", "win32")
    assert argv is None and why.startswith("not-this-platform")
    assert control.command("off", "win32")[0] == ["shutdown.exe", "/s", "/t", "0"]


def test_unknown_action_refused_and_alias():
    assert control.command("format-c", "linux")[0] is None
    assert control.normalize("poweroff") == "off"


def test_dry_run_runs_nothing():
    calls = []
    r = control.do("sleep", apply=False, platform="linux", run=lambda *a, **k: calls.append(a))
    assert r["ok"] and not r["applied"] and not calls


def test_apply_runs_the_table_command():
    seen = []

    class R:
        returncode = 0
    r = control.do("off", apply=True, platform="linux", run=lambda argv, **k: seen.append(argv) or R())
    assert r["applied"] and seen == [["systemctl", "poweroff"]]


def test_magic_packet_shape():
    p = control.magic_packet("aa:bb:cc:dd:ee:ff")
    assert len(p) == 102 and p[:6] == b"\xff" * 6 and p[6:12] == bytes.fromhex("aabbccddeeff")


def test_bad_mac_and_wake_send():
    assert not control.wake("nope")["ok"]
    sent = []
    r = control.wake("aa-bb-cc-dd-ee-ff", "10.77.0.255", send=lambda p, addr: sent.append(addr))
    assert r["ok"] and sent == [("10.77.0.255", 9)]
