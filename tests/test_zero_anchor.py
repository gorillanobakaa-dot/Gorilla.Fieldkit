"""Zero permanence: only the seat holder is exempt from rotation (it compacts), and its anchor comes back."""
import io
import json
import socket

import pytest

from fieldkit.tokens import rotate, rotate_stop
from fieldkit.zero import anchor, hooks

HOST = socket.gethostname()
ZERO = "1a57e34b-0000-4000-8000-000000000001"
OTHER = "5e56daf3-0000-4000-8000-000000000002"


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    for name in ("FIELDKIT_ZERO_DIR", "FIELDKIT_COORDINATION_DIR", "FIELDKIT_ROTATE_DIR"):
        monkeypatch.setenv(name, str(tmp_path / name))
    empty = tmp_path / "pz.json"
    empty.write_text('{"transcripts": []}', encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(empty))
    for name in ("FIELDKIT_ROTATE", "FIELDKIT_JOB_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(anchor, "inbox_titles", lambda: [])
    from fieldkit.lifecycle import tasks
    (tmp_path / "tasks").mkdir()
    monkeypatch.setattr(tasks, "state_dir", lambda: tmp_path / "tasks")
    monkeypatch.setattr(anchor, "net_facts", lambda: {"seat": f"claude:{ZERO[:8]}@{HOST}", "epoch": 54})
    seat(tmp_path, f"claude:{ZERO[:8]}@{HOST}")
    return tmp_path


def seat(tmp_path, station):
    """NET.yaml as a handover by name or a cable mirror writes it: a station, no `session`."""
    folder = tmp_path / "FIELDKIT_COORDINATION_DIR"
    folder.mkdir(exist_ok=True)
    (folder / "NET.yaml").write_text(
        f"epoch: 54\nnet: open\nzero:\n  machine: {HOST}\n  name: command post\n  station: {station}\nupdated: x\n",
        encoding="utf-8")


def facts(sid, context=180_000, usd=90.0):
    return {"session": sid, "source": "claude-code", "entrypoint": "claude-desktop", "context_last": context,
            "usd": usd, "model": None, "compactions": 0}


def test_only_the_seat_holder_compacts_everyone_else_rotates():
    zero, other = rotate.judged(facts(ZERO), compact=False), rotate.judged(facts(OTHER), compact=False)
    assert zero["level"] == "COMPACT" and rotate.EXIT[zero["level"]] == 1
    assert not any("ROTATE" in w or "WARN" in w for w in zero["why"])
    assert other["level"] == "ROTATE" and rotate.EXIT[other["level"]] == 2


def test_the_seat_holder_under_the_lines_is_ok():
    assert rotate.judged(facts(ZERO, 10_000, 1.0))["level"] == "OK"


def test_the_exemption_follows_the_seat(place):
    seat(place, f"claude:{OTHER[:8]}@{HOST}")
    assert rotate_stop.permanent_zero(OTHER) and not rotate_stop.permanent_zero(ZERO)


def test_the_same_id_on_another_computer_does_not_hold_the_seat(place):
    seat(place, f"claude:{ZERO[:8]}@another-computer")
    assert not rotate_stop.permanent_zero(ZERO)


def test_a_short_or_missing_station_exempts_nobody(place):
    seat(place, f"claude:1a@{HOST}")
    assert not rotate_stop.permanent_zero("1a")
    (place / "FIELDKIT_COORDINATION_DIR" / "NET.yaml").write_text("net: open\n", encoding="utf-8")
    assert not rotate_stop.permanent_zero(ZERO)


def test_a_compact_mark_is_readable_and_never_stops_a_tool(place):
    mark = place / "m.json"
    rotate_stop.write_mark(mark, {"level": "COMPACT", "t": 0})
    assert rotate_stop.read_mark(mark)["level"] == "COMPACT"


def test_the_anchor_holds_every_part_and_the_same_facts_give_the_same_bytes():
    for argv in (["add", "plan", "docs/MASTER.md"], ["add", "order", "never rotate Zero"],
                 ["add", "decision", "which model"], ["add", "succession", "VAIO command post"],
                 ["job", "test-2", "--brief", "failover", "--branch", "g/zero-failover", "--pr", "981"]):
        assert anchor.main(argv) == 0
    first = anchor.write()
    for part in ("docs/MASTER.md", "never rotate Zero", "which model", "VAIO command post",
                 "- test-2 | failover | g/zero-failover | 981 | open", f"claude:{ZERO[:8]}@{HOST}"):
        assert part in first
    assert anchor.write() == first and (anchor.folder() / "ANCHOR.md").read_text(encoding="utf-8") == first


def test_a_damaged_ledger_is_never_replaced_by_an_empty_anchor():
    anchor.main(["add", "order", "keep me"])
    (anchor.folder() / "ledger.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        anchor.write()
    assert "keep me" in (anchor.folder() / "ANCHOR.md").read_text(encoding="utf-8")


def test_check_finds_the_job_the_sitrep_leaves_out(place):
    anchor.main(["job", "test-2", "--pr", "981"])
    anchor.main(["job", "test-3", "--branch", "g/inbox"])
    anchor.main(["job", "old", "--state", "merged"])
    note = place / "sitrep.md"
    note.write_text("PR #981 is waiting. Nothing else.", encoding="utf-8")
    assert anchor.check(note.read_text(encoding="utf-8")) == {"open": 2, "missing": ["test-3"], "net": ""}
    assert anchor.main(["check", "--sitrep", str(note)]) == 3
    note.write_text("PR #981 waits; g/inbox is in CI.", encoding="utf-8")
    assert anchor.main(["check", "--sitrep", str(note)]) == 0


def test_a_longer_number_does_not_name_a_job():
    assert anchor.missing_from("see PR #9810 and g/inbox-2", {"a": {"pr": "981", "branch": "g/inbox"}}) == ["a"]


def test_the_net_s_open_orders_are_jobs(monkeypatch):
    monkeypatch.setattr(anchor, "net_facts", lambda: {"orders": [("claude:aaaa1111@h", "build it", "UP")]})
    assert anchor.check("") == {"open": 1, "missing": ["claude:aaaa1111@h"], "net": ""}


def hook(event, sid):
    return anchor.hook(io.StringIO(json.dumps({"hook_event_name": event, "session_id": sid})))


def test_precompact_and_session_start_give_the_anchor_to_zero_only(capsys):
    anchor.main(["add", "order", "hold the line"])
    capsys.readouterr()
    assert hook("PreCompact", ZERO) == 0
    assert "hold the line" in capsys.readouterr().out
    assert hook("SessionStart", ZERO) == 0
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart" and "hold the line" in out["additionalContext"]
    for event in ("PreCompact", "SessionStart"):
        assert hook(event, OTHER) == 0 and capsys.readouterr().out == ""


def test_a_long_anchor_is_shortened_and_names_its_file():
    for n in range(80):
        anchor.main(["job", f"job-{n:02d}", "--brief", "x" * 400])
    text = anchor.injection()
    assert len(text) <= anchor.LIMIT and "ANCHOR.md" in text and "job-79" in text


def test_the_room_hook_puts_it_back_after_a_compaction_only(monkeypatch):
    count = [0]
    monkeypatch.setattr(anchor, "_compactions", lambda tp: count[0])
    call = {"transcript_path": "t"}
    assert "Zero anchor" in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=1000)
    assert anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=2000) == ""
    count[0] = 1
    assert "Zero anchor" in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=3000)


