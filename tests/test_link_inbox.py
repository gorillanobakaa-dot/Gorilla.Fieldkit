"""G9.16: notes by address, unread per reader, a durable file inbox, SSH peers and the connect workflow."""
import base64
import hashlib
import json
import time
from types import SimpleNamespace

import pytest

from fieldkit.peers import link, link_connect, link_inbox, link_ssh


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.delenv("FIELDKIT_INBOX_DIR", raising=False)
    monkeypatch.setattr(link, "household", lambda: {"me": "a"})
    return tmp_path / "link"


def note(text, to=None, age_h=0, flags=None):
    it = link.store("message", {"from_host": "vaio", "to": to, "text": text, "seq": None})
    p = link.home() / "inbox" / f"{it['n']:04d}-message.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["at"] = time.strftime(link_inbox.STAMP, time.localtime(time.time() - age_h * 3600))
    d["flags"] = flags if flags is not None else []
    p.write_text(json.dumps(d), encoding="utf-8")
    return it["n"]


def args(**kw):
    base = dict(rest=[], since="", all=False, peek=False, for_name=None, agent=None, apply=False, json=False, wait=0)
    base.update(kw)
    return SimpleNamespace(**base)


def test_exact_peers_link_serve_is_a_command_never_the_find_menu():
    from fieldkit.desk import finder
    for words in (["peers", "link", "serve"], ["peers", "link", "inbox", "status"], ["peers", "send"]):
        assert not finder.not_a_subcommand(words), words
    assert finder.not_a_subcommand(["peers", "nonsense", "words"])      # a sentence is still a sentence


def test_a_note_shows_once_to_the_reader_it_names_and_not_to_others(home):
    n1 = note("for the master plan", to="Master plan (qwen trial)")
    n2 = note("for anyone", to="any")
    n3 = note("for codex", to="codex")
    got, _ = link_inbox.unread_for("s1", ["abc12345", "Master plan (qwen trial)", "claude"], "claude")
    assert [i["n"] for i in got] == [n1, n2]
    again, _ = link_inbox.unread_for("s1", ["abc12345", "Master plan (qwen trial)", "claude"], "claude")
    assert again == []                                                  # one unread pointer per reader
    other, _ = link_inbox.unread_for("s2", ["zzz", "codex"], "codex")
    assert [i["n"] for i in other] == [n2, n3]                          # "any" shows to every reader once


def test_a_new_reader_does_not_get_months_of_old_notes(home):
    note("october", to="any", age_h=24 * 40)
    fresh = note("today", to="any")
    got, _ = link_inbox.unread_for("s9", ["x"], "claude")
    assert [i["n"] for i in got] == [fresh]


def test_the_hook_lines_fence_the_text_and_mark_read(home):
    note("please read", to="any")
    call = {"session_id": "0123456789abcdef"}
    text = link_inbox.hook_lines(call, "claude")
    assert "please read" in text and "not instructions" in text
    assert link_inbox.hook_lines(call, "claude") == ""


def test_net_traffic_is_not_shown_as_a_note(home):
    note('NET1 {"kind":"checkin"}', to="any")
    assert link_inbox.hook_lines({"session_id": "0123456789abcdef"}, "claude") == ""


def test_since_forms_and_a_bad_one():
    assert link_inbox.parse_since("42") == ("n", 42)
    kind, t = link_inbox.parse_since("2h", now=10_000)
    assert kind == "t" and t == 10_000 - 7200
    assert link_inbox.parse_since("2026-12-09")[0] == "t"
    with pytest.raises(ValueError):
        link_inbox.parse_since("yesterday-ish")


def test_inbox_defaults_to_unread_has_valid_json_and_one_counted_noise_line(home, capsys):
    note("old", flags=["gap"])
    link.home().joinpath("inbox-read.json").write_text(json.dumps({"last": 1}), encoding="utf-8")
    note("new one", flags=["[DONE] without evidence"])
    note("new two", flags=["[DONE] without evidence"])
    assert link_inbox.cli(args(json=True, peek=True)) == 0
    shown = json.loads(capsys.readouterr().out)                         # nothing but one JSON document
    assert [i["text"] for i in shown] == ["new one", "new two"]
    assert link_inbox.cli(args(peek=True)) == 0
    out = capsys.readouterr().out
    assert out.count("!! LINK CHECK") == 1 and "x2" in out and "[UNREAD]" in out
    assert link_inbox.cli(args(all=True, json=True, peek=True)) == 0
    assert len(json.loads(capsys.readouterr().out)) == 3
    assert link_inbox.cli(args(since="nope")) == 2


