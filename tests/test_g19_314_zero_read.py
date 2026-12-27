"""G19.314: when who Zero is cannot be read, the clean slate offers no session at all.

Made-up folders and a stubbed plan only: nothing on the real computer is read or changed."""
import argparse

from fieldkit import proc as fkproc
from fieldkit.aiclean import cleaner as C
from fieldkit.aiclean import capture as CAP


def test_g19_314_a_failed_zero_read_offers_no_session(monkeypatch):
    def cannot_run(*a, **k):
        raise OSError("fieldkit is not runnable here")

    monkeypatch.setattr(fkproc, "run", cannot_run)
    keep = CAP.live_keep_ids(fieldkit="fieldkit")
    # the case is there: the read failed and the list says so
    assert getattr(keep, "unreadable", False) is True

    # one stubbed session the cleaner would otherwise offer
    monkeypatch.setattr(C, "plan_slate", lambda *a, **k: ([{"pid": 1, "path": "stub-session-path"}], []))
    a = argparse.Namespace(older_than=None, cache_only=True, keep_scratch=True, include_state=False,
                           include_memory=False, keep_session=None)
    items, held, kept = C.plan_capture({"providers": []}, a, set(), [], set(), (), keep_ids=keep)

    assert items == [] and held == []
    # the refused session is named in the kept list, so nothing is silently dropped
    assert any("stub-session-path" in str(why) for _pid, why in kept)


def test_g19_314_a_readable_keep_list_offers_the_session(monkeypatch):
    monkeypatch.setattr(C, "plan_slate", lambda *a, **k: ([{"pid": 1, "path": "stub-session-path"}], []))
    a = argparse.Namespace(older_than=None, cache_only=True, keep_scratch=True, include_state=False,
                           include_memory=False, keep_session=None)
    keep = CAP.live_keep_ids(fieldkit=None)
    assert getattr(keep, "unreadable", False) is False
    items, held, kept = C.plan_capture({"providers": []}, a, set(), [], set(), (), keep_ids=keep)
    assert [i["path"] for i in items] == ["stub-session-path"]
