"""G11.42 (owner, 2026-12-11 06:25): no worker sits idle with work left.

The end-of-turn next order (fieldkit/lifecycle/nextorder.py), the dispatcher's events to the PR's owner and Zero's
heartbeat (fieldkit/lifecycle/prwake.py), the fan-out guard's narrow event exemption (roundup._event_wake), and the
Claude Code and Antigravity Stop hooks that carry it. Every test proves a rule can fail (tests/nextorder_mutations.yaml).
"""
import io
import json
import time

import pytest

from fieldkit.lifecycle import nextorder as no
from fieldkit.lifecycle import prwake

NOW = 1_800_000_000.0
SIDE = "Background (from the session that started this one):\nDo the job."
POOL = SIDE + "\nPLAN ROWS: pool"
PLAN = """| Id | What | Who | Stage | Status |
|---|---|---|---|---|
| A1 | first row, done | owner | F | DONE |
| A2 | parked row | owner | F | PARKED: waits on inbox 9 |
| A3 | named by an open PR range | owner | F | TODO |
| A4 | the oldest free row | owner | F | TODO |
| A5 | the next free row | owner | F | TODO |
"""


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path / "no"))
    for k in ("FIELDKIT_JOB_DIR", "FIELDKIT_TASK_ID"):
        monkeypatch.delenv(k, raising=False)


class FakePorts:
    def __init__(self, task=POOL, prs=(), usd=1.0,
                 holds=None, unread=(), stations=None, gone=(), plan=PLAN, open_prs=None, zero_sid="zero0000"):
        self.task, self.prs, self.usd = task, set(prs), usd
        self._holds, self._unread, self._stations = holds or {}, list(unread), stations or {}
        self._gone, self._plan = set(gone), plan
        self._open = {3: "Stage A rows A1-A3 done"} if open_prs is None else open_prs
        self.zero_sid = zero_sid

    def facts(self, transcript):
        return {"prs": self.prs, "usd": self.usd, "task": self.task}

    def station(self, sid):
        return f"claude:{sid[:8]}@pc"

    def stations(self):
        return self._stations

    def zero(self):
        return f"claude:{self.zero_sid}@pc"

    def is_zero(self, sid, transcript):
        return sid.startswith(self.zero_sid)

    def holds(self):
        return self._holds

    def unread_from_zero(self, me, zero):
        return self._unread

    def gone(self):
        return self._gone

    def plan_text(self, rel):
        return self._plan if rel == "master" else ""

    def open_pr_text(self):
        return self._open


def _decide(sid="worker-aaaa", ports=None, now=NOW, **kw):
    return no.decide(sid, "t.jsonl", ports=ports or FakePorts(), now=now, pol=dict(no.policy(), **kw))


# -- who is held back ---------------------------------------------------------------------------------------------------
def test_zero_and_the_owners_own_chat_are_never_held_back():
    assert _decide("zero0000-1111")["action"] == "exempt"
    assert _decide(ports=FakePorts(task="hi, can you look at my printer?"))["action"] == "exempt"
    assert _decide()["action"] == "order"                                # a side session's brief: a worker


def test_a_station_with_a_zero_order_or_a_job_env_is_a_worker(monkeypatch):
    owner_chat = "hello"
    zero = [{"id": "M-7", "text": "do Z"}]                                # a Zero order: no pool needed
    p = FakePorts(task=owner_chat, unread=zero, stations={"claude:worker-a@pc": {"order": {"id": "O1", "objective": "x"}}})
    assert _decide(ports=p)["action"] == "order"
    monkeypatch.setenv("FIELDKIT_JOB_DIR", "x")
    assert _decide("worker-bbbb", ports=FakePorts(task=owner_chat, unread=zero))["action"] == "order"