def test_other_agents_get_it_when_they_hold_the_seat():
    got = hooks.receive("codex", "SessionStart", {"session_id": ZERO}, receive_line=lambda c, e: "")
    assert "Zero anchor" in got["hookSpecificOutput"]["additionalContext"]
    assert hooks.receive("codex", "SessionStart", {"session_id": OTHER}, receive_line=lambda c, e: "") == {}
    assert anchor.inject_for(ZERO, "codex", "UserPromptSubmit") == ""            # unchanged and just given
    assert anchor.inject_for(ZERO, "codex", "UserPromptSubmit", now=10 ** 12)    # long ago: given again


def test_the_comms_check_finds_a_late_report_and_a_job_zero_does_not_name():
    from fieldkit.zero import command
    now = 1_000_000.0
    rec = {"order": {"id": "o1", "objective": "x", "at": now}, "lease_until": now + 600, "sitrep_at": now - 6000,
           "sitrep": {"job": "j"}}
    stations = {"claude:w@H": rec}
    assert command.active(rec), "the fixture has an open order"
    found = command.report_findings(stations, now, anchor_check=lambda: {"missing": ["local_lost"]})
    assert [f["kind"] for f in found] == ["REPORT LATE", "NOT IN SITREP"]
    rec["sitrep_at"] = now - 60
    rec["sitrep"] = {"job": "j"}
    assert command.report_findings(stations, now, anchor_check=lambda: {"missing": []}) == []


