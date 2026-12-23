"""G17.63: the cable listener's timer failed with code 1 every 5 minutes when the cable address was not on this computer."""
import errno

from fieldkit.peers import link


def test_an_absent_cable_address_is_known():
    assert link.address_absent(OSError(errno.EADDRNOTAVAIL, "x"))
    win = OSError(10049, "The requested address is not valid in its context")
    win.winerror = 10049
    assert link.address_absent(win)
    assert not link.address_absent(OSError(errno.EADDRINUSE, "taken"))
    assert not link.address_absent(PermissionError(13, "no"))


def test_serve_with_no_cable_address_exits_3_not_1(monkeypatch, capsys):
    def no_address(*a, **k):
        raise OSError(errno.EADDRNOTAVAIL, "address not available")
    monkeypatch.setattr(link, "serve", no_address)
    monkeypatch.setattr(link, "_log", lambda *a, **k: None)
    monkeypatch.setattr(link, "_rescue_door", lambda *a, **k: None)
    assert link.main(["serve", "--seconds", "1"]) == 3
    assert "nothing to listen on" in capsys.readouterr().out
