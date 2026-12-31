"""Owner 2026-12-31: no repair job that Fieldkit starts by itself costs money before the fault is proven, and the person
is told what started, why, where, and how it ended."""
import json
import re
from pathlib import Path

import pytest

from fieldkit.lifecycle import keeper, selfrepair
from fieldkit.zero import listen

NOW = 1_800_000_000
CRASH = "rule failed: TypeError: ask() got an unexpected keyword argument"
KEY = "enforcement:loop:tidy"


class P:
    """The keeper's door to the outside: a start is counted, a folder's left-over work is what the test says."""

    def __init__(self, left=""):
        self.begun, self.left = [], left

    def start(self, brief, **kw):
        self.begun.append(Path(brief).read_text(encoding="utf-8"))
        return {"id": f"T-20261231-06011{len(self.begun)}-abcdef", "status": "started"}

    def work_left(self, t):
        return self.left


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("USERNAME", "Ana")
    from fieldkit.method import lessons
    learned = []
    monkeypatch.setattr(lessons, "add", lambda text, **kw: learned.append(text))
    return learned


def diary(*lines):
    f = keeper.state_dir() / "keeper.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("".join(json.dumps({"rule": r, "what": w, "ok": False}) + "\n" for r, w in lines), encoding="utf-8")


def ctx(**kw):
    return {"now": NOW, "stamp": "s", "led": {}, "own": {}, "retry": [], "prs": [], "ci": lambda sha: ("none", ""), **kw}


def ask(p, c, rule="wake", key=KEY, facts=None):
    brief = keeper.state_dir() / "b.md"
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text("# x\n\nPLAN ITEM: G11.44\n", encoding="utf-8")
    return keeper._start(p, rule, key, brief, "a job", c, facts=facts, model="sonnet")


# the last lines of the three rules that got a paid job on 2026-12-31, none of them a crash
@pytest.mark.parametrize("line", [
    "row G11.45: NOT flipped, the pull request never names the row; row stays open",
    "job T-1 is closed in the ledger, the anchor still lists it as open",
    "T-1 said done: not started, 4 model job(s) nobody asked for in 24 h (limit 4)"])
def test_the_three_false_alarms_of_that_night_start_nothing(home, line):
    p = P()
    diary(("tidy", line), ("tidy", line))
    a = ask(p, ctx())
    assert p.begun == [] and a["unproven"] and "nothing was spent" in a["what"]
    assert selfrepair.round_end({}) == [], "nothing started: no message"


def test_one_crash_is_not_enough_and_two_in_a_row_are(home):
    p = P()
    diary(("tidy", CRASH), ("tidy", "tidied 2 folders"), ("tidy", CRASH))
    assert ask(p, ctx())["unproven"] and p.begun == []
    diary(("tidy", CRASH), ("gaps", "other rule"), ("tidy", CRASH))
    assert ask(p, ctx())["ok"] and len(p.begun) == 1
    assert "FALSE ALARM:" in p.begun[0] and "PLAN ITEM: G11.44" in p.begun[0], "the job proves the fault first"


def test_a_fault_somebody_already_repairs_starts_no_second_job(home):
    diary(("tidy", CRASH), ("tidy", CRASH))
    p = P()
    assert "pull request 9" in ask(p, ctx(prs=[{"number": 9, "title": "the Tidy rule", "headRefName": "fix/a"}]))["what"]
    assert ask(p, ctx())["ok"]
    assert "already started" in ask(p, ctx())["what"] and len(p.begun) == 1


@pytest.mark.parametrize("rule, key", [("wake", "enforcement:audit:x"), ("stale_checkout", "stale_checkout:/r:abc:BEHIND"),
                                       ("wake", "stalled:T-1"), ("wake", "a-kind-nobody-described:1")])
def test_an_alarm_that_is_only_said_or_unknown_starts_nothing(home, rule, key):
    p = P("1 commit")
    a = ask(p, ctx(), rule, key)
    assert a["unproven"] and p.begun == [] and "could not run" not in a["what"]


def test_a_check_that_breaks_is_a_no(home, monkeypatch):
    monkeypatch.setitem(selfrepair.PROOFS, "crashed_twice", lambda *a: 1 / 0)
    p = P()
    assert "could not run" in ask(p, ctx())["what"] and p.begun == []


@pytest.mark.parametrize("rule, key, facts, bad, good", [
    ("died_restart", "restart:T-1", {}, {"left": ""}, {"left": "1 commit"}),
    ("wake", "unmerged:T-1", {"line": "UNMERGED T-1"}, {"facts": {}}, {}),
    ("throughput", "stall:1", {"queue": [7], "min": 50}, {"prs": []}, {"prs": [{"number": 7}]}),
    ("throughput", "stall:1", {"queue": [7], "min": 50},
     {"prs": [{"number": 7}, {"number": 8, "headRefName": "night/batch", "headRefOid": "p"}]}, {"prs": [{"number": 7}]}),
    ("job_truth", "truth:T-1:nopr", {}, {"note": "FALSE ALARM: nothing broke"}, {"note": "all built"}),
    ("job_truth", "truth:https://github.com/o/r/pull/1:p", {}, {}, {"prs": [{"number": 1, "headRefOid": "p", "mergeStateStatus": "DIRTY"}]}),
    ("pr_events", "o__r:sent-back:8:t", {"pr": 8, "why": "red alone"}, {"prs": [{"number": 9}]}, {"prs": [{"number": 8}]}),
])
def test_each_kind_needs_its_own_proof(home, rule, key, facts, bad, good):
    def go(x):
        p = P(x.get("left", ""))
        c = ctx(prs=x.get("prs", []), led={"T-1": {"id": "T-1", "note": x.get("note", "")}},
                ci=lambda sha: ("pending" if sha == "p" else "none", ""))
        ask(p, c, rule, key, x.get("facts", facts))
        return len(p.begun)
    assert go(bad) == 0 and go(good) == 1