def test_the_seat_title_notice_goes_only_to_the_session_the_net_names_as_zero(tmp_path, monkeypatch):
    """2026-12-22: a session listed in rules/permanent_zero.json only so that it is never rotated was told at every
    prompt to rename itself to the seat's title, while the net named another session as Zero."""
    from fieldkit.zero import net as zero_net
    monkeypatch.setattr(anchor, "_compactions", lambda tp: 0)
    tp = tmp_path / "t.jsonl"
    tp.write_text(json.dumps({"type": "custom-title", "customTitle": "Audit repairs"}) + "\n", encoding="utf-8")
    call = {"transcript_path": str(tp)}
    net = {"net": "open", "zero": {"station": f"claude:{ZERO[:8]}@{HOST}"}}
    monkeypatch.setattr(zero_net, "load_net", lambda: net)
    assert "SEAT TITLE LOST" not in anchor.on_zero_event(OTHER, call, "UserPromptSubmit", now=1000)
    assert "SEAT TITLE LOST" in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=1000)
    assert anchor.holds_seat(ZERO, net) and not anchor.holds_seat(OTHER, net)
    assert anchor.holds_seat(OTHER, {}) and anchor.holds_seat(OTHER, {"net": "closed", "zero": net["zero"]})
    monkeypatch.setattr(zero_net, "load_net", lambda: {})          # no net names anyone else: the listed session
    assert "SEAT TITLE LOST" in anchor.on_zero_event(OTHER, call, "UserPromptSubmit", now=2000)


def test_the_seat_title_guard_speaks_when_the_title_is_lost(tmp_path, monkeypatch):
    monkeypatch.setattr(anchor, "_compactions", lambda tp: 0)
    tp = tmp_path / "t.jsonl"
    call = {"transcript_path": str(tp)}
    tp.write_text(json.dumps({"type": "custom-title", "customTitle": "7"}) + "\n", encoding="utf-8")
    assert "SEAT TITLE LOST" in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=1000)
    assert "SEAT TITLE LOST" in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=2000)
    tp.write_text(json.dumps({"type": "custom-title", "customTitle": "[L15-WIN] Zero.Control.Session"}) + "\n",
                  encoding="utf-8")
    assert "SEAT TITLE LOST" not in anchor.on_zero_event(ZERO, call, "UserPromptSubmit", now=3000)


def test_a_session_start_reads_net_and_inbox_once(monkeypatch):
    reads = []
    monkeypatch.setattr(anchor, "inbox_titles", lambda: reads.append("inbox") or [])
    monkeypatch.setattr(anchor, "_compactions", lambda tp: 0)
    assert "Zero anchor" in anchor.on_zero_event(ZERO, {"transcript_path": "t"}, "SessionStart", now=1000)
    assert reads == ["inbox"]


