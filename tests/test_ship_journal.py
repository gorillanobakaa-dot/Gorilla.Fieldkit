"""G15.42: record before send; after a crash GitHub is read first and nothing is sent twice."""
import json

import pytest

from fieldkit.method import shipjournal as sj


def test_begin_is_on_disk_before_send(tmp_path):
    p = tmp_path / "j.jsonl"
    seen = []

    def send():
        seen.append(p.read_text(encoding="utf-8"))
        return (True, "url", "")
    how, _ = sj.guarded(p, "pr-send", "k", lambda: "", send)
    assert how == "sent" and '"phase": "begin"' in seen[0]
    assert json.loads(p.read_text().splitlines()[-1])["phase"] == "done"


def test_crash_then_rerun_adopts_and_never_sends_twice(tmp_path):
    p = tmp_path / "j.jsonl"
    sent = []

    def boom():
        sent.append(1)
        raise TimeoutError("gh timed out")
    with pytest.raises(TimeoutError):
        sj.guarded(p, "release-send", "r@v1", lambda: "", boom)
    assert sj.pending(p, "release-send", "r@v1")
    how, found = sj.guarded(p, "release-send", "r@v1", lambda: "https://x/r/v1", lambda: sent.append(2))
    assert how == "adopted" and found.endswith("v1") and sent == [1]
    assert not sj.pending(p, "release-send", "r@v1")


def test_crash_and_nothing_on_github_sends_again(tmp_path):
    p = tmp_path / "j.jsonl"
    with pytest.raises(OSError):
        sj.guarded(p, "tag-send", "v1", lambda: False, lambda: (_ for _ in ()).throw(OSError("x")))
    how, _ = sj.guarded(p, "tag-send", "v1", lambda: False, lambda: (True, "", ""))
    assert how == "sent"


def test_refused_send_is_not_pending(tmp_path):
    p = tmp_path / "j.jsonl"
    sj.guarded(p, "pr-send", "k", lambda: "", lambda: (False, "", "refused"))
    assert not sj.pending(p, "pr-send", "k")
