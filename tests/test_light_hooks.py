"""G15.18: the hooks must not eat the processor. The capture hook only admits; one worker files; the small hooks run on
the resident server; an old Rust client never gets a command it would answer with exit 2 (a blocked Stop)."""
import json
import os
from datetime import datetime, timezone

import pytest

from fieldkit import refusals
from fieldkit.capture import admit, hookguard, store as st
from fieldkit.hookd import client, server, switch


@pytest.fixture
def cap(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "capture"))
    monkeypatch.setenv("FIELDKIT_CAPTURE_NODRAIN", "1")
    monkeypatch.delenv(admit.SERVING, raising=False)
    (tmp_path / "capture").mkdir()
    return tmp_path / "capture"


def event(command):
    return json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "s1", "cwd": ".",
                       "tool_input": {"command": command}, "tool_response": {"stdout": "ok"}})


def test_a_small_store_files_in_the_hook_and_a_large_one_or_the_server_defers(cap, monkeypatch):
    assert not admit.must_defer()
    (cap / "index.json").write_bytes(b"x" * (admit.SYNC_BYTES + 1))
    assert admit.must_defer()
    (cap / "index.json").unlink()
    monkeypatch.setenv(admit.SERVING, "1")
    assert admit.must_defer()


def test_admitting_reads_no_index_and_the_worker_files_every_event_once(cap, monkeypatch):
    when = datetime(2020, 1, 2, tzinfo=timezone.utc)
    with monkeypatch.context() as m:
        m.setattr(st.Store, "state", lambda self: pytest.fail("the hook must not load the index"))
        for n in range(3):
            admit.defer("claude", event(f"echo {n}"), when)
    assert admit.drain_all(chunk=2) == {"handled": 3, "bad": 0, "busy": False}
    s = st.Store()
    assert len(s.state()["items"]) == 3 and not hookguard.spool_path().exists()
    assert "2020-01-02T00:00:00" in s.journal.read_text(encoding="utf-8")       # stamped when it happened
    assert admit.drain_all()["handled"] == 0


def test_a_dead_workers_claim_is_taken_up_and_a_torn_row_is_kept(cap):
    row = json.dumps({"agent": "claude", "text": event("echo a"), "observed": "2020-01-01T00:00:00+00:00"})
    (cap / "hook-spool.jsonl.111").write_text(row + "\n{torn\n", encoding="utf-8", newline="\n")
    assert admit.drain_all() == {"handled": 1, "bad": 1, "busy": False}
    assert (cap / "spool.bad").read_bytes() == b"{torn\n"
    assert not (cap / "hook-spool.jsonl.111").exists()


def test_only_one_worker_files_at_a_time(cap):
    with admit._only_one(cap / "drain.lock") as mine:
        assert mine and admit.drain_all()["busy"]


def test_the_worker_is_started_once_per_interval(cap, monkeypatch):
    monkeypatch.delenv("FIELDKIT_CAPTURE_NODRAIN")
    started = []
    for _ in range(3):
        admit.maybe_drain(popen=lambda argv, **kw: started.append(argv))
    assert len(started) == 1 and started[0][-2:] == ["capture", "drain"]


def test_the_policy_is_parsed_once(monkeypatch):
    import yaml
    real, calls = yaml.load, []
    monkeypatch.setattr(yaml, "load", lambda *a, **k: calls.append(1) or real(*a, **k))
    refusals._policy_cache.clear()
    for _ in range(50):
        refusals.is_fixture("some refusal text")
    assert len(calls) == 1


@pytest.mark.parametrize("key", client.HOOKS)
def test_every_server_hook_has_a_call_and_keeps_its_words(key):
    argv = client.argv_of(key)
    assert client.key_of(argv) == key
    name, _call = server.target(key)
    assert __import__(name, fromlist=["x"])
    old = f'"C:/py/pythonw.exe" -m {" ".join(argv)}'
    thin = switch.convert(old, True)
    assert "client.py" in thin and " ".join(argv) in thin and switch.convert(thin, False).endswith(" ".join(argv))


