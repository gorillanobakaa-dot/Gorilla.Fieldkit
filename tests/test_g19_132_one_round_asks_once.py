"""G19.132: a part of one round asks a question once. These tests count the programs started with a fake runner."""
import types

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
