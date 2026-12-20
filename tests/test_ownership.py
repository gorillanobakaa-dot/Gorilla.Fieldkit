import os
import subprocess
import sys

import pytest

from fieldkit.desk import ownership


@pytest.mark.parametrize("value", ["C:\\", "C:relative", r"\\server\share\file",
                                   r"C:\name:stream", r"C:\x\..\file", r"C:\COM1.txt", r"C:\*.txt"])
def test_refuses_nonliteral_or_broad_targets(value):
    with pytest.raises(ValueError):
        ownership.target_path(value)


def test_accepts_spaces_and_shell_metacharacters_as_literal_path():
    path = r"C:\a space & (a) %b% !c!\t.txt"
    assert str(ownership.target_path(path)) == path


def _person_at_the_screen(monkeypatch):
    """G13.5: take/take-drive first ask the helper route; these tests are about the person path (UAC prompt)."""
    from fieldkit.desk import ownership_helper
    monkeypatch.setattr(ownership_helper, "interactive", lambda: True)
    monkeypatch.setattr(ownership_helper, "helper_installed", lambda: False)


@pytest.mark.parametrize("action", ["take", "take-drive"])
def test_cancellation_has_a_distinct_result(monkeypatch, capsys, action):
    class Cancelled(OSError):
        winerror = 1223

    def cancel(*args, **kwargs):
        raise Cancelled()

    monkeypatch.setattr(ownership.sys, "platform", "win32")
    _person_at_the_screen(monkeypatch)
    monkeypatch.setattr(ownership, "take", cancel)
    assert ownership.main([action, "C:/one" if action == "take" else "C:/"]) == 2
    assert "Take Ownership cancelled." in capsys.readouterr().err


def test_cancelled_drive_confirmation_never_requests_elevation(monkeypatch):
    def unexpected_take(*args, **kwargs):
        pytest.fail("cancelling the drive confirmation should prevent the ownership operation")

    monkeypatch.setattr(ownership.sys, "platform", "win32")
    _person_at_the_screen(monkeypatch)
    monkeypatch.setattr(ownership, "_confirm_drive", lambda path, recover: False)
    monkeypatch.setattr(ownership, "take", unexpected_take)
    assert ownership.main(["take-drive", "--explorer", "D:/"]) == 2


def test_drive_root_runs_only_through_the_recursive_action():
    path = ownership.target_path("D:/", drive=True)
    assert str(path) == "D:\\"
    assert ownership._takeown_args(path, drive=True) == ["/f", str(path), "/r", "/skipsl", "/d", "N"]
    assert ownership._takeown_args(path, drive=True, recover_inaccessible=True)[-1] == "Y"
    assert ownership._takeown_args(path / "one.txt") == ["/f", str(path / "one.txt")]
    for invalid in ("D:", "D:/folder", "//server/share"):
        with pytest.raises(ValueError):
            ownership.target_path(invalid, drive=True)


def test_cli_dispatches_whole_drive_with_explicit_permission_recovery(monkeypatch):
    calls = []
    monkeypatch.setattr(ownership.sys, "platform", "win32")
    _person_at_the_screen(monkeypatch)
    monkeypatch.setattr(ownership, "take", lambda *args, **kw: calls.append((args, kw)) or "verified")
    assert ownership.main(["take-drive", "D:/"]) == 0
    assert ownership.main(["take-drive", "D:/", "--recover-inaccessible"]) == 0
    assert calls == [
        (("D:/",), {"drive": True, "recover_inaccessible": False}),
        (("D:/",), {"drive": True, "recover_inaccessible": True}),
    ]


@pytest.mark.skipif(sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true",
                    reason="needs the elevated Windows runner: on a desktop this would open a UAC prompt")
def test_a_file_owned_by_another_account_is_taken_over(tmp_path):
    """P46 different-owner check, live: SYSTEM owns the file, the real take() moves it and keeps the ACL."""
    target = tmp_path / "other owner.txt"
    target.write_text("x", encoding="utf-8")
    subprocess.run(["icacls", str(target), "/setowner", "*S-1-5-18"], check=True, capture_output=True)
    descriptor = ownership._native()[3]
    lock = ownership._native()[2]

    def owner():
        from contextlib import ExitStack
        with ExitStack() as stack:
            return descriptor(lock(target, stack, selected=True))[0]

    assert owner() == "S-1-5-18"
    assert "is now yours" in ownership.take(str(target))
    assert owner() != "S-1-5-18"


def test_messages_are_plain_and_say_nothing_was_lost():
    for text in (ownership.CANCELLED, ownership._plain_failure(OSError("x"))):
        assert "Nothing was lost" in text
        assert "ACL" not in text and "Discretionary" not in text


def test_explorer_verbs_use_the_windowless_python(tmp_path, monkeypatch):
    (tmp_path / "python.exe").write_text("")
    (tmp_path / "pythonw.exe").write_text("")
    monkeypatch.setattr(ownership.sys, "executable", str(tmp_path / "python.exe"))
    assert ownership._windowless_python().endswith("pythonw.exe")
    (tmp_path / "pythonw.exe").unlink()
    assert ownership._windowless_python().endswith("python.exe")