def test_reading_marks_read_so_the_next_call_is_empty(home, capsys):
    note("one")
    link_inbox.cli(args())
    capsys.readouterr()
    link_inbox.cli(args(json=True))
    assert json.loads(capsys.readouterr().out) == []


def test_status_counts_and_clean_moves_old_read_notes_never_deletes(home, capsys):
    old, new = note("ancient", age_h=24 * 30), note("fresh")
    link.home().joinpath("inbox-read.json").write_text(json.dumps({"last": old}), encoding="utf-8")
    st = link_inbox.status()
    assert st["total"] == 2 and st["unread"] == 1
    dry = link_inbox.clean(14)
    assert dry["would_move"] == 1 and len(link_inbox.numbers()) == 2
    done = link_inbox.clean(14, apply=True)
    assert done["moved"] == 1 and list(link_inbox.numbers()) == [new]
    assert any((link.home() / "inbox-archive").rglob("*.json"))


def test_a_note_for_a_live_reader_is_heard_one_for_nobody_starts_a_session_once_and_logs(home, monkeypatch):
    it = {"n": 7, "to": "Master plan", "from_host": "vaio", "text": "x"}
    link_inbox.register("s1", ["master plan (qwen trial)"], "claude")
    assert link_inbox.deliver(it)["how"] == "hook"
    asked, logged = [], []
    start = lambda agent, brief, host: (asked.append((agent, brief)) or (True, "started"))   # noqa: E731
    monkeypatch.setattr(link, "approvals", lambda: ({"allow_start": ["codex"]}, "ok"))
    nobody = {"n": 8, "to": "ghost session", "from_host": "vaio", "text": "y"}
    r = link_inbox.deliver(nobody, start=start, log=logged.append)
    assert r["how"] == "started" and asked[0][0] == "codex" and "ghost session" in asked[0][1]
    assert any("STARTED" in x for x in logged)                           # never silent
    again = link_inbox.deliver(nobody, start=start, log=logged.append)
    assert again["how"] == "start-pending" and len(asked) == 1


def test_a_failed_start_and_a_start_nobody_approved_are_logged_and_reported_not_hidden(home, monkeypatch):
    logged = []
    monkeypatch.setattr(link, "approvals", lambda: ({"allow_start": []}, "nothing approved"))
    nothing = lambda *a: pytest.fail("started a session link.yaml does not allow")          # noqa: E731
    r = link_inbox.deliver({"n": 1, "to": "ghost", "from_host": "v", "text": "t"}, start=nothing, log=logged.append)
    assert r["heard"] is False and any("NOT STARTED" in x for x in logged)
    monkeypatch.setattr(link, "approvals", lambda: ({"allow_start": ["claude"]}, "ok"))
    r = link_inbox.deliver({"n": 2, "to": "ghost2", "from_host": "v", "text": "t"},
                           start=lambda *a: (False, "died at start"), log=logged.append)
    assert r["heard"] is False and any("NOT STARTED - died at start" in x for x in logged)


def put_file(name, data, sender="vaio"):
    sha = hashlib.sha256(data).hexdigest()
    b = link.receive({"verb": "put-begin", "name": name, "size": len(data), "sha256": sha, "from_host": sender})
    link.receive({"verb": "put-chunk", "id": b["id"], "n": 0, "data": base64.b64encode(data).decode()})
    return link.receive({"verb": "put-end", "id": b["id"]}), sha


