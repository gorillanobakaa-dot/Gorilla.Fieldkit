"""The daily look for gaps does one part in a keeper round, and the daily jobs never meet in one round.

2027-01-02: the first round after the computer started did the whole look, the inbox, the prices and a draft review at once:
76 processor seconds of a 2010 laptop, 25 of them the look. A round may take 5.
"""
import json
import os
from types import SimpleNamespace

import pytest

from fieldkit import gaps
from fieldkit.gaps import left, turns
from fieldkit.lifecycle import aarwake, keeper, onewalk, slotfill

NOW = 2_000_000_000.0


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A state folder with five folders and seven left holds, and no other look that finds anything but one."""
    root = tmp_path / "state"
    for n in range(7):
        f = root / f"d{n % 5}" / f"x{n}.lock"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("4242", encoding="utf-8")
        os.utime(f, (NOW - 9 * 86400,) * 2)
    ran = []
    monkeypatch.setattr(onewalk, "path", lambda: tmp_path / "keeper" / "one-walk.json")
    monkeypatch.setattr(onewalk, "FOLDERS_A_ROUND", 2)
    monkeypatch.setattr(turns, "FILES_A_ROUND", 3)
    monkeypatch.setattr(left, "roots", lambda: [root])
    monkeypatch.setattr(left.contain, "psutil", object())
    monkeypatch.setattr(left, "_why", lambda path, now, born: ran.append(path.name) or "gone")
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "none")
    monkeypatch.setattr(gaps, "_parked", lambda g: False)
    monkeypatch.setattr(gaps, "by_design", lambda: {})
    hook = gaps._gap("hook", "h", "a hook", "fix it")
    monkeypatch.setattr(gaps, "LOOKS", {k: [lambda home, bd, k=k: ran.append(k) or ([hook] if k == "hook" else [])]
                                        for k in gaps.LOOKS})
    return SimpleNamespace(state=tmp_path / "gaps", ran=ran, root=root, hook=hook["id"])


def rounds(box, most=30, now=NOW):
    """-> [(what ran, the ids the round handed over)] until the look rests."""
    out = []
    while gaps.due(box.state, now) and len(out) < most:
        box.ran.clear()
        with slotfill.one_round():
            got = gaps.daily(box.state, now=now + len(out) * 300)
        out.append((list(box.ran), got))
    return out


def test_one_round_does_one_part_and_the_last_hands_over_every_gap(box):
    got = rounds(box)
    names = [n for ran, _ in got for n in ran]
    assert sorted(names) == sorted([k for k in gaps.LOOKS if k != "left-hold"] + [f"x{n}.lock" for n in range(7)]), "each part once"
    for ran, _ in got:
        assert len([n for n in ran if n.endswith(".lock")]) <= 3
        assert not (set(ran) & set(turns.DEAR)) or len(ran) == 1, "a dear look has its round for itself"
    assert [ids for _, ids in got[:-1]] == [[]] * (len(got) - 1) and len(got[-1][1]) == 8 and box.hook in got[-1][1]
    assert len(list((box.state / "rows").glob("*.md"))) == 8 and not (box.state / "going.json").exists()


def test_the_walk_reads_a_few_folders_and_goes_on_where_it_stopped(box, monkeypatch):
    seen, real = [], onewalk._folder
    monkeypatch.setattr(onewalk, "_folder", lambda f: seen.append(f) or real(f))
    answers = []
    for _ in range(3):
        with slotfill.one_round():
            answers.append((onewalk.ready([box.root], NOW), len(seen)))
    assert answers == [(False, 2), (False, 4), (True, 6)] and len(set(seen)) == 6, "the root and five folders, each once"
    with slotfill.one_round():
        assert sorted(map(tuple, onewalk.names(box.root, NOW))) == sorted(onewalk.walk(box.root))
    assert onewalk.ready([box.root / "other"], NOW), "a person's own command never waits for a round"


def test_a_person_gets_the_whole_look_at_once(box, monkeypatch):
    monkeypatch.setattr(gaps, "scan", lambda home=None: [gaps._gap("hook", "h", "a hook", "fix it")])
    assert gaps.daily(box.state, now=NOW) == [box.hook]


def test_a_look_begun_a_day_ago_begins_anew(box):
    with slotfill.one_round():
        gaps.daily(box.state, now=NOW)
    assert json.loads((box.state / "going.json").read_text(encoding="utf-8"))["at"] == NOW
    with slotfill.one_round():
        gaps.daily(box.state, now=NOW + turns.OLD_S)
    assert json.loads((box.state / "going.json").read_text(encoding="utf-8"))["at"] == NOW + turns.OLD_S


def test_the_look_covers_every_kind_a_gap_can_have():
    first = turns._parts()
    kinds = [k for p in first for k in p.get("looks", [])]
    assert sorted([*kinds, "left-hold"]) == sorted(gaps.LOOKS) and [p["root"] for p in first if "root" in p] == [str(r) for r in left.roots()]


def test_the_daily_jobs_never_meet_in_one_round(monkeypatch):
    """Each of them, due in a round another chore has, does nothing and stays due."""
    port = SimpleNamespace(repo=None, gaps_due=lambda: True, gaps_daily=lambda: pytest.fail("gaps ran"),
                           half_written=lambda: pytest.fail("half_written ran"))
    for rule in ("gaps", "half_written", "lost_prs", "price_check", "inbox_clean"):
        st = {}
        assert keeper.RULES[rule](port, {}, st, {"now": NOW, "wake": [], "chore": "another"}) == []
        assert not st.get("done") and not [k for k in st if k.endswith("_at")], f"{rule} stays due"


def test_a_milestone_waits_for_a_round_without_a_chore():
    """It is asked before anything is learned: main turned green once, and that must not be forgotten."""
    st = {"aar": {"done": [], "main": "red", "at": NOW - 60, "green_n": 0}, "main": {"state": "green"}}
    wrote = []

    def rule(**ctx):
        return aarwake.rule_milestone_aar(SimpleNamespace(repo=None), {}, st, {"now": NOW, "wake": [], "led": {}, **ctx},
                                          merges_since=lambda h: [], write=lambda path, fill: wrote.append(path) or "text")
    assert rule(chore="gaps") == [] and st["aar"]["main"] == "red" and not wrote
    ctx_free = rule()
    assert len(wrote) == 1 and ctx_free[0]["key"] == "main_green:1"


def test_half_written_files_wait_until_the_walk_is_over():
    answers = [None, (2, 1_000_000)]
    port, st = SimpleNamespace(half_written=lambda: answers.pop(0)), {}
    assert keeper.rule_half_written(port, {}, st, {"now": NOW}) == [] and not st["half_written_at"]
    assert "2 temporary file(s)" in keeper.rule_half_written(port, {}, st, {"now": NOW + 300})[0]["what"]
    assert st["half_written_at"] == NOW + 300