def test_a_room_hook_event_writes_the_anchor_once(monkeypatch):
    """G19.28: write() reads the net and the inbox; the hook that wrote it hands the text on."""
    calls = []
    real = anchor.write
    monkeypatch.setattr(anchor, "_compactions", lambda tp: 0)
    monkeypatch.setattr(anchor, "write", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert "Zero anchor" in anchor.on_zero_event(ZERO, {"transcript_path": "t"}, "UserPromptSubmit", now=1000)
    assert len(calls) == 1


def _record(**facts):
    """Put facts in the ledger in one write (one `anchor add` each would write the file a thousand times)."""
    anchor.save({**anchor.load(), **facts})


def _jobs(n, **fields):
    _record(job={T(i): {"state": "open", "brief": "old job", **fields} for i in range(n)})


def T(n):
    return f"T-20261201-{n:06d}-aaaa"


def test_a_job_whose_task_ended_is_not_listed():
    jobs = {k: {"state": "open"} for k in (T(1), T(2), T(3), "waiting-x")}
    status = {T(1): {"status": "done"}, T(2): {"status": "blocked"}, T(3): {"status": "started"}}
    assert sorted(anchor.open_jobs(jobs, status)) == sorted([T(2), T(3), "waiting-x"])


def test_an_ended_task_still_waiting_on_zero_stays_until_settled():
    jobs = {T(1): {"state": "open"}, T(2): {"state": "open"}}
    back = {"status": "failed", "verdict": "send_back", "pr": "https://x/pull/9"}
    assert T(1) in anchor.open_jobs(jobs, {T(1): back})
    settled = {T(1): back, T(5): {"status": "done", "verdict": "pass", "pr": "https://x/pull/9"}}
    assert T(1) not in anchor.open_jobs(jobs, settled)


def test_task_status_reads_the_old_file_too(tmp_path):
    d = tmp_path / "tasks"
    (d / "tasks.jsonl").write_text('{"id": "T-1", "status": "done"}\nnot json\n', encoding="utf-8")
    (d / "tasks-202612.jsonl").write_text('{"id": "T-2", "status": "failed", "verdict": "send_back"}\n'
                                          '{"id": "T-2", "status": "failed"}\n', encoding="utf-8")
    assert anchor.task_status() == {"T-1": {"status": "done"}, "T-2": {"status": "failed", "verdict": "send_back"}}


def test_a_key_holding_a_pasted_line_is_matched_by_its_task_id():
    key = f"{T(7)} | GitHub runner limits | started"
    assert anchor.task_id(key) == T(7)
    assert anchor.open_jobs({key: {"state": "open"}}, {T(7): {"status": "done"}}) == {}
    assert "UNKNOWN" not in "\n".join(anchor.job_lines({key: {"state": "open"}}, status={T(7): {"status": "blocked"}}))


def test_jobs_without_a_task_record_are_one_counted_line():
    _jobs(5)
    text = anchor.write()
    assert text.count("UNKNOWN: no task record: 5 job(s)") == 1 and "T-20261201-000001" not in text


def test_a_task_of_today_comes_before_forty_undated_jobs():
    jobs = {f"waiting-{i}": {"state": "open"} for i in range(40)}
    jobs["T-20261226-010000-bbbb"] = {"state": "open"}
    lines = anchor.job_lines(jobs, status={"T-20261226-010000-bbbb": {"status": "blocked"}})
    assert lines[0].startswith("- T-20261226-010000-bbbb") and any("11 older job(s) left out" in x for x in lines)


def test_a_thousand_old_jobs_stay_under_the_hook_limit_newest_first(monkeypatch):
    _jobs(1000)
    monkeypatch.setattr(anchor, "task_status", lambda: {T(i): {"status": "started"} for i in range(1000)})
    text = anchor.injection()
    assert len(text) <= anchor.LIMIT
    assert T(999) in text and T(0) not in text
    shown = text.count("- T-20261201-")
    assert 20 < shown <= anchor.SHOWN and f"0 shortened, {1000 - shown} older job(s) left out: `fieldkit zero anchor show --all`" in text


def test_an_earlier_done_task_does_not_hide_a_later_sent_back_one():
    old, new = "T-20261225-010000-aaaa", "T-20261226-010000-bbbb"
    pr = "https://x/pull/9"
    back = {"status": "failed", "verdict": "send_back", "pr": pr}
    done = {"status": "done", "verdict": "pass", "pr": pr}
    assert new in anchor.open_jobs({new: {"state": "open"}}, {old: done, new: back})
    assert old not in anchor.open_jobs({old: {"state": "open"}}, {old: back, new: done})


def test_a_job_zero_closed_with_a_colon_is_not_listed():
    back = {"status": "failed", "verdict": "send_back"}
    jobs = {T(1): {"state": "done: PR 1 merged"}, T(2): {"state": "failed 19:17: restart blocked"}}
    assert list(anchor.open_jobs(jobs, {T(1): back, T(2): back})) == [T(2)]


def test_a_job_recorded_now_comes_before_older_jobs():
    anchor.main(["job", "waiting-old", "--brief", "x"])
    anchor.main(["job", "T-20261201-000001-aaaa", "--brief", "x"])
    data = anchor.load()
    data["job"]["waiting-old"].pop("at")
    anchor.save(data)
    anchor.main(["job", "waiting-new", "--brief", "x"])
    lines = anchor.job_lines(anchor.load()["job"], status={"T-20261201-000001-aaaa": {"status": "started"}})
    assert lines[0].startswith("- waiting-new")


CMD = "`fieldkit zero anchor show --all`"


def _orders(n, first="says one thing."):
    orders = [f"Order {i} {first} " + "More words about it. " * 40 for i in range(1, n + 1)]
    _record(order=orders)
    return orders


def _section(text, title):
    """The lines under one heading, up to the next empty line."""
    lines = text.splitlines()
    start = next(i for i, x in enumerate(lines) if x.startswith(f"## {title}")) + 1
    return lines[start:lines.index("", start)] if "" in lines[start:] else lines[start:]


def _started(monkeypatch, n):
    monkeypatch.setattr(anchor, "task_status", lambda: {T(i): {"status": "started"} for i in range(n)})


def test_a_thousand_jobs_and_sixty_long_orders_show_whole_under_the_limit(monkeypatch):
    _jobs(1000)
    _orders(60)
    _started(monkeypatch, 1000)
    text = anchor.injection()
    assert len(text) <= anchor.LIMIT
    assert _section(text, "Owner's") == [f"{i}. Order {i} says one thing." for i in range(1, 61)] + [
        f"- 60 shortened, 0 left out: {CMD}"]
    assert "Succession order" in text


def test_the_file_keeps_every_order_word_for_word():
    orders = _orders(60)
    assert len(anchor.injection()) <= anchor.LIMIT
    on_disk = (anchor.folder() / "ANCHOR.md").read_text(encoding="utf-8").split("\n")
    for i, order in enumerate(orders, 1):
        assert f"{i}. {order}" in on_disk


def test_a_hundred_orders_with_long_first_sentences_all_keep_a_line():
    _orders(103, "says " + "a long thing and " * 8 + "stops.")
    text = anchor.injection()
    shown = _section(text, "Owner's")
    assert [x.split(" ")[0] for x in shown[:-1]] == [f"{i}." for i in range(1, 104)]
    assert shown[-1] == f"- 103 shortened, 0 left out: {CMD}"
    assert anchor.LIMIT - 200 < len(text) <= anchor.LIMIT, "the orders get all the room the other sections leave"


def test_orders_that_do_not_fit_keep_the_newest_with_their_numbers():
    _orders(400)
    text = anchor.injection()
    *shown, count = _section(text, "Owner's")
    assert len(text) <= anchor.LIMIT and 0 < len(shown) < 400
    assert shown == [f"{i}. Order {i} says one thing." for i in range(401 - len(shown), 401)]
    assert count == f"- {len(shown)} shortened, {400 - len(shown)} left out: {CMD}"


def test_every_section_grown_at_once_stays_under_the_limit(monkeypatch):
    _jobs(1000, brief="b" * 300)
    _orders(400)
    _record(plan=["p" * 3000] * 20, decision=["d" * 500] * 50, succession=["s" * 500] * 50)
    _started(monkeypatch, 1000)
    monkeypatch.setattr(anchor, "inbox_titles", lambda: [f"title {i} " + "t" * 100 for i in range(200)])
    text = anchor.injection()
    assert len(text) <= anchor.LIMIT
    assert f"Seat: claude:{ZERO[:8]}@{HOST}" in text
    for title, counts in (("Master plan", 1), ("Open jobs", 1), ("Owner's", 1), ("Pending", 2), ("Succession", 1)):
        assert sum("left out: " + CMD in x for x in _section(text, title)) == counts, title
    assert "- inbox: title 199 " in text and "- inbox: title 0 " not in text


def test_long_job_lines_stay_in_their_share_newest_first(monkeypatch):
    _jobs(100, branch="fix/" + "b" * 90, pr="https://github.com/someone/Some.Repo/pull/3413", state="started " + "s" * 200)
    _started(monkeypatch, 100)
    _orders(60)
    *shown, count = _section(anchor.injection(), "Open jobs")
    assert sum(len(x) + 1 for x in [*shown, count]) <= anchor.LIMIT * anchor.SHARE["job"] // 100
    assert [x.split(" ")[1] for x in shown] == [T(99 - i) for i in range(len(shown))] and shown
    assert all("Some.Repo#3413" in x for x in shown)
    assert count == f"- {len(shown)} shortened, {100 - len(shown)} older job(s) left out: {CMD}"


def test_the_shown_text_says_which_source_was_not_read(monkeypatch):
    def broken():
        raise OSError
    monkeypatch.setattr(anchor, "inbox_titles", broken)
    _orders(60)
    assert "owner inbox NOT READ: OSError" in anchor.injection()


def test_show_shown_measures_the_hook_text_and_fails_over_the_limit(monkeypatch, capsys):
    _orders(60)
    assert anchor.main(["show", "--shown", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["text"] == anchor.injection() and got["size"] == len(got["text"]) <= got["limit"] == anchor.LIMIT
    monkeypatch.setattr(anchor, "injection", lambda: "x" * (anchor.LIMIT + 1))
    assert anchor.main(["show", "--shown"]) == 3
    assert f"SHOWN: {anchor.LIMIT + 1} of at most {anchor.LIMIT} characters" in capsys.readouterr().out
