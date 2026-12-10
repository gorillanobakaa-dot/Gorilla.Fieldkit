"""No test runs with a terminal on stdin (tests/conftest.py _stdin_is_no_terminal): an owner prompt refuses at once
instead of waiting for a typed yes until the shard's deadline (Windows shard 11, 2026-12-10)."""
import sys

from fieldkit.mandate import mandate


def test_stdin_is_never_a_terminal_in_a_test():
    assert not sys.stdin.isatty()


def test_an_owner_prompt_refuses_instead_of_waiting():
    assert mandate._typed_yes("Type yes: ") is False


def test_a_test_can_still_type_its_own_yes(monkeypatch):
    """The check can fail: with a terminal and a typed yes, the prompt says yes."""
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    assert mandate._typed_yes("Type yes: ", isatty=True) is True


def test_getpass_never_reads_the_console_in_a_test():
    """getpass reads the console itself (Windows msvcrt.getwch, Linux /dev/tty): the guard fails the test at once."""
    import getpass

    import pytest
    from _pytest.outcomes import Failed
    with pytest.raises(Failed, match="REAL terminal prompt"):
        getpass.getpass("Owner key passphrase: ")


def test_msvcrt_readers_are_refused_where_they_exist():
    import pytest
    from _pytest.outcomes import Failed
    try:
        import msvcrt
    except ImportError:
        pytest.skip("msvcrt exists only on Windows")
    for fn in ("getch", "getwch"):
        with pytest.raises(Failed, match="REAL terminal prompt"):
            getattr(msvcrt, fn)()


def test_a_test_can_still_supply_its_own_passphrase(monkeypatch):
    import getpass
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "pw")
    assert getpass.getpass("x") == "pw"
