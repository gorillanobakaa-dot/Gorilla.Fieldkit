"""peers --on HOST (fieldkit/peers/remote.py) with a fake ssh runner: no network, no Mac."""
import json
import types

from fieldkit.peers import peers, remote

SESS = [{"name": "a", "pid": 11, "folder": "/x", "version": "1", "started": "2026-01-01T00:00:00Z", "busy": False, "tty": "ttys001"},
        {"name": "b", "pid": 22, "folder": "/y", "version": "1", "started": "2026-02-01T00:00:00Z", "busy": True, "tty": "ttys002"}]

def fake(os_name="Darwin", dropped=False, ack='{"ok":true}', sessions=SESS, log=None):
    log = log if log is not None else []
    typed = []
    def run(argv, stdin=None):
        cmd = argv[-1]
        log.append(argv)
        if argv[0] == "scp":
            return 0, ""
        if cmd == "uname -s":
            return 0, os_name + "\n"
        if "- list" in cmd:
            return 0, "** WARNING: connection is not using a post-quantum key exchange\n" + json.dumps(sessions)
        if "- send" in cmd:
            return 0, ack
        if "keystroke" in cmd:
            typed.append(cmd)
            return 0, ""
        if cmd.startswith("osascript") and "return r" in cmd:
            return 0, "" if dropped else " ".join(typed)
        if "tmux list-panes" in cmd:
            return 0, "/dev/ttys001 %3"
        if "tmux capture-pane" in cmd:
            return 0, "" if dropped else " ".join(a[-1] for a in log if "send-keys" in a[-1])
        return 0, ""
    return run

def test_list_filters_ssh_warning():
    r = remote.sessions(remote.Host("macair", fake()))
    assert r["ok"] and [s["pid"] for s in r["sessions"]] == [11, 22]

def test_pick_needs_a_choice_when_many():
    s, why = remote.pick(SESS)
    assert s is None and "--pid" in why
    assert remote.pick(SESS, newest=True)[0]["pid"] == 22
    assert remote.pick(SESS, oldest=True)[0]["pid"] == 11
    assert remote.pick(SESS, pid=11)[0]["pid"] == 11

def test_send_checks_ok_reply():
    assert remote.send(remote.Host("macair", fake()), "hi", newest=True)["ok"]
    bad = remote.send(remote.Host("macair", fake(ack='{"ok":false,"error":"no"}')), "hi", newest=True)
    assert not bad["ok"] and bad["status"] == "refused"

def test_type_detects_silent_drop_and_never_presses_enter():
    log = []
    r = remote.type_text(remote.Host("macair", fake(dropped=True, log=log)), "hello world", enter=True, pid=11)
    assert r["status"] == "dropped" and "Accessibility not granted" in r["error"] and "sshd-keygen-wrapper" in r["error"]
    assert not any("key code 36" in a[-1] for a in log)

def test_type_ok_with_enter():
    log = []
    r = remote.type_text(remote.Host("macair", fake(log=log)), "hello world", enter=True, pid=11)
    assert r["ok"] and r["verified"]
    assert any("key code 36" in a[-1] for a in log)

def test_type_linux_tmux():
    r = remote.type_text(remote.Host("vaio", fake(os_name="Linux")), "hello world", pid=11)
    assert r["ok"] and "tmux" in r["how"]

def test_shot_fetches(tmp_path):
    log = []
    r = remote.take_shot(remote.Host("macair", fake(log=log)), str(tmp_path / "s.png"))
    assert r["ok"] and any(a[0] == "scp" for a in log)

def test_try_reports_steps_and_needs_a_new_session():
    r = remote.try_binary(remote.Host("macair", fake()), "C:/bin/gorilla", out_prefix="x", settle=0)
    assert r["steps"][0]["step"] == "copy" and not r["ok"]
    assert "did not register" in r["error"]          # no new session appeared: nothing typed into old ones

def test_send_text_is_positional_with_on():
    a = types.SimpleNamespace(on="h", action="send", to="hello", text=None, pid=None, newest=True, oldest=False)
    r, code = remote.run(a, fake())
    assert code == 0 and r["ok"]

def test_peers_main_routes_on(monkeypatch, capsys):
    monkeypatch.setattr(remote, "local_runner", fake())
    monkeypatch.setattr(remote.Host, "__init__", lambda self, host=None, runner=None: (
        setattr(self, "host", host), setattr(self, "runner", fake())) and None)
    assert peers.main(["list", "--on", "macair", "--json"]) == 0
    assert '"pid": 22' in capsys.readouterr().out
