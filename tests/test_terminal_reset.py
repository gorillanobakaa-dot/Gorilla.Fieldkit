"""G14.69 (I-71): stopping a TUI by PID leaves mouse/focus reporting on; the stop path writes the reset."""
import io

from fieldkit.core import liveness


class Tty(io.StringIO):
    def isatty(self):
        return True


def test_reset_terminal_switches_mouse_focus_modes_off():
    t = Tty()
    assert liveness.reset_terminal(t) is True
    for m in (1000, 1003, 1004, 1015):
        assert f"\x1b[?{m}l" in t.getvalue()


def test_reset_terminal_never_writes_to_a_pipe():
    p = io.StringIO()
    assert liveness.reset_terminal(p) is False
    assert p.getvalue() == ""
