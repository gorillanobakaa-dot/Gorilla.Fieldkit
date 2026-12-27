"""G11.40: never pay for a cold wake; an optional spend cap. Every rule here has a case that must be refused."""
import json
import os
import time

import pytest

from fieldkit.lifecycle import costguard as cg

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COSTGUARD_HOME", str(tmp_path / "cg"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr(cg, "is_zero", lambda s: False)


def session(tmp_path, sid="abcdef12-0000", tokens=200_000, model="claude-opus-5-5", idle=7200):
    p = tmp_path / "claude" / "projects" / "proj" / f"{sid}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"message": {"model": model, "usage": {"input_tokens": 10,
                 "cache_read_input_tokens": tokens - 10}}}) + "\n", encoding="utf-8")
    os.utime(p, (NOW - idle, NOW - idle))
    return sid


def test_the_estimate_reads_tokens_model_and_idle_time(tmp_path):
    m = cg.measure(session(tmp_path), NOW)
    assert (m["tokens"], m["model"], int(m["idle_s"])) == (200_000, "claude-opus-5-5", 7200)
    assert cg.price(1_000_000, "claude-opus-5-5") > cg.price(1_000_000, "claude-sonnet-5-5") > 0


@pytest.mark.parametrize("tokens, model, idle, allowed", [
    (200_000, "claude-sonnet-5-5", 7200, False),   # over 100k
    (150_000, "claude-sonnet-5-5", 600, True),     # warm: up to 400k re-reads from the cache (owner, 2026-12-13)
    (390_000, "claude-sonnet-5-5", 3500, True),    # warm, just under the hour and under 400k
    (450_000, "claude-sonnet-5-5", 600, False),    # over 400k even while warm
    (150_000, "claude-sonnet-5-5", 3700, False),   # the same size cold: over 100k
    (20_000, "claude-opus-5-5", 7200, False),      # cold Opus, whatever the size
    (20_000, "claude-fable-5-1", 7200, False),
    (20_000, "claude-sonnet-5-5", 7200, True),     # cold but small and cheap
    (20_000, "claude-opus-5-5", 600, True),        # warm
    (500_000, "claude-opus-5-5", 5, True),         # working right now: not a wake
])
def test_which_wakes_are_refused(tmp_path, tokens, model, idle, allowed):
    sid = session(tmp_path, tokens=tokens, model=model, idle=idle)
    assert cg.guard(f"claude:{sid[:8]}@HOST", now=NOW)["allow"] is allowed


def test_a_refused_wake_starts_one_fresh_job_with_the_handover_and_logs_the_saving(tmp_path):
    sid = session(tmp_path)
    cg.retire(sid, branch="feat/x", pr=7, left="finish the docs", now=NOW)
    started = []

    def start(brief, pol, cwd=""):
        started.append((brief.read_text(encoding="utf-8"), pol["fresh"]["model"]))
        return {"id": "T-1"}

    first = cg.guard(sid, "fix the test", now=NOW, start=start)
    again = cg.guard(sid, "fix the test", now=NOW, start=start)
    assert not first["allow"] and first["fresh"]["job"] == "T-1" and first["saved_usd"] > 0
    assert again["fresh"]["started"] is False and len(started) == 1       # no flood
    text, model = started[0]
    assert "finish the docs" in text and "feat/x" in text and "fix the test" in text and model == "sonnet"


def test_the_daily_limit_of_fresh_jobs_keeps_the_brief_and_starts_nothing(tmp_path):
    n = cg.policy()["fresh"]["max_per_day"]
    start = lambda *a: {"id": "T"}                                        # noqa: E731
    results = [cg.fresh_job("abcdef12", f"task {i}", "x", NOW, start=start) for i in range(n + 1)]
    assert [r["started"] for r in results] == [True] * n + [False]
    assert os.path.isfile(results[-1]["brief"])