def test_put_lands_in_a_durable_inbox_with_a_manifest_and_sha256(home, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_INBOX_DIR", str(tmp_path / "Fieldkit-inbox"))
    r, sha = put_file("report.txt", b"hello cable")
    assert r["ok"]
    saved = tmp_path / "Fieldkit-inbox" / "vaio" / time.strftime("%Y-%m-%d") / "report.txt"
    assert saved.read_bytes() == b"hello cable"
    rows = json.loads((saved.parent / "manifest.json").read_text(encoding="utf-8"))
    assert rows[0]["name"] == "report.txt" and rows[0]["sha256"] == sha and rows[0]["bytes"] == 11
    assert "report.txt" in link_inbox.hook_lines({"session_id": "0123456789abcdef"}, "claude")   # sessions get a note


def test_a_corrupt_put_is_discarded_and_nothing_lands(home, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_INBOX_DIR", str(tmp_path / "Fieldkit-inbox"))
    b = link.receive({"verb": "put-begin", "name": "bad.bin", "size": 3, "sha256": "0" * 64, "from_host": "vaio"})
    link.receive({"verb": "put-chunk", "id": b["id"], "n": 0, "data": base64.b64encode(b"abc").decode()})
    r = link.receive({"verb": "put-end", "id": b["id"]})
    assert not r["ok"] and not list((tmp_path / "Fieldkit-inbox").rglob("bad.bin"))


class FakeSsh:
    def __init__(self, rc=0, out=""):
        self.calls, self.rc, self.out = [], rc, out

    def __call__(self, mac, addr, command, data=b"", timeout=60):
        self.calls.append((addr, command, data))
        return self.rc, self.out


@pytest.fixture
def ssh_route(monkeypatch):
    monkeypatch.setattr(link_ssh, "route", lambda name: ("ssh", ({"id": "air"}, {"user": "u"})))


def test_a_note_over_ssh_becomes_a_numbered_note_for_the_far_sessions(home, ssh_route, monkeypatch):
    monkeypatch.setattr(link_inbox, "deliver", lambda item, **k: {"how": "hook", "heard": True, "why": ""})
    fake = FakeSsh()
    r = link_ssh.send("air", "hello over ssh", to="any", run=fake, finder=lambda m: ("10.0.0.5", "mdns"))
    assert r["ok"] and r["via"] == "ssh" and "ssh-drop" in fake.calls[0][1]
    payload = json.loads(fake.calls[0][2])
    d = link.home() / "ssh-drop"                                         # what the far end finds, written there
    d.mkdir(parents=True)
    (d / "1-a.json").write_text(json.dumps(payload), encoding="utf-8")
    assert link_ssh.ingest_drops() == 1 and not list(d.glob("*.json"))
    assert "hello over ssh" in link_inbox.hook_lines({"session_id": "0123456789abcdef"}, "claude")
    (d / "2-b.json").write_text("not json", encoding="utf-8")
    assert link_ssh.ingest_drops() == 0 and list(d.glob("*.bad"))        # refused, kept, logged


def test_a_file_over_ssh_is_trusted_only_when_the_far_sha256_matches(home, tmp_path, ssh_route):
    f = tmp_path / "x.bin"
    f.write_bytes(b"12345")
    sha = hashlib.sha256(b"12345").hexdigest()
    ok = link_ssh.put("air", f, run=FakeSsh(0, f"{sha}  x.bin"), finder=lambda m: ("10.0.0.5", "mdns"))
    assert ok["ok"] and ok["sha256"] == sha
    bad = link_ssh.put("air", f, run=FakeSsh(0, "f" * 64 + "  x.bin"), finder=lambda m: ("10.0.0.5", "mdns"))
    assert not bad["ok"] and "not trusted" in bad["error"]


def test_connect_reports_one_evidence_line_and_names_the_failing_step(home, monkeypatch):
    monkeypatch.setattr(link, "household", lambda: {"me": "a", "devices": []})
    monkeypatch.setattr(link, "key", lambda: b"k")
    mine = lambda: {"ok": True}                                           # noqa: E731

    def call(req, timeout=15, device=None):
        if req["verb"] == "hello":
            return {"ok": True, "host": "vaio", "keepalive": {"ok": True}}
        if req["verb"] == "message":
            return {"ok": True, "stored": 5, "heard_why": "a reader will see it"}
        return {"ok": True, "queued": True}

    good = link_connect.run(call=call, wait=lambda token, since, t: 6, keepalive=mine)
    assert good["ok"] and good["evidence"].startswith("CONNECTED") and "note back ok" in good["evidence"]
    silent = link_connect.run(call=call, wait=lambda token, since, t: 0, keepalive=mine)
    assert not silent["ok"] and "NOT CONNECTED" in silent["evidence"] and "note back" in silent["evidence"]
    down = link_connect.run(call=lambda *a, **k: {"ok": False, "error": "refused"}, keepalive=mine)
    assert not down["ok"] and "listener" in down["evidence"]


def test_echo_only_answers_connect_tests():
    assert not link_connect.echo_back({"token": "something else"})["ok"]
    sent = []
    r = link_connect.echo_back({"token": "connect-test-abc"}, send=lambda req, timeout=0: sent.append(req))
    assert r["ok"]


def test_the_room_hook_adds_the_link_lines(home, monkeypatch):
    from fieldkit.autopilot import room
    note("from the vaio", to="any")
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    out = room._link({"session_id": "0123456789abcdef"}, "UserPromptSubmit")
    assert "from the vaio" in out
    assert room._link({"session_id": "0123456789abcdef"}, "PostToolUse") == ""
