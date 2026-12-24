"""fieldkit voice hook: it speaks only when a person has something new to see, and says where."""
import json
import re
import os

import pytest

from fieldkit.voice import hook as vh

SID, CLI = "local_abc", "c0ffee"


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_VOICE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(vh, "_user", lambda: {"name": "Yo Gorilla", "batch_seconds": 0})
    from fieldkit.peers import machine
    monkeypatch.setattr(machine, "current", lambda: "[L15-WIN]")   # this machine, whatever runs the test
    store =tmp_path / "app" / "claude-code-sessions" / "acc" / "org"
    store.mkdir(parents=True)
    monkeypatch.setenv("FIELDKIT_CLAUDE_APP_DIRS", str(tmp_path / "app"))
    return tmp_path, store


def record(store, sid=SID, cli=CLI, title="[L15-WIN] Zero", archived=False):
    (store / f"{sid}.json").write_text(json.dumps({"sessionId": sid, "cliSessionId": cli, "title": title,
                                                   "isArchived": archived}), encoding="utf-8")


def transcript(tmp, *recs, entry="claude-desktop", name="t.jsonl"):
    p = tmp / name
    p.write_text("".join(json.dumps(dict(r, entrypoint=entry)) + "\n" for r in recs), encoding="utf-8")
    return str(p)


def user(text, origin="human", **kw):
    return dict({"type": "user", "turnOrigin": origin, "message": {"content": text}}, **kw)


ANSWER = {"type": "assistant", "message": {"content": [{"type": "text", "text": "done"}]}}
RESULT = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * 400000}]}}


def call(tmp, recs, event="stop", env=None, entry="claude-desktop", **payload):
    said = []
    payload = dict({"session_id": CLI, "transcript_path": transcript(tmp, *recs, entry=entry)}, **payload)
    vh.run(payload, event, env=env if env is not None else {}, speak=said.append, sleep=lambda s: None)
    return said


def test_a_human_started_turn_speaks_the_title(box):
    tmp, store = box
    record(store)
    assert call(tmp, [user("fix it"), RESULT, ANSWER]) == ["Yo Gorilla. Zero has finished."]


@pytest.mark.parametrize("last", [
    user("<task-notification> x", "task_notification"),
    user("Another Claude session sent a message", "peer", isMeta=True),
    user('<system-reminder> The session "x" ended', "host_synthetic"),
    user("Stop hook feedback: keep working", None, isMeta=True),
    user("Goal check-in: keep going", None, isMeta=True),
])
def test_a_turn_no_person_started_is_silent(box, last):
    tmp, store = box
    record(store)
    assert call(tmp, [user("fix it"), ANSWER, last, ANSWER]) == []


def test_typing_while_a_machine_turn_runs_is_answered_aloud(box):
    tmp, store = box
    record(store)
    queued = {"type": "attachment", "attachment": {"type": "queued_command", "origin": {"kind": "human"}}}
    assert call(tmp, [user("n", "task_notification"), queued, ANSWER]) == ["Yo Gorilla. Zero has finished."]


def test_headless_keeper_subagent_and_archived_are_silent(box):
    tmp, store = box
    record(store)
    human = [user("go"), ANSWER]
    assert call(tmp, human, entry="sdk-cli") == []
    assert call(tmp, human, env={"FIELDKIT_TASK_ID": "T-1"}) == []
    assert call(tmp, human, agent_id="a1") == []
    assert call(tmp, human, stop_hook_active=True) == []
    record(store, archived=True)
    assert call(tmp, human) == []


