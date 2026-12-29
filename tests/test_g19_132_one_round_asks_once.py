"""G19.132: a part of one round asks a question once. These tests count the programs started with a fake runner."""
import types

from fieldkit.analytics import ghclient
from fieldkit.zero import schedule


def _timer_row(name, code):
    return f'"PC","\\{name}","N/A","Ready","Interactive only","1/1/2026 1:00:00 AM","{code}","N/A"\n'


def test_the_timer_check_starts_one_program_for_twenty_two_timers():
    names = [f"Fieldkit timer {i}" for i in range(22)]
    seen = []

    def run(args, **kw):
        seen.append(args)
        return types.SimpleNamespace(stdout="".join(_timer_row(n, "1" if i == 3 else "0") for i, n in enumerate([*names, "OneOther"])),
                                     returncode=0)
    found = schedule.failing("win32", run)
    assert len(names) == 22 and found == [("Fieldkit timer 3", "1")], found   # OneOther is not ours
    assert len(seen) == 2, seen          # one table of every timer, then the XML of the one failed timer
    assert sum(1 for a in seen if "/V" in a) == 1


def test_the_login_is_read_once_by_many_clients_outside_a_round(monkeypatch):
    for name in ("GH_ANALYTICS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ghclient, "_PROCESS_TOKEN", ["", 0.0])
    started = []

    def run(args, **kw):
        started.append(args)
        return types.SimpleNamespace(returncode=0, stdout="tok-123\n", stderr="")
    from fieldkit import proc
    monkeypatch.setattr(proc, "run", run)
    from fieldkit.lifecycle import slotfill
    assert slotfill.round_kept(("gh-login",)) is None, "the case: no round is open"
    got = {ghclient._token() for _ in range(30)}
    assert got == {"tok-123"}
    assert len(started) == 1, len(started)


def test_a_failed_login_read_is_never_kept(monkeypatch):
    for name in ("GH_ANALYTICS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ghclient, "_PROCESS_TOKEN", ["", 0.0])
    started = []

    def run(args, **kw):
        started.append(args)
        return types.SimpleNamespace(returncode=1, stdout="", stderr="not logged in")
    from fieldkit import proc
    monkeypatch.setattr(proc, "run", run)
    assert ghclient._token() == "" and ghclient._token() == ""
    assert len(started) == 2, "an empty answer is asked again"
