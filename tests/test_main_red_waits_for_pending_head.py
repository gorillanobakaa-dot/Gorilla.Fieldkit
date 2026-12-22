"""G18.47: no fix job for a red whose newer head of main is still running (2026-12-22: a job started 21 minutes after the fix merged)."""
from fieldkit.method import mainred


def test_a_newer_pending_head_holds_the_fix_job():
    red = {"state": "red", "last_green": "a" * 40, "first_red": "b" * 40, "pending": True, "newer_head": True}
    assert mainred.due(red, {}, 0, 24) == ""
    assert mainred.due(dict(red, pending=False), {}, 0, 24)      # the newer run finished: judge again


def test_the_reader_marks_a_newer_head_while_its_run_is_pending():
    class GH:
        slug = "o/r"

        def _json(self, *a):
            if a[0] == "run":
                return [{"status": "in_progress", "conclusion": "", "headSha": "ccc", "event": "push"},
                        {"status": "completed", "conclusion": "failure", "headSha": "bbb", "event": "push"},
                        {"status": "completed", "conclusion": "success", "headSha": "aaa", "event": "push"}]
            if a[1].endswith("compare/bbb...main"):
                return {"commits": [{"sha": "ccc", "commit": {"message": "Merge pull request #9 from o/feat/x"}}]}
            return {}
    r = mainred.read(GH())
    assert r["pending"] and r["newer_head"] is True and mainred.due(r, {}, 0, 24) == ""