def test_a_note_that_found_no_place_is_started_by_a_later_sweep_never_lost(tmp_path):
    """G14.47: the daily limit used to leave the brief on disk and tell the sender not to send again: the note was lost."""
    n = cg.policy()["fresh"]["max_per_day"]
    started = []
    start = lambda *a: started.append(a) or {"id": "T"}                   # noqa: E731
    results = [cg.fresh_job("abcdef12", f"task {i}", "x", NOW, start=start) for i in range(n + 1)]
    assert results[-1]["started"] is False and len(started) == n
    assert cg.start_pending(NOW + 60, start=start) == []                  # still no place today
    cg.sweep(NOW + 90000, {}, start=start)                                # the sweep itself starts it, no one else asks
    assert len(started) == n + 1
    assert cg.start_pending(NOW + 90001, start=start) == []               # once


def test_a_sweep_starts_the_waiting_note_when_a_place_is_free(tmp_path):
    """G17.103: the sweep itself must call start_pending; the test above calls start_pending directly and missed a removed call."""
    n = cg.policy()["fresh"]["max_per_day"]
    started = []
    start = lambda *a: started.append(a) or {"id": "T"}                   # noqa: E731
    for i in range(n + 1):
        cg.fresh_job("abcdef12", f"task {i}", "x", NOW, start=start)
    assert len(started) == n
    cg.sweep(NOW + 90000, stations={}, start=start)
    assert len(started) == n + 1


def test_a_retired_session_is_never_woken_even_when_small_and_warm(tmp_path):
    sid = session(tmp_path, tokens=1000, model="claude-haiku-5-5", idle=600)
    assert cg.guard(sid, now=NOW)["allow"]
    cg.retire(sid, now=NOW)
    assert not cg.guard(sid, now=NOW)["allow"]


def test_sweep_names_the_quiet_and_retires_nobody(tmp_path):
    old, new = session(tmp_path, "aaaaaaaa-1", idle=7200), session(tmp_path, "bbbbbbbb-1", idle=60)
    stations = {f"claude:{s[:8]}@H": {} for s in (old, new)}
    seen = cg.sweep(NOW, stations)
    assert [r["session"] for r in seen] == ["claude:aaaaaaaa@H"] and seen[0]["quiet_min"] == 120 and seen[0]["usd"] > 0
    assert not cg.retired(old)                                            # paused for two hours is not finished
    cg.retire(old, now=NOW)
    assert cg.sweep(NOW, stations) == []                                  # retired by name: not named again


def test_send_message_to_a_cold_session_is_refused(tmp_path):
    sid = session(tmp_path, idle=10 ** 8)
    cg.retire(sid, now=NOW)                                  # retired: its follow-up may go to a fresh job
    call = {"tool_name": "SendMessage", "tool_input": {"to": f"claude:{sid[:8]}@H", "message": "status?"}}
    why = cg.send_refusal(call, start=lambda *a: {"id": "T-9"})
    assert "COST GUARD" in why and "T-9" in why
    assert cg.send_refusal({"tool_name": "Bash", "tool_input": {}}) is None


def test_this_session_is_retired_when_its_pr_is_queued():
    cg.retire_current([12], NOW, env={"CLAUDE_CODE_SESSION_ID": "cccccccc-2"})
    assert cg.retired("claude:cccccccc@H")["pr"] == "#12"


def test_a_retired_session_with_no_folder_on_record_is_not_archivable():
    cg.retire("dddddddd-1", now=NOW)
    assert cg.safe_to_archive("dddddddd-1") is False
    assert cg.safe_to_archive("eeeeeeee-1") is False


def days(today, *past):
    return {"anthropic": {cg._day(NOW): today, **{cg._day(NOW - (i + 1) * 86400): v for i, v in enumerate(past)}}}


CAPPED = {"daily_usd": 10, "monthly_usd": 100}


def capped_policy():
    pol = cg.policy()
    pol["caps"].update(CAPPED)
    return pol


def test_the_caps_and_the_velocity_breaker_trip():
    pol = capped_policy()
    assert cg.over(days(1), NOW, pol) == []
    assert "daily cap" in cg.over(days(11), NOW, pol)[0]
    assert any("monthly" in x for x in cg.over({"openai": {cg._day(NOW): 101}}, NOW, pol))
    assert "velocity" in cg.over(days(9, 1, 1, 1), NOW, pol)[0]
    assert cg.over(days(9, 8, 8, 8), NOW, pol) == []