def test_a_headless_child_of_a_desktop_session_is_not_that_session(box):
    tmp, store = box
    record(store)
    env = {"CLAUDE_CODE_HOST_SESSION_ID": SID, "CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}
    assert call(tmp, [user("go"), ANSWER], entry="sdk-cli", env=env, session_id="child") == []


def test_a_terminal_session_says_its_folder(box):
    tmp, _ = box
    assert call(tmp, [user("go", None), ANSWER], entry="cli", cwd="/x/myproject") == ["Yo Gorilla. a background job myproject has finished."]


def test_notification_speaks_only_when_waiting_on_the_person(box):
    tmp, store = box
    record(store, title="Red PR repair")
    recs = [user("n", "task_notification"), ANSWER]
    assert call(tmp, recs, "notification", notification_type="idle_prompt") == []
    assert call(tmp, recs, "notification", notification_type="permission_prompt") == ["Yo Gorilla. Red PR needs you."]


def test_three_sessions_finishing_together_are_one_line(box):
    tmp, store = box
    for i, title in enumerate(("Zero", "Cost analysis", "Red PR repair")):
        record(store, f"local_{i}", f"c{i}", title)
    said = []

    def others(_seconds):                        # while the first waits, two more finish
        for i in (1, 2):
            vh.run({"session_id": f"c{i}", "transcript_path": transcript(tmp, user("go"), name=f"{i}.jsonl")},
                   "stop", env={}, speak=said.append, sleep=lambda s: None)

    vh.run({"session_id": "c0", "transcript_path": transcript(tmp, user("go"))}, "stop", env={},
           speak=said.append, sleep=others)
    assert said == ["Yo Gorilla. 3 have finished: Zero, Cost, Red PR."]


def test_a_dead_speakers_lock_is_taken_over_and_a_live_one_is_not(box):
    d = vh.data()
    queue = vh.home_dir() / "voice-queue"
    queue.mkdir(parents=True)
    lock = queue / "speaking.lock"
    entry = {"kind": "done", "title": "A", "session": "a"}
    lock.write_text(f"{os.getpid()} 0")
    assert vh.announce(entry, d, speak=lambda t: None, sleep=lambda s: None) == [] and lock.is_file()
    lock.write_text("999999999 0")
    assert vh.announce(entry, d, speak=lambda t: None, sleep=lambda s: None) == ["Yo Gorilla. A has finished."]


def test_mute_off_and_romanian(box, monkeypatch):
    tmp, store = box
    record(store)
    human = [user("go"), ANSWER]
    monkeypatch.setattr(vh, "_user", lambda: {"mute": ["zero"], "batch_seconds": 0})
    assert call(tmp, human) == []
    monkeypatch.setattr(vh, "_user", lambda: {"enabled": False})
    assert call(tmp, human) == []
    monkeypatch.setattr(vh, "_user", lambda: {"language": "ro", "name": "Yo Gorilla", "batch_seconds": 0})
    assert call(tmp, human) == ["Yo Gorilla. Zero a terminat."]


def test_no_speech_program_is_silence_not_an_error():
    d = vh.data()
    for system in ("win32", "linux", "darwin"):
        assert vh.say("x", d, d["settings"], platform=system, which=lambda n: None) is False


def test_install_replaces_bare_speech_hooks_and_keeps_the_others(box):
    tmp, _ = box
    s = tmp / "settings.json"
    bare = {"type": "command", "command": "powershell -c 'Add-Type -AssemblyName System.Speech; ...'"}
    s.write_text(json.dumps({"model": "x", "hooks": {
        "Stop": [{"hooks": [bare]}, {"hooks": [{"type": "command", "command": "other"}]}],
        "Notification": [{"hooks": [bare]}]}}), encoding="utf-8")
    assert vh.install(s, python="py")["changed"] == ["Stop", "Notification"]
    got = json.loads(s.read_text(encoding="utf-8"))
    cmds = [h["command"] for g in got["hooks"]["Stop"] for h in g["hooks"]]
    assert got["model"] == "x" and cmds == ["other", vh.command("stop", "py")]
    assert vh.install(s, add=True, python="py")["changed"] == [], "once is once"


def test_install_adds_nothing_where_nobody_asked_for_voice(box):
    tmp, _ = box
    s = tmp / "settings.json"
    s.write_text("{}", encoding="utf-8")
    assert vh.install(s)["changed"] == [] and s.read_text(encoding="utf-8") == "{}"
    assert vh.install(s, add=True, python="py")["changed"] == ["Stop", "Notification"]


def test_a_fresh_install_wires_each_agent_in_its_own_shape_and_once(box):
    tmp, _ = box
    d = vh.data()
    for w in d["wiring"].values():
        (tmp / "h" / w["dir"]).mkdir(parents=True, exist_ok=True)
    done = vh.wire(add=True, python="py", env={}, home=tmp / "h")
    assert [r["agent"] for r in done] == list(d["wiring"]) and all(r["written"] for r in done)
    read = {a: json.loads((tmp / "h" / w["dir"] / w["file"]).read_text(encoding="utf-8")) for a, w in d["wiring"].items()}
    assert read["gemini"]["hooks"]["AfterAgent"] and read["codex"]["hooks"]["PermissionRequest"]
    assert read["antigravity"]["fieldkit-voice"]["Stop"] and read["opencode"]["hooks"][0]["event"] == "turn_end"
    assert read["kiro"]["hooks"][0]["trigger"] == "Stop" and "--agent bob" in json.dumps(read["bob"])
    assert vh.wire(add=True, python="py", env={}, home=tmp / "h") == []


def test_an_update_swaps_bare_speech_in_any_agent_and_adds_nothing_else(box):
    tmp, _ = box
    h = tmp / "h"
    files = {".gemini/config/hooks.json": {"mine": {"Stop": [{"command": "spd-say done"}, {"command": "keep"}]}},
             ".config/gorilla-opencode/config.json": {"x": 1, "hooks": [{"event": "turn_end", "command": "say done"},
                                                                      {"event": "after_tool", "command": "keep"}]},
             ".kiro/hooks/mine.json": {"version": "v1", "hooks": [{"trigger": "Stop", "action": {"command": "espeak x"}},
                                                                   {"trigger": "Stop", "action": {"command": "keep"}}]},
             ".codex/hooks.json": {"hooks": {"Stop": [{"hooks": [{"command": "keep"}]}]}}}
    for name, conf in files.items():
        (h / name).parent.mkdir(parents=True, exist_ok=True)
        (h / name).write_text(json.dumps(conf), encoding="utf-8")
    assert {r["agent"] for r in vh.wire(python="py", env={}, home=h)} == {"antigravity", "opencode", "kiro"}
    for name in files:
        text = (h / name).read_text(encoding="utf-8")
        assert "keep" in text and "say done" not in text and "espeak" not in text, name
    opencode = (h / ".config/gorilla-opencode/config.json").read_text(encoding="utf-8")
    assert "voice hook --event" in opencode, "the user keeps a voice where the bare hook was"


def test_a_broken_settings_file_is_reported_not_overwritten(box):
    tmp, _ = box
    (tmp / "h" / ".bob" / "settings").mkdir(parents=True)
    (tmp / "h" / ".bob" / "settings" / "settings.json").write_text("{ // mine", encoding="utf-8")
    r = vh.wire(add=True, python="py", env={}, home=tmp / "h")
    assert r[0]["error"] and (tmp / "h" / ".bob" / "settings" / "settings.json").read_text() == "{ // mine"


@pytest.mark.parametrize("agent,argv", [("codex", ["codex", "exec", "go"]), ("gemini", ["node", "gemini", "-p", "go"]),
                                        ("kiro", ["kiro-cli", "chat", "--no-interactive"])])
def test_a_headless_run_of_another_agent_is_silent(box, agent, argv):
    d = vh.data()
    assert vh.decide({"session_id": "s", "cwd": "/x/p"}, "stop", agent, {}, d, chain=[(argv[0], argv)])[0] is None
    got = vh.decide({"session_id": "s", "cwd": "/x/p"}, "stop", agent, {}, d, chain=[(argv[0], argv[:-1][:1])])[0]
    assert got and got["title"] == "a background job p"


def test_opencode_reads_its_variables_and_skips_a_canceled_turn(box):
    d = vh.data()
    env = {"GORILLA_HOOK_SESSION": "s", "GORILLA_HOOK_FINISH_REASON": "end_turn"}
    assert vh.decide({}, "stop", "opencode", env, d, chain=[])[0]["session"] == "s"
    assert vh.decide({}, "stop", "opencode", dict(env, GORILLA_HOOK_FINISH_REASON="canceled"), d, chain=[])[0] is None


def test_an_agent_that_waits_for_its_hook_gets_a_speaker_of_its_own(box):
    started = []
    assert vh.run({"session_id": "s", "cwd": "/x/p"}, "stop", "gemini", env={}, chain=[],
                  spawn=lambda: started.append(1)) == []
    assert started and vh.drain(sleep=lambda s: None, speak=lambda t: None) == ["Yo Gorilla. a background job p has finished."]


def test_codex_says_the_thread_name(box):
    tmp, _ = box
    (tmp / "cx").mkdir()
    (tmp / "cx" / "session_index.jsonl").write_text('{"id": "s", "thread_name": "Capture flows"}\n', encoding="utf-8")
    d = vh.data()
    assert vh.decide({"session_id": "s"}, "stop", "codex", {"CODEX_HOME": str(tmp / "cx")}, d,
                     chain=[])[0]["title"] == "Capture"


def test_the_other_adapters_tell_a_person_from_a_machine(box):
    tmp, _ = box
    d = vh.data()
    p = transcript(tmp, {"source": "USER_EXPLICIT"}, {"source": "MODEL"}, name="a.jsonl")
    assert vh.decide({"transcriptPath": p}, "stop", "antigravity", {}, d)[0]
    base = {"session_id": "s", "visible": True}
    assert vh.decide(dict(base, turn_origin="human"), "stop", "generic", {}, d)[0]
    assert not vh.decide(dict(base, turn_origin="timer"), "stop", "generic", {}, d)[0]


def test_the_greeting_is_there_by_default(box, monkeypatch):
    tmp, store = box
    record(store, title="Red PR repair")
    monkeypatch.setattr(vh, "_user", lambda: {"batch_seconds": 0})
    assert call(tmp, [user("go"), ANSWER]) == ["Yo Gorilla. Red PR has finished."]


def test_an_id_or_long_number_is_never_spoken(box):
    sid = "9f2c1ab4-1111-4222-8333-444455556666"
    for title in ("T-20261215-041351-ad57cc", sid, "local_" + sid, "run 20261215041351", "deadbeef12"):
        assert not re.search(r"\d{6}|[0-9a-f]{7,}", vh.scrub(title)), title
    assert vh.scrub("G15.24 PR 1607 red") == "G15.24 pull request 1607 red"
    assert vh.scrub("fix #930") == "fix pull request 930"
    d = vh.data()
    line = vh.compose([{"kind": "done", "title": "x 20261215041351", "session": "a"}], dict(d["settings"]),
                      d["phrases"]["en"])
    assert "20261215041351" not in line


def test_the_title_wins_over_the_id(box):
    tmp, store = box
    record(store, title="[L15-WIN] Red PR repair: 10 open red PRs")
    got = call(tmp, [user("go"), ANSWER])
    assert got and "Red PR" in got[0] and SID not in got[0] and CLI not in got[0]


def test_nothing_known_says_a_background_job_and_the_folder():
    got = vh.decide({"session_id": "s", "cwd": "/x/Fieldkit"}, "stop", "gemini", {}, vh.data(), chain=[])[0]
    assert got["title"] == "a background job Fieldkit"


def test_each_agent_has_a_title_source(box):
    d = vh.data()
    assert vh.decide({"session_id": "s", "visible": True, "turn_origin": "human", "session_title": "Order 17"},
                     "stop", "generic", {}, d)[0]["title"] == "Order"
    p = transcript(box[0], {"source": "USER_EXPLICIT"}, {"source": "MODEL"}, name="b.jsonl")
    assert vh.decide({"transcriptPath": p, "conversation_name": "Execute Fieldkit Order 17"}, "stop",
                     "antigravity", {}, d)[0]["title"] == "Execute Fieldkit"
    assert vh.decide({"session_id": "s", "cwd": "/x/p"}, "stop", "gemini", {"FIELDKIT_TASK_TITLE": "G15.24 PR 1607 red"},
                     d, chain=[])[0]["title"] == "G15 24 pull"


def test_punctuation_is_not_spoken():
    # owner 2026-12-15: "Zero DOT Control DOT Session" is longer and harder to follow than "Zero"
    assert vh.speakable("Zero.Control.Session") == "Zero Control Session"
    assert vh.speakable("fix_voice-names/now? (yes!)") == "fix voice names now yes"
    assert vh.speakable("don't stop") == "don't stop"           # an apostrophe inside a word is spoken as a word
    said = vh.short_title("[L15-WIN] Zero.Control.Session", 40)
    assert said == "Zero"
    assert not re.search(r"[._\-–—/\\?!#]", vh.short_title("G15.35 — voice_names / sessions?", 60))


def test_no_sidebar_name_is_spoken_with_its_marks(box):
    # owner 2026-12-15: the rule holds for every session in every sidebar, not only Claude and Zero
    d = vh.data()
    p = transcript(box[0], {"source": "USER_EXPLICIT"}, {"source": "MODEL"}, name="c.jsonl")
    assert vh.decide({"transcriptPath": p, "conversation_name": "Execute.Fieldkit_Order/17?"}, "stop",
                     "antigravity", {}, d)[0]["title"] == "Execute Fieldkit"
    assert vh.decide({"session_id": "s", "visible": True, "turn_origin": "human",
                      "session_title": "[L15-WIN] Zero.Control.Session"}, "stop", "generic", {}, d)[0]["title"] \
        == "Zero"
    assert vh.decide({"session_id": "s", "cwd": "/x/p"}, "stop", "codex",
                     {"FIELDKIT_TASK_TITLE": "red_pr.repair — wave/2"}, d, chain=[])[0]["title"] == "red pr"


def test_g1535b_short_names_and_machine(monkeypatch):
    from fieldkit.peers import machine
    from fieldkit.voice import speakable as sp
    d = vh.data()
    assert vh.short_title("Red PR repair: 10 open red PRs", 40) == "Red PR"
    assert "session" not in vh.short_title("the chat session job", 40).lower()
    monkeypatch.setattr(machine, "current", lambda: "[L15-WIN]")
    assert vh.machine_words("[L15-WIN] Zero", d) == ""
    assert vh.machine_words("[L15-LNX] Red PR", d) == "L15 Linux"
    monkeypatch.setattr(machine, "current", lambda: "")
    assert vh.machine_words("[L15-LNX] Red PR", d) == ""
    cfg, ph = {"name": "Yo Gorilla", "max_titles": 4}, d["phrases"]["en"]
    e = lambda t, w: {"kind": "done", "session": "a", "title": t, "where": w}
    assert vh.compose([e("Red PR", "L15 Linux")], cfg, ph) == "Yo Gorilla. L15 Linux, Red PR has finished."
    assert vh.compose([e("", "L15 Linux")], cfg, ph) == "Yo Gorilla. L15 Linux has finished."
    assert vh.compose([e("Zero", "")], cfg, ph) == "Yo Gorilla. Zero has finished."
    for kind in ("done", "needs"):
        one = [{"kind": kind, "session": "0", "title": "Alpha Bravo Charlie", "where": "VAIO Linux"}]
        many = [{"kind": kind, "session": str(i), "title": "Alpha Bravo Charlie", "where": ""} for i in range(6)]
        for ents in (one, many):
            assert len(vh.compose(ents, cfg, ph)) <= sp.SPOKEN_LIMIT




def test_fk_update_apply_also_swaps_the_bare_speech_hooks(monkeypatch):
    """G15.12: `fk update --apply` replaces the old bare speech hooks, as `fk sync --apply` does."""
    import argparse
    from fieldkit import cli, update as U
    from fieldkit.voice import hook as vh
    calls = []
    monkeypatch.setattr(vh, "after_update", lambda *a, **k: calls.append(1) or "")
    empty = {"apt": {"status": U.OK, "items": []}, "github": [], "native": [], "behind_count": 0, "unknown_count": 0}
    monkeypatch.setattr(U, "survey", lambda *a, **k: empty)
    monkeypatch.setattr(U, "apply_plan", lambda *a, **k: {"doable": [], "needs_root": []})
    cli.cmd_update(argparse.Namespace(only=None, apply=True, json=True))
    assert calls == [1]


def test_a_long_session_name_loses_words_until_the_line_fits():
    from fieldkit.voice import hook
    from fieldkit.voice.speakable import SPOKEN_LIMIT
    line = hook.fit("{title} is done", "first " + "word " * SPOKEN_LIMIT, "", {"name": "Zero"})
    assert line.startswith("first word") and line.endswith(" is done") and len(f"Zero. {line}.") <= SPOKEN_LIMIT


def test_the_session_record_written_last_is_read_first(box, monkeypatch):
    import os
    from pathlib import Path
    _, store = box
    for n in range(4):
        record(store, sid=f"local_{n}", cli=CLI if n == 3 else f"other-{n}")
        os.utime(store / f"local_{n}.json", (1000 + n, 1000 + n))
    read, real = [], Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: read.append(p.name) or real(p))
    assert vh.desktop_record(CLI, "")["id"] == "local_3" and read == ["local_3.json"]
