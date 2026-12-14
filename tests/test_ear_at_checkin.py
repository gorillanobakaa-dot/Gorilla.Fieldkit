"""G14.27: every check-in says whether this station's ear runs and gives the exact background line when it does not."""
from fieldkit.zero import net


def test_deaf_station_gets_the_start_line():
    r = net.ear_at_checkin("gemini:x@L15", state=lambda me: {"state": "never"},
                           line=lambda me: f"fk peers link relay listen --as {me} --since 0 --follow")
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
    assert '"ear": ear_at_checkin(me, off)' in src and "EAR NOT RUNNING (" in src