def test_no_cap_is_the_default_and_never_brakes():
    assert cg.policy()["caps"]["daily_usd"] == cg.policy()["caps"]["monthly_usd"] == 0
    assert cg.brake(NOW, spend=days(5000, 1, 1, 1)) == []
    cg.require_money(NOW)


def test_over_a_set_cap_refuses_and_files_nothing(monkeypatch):
    from fieldkit.autopilot import inbox
    filed = []
    monkeypatch.setattr(inbox, "add", lambda *a, **k: filed.append(a))
    assert cg.brake(NOW, capped_policy(), spend=days(50))
    monkeypatch.setattr(cg, "brake", lambda now=None: ["anthropic: too much"])
    with pytest.raises(ValueError, match="MONEY BRAKE"):
        cg.require_money(NOW)
    assert filed == []


def test_only_a_person_changes_the_cap():
    with pytest.raises(PermissionError):
        cg.set_caps(500, 5000, tty=False)
    cg.set_caps(20, 200, tty=True)
    assert cg.policy()["caps"]["daily_usd"] == 20
    cg.set_caps(0, 0, tty=True)
    assert not cg.capped(cg.policy())


def test_a_resume_with_a_big_context_goes_fresh():
    from fieldkit.autopilot import checkpoint
    cp = {"attempts": 1, "session_id": "s", "ended_at": time.time()}
    assert checkpoint.resume_mode(cp, context=50_000) == ("session", "s")
    assert checkpoint.resume_mode(cp, context=110_000) == ("checkpoint", None)


def test_runner_loss_and_shard_timeout_are_known_flaky():
    from fieldkit.method import strikes
    assert strikes.infra(["The hosted runner lost communication with the server."])
    assert strikes.infra(["##[error]The job running on runner GitHub Actions 3 has exceeded the maximum execution time of 30 minutes."])
    assert not strikes.infra(["FAILED tests/test_x.py::test_y", "The runner has received a shutdown signal"])


# -- the call sites -----------------------------------------------------------------------------------------------------
def refuse(*a, **k):
    return {"allow": False, "why": "cold"}


def test_the_tool_hook_asks_the_guard_for_send_tools_only(monkeypatch):
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(cg, "send_refusal", lambda call: "COST GUARD: no")
    assert toolrouter._coldwake({"tool_name": "SendMessage"}) == "COST GUARD: no"
    assert toolrouter._coldwake({"tool_name": "Bash"}) is None


def test_zero_send_does_not_wake_what_the_guard_refuses(monkeypatch):
    from fieldkit.zero import net
    monkeypatch.setattr(net, "zero_of", lambda n: "claude:zzzzzzzz@H")
    monkeypatch.setattr(cg, "guard", refuse)
    res = net.wake_claude_session({"to": "claude:abcdef12@H", "text": "hi"}, {})
    assert res["ok"] is False and "cost guard" in res["detail"]


def test_the_ear_supervisor_wakes_only_what_the_guard_allows(monkeypatch):
    from fieldkit.peers import ear_wake
    items = [{"station": s, "host_session": "", "id": s, "at": ""} for s in ("cold", "warm")]
    monkeypatch.setattr(ear_wake, "scan", lambda now=None: ("zero", items))
    monkeypatch.setattr(ear_wake, "load_woken", set)
    monkeypatch.setattr(ear_wake, "save_woken", lambda done: None)
    monkeypatch.setattr(cg, "guard", lambda s, t="": {"allow": s == "warm"})
    sent = []
    assert [w["id"] for w in ear_wake.run(send=sent.append)] == ["warm"] and len(sent) == 1


