"""G17.29: the callers of the old agent-sessions reader ask the Rust program first; the old reader is only the fallback."""
import json
import subprocess

import pytest

from fieldkit.sessioncontrol import engine


def _cp(out="", rc=0, err=""):
    return subprocess.CompletedProcess([], rc, out, err)


@pytest.fixture
def old_reader(monkeypatch):
    """Any call to the old Python reader is recorded."""
    from fieldkit.agentsessions import cli as old
    calls = []
    monkeypatch.setattr(old, "main", lambda argv=None: calls.append(list(argv)) or 0)
    monkeypatch.setattr(old, "sessions_of", lambda ctx, *a, **k: calls.append("sessions_of") or ([], []))
    return calls


def test_front_uses_rust_not_old(monkeypatch, capsys, old_reader):
    monkeypatch.setattr(engine, "rust_run", lambda argv, timeout=120: _cp("from rust\n"))
    assert engine.agent_sessions_main(["find", "x", "--agent", "claude"]) == 0
    assert capsys.readouterr().out == "from rust\n" and old_reader == []


def test_front_falls_back_when_program_absent(monkeypatch, old_reader):
    def absent(argv, timeout=120):
        raise RuntimeError("no gorilla-audit here")
    monkeypatch.setattr(engine, "rust_run", absent)
    monkeypatch.setattr(engine, "log_fallback", lambda why: None)
    engine.agent_sessions_main(["list"])
    assert old_reader == [["list"]]


def test_front_passes_exit_code_and_unknown_option_falls_back(monkeypatch, old_reader):
    monkeypatch.setattr(engine, "rust_run", lambda argv, timeout=120: _cp(rc=1, err="agent-sessions: no match"))
    assert engine.agent_sessions_main(["read", "zz"]) == 1 and old_reader == []
    monkeypatch.setattr(engine, "rust_run", lambda argv, timeout=120: _cp(rc=2, err="agent-sessions: unknown option --zz"))
    engine.agent_sessions_main(["list", "--zz"])
    assert old_reader == [["list", "--zz"]]


def test_front_keeps_control_and_unknown_verbs_in_python(monkeypatch, old_reader):
    monkeypatch.setattr(engine, "rust_run", lambda *a, **k: pytest.fail("Rust asked for a verb it lacks"))
    engine.agent_sessions_main(["table", "control"])
    assert old_reader == [["table", "control"]]


def test_every_front_door_goes_through_the_one_front(monkeypatch, old_reader):
    seen = []
    monkeypatch.setattr(engine, "agent_sessions_main", lambda argv: seen.append(list(argv)) or 0)
    from fieldkit import cli as fkcli
    from fieldkit.lifecycle import main as lifecycle_main
    from fieldkit.sessioncontrol import cli as scli
    scli.main(["find", "q"])
    assert seen == [["find", "q"]]
    fkcli.main(["agent-sessions", "agents"])
    lifecycle_main(["agent-sessions", "agents"])
    assert seen[1:] == [["agents"], ["agents"]] and old_reader == []


def test_session_review_hub_sources_use_the_front(monkeypatch, old_reader):
    seen = []
    monkeypatch.setattr(engine, "agent_sessions_main", lambda argv: seen.append(list(argv)) or 0)
    from fieldkit import session_review
    session_review.main(["find", "q", "--source", "claude"])
    assert seen == [["find", "q", "--agent", "claude"]] and old_reader == []


def test_send_list_local_reads_rust_table(monkeypatch, old_reader):
    row = {"id": "a1", "agent": "claude", "model": "sonnet", "updated": "2026-12-26T01:02:03Z", "title": " a  b "}
    asked = []
    monkeypatch.setattr(engine, "rust_run", lambda argv, timeout=120: asked.append(argv) or _cp(json.dumps({"sessions": [row], "problems": []})))
    from fieldkit.send import core
    rows = core.list_local(show_all=True)
    assert asked == [["table", "--json", "--all"]] and old_reader == []
    assert rows == [{"id": "a1", "agent": "claude", "model": "sonnet", "device": "here", "updated": "2026-12-26T01:02:03", "title": "a b"}]


def test_send_list_local_falls_back(monkeypatch, old_reader):
    def absent(argv, timeout=120):
        raise RuntimeError("absent")
    monkeypatch.setattr(engine, "rust_run", absent)
    monkeypatch.setattr(engine, "log_fallback", lambda why: None)
    from fieldkit.send import core
    assert core.list_local() == [] and old_reader == ["sessions_of"]


@pytest.mark.parametrize("argv", [["export-all", "--into", "out"], ["find", "words", "--text"]])
def test_front_never_kills_slow_work_or_runs_it_twice(monkeypatch, capsys, old_reader, argv):
    seen = []

    def slow(a, timeout=120):
        seen.append(timeout)
        raise subprocess.TimeoutExpired("gorilla-audit", 1)
    monkeypatch.setattr(engine, "rust_run", slow)
    monkeypatch.setattr(engine, "log_fallback", lambda why: None)
    assert engine.agent_sessions_main(argv) == 1
    assert old_reader == [] and seen == [None]          # no fixed kill limit, the old reader never repeats the work
    assert "nothing was run twice" in capsys.readouterr().err


def test_front_failed_output_write_does_not_start_old_reader(monkeypatch, old_reader):
    monkeypatch.setattr(engine, "rust_run", lambda a, timeout=120: _cp("answer\n"))

    class Broken:
        def write(self, text):
            raise OSError("closed pipe")
    monkeypatch.setattr(engine.sys, "stdout", Broken())
    with pytest.raises(OSError):
        engine.agent_sessions_main(["list"])
    assert old_reader == []


def test_json_before_the_verb_goes_through_the_front(monkeypatch, old_reader):
    got = []
    monkeypatch.setattr(engine, "rust_run", lambda a, timeout=120: got.append(a) or _cp("{}\n"))
    assert engine.agent_sessions_main(["--json", "list"]) == 0
    assert got == [["list", "--json"]] and old_reader == []


def test_the_parser_entry_is_the_front(monkeypatch, old_reader):
    seen = []
    monkeypatch.setattr(engine, "agent_sessions_main", lambda argv: seen.append(list(argv)) or 0)
    from fieldkit import cli as fkcli
    parser = fkcli.build_parser() if hasattr(fkcli, "build_parser") else None
    if parser is None:
        pytest.skip("no build_parser")
    args = parser.parse_args(["agent-sessions", "list"])
    assert args.fn(args) == 0 and seen == [["list"]]
