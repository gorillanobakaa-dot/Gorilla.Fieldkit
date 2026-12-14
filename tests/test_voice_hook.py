"""fieldkit voice hook: it speaks only when a person has something new to see, and says where."""
import json
import os

import pytest

from fieldkit.voice import hook as vh

SID, CLI = "local_abc", "c0ffee"


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_VOICE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(vh, "_user", lambda: {"name": "Gorilla", "batch_seconds": 0})
    store = tmp_path / "app" / "claude-code-sessions" / "acc" / "org"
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
    assert call(tmp, [user("fix it"), RESULT, ANSWER]) == ["Gorilla: Zero finished"]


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
    assert call(tmp, [user("n", "task_notification"), queued, ANSWER]) == ["Gorilla: Zero finished"]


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
    assert call(tmp, [user("go", None), ANSWER], entry="cli", cwd="/x/myproject") == ["Gorilla: myproject finished"]


def test_notification_speaks_only_when_waiting_on_the_person(box):
    tmp, store = box
    record(store, title="Red PR repair")
    recs = [user("n", "task_notification"), ANSWER]
    assert call(tmp, recs, "notification", notification_type="idle_prompt") == []
    assert call(tmp, recs, "notification", notification_type="permission_prompt") == ["Gorilla: Red PR repair needs you"]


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
    assert said == ["Gorilla: 3 sessions finished: Zero, Cost analysis, Red PR repair"]


def test_a_dead_speakers_lock_is_taken_over_and_a_live_one_is_not(box):
    d = vh.data()
    queue = vh.home_dir() / "voice-queue"
    queue.mkdir(parents=True)
    lock = queue / "speaking.lock"
    entry = {"kind": "done", "title": "A", "session": "a"}
    lock.write_text(f"{os.getpid()} 0")
    assert vh.announce(entry, d, speak=lambda t: None, sleep=lambda s: None) == [] and lock.is_file()
    lock.write_text("999999999 0")
    assert vh.announce(entry, d, speak=lambda t: None, sleep=lambda s: None) == ["Gorilla: A finished"]


def test_mute_off_and_romanian(box, monkeypatch):
    tmp, store = box
    record(store)
    human = [user("go"), ANSWER]
    monkeypatch.setattr(vh, "_user", lambda: {"mute": ["zero"], "batch_seconds": 0})
    assert call(tmp, human) == []
    monkeypatch.setattr(vh, "_user", lambda: {"enabled": False})
    assert call(tmp, human) == []
    monkeypatch.setattr(vh, "_user", lambda: {"language": "ro", "name": "Gorilla", "batch_seconds": 0})
    assert call(tmp, human) == ["Gorilla: Zero a terminat"]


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


def test_the_other_adapters_tell_a_person_from_a_machine(box):
    tmp, _ = box
    d = vh.data()
    p = transcript(tmp, {"source": "USER_EXPLICIT"}, {"source": "MODEL"}, name="a.jsonl")
    assert vh.decide({"transcriptPath": p}, "stop", "antigravity", {}, d)[0]
    base = {"session_id": "s", "visible": True}
    assert vh.decide(dict(base, turn_origin="human"), "stop", "generic", {}, d)[0]
    assert not vh.decide(dict(base, turn_origin="timer"), "stop", "generic", {}, d)[0]
