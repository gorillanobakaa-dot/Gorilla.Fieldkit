"""`fk inbox` at a person's console opens the inbox itself, and a long page says where you are and never throws you out
(owner 2026-12-19: "once you type fk inbox you are already in the inbox"; "it does not tell you how many pages";
"a normal user ... ends up at the end ... and it's kicked out automatically")."""
import io

from fieldkit import aliases as A, pager

LINES = "".join(f"line {i}\n" for i in range(70))          # 3 pages: 30, 30, 10


def _result(rc=0):
    return type("R", (), {"returncode": rc, "stdout": "INBOX: 2 item(s)\n", "stderr": ""})()


def test_at_a_persons_console_fk_inbox_runs_live_with_the_keyboard(monkeypatch, capsys):
    monkeypatch.setattr(A, "person_at_console", lambda: True)
    seen = []
    assert A.main(["inbox"], run=lambda argv, **kw: seen.append((argv, kw)) or _result()) == 0
    argv, kw = seen[0]
    assert argv[-1] == "inbox" and "capture_output" not in kw and "stdin" not in kw    # the list can take keys
    assert "fk man inbox shows every option" in capsys.readouterr().out                  # the manual line stays


def test_without_a_person_fk_inbox_stays_the_captured_list(monkeypatch, capsys):
    monkeypatch.setattr(A, "person_at_console", lambda: False)
    called = []
    monkeypatch.setattr(A.fkproc, "run", lambda argv, **kw: called.append(kw) or _result())
    assert A.main(["inbox"], run=lambda argv, **kw: 1 / 0) == 0
    assert called and called[0].get("capture_output") and "INBOX: 2" in capsys.readouterr().out


def test_an_agent_shell_is_never_a_person_at_the_console():
    assert A.person_at_console() is False                    # pytest: no console on stdin


def test_the_last_page_waits_for_q_and_says_the_end():
    out, keys = io.StringIO(), iter(["\r", "\r", "\r", "\r", "q"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    b.write(LINES)
    b.close_page()
    text = out.getvalue()
    assert list(keys) == []                                  # two Enters at the end did not leave; q did
    assert "THE END: page 3 of 3" in text and "line 69\n" in text
    assert "page 1 ·" in text and "more to come" not in text    # owner test 2: no uncertainty on a page line


def test_back_works_from_the_end():
    out, keys = io.StringIO(), iter(["\r", "\r", "b", "q"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    b.write(LINES)
    b.close_page()
    assert out.getvalue().count("line 30\n") == 2 and "page 2 of 3" in out.getvalue()


def test_a_stuck_key_at_the_end_never_loops_forever():
    out = io.StringIO()
    b = pager.Budget(out, True, key=lambda: "\r")
    b.write(LINES)
    b.close_page()
    assert out.getvalue().count("THE END") == pager.END_PATIENCE


def test_a_page_closed_before_a_question_does_not_wait():
    out, keys = io.StringIO(), iter(["\r", "\r"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    b.write(LINES)
    b.close_page(final=False)
    assert "THE END" not in out.getvalue()


def test_a_short_output_never_waits():
    out = io.StringIO()
    b = pager.Budget(out, True, key=lambda: 1 / 0)
    b.write("one\ntwo\n")
    b.close_page()
    assert out.getvalue() == "one\ntwo\n"


def test_a_known_text_says_page_x_of_y(monkeypatch):
    out, keys = io.StringIO(), iter(["q"])
    b = pager.Budget(out, True, key=lambda: next(keys))
    monkeypatch.setattr(pager.sys, "stdout", b)
    pager.expect(LINES.rstrip("\n").split("\n"))
    b.write(LINES)
    assert "page 1 of 3" in out.getvalue()
