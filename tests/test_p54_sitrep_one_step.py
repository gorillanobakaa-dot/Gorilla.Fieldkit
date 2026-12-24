"""P54: a sitrep in one step. gather --render always passes check; inbox add names its id; unread is this session's; trim keeps ids."""
import contextlib
import time
from types import SimpleNamespace

import pytest

from fieldkit.github import kpi
from fieldkit.peers import unread_ledger as U
from fieldkit.sitrep import gather
from fieldkit.tokens import trim
from test_sitrep_gather import facts

LONG = "Decide whether the keeper loop may retire every queued worker session after the second red check on main today"


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))


def test_gather_render_with_long_asks_and_idless_kpi_line_passes_check(monkeypatch):
    f = facts()
    f["inbox"] = [{"n": 570 + i, "title": LONG, "why": "the queue is blocked on a long wait", "do": bool(i % 2)}
                  for i in range(3)]
    res = {"at": time.time(), "goal": 2000, "merged_today": 3, "busy": 4, "limit": 34, "main_red_min": 0,
           "top_blocker": "slots: runners are stuck waiting (acts: Zero)", "kpis": []}
    monkeypatch.setattr(kpi, "saved", lambda: res)
    text, chk = gather.render(f, "en")
    assert chk["ok"], chk["problems"]
    assert "(finding R-" in text


@pytest.mark.parametrize("do", [True, False])
def test_ask_line_never_exceeds_25_words(do):
    s = lambda k, **kw: gather._say(gather.phrases(), "en", k, **kw)
    line = gather.ask_line(s, {"n": 9, "title": LONG * 2, "why": "a very long reason that goes on", "do": do})
    assert len(line.split()) <= 25 and "[9]" in line


def test_inbox_add_prints_its_id_first_and_one_example_on_refusal(monkeypatch, capsys):
    from fieldkit import cli
    from fieldkit.autopilot import inbox
    from fieldkit.lifecycle import onestart
    from fieldkit.method import undo
    monkeypatch.setattr(inbox, "add", lambda *a, **k: {"n": 570, "routed": "owner", "kind": "hardline"})
    monkeypatch.setattr(onestart, "guard_inbox", lambda *x: None)
    monkeypatch.setattr(inbox, "command_problem", lambda c: "")
    monkeypatch.setattr(undo, "record", lambda *a, **k: contextlib.nullcontext())
    a = SimpleNamespace(action="add", rest=["t", "w"], kind="hardline", plan="", what="", if_approve="", if_leave="",
                        covers="", item_repo="", branch="", model="", option=[], recommended="", json=False,
                        **{"x_" + k: "x" for k in inbox.EXPLAIN})
    a.x_touches = "program"
    cli.cmd_inbox(a)
    assert capsys.readouterr().out.splitlines()[0] == "ADDED [570]"
    a.x_touches = ""
    assert cli.cmd_inbox(a) == 2
    out = capsys.readouterr().out
    assert out.count("fieldkit inbox add") == 1 and "--touches program" in out and "allowed --touches" in out


def test_unread_mine_is_newest_first_and_machine_chatter_is_left_out(monkeypatch):
    now = time.time()
    rows = [{"id": f"M-{i:04d}", "ts": now - 600 + i, "owner": "me", "from": "z", "text": "hello", "state": "unread"}
            for i in range(3)]
    rows.append({"id": "M-ffff", "ts": now, "owner": "me", "from": "z", "text": 'NET1 {"x":1}', "state": "unread"})
    acked = []
    monkeypatch.setattr(U, "station_of_session", lambda sid: "me")
    monkeypatch.setattr(U, "open_rows", lambda *a, **k: list(rows))
    monkeypatch.setattr(U, "mark", lambda i, st="acked", by=None, **k: acked.append(i))
    got = U.mine("abcdef123456")
    assert [r["id"] for r in got] == ["M-0002", "M-0001", "M-0000"] and acked == [["M-ffff"]]     # one write for all of them
    assert U.ack_line(got) == "fieldkit peers unread ack M-0002 M-0001 M-0000"


def test_trim_keeps_the_lines_that_carry_an_id_a_next_line_asks_for():
    body = [f"row {i}" for i in range(300)]
    body[150] = "ADDED note M-abc123 from zero"
    out = trim.trim("\n".join(body + ["NEXT: fieldkit peers unread ack M-abc123"]))
    assert "ADDED note M-abc123 from zero" in out and "NEXT: fieldkit peers unread ack M-abc123" in out


def test_an_ask_longer_than_the_limit_loses_words_of_its_title():
    from fieldkit.sitrep import gather
    say = {"ask_yes_missing": "Yes", "ask_no_missing": "No"}

    def s(key, **k):
        return say.get(key) or f"Answer item {k.get('n')}: {k.get('title', '')}" + (" and more" * 30 if key.startswith("ask_") else "")
    line = gather.ask_line(s, {"title": "go " * 30, "n": 3, "why": "Because", "if_approve": "It runs"})
    assert line.startswith("Answer item 3: go go") and len(line.split()) <= gather.ASK_WORDS
