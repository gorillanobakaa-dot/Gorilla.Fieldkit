"""fieldkit send: one verb for every agent and link (G15.48). Fakes every sender; no real session is touched."""
import io

import pytest

from fieldkit.antigravity import sendargs
from fieldkit.send import cli, core

ROWS = [
    {"id": "aaaaaaaa-1111", "agent": "antigravity", "model": "", "device": "here", "updated": "2026-12-16T21:00:00", "title": "Casual chat"},
    {"id": "bbbbbbbb-2222", "agent": "claude", "model": "sonnet", "device": "here", "updated": "2026-12-16T20:00:00", "title": "Zero Control"},
    {"id": "cccccccc-3333", "agent": "claude", "model": "opus", "device": "here", "updated": "2026-12-16T19:00:00", "title": "Zero deputy"},
    {"id": "vaio", "agent": "*", "model": "", "device": "vaio", "updated": "", "title": "linked computer (cable)"},
]


def fakes(log):
    def mk(name):
        def f(route, text):
            log.append((name, route, text))
            return {"ok": True, "route": name, "detail": "ok"}
        return f

    def dev(d, text):
        log.append(("device", d, text))
        return {"ok": True, "route": "device " + d, "detail": ""}
    return {"antigravity": mk("antigravity"), "station": mk("station"), "device": dev}


def run(argv, log, **kw):
    return cli.main(argv, deliverers=fakes(log), rows=ROWS, stdin=io.StringIO(kw.pop("stdin", "")) if "stdin" in kw else io.StringIO(""), **kw)


# --- the four misses of 2026-12-16 -------------------------------------------------------------------------------
def test_miss2_help_works(capsys):
    argv, stop = sendargs.normalize(["--help"])
    assert argv is None and "usage: fieldkit antigravity send" in stop


def test_miss3_id_and_file(tmp_path):
    f = tmp_path / "m.txt"
    f.write_text("hello from file", encoding="utf-8")
    argv, stop = sendargs.normalize(["abc12345-xyz", "--file", str(f)])
    assert stop is None and argv == ["--conversation", "abc12345-xyz", "--prompt", "hello from file"]


def test_miss4_id_and_positional_text():
    argv, stop = sendargs.normalize(["abc12345-xyz", "hello there"])
    assert argv == ["--conversation", "abc12345-xyz", "--prompt", "hello there"]


def test_old_prompt_form_unchanged():
    argv, _ = sendargs.normalize(["--conversation", "X", "--prompt", "p", "--json"])
    assert argv == ["--conversation", "X", "--prompt", "p", "--json"]


def test_single_positional_is_text_not_id():
    argv, _ = sendargs.normalize(["just text"])
    assert argv == ["--prompt", "just text"]


def test_missing_file_is_an_error():
    argv, stop = sendargs.normalize(["abc12345-xyz", "--file", "nope.txt"])
    assert argv is None and stop.startswith("ERROR")


def test_miss1_one_command_reaches_antigravity():
    log = []
    assert run(["antigravity", "hi"], log) == 0
    assert log[0][0] == "antigravity" and log[0][2] == "hi"


# --- resolving the target ----------------------------------------------------------------------------------------
def test_resolve_kinds():
    assert core.resolve("vaio", ROWS) == {"kind": "device", "device": "vaio"}
    assert core.resolve("agy", ROWS)["agent"] == "antigravity"
    assert core.resolve("claude", ROWS)["latest"]["id"] == "bbbbbbbb-2222"
    assert core.resolve("bbbbbbbb", ROWS)["session"]["id"] == "bbbbbbbb-2222"
    assert core.resolve("Casual", ROWS)["session"]["agent"] == "antigravity"
    assert core.resolve("zero", ROWS)["kind"] == "many"
    assert core.resolve("nobody-here", ROWS)["kind"] == "none"


def test_device_name_without_household_row():
    assert core.resolve("macbook", ROWS[:3])["device"] == "macbook"


def test_send_to_device_and_session():
    log = []
    assert run(["vaio", "ping"], log) == 0 and log[-1][:2] == ("device", "vaio")
    assert run(["bbbbbbbb-2222", "ping"], log) == 0 and log[-1][0] == "station"


def test_unknown_target_refused(capsys):
    assert run(["zzz-nobody", "x"], []) == 2
    assert "no session, agent or computer" in capsys.readouterr().err


# --- text sources, list, guided, attachments ---------------------------------------------------------------------
def test_text_from_file_and_stdin(tmp_path):
    f = tmp_path / "t.txt"
    f.write_text("from file", encoding="utf-8")
    log = []
    assert run(["claude", "--file", str(f)], log) == 0 and log[-1][2] == "from file"

    class Pipe(io.StringIO):
        def isatty(self):
            return False
    log2 = []
    assert cli.main(["claude"], deliverers=fakes(log2), rows=ROWS, stdin=Pipe("piped")) == 0
    assert log2[-1][2] == "piped"


def test_list_shows_every_agent(capsys):
    assert cli.main(["--list"], rows=ROWS) == 0
    out = capsys.readouterr().out
    assert "antigravity" in out and "claude" in out and "vaio" in out and "total: 4" in out


def test_list_json(capsys):
    import json
    cli.main(["--list", "--json"], rows=ROWS)
    assert json.loads(capsys.readouterr().out)["count"] == 4


def test_guided_with_no_arguments(capsys):
    answers = iter(["vaio", "hello"])
    log = []
    assert cli.main([], deliverers=fakes(log), rows=ROWS, input_fn=lambda _p: next(answers)) == 0
    assert log[-1][:2] == ("device", "vaio") and log[-1][2] == "hello"
    assert "total: 4" in capsys.readouterr().out


def test_no_text_refused(capsys):
    assert run(["claude"], []) == 2


def test_attachment_goes_as_path_and_says_so(tmp_path, capsys):
    img = tmp_path / "s.png"
    img.write_bytes(b"png")
    log = []
    assert run(["claude", "look", "--image", str(img)], log) == 0
    assert str(img.resolve()) in log[-1][2]
    assert "sent as a path" in capsys.readouterr().out


def test_missing_attachment_refused():
    assert run(["claude", "x", "--attach", "nofile.bin"], []) == 2


def test_failed_delivery_exits_3():
    def bad(route, text):
        return {"ok": False, "route": "r", "detail": "no"}
    d = {"antigravity": bad, "station": bad, "device": lambda dev, t: {"ok": False, "route": "r", "detail": ""}}
    assert cli.main(["claude", "x"], deliverers=d, rows=ROWS, stdin=io.StringIO("")) == 3


# --- the old command stays an alias that reaches the new core ---------------------------------------------------
def test_antigravity_send_entry_normalizes(monkeypatch):
    import fieldkit.antigravity as ag
    seen = []
    monkeypatch.setattr(ag, "run_bridge", lambda cmd, rest: seen.append((cmd, rest)) or 0)
    assert ag.main(["send", "abc12345-xyz", "hello"]) == 0
    assert seen == [("send", ["--conversation", "abc12345-xyz", "--prompt", "hello"])]
    assert ag.main(["send", "--help"]) == 0 and len(seen) == 1



def test_a_device_alias_resolves_to_the_household_row_name():
    rows = ROWS + [{"id": "MacBook", "agent": "*", "model": "", "device": "macbook", "updated": "", "title": "linked"}]
    assert core.resolve("mac", rows) == {"kind": "device", "device": "MacBook"}
