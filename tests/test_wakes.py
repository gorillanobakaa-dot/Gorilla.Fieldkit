"""Every wake kind the keeper sends to Zero is named in fieldkit/lifecycle/wakes.yaml (row G19.233)."""
import re
from pathlib import Path

from fieldkit.core.settings import load_yaml

LIFE = Path(__file__).resolve().parent.parent / "fieldkit" / "lifecycle"
KEY = re.compile(r"""\[?"wake"\]\.(?:append|insert)\((?:0,\s*)?\{"key":\s*f?"([a-z_-]+)""")


def _sent():
    kinds = set()
    for name in ("keeper.py", "aarwake.py"):
        kinds |= set(KEY.findall((LIFE / name).read_text(encoding="utf-8")))
    return kinds


def test_every_wake_kind_is_in_the_file():
    listed = (load_yaml((LIFE / "wakes.yaml").read_text(encoding="utf-8")) or {}).get("kinds") or {}
    sent = _sent()
    assert len(sent) >= 10, f"the scan found too few wake kinds: {sorted(sent)}"
    assert not sent - set(listed), f"wake kind not in wakes.yaml: {sorted(sent - set(listed))}"
    for k, v in listed.items():
        assert v.get("ends_by") in ("program", "job", "person"), k


def test_wake_note_is_four_lines_most_urgent_first():
    from fieldkit.lifecycle.keeper import _wake_note
    new = [{"key": f"stale:{i}", "state": "STALE", "line": f"old {i}"} for i in range(6)]
    new.append({"key": "red-unproven:1:x", "state": "RED", "line": "red one"})
    note = _wake_note(new)
    assert note.startswith("WAKE (keeper): red one | old 0")
    assert note.count(" | ") == 4 and "+3 more" in note


def test_g19_523_batchred_sends_no_wake_when_a_repair_job_takes_the_red_pr():
    from fieldkit.lifecycle.keeper import _red_fix_takes

    class P:
        def parked(self, b):
            return b == "fix/parked"

    ok = {"headRefName": "fix/a"}
    assert _red_fix_takes(P(), ok)
    assert not _red_fix_takes(P(), {"headRefName": "fix/parked"})
    assert not _red_fix_takes(P(), {"headRefName": "other/x"})
    assert not _red_fix_takes(P(), dict(ok, isDraft=True))
