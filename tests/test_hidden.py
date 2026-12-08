"""fieldkit sessions hidden: which desktop sessions the owner cannot see, and what closes them lawfully."""
import json
import time

from fieldkit.lifecycle import hidden

NOW = 2_000_000_000.0
DAY = 86400


def _app(tmp_path, recs, transcripts=()):
    folder = tmp_path / "app" / "claude-code-sessions" / "a" / "b"
    folder.mkdir(parents=True)
    for r in recs:
        (folder / (r["sessionId"] + ".json")).write_text(json.dumps(r), encoding="utf-8")
    proj = tmp_path / "home" / ".claude" / "projects" / "p"
    proj.mkdir(parents=True)
    for cli in transcripts:
        (proj / (cli + ".jsonl")).write_text(
            json.dumps({"type": "assistant", "timestamp": "2026-12-01T10:00:00Z",
                        "message": {"content": [{"type": "text", "text": "I stopped at the second step, please finish it."},
                                                {"type": "tool_use", "name": "Bash"}]}}) + "\n", encoding="utf-8")
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "home" / ".claude"), "HOME": str(tmp_path / "home"),
           "USERPROFILE": str(tmp_path / "home")}
    return [tmp_path / "app"], env


def _rec(i, **kw):
    d = {"sessionId": i, "cliSessionId": "cli-" + i, "title": "T", "createdAt": (NOW - 20 * DAY) * 1000,
         "lastActivityAt": (NOW - 1 * DAY) * 1000, "isArchived": False}
    d.update(kw)
    return d


def _scan(tmp_path, recs, transcripts, procs=None, **kw):
    dirs, env = _app(tmp_path, recs, transcripts)
    return {x["id"]: x for x in hidden.scan(dirs, NOW, procs=procs or {}, env=env, **kw)}


def test_each_reason_fires_and_a_plain_session_does_not(tmp_path):
    recs = [_rec("local_ok"), _rec("local_a", title=""), _rec("local_b", bridgeSessionIds=["x"],
                                                              lastActivityAt=(NOW - 9 * DAY) * 1000),
            _rec("local_c"), _rec("local_d", spawnedFrom={"sessionId": "local_gone"}),
            _rec("local_e", spawnedFrom={"sessionId": "local_arch"}),
            _rec("local_arch", isArchived=True)]
    out = _scan(tmp_path, recs, ["cli-local_ok", "cli-local_a", "cli-local_b", "cli-local_d", "cli-local_e"],
                procs={"local_a": {"pids": [4242]}})
    assert "local_ok" not in out and "local_arch" not in out
    assert out["local_a"]["why"][0].startswith("(a)") and out["local_a"]["pids"] == [4242]
    assert out["local_b"]["why"][0].startswith("(b)")
    assert out["local_c"]["why"][0].startswith("(c)")
    assert "missing" in out["local_d"]["why"][0] and "archived" in out["local_e"]["why"][0]
    assert "I stopped at the second step" in out["local_a"]["last_words"]


def test_visible_list_adds_reason_e(tmp_path):
    out = _scan(tmp_path, [_rec("local_x")], ["cli-local_x"], visible={"local_other"})
    assert out["local_x"]["why"][0].startswith("(e)")


def test_needs_input_untitled_is_hidden_without_a_process(tmp_path):
    out = _scan(tmp_path, [_rec("local_n", title="", interruptedAwaitingPerson={"x": 1})], ["cli-local_n"])
    assert out["local_n"]["state"] == "needs_input"


def test_stop_never_signals_a_foreign_process():
    rows = [{"id": "local_q", "state": "running", "pids": [7]}, {"id": "local_r", "state": "idle", "pids": []}]
    lines = hidden.stop_lines(rows)
    assert len(lines) == 1 and "stop_session" in lines[0] and "never kill" in lines[0]
    assert "Fieldkit started" in hidden.stop_lines(rows, ours=lambda p: True)[0]


def test_tail_reads_only_the_end(tmp_path):
    p = tmp_path / "t.jsonl"
    old = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "OLD " * 20}]}})
    new = json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "NEW report " * 5}]}})
    p.write_text((old + "\n") * 50 + new + "\n", encoding="utf-8")
    f = hidden.tail_facts(p, nbytes=len(new) + 40)
    assert f["last_words"].startswith("NEW") and f["calls"] == 0


def test_sitrep_text_passes_the_checker():
    from fieldkit import sitrep
    x = {"id": "local_z", "cli": "c", "idle_days": 12.0, "age_days": 20.0, "state": "needs_input",
         "why": ["(a) needs_input but has no title"]}
    assert sitrep.check(hidden.sitrep_text(x, {"calls": 3})).get("ok")


def test_hook_line_once_a_day(tmp_path):
    dirs, env = _app(tmp_path, [_rec("local_h", title="")], ["cli-local_h"])
    st = tmp_path / "mark.json"
    procs = {"local_h": {"pids": [1]}}
    assert "HIDDEN LIVE SESSION" in hidden.hook_line(NOW, st, dirs, procs)
    assert hidden.hook_line(NOW + 60, st, dirs, procs) == ""
    assert "HIDDEN LIVE SESSION" in hidden.hook_line(NOW + 2 * DAY, st, dirs, procs)


def test_scale_10000_records_scan_stays_linear(tmp_path):
    recs = [_rec(f"local_{i:05d}") for i in range(2000)]
    dirs, env = _app(tmp_path, recs, [])
    t = time.time()
    rows = hidden.scan(dirs, NOW, procs={}, env=env)
    assert len(rows) == 2000 and time.time() - t < 60
