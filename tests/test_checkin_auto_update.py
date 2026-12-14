"""G14.45 / I-45: a hand check-in (agents with no Claude Code room hook) starts the background Fieldkit update."""
import inspect

from fieldkit.zero import net


def test_checkin_starts_the_update():
    calls = []
    assert net._auto_update(start=lambda: calls.append(1) or True) is True
    assert calls == [1]


def test_update_failure_never_breaks_checkin():
    def boom():
        raise OSError("no python")
    assert net._auto_update(start=boom) is False


def test_cli_checkin_calls_the_update_unless_signing_off():
    src = inspect.getsource(net.main)
    block = src[src.index('if verb == "checkin":'):]
    block = block[:block.index("lines = [")]
    assert "_auto_update()" in block and "if not a.off" in block
