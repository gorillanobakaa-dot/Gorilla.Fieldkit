"""G17.57: a job, a reviewer or a person gets a whole text, or a marked cut, never a silent half; and no work is done twice."""
import json
import os
import subprocess
import time

from fieldkit.lifecycle import (autoaccept, batchrows, brieflint, desktop, friction, modelauth, nested, nextorder,
                                ownerproof, prwake, roles, sessionmode, sitrepgate, worktrees)
from fieldkit.method import batchwatch
from fieldkit.thermal import watch


def test_a_batch_header_after_a_long_preamble_is_still_read():
    brief = "x" * 9000 + "\n# Rows G1.1, G1.2 of the master plan\n"
    assert batchrows.ids(brief) == ["G1.1", "G1.2"]


def test_roles_ends_keeps_the_start_and_the_end():
    t = "A" * 50 + "M" * 5000 + "Z" * 50
    s = roles.ends(t, 50, 50)
    assert s.startswith("A" * 50) and s.endswith("Z" * 50) and "characters left out" in s
    assert roles.ends("short") == "short"


def test_an_order_is_stored_whole(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path))
    text = "do this. " * 300 + "THE LAST WORD"                 # 2,700+ characters, over the old 1,200
    assert nextorder.add_order("st", "k", text)
    assert nextorder.pending_orders("st")[0][1]["text"].endswith("THE LAST WORD")


def test_the_reviewer_sees_the_start_and_the_end_of_long_evidence():
    ev = "START-" + "e" * 60000 + "-END"
    p = autoaccept.prompt_for("pr", "item", "a", [], "ok?", ev, "p", pol={"reviewer": {"max_evidence_chars": 1000}})
    assert "START-" in p and "-END" in p and "characters of the evidence left out" in p


def test_the_heartbeat_loses_no_line():
    lines = [f"DONE T-{i:04d}: " + "w" * 100 for i in range(40)]
    msgs = prwake.heartbeat_messages(lines)
    assert len(msgs) > 1 and all(len(m) <= 1500 for m in msgs)
    assert sum(m.count("DONE T-") for m in msgs) == 40


def test_the_owner_is_never_asked_to_approve_more_than_the_dialog_shows(monkeypatch):
    monkeypatch.delenv("FIELDKIT_OWNERPROOF_ASK", raising=False)
    shown = []
    def fake_run(cmd, **kw):                                        # a dialog that would answer: only the length may stop it
        shown.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "pw\n", "")
    monkeypatch.setattr(ownerproof.fkproc, "run", fake_run)
    monkeypatch.setattr(ownerproof.shutil, "which", lambda name: name)
    monkeypatch.setattr(ownerproof.sys, "platform", "win32")
    assert ownerproof._dialog_passphrase("a" * ownerproof.DIALOG_MAX) == "pw" and len(shown) == 1
    assert ownerproof._dialog_passphrase("a" * (ownerproof.DIALOG_MAX + 1)) is None and len(shown) == 1


def test_the_passphrase_prompt_gives_up(monkeypatch):
    import threading
    release, seen = threading.Event(), []

    def nobody_types(prompt):
        seen.append(threading.current_thread())
        release.wait(10)
    monkeypatch.setattr(ownerproof, "_tty_read", nobody_types)
    t = time.time()
    try:
        assert ownerproof._tty_passphrase("p", wait=0.2) is None and time.time() - t < 3
    finally:
        release.set()                                         # let the waiting thread end: no thread outlives the test
        for th in seen:
            th.join(5)


def test_a_note_cut_for_the_owner_says_where_the_whole_is():
    row = friction._first({"text": "n" * 900, "n": 7, "from_host": "vaio"})
    assert "fieldkit peers unread" in row and "#7" in row
    assert friction._first({"text": "short", "n": 1, "from_host": "h"}) == "short"