# -- the order of the sources -------------------------------------------------------------------------------------------
def test_a_held_pr_comes_first_then_zeros_unread_order_then_the_oldest_free_row():
    held = FakePorts(prs={77}, holds={77: {"why": "culprit of batch #80", "at": 5}},
                     unread=[{"id": "M-1", "text": "do X"}])
    d = _decide(ports=held)
    assert d["kind"] == "own_pr" and "#77" in d["text"] and "culprit of batch #80" in d["text"]
    d = _decide(ports=FakePorts(unread=[{"id": "M-1", "text": "do X"}]))
    assert d["kind"] == "zero_order" and "M-1" in d["text"] and "fieldkit zero ack M-1 --did WHAT" in d["text"]
    d = _decide(ports=FakePorts())
    assert d["kind"] == "plan_row" and d["key"] == "row:A4"            # A1 done, A2 parked, A3 in an open PR's range


def test_an_unread_zero_order_is_handed_over_once_then_left_to_the_ear():
    p = FakePorts(unread=[{"id": "M-2", "text": "do Y"}], plan="")
    assert _decide(ports=p)["kind"] == "zero_order"
    assert _decide(ports=p, now=NOW + 1)["action"] == "stop"


def test_nothing_left_lets_the_stop_happen_and_lists_the_session_free_to_archive():
    d = _decide(ports=FakePorts(plan=""))
    assert d["action"] == "stop"
    assert "worker-aaaa" in json.loads((no.home() / "free.json").read_text(encoding="utf-8"))


def test_a_disk_order_from_the_dispatcher_is_delivered_once():
    assert no.add_order("claude:worker-a@pc", "slug:culprit:9:t", "your PR #9 is back", NOW)
    assert not no.add_order("claude:worker-a@pc", "slug:culprit:9:t", "again", NOW)   # deduplicated
    d = _decide(ports=FakePorts(plan=""))
    assert d["kind"] == "own_pr" and "PR #9" in d["text"]
    assert _decide(ports=FakePorts(plan=""), now=NOW + 1)["action"] == "stop"


# -- leases: one row, one session ---------------------------------------------------------------------------------------
def test_two_sessions_never_get_the_same_row_and_a_stale_or_archived_lease_is_taken_over():
    a = _decide("worker-aaaa")
    b = _decide("worker-bbbb")
    assert (a["key"], b["key"]) == ("row:A4", "row:A5")
    stale = NOW + no.policy()["lease_min"] * 60 + 1
    c = _decide("worker-cccc", now=stale, ports=FakePorts(gone={"worker-bbbb-full-id"}))
    assert c["key"] == "row:A4"                                          # aaaa's lease went stale
    log = (no.home() / "journal.jsonl").read_text(encoding="utf-8")
    assert '"kind": "takeover"' in log
    ok, why = no.take("row:A4", "worker-dddd", stale + 1, no.policy())
    assert not ok and "worker-c" in why                                  # cccc holds it now


def test_a_session_with_rows_in_hand_gets_no_new_row():
    many = FakePorts(plan=PLAN + "| A6 | row 6 | owner | F | TODO |\n")
    _decide(ports=many)
    _decide(now=NOW + 1, ports=many)
    assert _decide(now=NOW + 2, rows_in_hand=2, ports=many)["action"] == "stop"
    assert _decide("worker-ffff", now=NOW + 3, ports=many)["key"] == "row:A6"     # the free row goes to another


def test_an_open_pr_naming_a_row_alone_or_in_a_range_keeps_it_free_of_a_second_job():
    assert no.named("B1.4", "Stage B rows B1.3-B1.5 done")
    assert no.named("G11.42", "fix G11.42.")
    assert not no.named("G11.4", "G11.42 only") and not no.named("C7", "C1-C5")
    d = _decide(ports=FakePorts(open_prs={5: "A3 and A4 done", 6: "A5 started"}))
    assert d["action"] == "stop"


def test_the_keeper_pass_leaves_the_open_pr_list_for_the_hook(tmp_path, monkeypatch):
    d = _dispatch_home(tmp_path, monkeypatch)
    assert d.is_dir()
    ctx = dict(_ctx(), prs=[{"number": 1053, "title": "Stage B rows B1.3-B1.5 done", "headRefName": "feat/b"}])
    prwake.rule_pr_events(None, {}, {}, ctx, ports=WakePorts())
    assert no.named("B1.4", no.Ports().open_pr_text()[1053])