def test_the_keeper_starts_waiting_notes_and_never_retires_a_session_on_idle_time(monkeypatch):
    from fieldkit.lifecycle import keeper
    assert "retire_idle" not in keeper.RULES and "start_pending" in keeper.RULES

    class P:
        def start_pending(self):
            return ["h1", "h2"]

    acts = keeper.rule_start_pending(P(), {}, {}, {"now": NOW})
    assert acts and "2 waiting note" in str(acts)
    monkeypatch.setattr(cg, "sweep", lambda *a, **k: pytest.fail("the keeper retired sessions on idle time"))
    monkeypatch.setattr(cg, "start_pending", lambda *a, **k: [])
    assert keeper.Ports.start_pending(None) == []


def test_a_retired_safe_session_archives_without_a_sitrep(monkeypatch):
    from fieldkit.lifecycle import sitrepgate
    call = {"tool_name": "mcp__x__archive_session", "tool_input": {}, "session_id": "s1", "transcript_path": ""}
    monkeypatch.setattr(cg, "safe_to_archive", lambda s: False)
    assert "ARCHIVE REFUSED" in sitrepgate.archive_refusal(call)
    monkeypatch.setattr(cg, "safe_to_archive", lambda s: True)
    assert sitrepgate.archive_refusal(call) is None


def test_a_real_job_start_passes_the_money_brake(monkeypatch):
    from fieldkit.lifecycle import tasks
    asked = []
    monkeypatch.setattr(cg, "require_money", asked.append)
    tasks.money_gate(None, NOW)
    tasks.money_gate(print, NOW)
    assert asked == [NOW]


def test_the_command_is_on_the_command_line(monkeypatch):
    from fieldkit import cli
    monkeypatch.setattr(cg, "main", lambda argv: 42 if argv == ["sweep"] else 0)
    assert cli.main(["costguard", "sweep"]) == 42


# -- I-75: a wake never forks a second worker on work a live session holds ------------------------------------------
def test_a_busy_session_gets_its_note_queued_and_no_job_starts(tmp_path, monkeypatch):
    sid = session(tmp_path, tokens=300_000, idle=4000)        # cold and over 100k, not retired: alive, holding its branch
    started = []
    g = cg.guard(f"claude:{sid[:8]}@H", "check PR 7", now=NOW, start=lambda *a: started.append(a) or {"id": "T-1"},
                 stations={})
    assert not g["allow"] and g["queued"] == f"claude:{sid[:8]}@H" and "fresh" not in g and not started
    real = cg.guard
    monkeypatch.setattr(cg, "guard", lambda to, task, start=None: real(to, task, now=NOW, start=start, stations={}))
    why = cg.send_refusal({"tool_name": "SendMessage", "tool_input": {"to": f"claude:{sid[:8]}@H", "message": "x"}},
                          start=lambda *a: started.append(a) or {"id": "T-2"})
    assert "no second worker" in why and "fieldkit zero send --to" in why and not started


def test_a_retired_session_whose_folder_a_live_station_works_in_queues_for_that_station(tmp_path):
    sid = session(tmp_path)
    cg.retire(sid, branch="feat/x", cwd=str(tmp_path / "wt"), now=NOW)
    live = {"claude:bbbbbbbb@H": {"cwd": str(tmp_path / "wt")}, f"claude:{sid[:8]}@H": {"cwd": str(tmp_path / "wt")}}
    started = []
    g = cg.guard(sid, "fix it", now=NOW, start=lambda *a: started.append(a) or {"id": "T-3"}, stations=live)
    assert g["queued"] == "claude:bbbbbbbb@H" and not started
    g = cg.guard(sid, "fix it", now=NOW, start=lambda *a: started.append(a) or {"id": "T-3"},
                 stations={"claude:bbbbbbbb@H": {"cwd": str(tmp_path / "other")}})
    assert g["fresh"]["started"] and len(started) == 1        # nobody holds the folder: the fresh job may take it


def test_zero_send_to_a_busy_session_says_queued(monkeypatch):
    from fieldkit.zero import net
    monkeypatch.setattr(net, "zero_of", lambda n: "claude:zzzzzzzz@H")
    monkeypatch.setattr(cg, "guard", lambda *a, **k: {"allow": False, "why": "300k tokens", "queued": "claude:abcdef12@H"})
    res = net.wake_claude_session({"to": "claude:abcdef12@H", "text": "hi"}, {})
    assert res["ok"] is False and res["queued"] == "claude:abcdef12@H" and "queued for a busy session" in res["detail"]