def test_the_server_runs_the_new_hooks(cap, tmp_path):
    post = event("echo hi").encode()
    code, _out, _err = server.run("fieldkit capture hook --agent claude", post, str(tmp_path), dict(os.environ), 1, 1)
    assert code == 0 and hookguard.spool_path().read_text(encoding="utf-8").count("echo hi") == 1
    assert server.run("fieldkit.tokens.trim", post, str(tmp_path), dict(os.environ), 1, 1)[0] == 0
    with pytest.raises(ValueError):
        server.run("fieldkit.zero.anchor", b"{}", str(tmp_path), dict(os.environ), 1, 1)


def test_an_old_rust_client_keeps_only_the_hooks_it_knows(monkeypatch):
    monkeypatch.setattr(switch, "knows", lambda binary: False)
    data = {"hooks": {"E": [{"hooks": [{"command": '"py" -m fieldkit.autopilot.toolrouter --hook'},
                                       {"command": '"py" -m fieldkit.tokens.rotate --stop-hook'}]}]}}
    assert switch.convert_data(data, True, rust="C:/old/gorilla-hook.exe") == 2
    router, rotate = [h["command"] for h in data["hooks"]["E"][0]["hooks"]]
    assert "gorilla-hook" in router and "gorilla-hook" not in rotate and "client.py" in rotate


def test_an_update_leaves_a_switched_off_machine_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOOKD_DIR", str(tmp_path / "hookd"))
    monkeypatch.setattr(switch, "permanent", lambda *a: True)
    f = tmp_path / "settings.json"
    cmd = '"py" -m fieldkit.tokens.rotate --stop-hook'
    f.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": cmd}]}]}}), encoding="utf-8")
    switch.mark_off(True)
    assert switch.upgrade(f) == 0
    switch.mark_off(False)
    assert switch.upgrade(f) == 1 and "client.py" in f.read_text(encoding="utf-8")


def test_hooks_may_point_at_the_installed_worktree_but_never_at_a_job_worktree(tmp_path):
    for name, ok in (("Fieldkit-installed", True), ("wt-job", False)):
        here = tmp_path / name / "fieldkit" / "hookd" / "client.py"
        here.parent.mkdir(parents=True)
        (tmp_path / name / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
        assert switch.permanent(here) is ok


def test_an_update_never_points_hooks_at_a_copy_older_than_them(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOOKD_DIR", str(tmp_path / "hookd"))
    monkeypatch.setattr(switch, "permanent", lambda *a: True)
    old = tmp_path / "old" / "client.py"
    old.parent.mkdir()
    old.write_text('HOOKS = ("fieldkit.autopilot.toolrouter",)', encoding="utf-8")
    f = tmp_path / "settings.json"
    cmds = [f'"py" -S "{old.as_posix()}" fieldkit.autopilot.toolrouter --hook', '"py" -m fieldkit.tokens.rotate --stop-hook']
    f.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": c} for c in cmds]}]}}), encoding="utf-8")
    assert switch.upgrade(f) == 0


def test_an_update_never_moves_a_working_hook_and_heals_one_that_names_a_missing_file(tmp_path, monkeypatch):
    """2026-12-14: an update run from a checkout with no built Rust client pointed the guard at a missing program."""
    monkeypatch.setenv("FIELDKIT_HOOKD_DIR", str(tmp_path / "hookd"))
    monkeypatch.setattr(switch, "permanent", lambda *a: True)
    exe = tmp_path / "gorilla-hook.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(switch, "knows", lambda binary: False)
    client_py = switch.CLIENT.as_posix()
    working = f'"{exe.as_posix()}" --python "py" --client "{client_py}" fieldkit.autopilot.toolrouter --hook'
    missing = f'"{(tmp_path / "gone" / "gorilla-hook.exe").as_posix()}" --python "py" --client "{client_py}" fieldkit.autopilot.room --hook'
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"hooks": {"E": [{"hooks": [{"command": c} for c in (working, missing)]}]}}), encoding="utf-8")
    assert switch.upgrade(f) == 1
    kept, healed = [h["command"] for h in json.loads(f.read_text(encoding="utf-8"))["hooks"]["E"][0]["hooks"]]
    assert kept == working and not switch.broken(healed) and "fieldkit.autopilot.room" in healed