def test_release_gives_a_row_back():
    _decide()
    assert no.release("row:A4", "worker-aaaa", why="parked: owner")
    assert _decide("worker-bbbb")["key"] == "row:A4"


def test_a_released_row_is_never_offered_back_to_the_session_that_gave_it_back():
    """Unhobbling item 9 (2026-12-11, sessions a4459b64, a7598057, dfb09dc6): release, then the Stop hook leased the
    same row right back, a loop until the hourly brake."""
    assert _decide()["key"] == "row:A4"
    assert no.release("row:A4", "worker-aaaa", why="outside my brief")
    again = _decide()
    assert again.get("key") != "row:A4"
    assert _decide("worker-bbbb")["key"] == "row:A4"                    # another session still gets it


# -- scope: rows only for the pool --------------------------------------------------------------------------------------
def test_a_scoped_session_is_never_offered_a_plan_row():
    for brief in (SIDE, "# EMERGENCY: fix one hook\nPLAN ITEM: W2", POOL + "\n- no plan rows"):
        assert _decide(ports=FakePorts(task=brief, stations={"claude:worker-a@pc": {"order": {"id": "O1"}}}))[
            "action"] == "stop", brief
    assert no.leases() == []


def test_a_brief_limited_to_its_own_faults_gets_no_plan_row():      # G14.64 (I-66)
    for line in ("Scope: only the 4-day faults of the bake-in", "brief limited to 4-day faults", "Work only on the 4-day faults"):
        assert _decide(ports=FakePorts(task=POOL + "\n" + line))["action"] == "stop", line
    assert no.leases() == []


def test_a_pool_worker_still_gets_a_row_by_its_brief_or_by_its_mark():
    stage = "# Stage C: finish the oldest open rows of the owner's plan (Zero)\n\nDo them."
    assert _decide("worker-aaaa", ports=FakePorts(task=stage))["key"] == "row:A4"
    assert no.main(["pool", "worker-bbbb"]) == 0
    assert _decide("worker-bbbb", ports=FakePorts(task="hello"))["key"] == "row:A5"


def test_a_session_that_released_once_gets_no_second_offer_of_any_row_or_orphan():
    assert _decide()["key"] == "row:A4"
    assert no.release("row:A4", why="outside my brief")                  # the command the order prints names no session
    orphan = {"claude:dead0000@pc": {"order": {"id": "O9", "objective": "x"}}}
    p = FakePorts(stations=orphan, gone={"dead0000-full"})
    assert _decide(ports=p, now=NOW + 1)["action"] == "stop"
    assert _decide(ports=FakePorts(), now=NOW + 10**7)["action"] == "stop"          # for the rest of its life
    assert _decide("worker-bbbb", ports=p)["kind"] == "orphan_order"


# -- brakes -------------------------------------------------------------------------------------------------------------
def test_the_runaway_brake_and_the_dollar_line():
    many = PLAN + "".join(f"| A{n} | row {n} | owner | F | TODO |\n" for n in range(6, 12))
    for i in range(3):
        assert _decide(now=NOW + i, max_per_hour=3, rows_in_hand=9, ports=FakePorts(plan=many))["action"] == "order"
    assert _decide(now=NOW + 3, max_per_hour=3, rows_in_hand=9, ports=FakePorts(plan=many))["action"] == "brake"
    assert _decide(now=NOW + 3700, max_per_hour=3, rows_in_hand=9,
                   ports=FakePorts(plan=many))["action"] == "order"                         # a new hour
    assert _decide("worker-eeee", ports=FakePorts(usd=99.0), usd_line=40)["action"] == "brake"


# -- the hooks of every agent -------------------------------------------------------------------------------------------
def test_the_adapters_answer_in_each_agents_own_words():
    d = {"action": "order", "text": "row X"}
    assert no.block_json(d, "claude")["decision"] == "block" and no.TAG in no.block_json(d, "claude")["reason"]
    assert no.block_json(d, "antigravity")["decision"] == "continue"
    assert no.block_json({"action": "stop"}, "claude") is None
    sid, tp, _ = no.from_payload({"conversationId": "c1", "transcriptPath": "x.jsonl"}, "antigravity")
    assert (sid, tp) == ("c1", "x.jsonl")