def test_a_flat_subscription_never_trips_a_dollar_brake():
    """G11.45 memory max-plan-not-api-credits: on a flat plan dollars are not the limit, whatever caps are set."""
    pol = capped_policy()
    pol["billing"] = "api"
    assert cg.capped(pol) and cg.over(days(500), NOW, pol)
    pol["billing"] = "subscription"
    assert not cg.capped(pol)
    assert cg.over(days(500), NOW, pol) == [] and cg.brake(NOW, pol, spend=days(500)) == []


def test_seat_list_is_read_from_the_checkout_when_installed(tmp_path, monkeypatch):
    """P139: an installed wheel has no rules/ next to the code: the seat file comes from the checkout (rules_root)."""
    (tmp_path / "chk" / "rules").mkdir(parents=True)
    (tmp_path / "chk" / "rules" / "permanent_zero.json").write_text(json.dumps({"transcripts": ["12345678-aaaa"]}), encoding="utf-8")
    from fieldkit.core import rulesroot
    monkeypatch.setattr(rulesroot, "rules_root", lambda *a, **k: tmp_path / "chk")
    assert cg.is_seat("claude:12345678-aaaa@H") is True


def test_one_listing_finds_what_the_search_per_session_found(tmp_path, monkeypatch):
    """2026-12-22: a keeper pass walked every project folder again for each of 2500 sessions (141 s)."""
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setattr(cg.Path, "home", lambda: tmp_path / "home")
    sids = [session(tmp_path, s) for s in ("aaaaaaaa-1", "bbbbbbbb-1")]
    newer = tmp_path / "claude" / "projects" / "other" / "aaaaaaaa-2.jsonl"
    newer.parent.mkdir(parents=True)
    newer.write_text("{}\n", encoding="utf-8")
    os.utime(newer, (NOW, NOW))
    roll = tmp_path / "codex" / "sessions" / "2026" / "12" / "rollout-2026-12-22-cccccccc-9.jsonl"
    roll.parent.mkdir(parents=True)
    roll.write_text("{}\n", encoding="utf-8")
    ask = [f"claude:{s[:8]}@H" for s in sids] + ["codex:cccccccc@H", "claude:dddddddd@H", "x"]
    got = cg.transcripts(ask)
    assert got == {s: cg.transcript(s) for s in ask if cg.transcript(s)} and len(got) == 3
    assert got["claude:aaaaaaaa@H"] == newer                             # the newest of two


def test_a_sweep_searches_the_folders_once(tmp_path, monkeypatch):
    stations = {f"claude:{session(tmp_path, s, idle=60)[:8]}@H": {} for s in ("aaaaaaaa-1", "bbbbbbbb-1")}
    monkeypatch.setattr(cg, "transcript", lambda *a, **k: pytest.fail("searched for one session"))
    assert cg.sweep(NOW, stations) == []


def test_g19_264_a_waiting_brief_is_swept_counted_and_a_failed_start_is_logged(tmp_path):
    n = cg.policy()["fresh"]["max_per_day"]
    ok = lambda *a: {"id": "T"}                                           # noqa: E731
    for i in range(n + 1):
        cg.fresh_job("abcdef12", f"task {i}", "x", NOW, start=ok)
    cg.start_pending(NOW + 60, start=ok)
    cg.start_pending(NOW + 120, start=ok)
    waits = list(cg.rows("waiting"))
    assert len(waits) == 1 and waits[0]["count"] == 1                     # counted once, not at every pass

    def broken(*a):
        raise RuntimeError("no place")
    cg.start_pending(NOW + 90000, start=broken)
    cg.start_pending(NOW + 90060, start=broken)
    fails = list(cg.rows("start_failed"))
    assert len(fails) == 1 and "no place" in fails[0]["error"]            # the reason is written, once a day
    assert cg.start_pending(NOW + 90100, start=ok)                        # still pending: it starts when it can