def test_a_change_whose_own_check_failed_is_no_standstill(home):
    """2026-12-31 08:36: every test green, the separate proof run red: a paid job was asked for "merges stand still"."""
    p, log = P(), keeper.state_dir() / "batch-run.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    left = "== run started 2026-12-31 08:36:19 UTC\nLEFT #7: its own CI is red (CI failed for a73280c430: verdict)\n"
    c, facts = ctx(prs=[{"number": 7}]), {"queue": [7], "min": 45}
    log.write_text(left, encoding="utf-8")
    assert "change 7 failed" in ask(p, c, "throughput", "stall:1", facts)["what"] and p.begun == []
    log.write_text(left + "== run started 2026-12-31 08:41:19 UTC\nstate: nothing-to-batch\n", encoding="utf-8")
    assert ask(p, c, "throughput", "stall:1", facts)["ok"], "only the last run counts"


def test_the_person_is_told_what_why_where_and_what_was_checked(home):
    diary(("tidy", CRASH), ("tidy", CRASH))
    ask(P(), ctx())
    text = "\n".join(lines := selfrepair.round_end({}))
    for words in ("Yo Ana, I started 1 repair job by myself.", "Who I am:", "Fault 1:", "What it does to you:",
                  "What it does to the project:", "Where:", "Checked BEFORE I spent anything:", "1 of 4 allowed"):
        assert words in text, words
    assert "{" not in text and text.count("    yes - ") == 4
    review = Path(re.search(r"The full review: (.+\.md)", text).group(1))
    assert review.is_absolute() and review.is_file() and review.with_suffix(".yaml").is_file()
    assert "PLAN ITEM: G11.44" in review.read_text(encoding="utf-8")
    assert selfrepair.last_message() == lines and selfrepair.round_end({}) == [], "told once"


def test_a_false_alarm_is_said_shuts_its_kind_and_becomes_a_lesson(home, monkeypatch):
    diary(("tidy", CRASH), ("tidy", CRASH), ("gaps", CRASH), ("gaps", CRASH))
    p = P()
    ask(p, ctx())
    selfrepair.round_end({})
    tid = "T-20261231-060111-abcdef"
    done = {tid: {"id": tid, "status": "done", "at": "2026-12-31 06:01:31", "reported": "2026-12-31 06:18:31",
                  "note": "False alarm: the limit was read as a crash"}}
    text = "\n".join(selfrepair.round_end(done))
    assert "FALSE ALARM. Nothing was broken, so that credit was wasted." in text and "17 minutes on sonnet" in text
    assert len(home) == 1 and "false alarm" in home[0]
    assert "1 of those were false alarms" in selfrepair.report() and "SHUT: broken-rule" in selfrepair.report()
    other = "enforcement:loop:gaps"
    assert "false" in ask(p, ctx(), key=other)["what"] and len(p.begun) == 1
    monkeypatch.setattr(selfrepair, "_sha", lambda rel: "the detector was repaired")
    assert ask(p, ctx(), key=other)["ok"] and "SHUT" not in selfrepair.report()


@pytest.mark.parametrize("status, note, want", [("done", "REAL: a key was missing", "REAL"), ("done", "repaired", "NOT SAID"),
                                                ("blocked", "no sign-in", "NO RESULT")])
def test_the_end_is_said_as_it_was(home, status, note, want):
    r = {"kind": {"asks_verdict": True}}
    assert selfrepair.verdict(r, {"status": status, "note": note}) == want
    assert selfrepair.table()["message"][want]


def test_the_whole_message_reaches_the_chat_window(home):
    diary(("tidy", CRASH), ("tidy", CRASH))
    ask(P(), ctx())
    said = [a["what"] for a in keeper.rule_self_repair(None, {}, {}, ctx())]
    assert listen.woke([json.dumps({"what": said[0]}).encode()]) == said, "the line wakes the window"
    shown = listen.lines_for(said)
    assert shown[0].startswith("ORDER: show this message") and "Yo Ana, I started 1 repair job by myself." in shown
    assert not any("slowing down" in x for x in shown), "it is no alarm"
    assert "Yo Ana" in listen.hook_order() and listen.hook_order() == ""


def test_every_kind_names_a_proof_a_real_detector_and_plain_words():
    t = selfrepair.table()
    for k in t["kinds"]:
        assert k["proof"] in selfrepair.PROOFS and (selfrepair.ROOT / k["detector"]).is_file(), k["id"]
        assert all(k[w] for w in ("fault", "you", "project", "serves", "where")), k["id"]
    assert {k["rule"] for k in t["kinds"]} | {"stale_checkout"} == set(keeper.UNASKED), "a new self-started job needs its proof"