def _worker_transcript(tmp_path):
    t = tmp_path / "projects" / "p" / "work1234-5678.jsonl"
    t.parent.mkdir(parents=True)
    rows = [{"type": "user", "timestamp": "2026-12-11T06:00:00Z", "cwd": str(tmp_path),
             "message": {"content": POOL}},
            {"type": "assistant", "timestamp": "2026-12-11T06:01:00Z", "cwd": str(tmp_path),
             "message": {"id": "m1", "model": "claude-sonnet-5-5", "stop_reason": "end_turn", "content": [],
                         "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    t.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return t


def test_the_claude_stop_hook_gives_the_next_order_even_in_a_continued_turn(tmp_path, capsys, monkeypatch):
    from fieldkit.tokens import rotate
    real = no.Ports

    class P(real):
        def is_zero(self, sid, transcript):
            return False

        def stations(self):
            return {}

        def zero(self):
            return ""

        def holds(self):
            return {}

        def unread_from_zero(self, me, zero):
            return []

        def gone(self):
            return set()

        def plan_text(self, rel):
            return PLAN if rel == "master" else ""

        def open_pr_text(self):
            return {}
    monkeypatch.setattr(no, "Ports", P)
    t = _worker_transcript(tmp_path)
    for active in (False, True):
        assert rotate.stop_hook(io.StringIO(json.dumps({"transcript_path": str(t), "stop_hook_active": active,
                                                        "session_id": "work1234-5678"})),
                                state_fn=lambda u: "MERGED", alive=lambda p: False) == 0
        seen = capsys.readouterr()
        # an empty stdout is the hook swallowing an error (it never raises): say what the order journal recorded
        journal = no.home() / "journal.jsonl"
        assert seen.out.strip(), (f"active={active}: the Stop hook printed nothing. stderr={seen.err[-600:]!r} "
                                  f"journal={journal.read_text(encoding='utf-8')[-900:] if journal.exists() else 'none'}")
        out = json.loads(seen.out)
        assert out["decision"] == "block" and no.TAG in out["reason"]


def test_the_antigravity_stop_hook_gives_the_next_order(monkeypatch):
    from fieldkit.antigravity import hooks
    monkeypatch.setattr(no, "stop_hook", lambda payload, agent: {"decision": "continue", "reason": agent})
    assert hooks.next_order({"conversationId": "c"}) == {"decision": "continue", "reason": "antigravity"}
    assert hooks.stop_hook({"continuationActive": True, "conversationId": "c2"}).get("reason") == "antigravity"


def test_the_command_says_exit_3_for_an_order(monkeypatch, capsys):
    monkeypatch.setattr(no, "decide", lambda *a, **k: {"action": "order", "kind": "plan_row", "key": "row:A4",
                                                       "text": "row A4"})
    assert no.main(["--session", "s1"]) == 3
    monkeypatch.setattr(no, "decide", lambda *a, **k: {"action": "stop", "why": "nothing left"})
    assert no.main(["--session", "s1"]) == 0
    assert no.main(["release", "row:none"]) == 3


# -- dispatcher events to the PR's owner --------------------------------------------------------------------------------
class WakePorts:
    def __init__(self, owner=("claude:own11111@pc", "own11111-full"), warm=True):
        self.owner, self.is_warm, self.sent = owner, warm, []

    def owner_of(self, pr):
        return self.owner

    def warm(self, sid, warm_s, now):
        return self.is_warm

    def send(self, to, text):
        self.sent.append((to, text))

    def zero(self):
        return "claude:zero0000@pc"


def _dispatch_home(tmp_path, monkeypatch):
    d = tmp_path / "dispatch" / "o__r"
    d.mkdir(parents=True)
    monkeypatch.setattr(prwake, "_ledger_dir", lambda: tmp_path / "dispatch")
    return d


def _journal(d, **row):
    with open(d / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def _ctx(dry=False):
    return {"now": NOW, "dry": dry, "retry": [], "own": {}, "model_jobs_per_day": 4, "led": {}}


def test_a_dispatcher_hold_reaches_a_warm_owner_once_and_history_is_not_news(tmp_path, monkeypatch):
    d = _dispatch_home(tmp_path, monkeypatch)
    _journal(d, kind="culprit", pr=1, batch=2, how="old", at="2026-12-10T00:00:00Z")
    ports = WakePorts()
    assert prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports) == [] and ports.sent == []   # first pass: seeds
    _journal(d, kind="culprit", pr=7, batch=9, how="failing tests", at="2026-12-11T06:00:00Z")
    out = prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    assert len(ports.sent) == 1 and ports.sent[0][0] == "claude:own11111@pc" and "#7" in ports.sent[0][1]
    assert out[0]["ok"]
    assert no.pending_orders("claude:own11111@pc")[0][0].startswith("o__r:culprit:7:")      # on disk too
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    assert len(ports.sent) == 1                                                              # once
    (d / "state.json").write_text(json.dumps({"held": {"12": {"why": "bisect out of rounds", "at": 5}}}),
                                  encoding="utf-8")                                         # a hold with no journal line
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    assert len(ports.sent) == 2 and "#12" in ports.sent[1][1]                                # once as well


def test_a_hold_with_no_warm_owner_becomes_one_fix_job(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    d = _dispatch_home(tmp_path, monkeypatch)
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=WakePorts())                          # seed
    _journal(d, kind="sent-back", pr=8, why="red alone", at="2026-12-11T06:00:00Z")
    started = []

    class P:
        def start(self, brief, **kw):
            started.append((brief, kw))
            return {"id": "T-1", "status": "started"}
    ports = WakePorts(warm=False)
    prwake.rule_pr_events(P(), {}, {}, _ctx(), ports=ports)
    assert ports.sent == [] and len(started) == 1 and started[0][1]["model"] == "sonnet"
    assert "red alone" in open(started[0][0], encoding="utf-8").read()
    prwake.rule_pr_events(P(), {}, {}, _ctx(), ports=ports)
    assert len(started) == 1


def test_the_fan_out_guard_passes_a_registered_event_wake_once_and_never_a_model_message():
    from fieldkit.lifecycle import roundup
    prwake.register_event_wake("own11111-full", "o__r:culprit:7:t", NOW)
    assert prwake.fanout_event_ok("own11111-full", NOW + 1)
    assert not prwake.fanout_event_ok("own11111-full", NOW + 2)                 # consumed
    assert not prwake.fanout_event_ok("other999", NOW + 2)                      # never registered
    for i in range(8):
        prwake.register_event_wake(f"s{i}aaaaaaa", f"k{i}", NOW)
    passed = sum(prwake.fanout_event_ok(f"s{i}aaaaaaa", NOW + 3, pol={"prwake": {"event_wakes_per_15min": 3}})
                 for i in range(8))
    assert passed == 2                                                          # 3 per 15 min, one already used
    assert roundup._event_wake("nobody", NOW) is False


def test_the_fan_out_guard_itself_lets_a_registered_event_wake_through(tmp_path, monkeypatch):
    from fieldkit.lifecycle import roundup
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "fanout.json")
    monkeypatch.setattr(roundup, "allow_state", lambda now=None: None)
    monkeypatch.setattr(roundup, "FANOUT_MAX", 2)

    def call(to):
        return {"session_id": "zero-seat", "tool_name": "mcp__ccd_session_mgmt__send_message",
                "tool_input": {"session_id": to}}
    now = time.time()
    assert roundup.fanout_refusal(call("a1"), now) is None and roundup.fanout_refusal(call("b2"), now) is None
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(call("c3"), now)          # a model's third session
    prwake.register_event_wake("c3", "o__r:culprit:7:t", now)
    assert roundup.fanout_refusal(call("c3"), now) is None                       # the system event wake
    assert "FAN-OUT REFUSED" in roundup.fanout_refusal(call("c3"), now)          # once


# -- Zero's heartbeat ---------------------------------------------------------------------------------------------------
class BeatPorts(WakePorts):
    def __init__(self, last, queued):
        super().__init__()
        self.last, self.queued = last, queued

    def slugs(self):
        return ["o__r"]

    def queue_len(self, slug):
        return self.queued

    def last_merge(self, slug):
        return self.last


def test_zero_is_woken_once_per_stall_and_never_for_finished_jobs():
    led = {"T-old": {"id": "T-old", "status": "done"}}
    ctx = dict(_ctx(), led=led)
    p = BeatPorts(last=NOW - 46 * 60, queued=3)
    prwake.rule_zero_heartbeat(None, {}, {}, ctx, ports=p)
    assert len(p.sent) == 1 and "STALL" in p.sent[0][1] and "T-old" not in p.sent[0][1]   # history is not news
    prwake.rule_zero_heartbeat(None, {}, {}, ctx, ports=p)
    assert len(p.sent) == 1                                                                # one per stall
    led["T-new"] = {"id": "T-new", "status": "done", "pr": "1100", "note": "merged"}
    prwake.rule_zero_heartbeat(None, {}, {}, ctx, ports=p)
    assert len(p.sent) == 1, "the case must be there: a new done job exists"   # G19.525: a finished job is no note to Zero
    assert "DONE" not in p.sent[0][1]


def test_no_stall_alarm_while_merges_flow_or_the_queue_is_empty():
    for last, queued in ((NOW - 10 * 60, 3), (NOW - 90 * 60, 0)):
        p = BeatPorts(last=last, queued=queued)
        prwake.rule_zero_heartbeat(None, {}, {}, _ctx(), ports=p)
        assert p.sent == []


def test_the_keeper_runs_both_rules_before_its_wake_rule():
    from fieldkit.lifecycle import keeper
    names = list(keeper.RULES)
    assert names.index("pr_events") < names.index("wake") and names.index("zero_heartbeat") < names.index("wake")
    cfg = keeper.load()["rules"]
    assert cfg["pr_events"]["enabled"] and cfg["zero_heartbeat"]["enabled"] and "pr_events" in keeper.UNASKED
    assert time.time() > 0

def test_a_lease_older_than_lease_min_holds_while_its_holder_session_is_alive():
    pol = no.policy()
    rec = {"key": "row:A4", "session": "worker-aaaa", "station": "Worker-A@pc", "beat": NOW}
    late = NOW + pol["lease_min"] * 60 + 1
    assert not no.lease_live(rec, late, pol)                                   # no proof: the clock frees it
    assert no.lease_live(rec, late, pol, live=frozenset({"worker-a@pc"}))      # holder alive: no clock ends it
    ok, _ = no.take("row:A4", "worker-bbbb", NOW, pol)
    assert ok
    ok, why = no.take("row:A4", "worker-cccc", late, pol, live=frozenset({"worker-bbbb"}))
    assert not ok and "held by" in why


def test_g17_107_a_rotated_journal_read_again_wakes_the_owner_once(tmp_path, monkeypatch):
    d = _dispatch_home(tmp_path, monkeypatch)
    _journal(d, kind="culprit", pr=1, batch=2, how="old " * 20, at="2026-12-10T00:00:00Z")
    ports = WakePorts()
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)                                # seeds the offset
    _journal(d, kind="culprit", pr=7, batch=9, how="x", at="2026-12-11T06:00:00Z")
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    assert len(ports.sent) == 1
    (d / "journal.jsonl").write_text(json.dumps(dict(kind="culprit", pr=7, batch=9, how="x", at="2026-12-11T06:00:00Z"))
                                     + "\n", encoding="utf-8")                              # rotated: shorter than the offset
    prwake.rule_pr_events(None, {}, {}, _ctx(), ports=ports)
    assert len(ports.sent) == 1


def test_a_row_whose_status_holds_a_skip_word_is_passed_over():
    from fieldkit import plan_progress as pp
    from fieldkit.lifecycle import nextorder
    rows = [("A1", "first", "OPEN parked for later"), ("A2", "second", "OPEN")]
    assert pp.kind(rows[0][2]) == "open"                                  # the case: the row is open, only the word skips it
    assert nextorder.free_row(rows, set(), {}, ["PARKED"])[0] == "A2"
    assert nextorder.free_row(rows, set(), {}, [])[0] == "A1"