def test_one_parse_of_a_transcript_serves_three_asks(tmp_path, monkeypatch):
    f = tmp_path / "t.jsonl"
    f.write_text(json.dumps({"type": "user", "message": {"content": "hi"}}) + "\n", encoding="utf-8")
    sitrepgate._MEMO.clear()
    first = sitrepgate.read_transcript(str(f))
    f.chmod(0o644)
    real_open = open
    opened = []
    monkeypatch.setattr("builtins.open", lambda *a, **k: opened.append(a[0]) or real_open(*a, **k))
    assert sitrepgate.read_transcript(str(f)) == first and not opened


def test_an_unchanged_transcript_is_not_scanned_again(tmp_path, monkeypatch):
    f = tmp_path / "t.jsonl"
    f.write_text("{}\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(desktop, "scan", lambda p, now=None: calls.append(p) or {"cards": [], "proposals": [], "waiting": ""})
    c = tmp_path / "cache.json"
    desktop.scan_cached(str(f), cache_file=c)
    desktop.scan_cached(str(f), cache_file=c)
    assert len(calls) == 1
    f.write_text("{}\n{}\n", encoding="utf-8")
    desktop.scan_cached(str(f), cache_file=c)
    assert len(calls) == 2


import pytest


@pytest.mark.real_modelauth
def test_a_login_that_failed_is_not_asked_again_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(modelauth, "state_file", lambda: tmp_path / "auth.json")
    (tmp_path / "auth.json").write_text(json.dumps({"ok": False, "at": 1000.0, "why": "not logged in"}), encoding="utf-8")
    calls = []

    def status(run=None):
        calls.append(1)
        return {"error": "no claude here"}
    monkeypatch.setattr(modelauth, "status", status)
    monkeypatch.setattr(modelauth, "_write", lambda d: None)
    assert modelauth.check(now=1010.0)["ok"] is False and not calls
    modelauth.check(now=1000.0 + modelauth.NOT_OK_TTL + 1)
    assert calls                                              # after the minute it asks again


def test_a_fetch_a_minute_ago_is_not_repeated(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    assert not worktrees._fetched_lately(tmp_path, lambda c, **k: type("R", (), {"returncode": 0, "stdout": ".git\n", "stderr": ""})())
    (git / worktrees.STAMP).write_text("ok")                # the stamp of our own full fetch (FETCH_HEAD alone is not trusted)

    def run(cmd, **k):
        class R:
            returncode, stdout, stderr = 0, ".git\n", ""
        return R()
    assert worktrees._fetched_lately(tmp_path, run)
    assert not worktrees._fetched_lately(tmp_path, run, now=time.time() + 3600)
    stamp = (git / worktrees.STAMP).stat().st_mtime
    assert worktrees._fetched_lately(tmp_path, run, now=stamp - 0.5), "a clock tick behind the file time is this instant"
    assert not worktrees._fetched_lately(tmp_path, run, now=stamp - 60), "a stamp from the future is not trusted"


def test_a_machine_with_no_sensor_is_proven_once_in_six_hours(tmp_path):
    assert not watch.no_sensor_recent(tmp_path)
    watch.mark_no_sensor(tmp_path)
    assert watch.no_sensor_recent(tmp_path)
    assert not watch.no_sensor_recent(tmp_path, now=time.time() + watch.NO_SENSOR_S + 5)


def test_the_two_red_notes_share_one_body():
    a, b = batchwatch.red_note_auto(5, "abc" * 5, ["t1"]), batchwatch.red_note(5, "abc" * 5, ["t1"])
    assert "Failing tests: t1." in a and "Failing tests: t1." in b and "merges by itself" in a and "next batch" in b


def test_the_zero_seat_sentence_is_one():
    assert nested.zero_seat_line("S", None).startswith("ZERO: S holds the Zero seat now (?)")


def test_dead_names_are_gone():
    for mod, name in [(autoaccept, "_rung"), (autoaccept, "_usable"), (autoaccept, "_held_back"),
                      (autoaccept, "_mark_if_gone"), (brieflint, "FALLBACK_ID")]:
        assert not hasattr(mod, name), name


def test_task_truth_takes_since():
    from fieldkit import lifecycle
    import argparse
    src = open(lifecycle.__file__, encoding="utf-8").read()
    assert '"--since"' in src and os.path.basename(lifecycle.__file__) == "__init__.py" and argparse
