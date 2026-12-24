"""G17.74: a model with no price row never counts as 0 dollars for a decider. The report's usd stays the priced sum;
usd_at_most adds the dearest row of the provider's table for every unpriced call."""
from fieldkit.tokens import session_cost as sc

TABLE = {"suffixes_stripped": [], "providers": {
    "anthropic": {"source": "t", "fetched": "2026-12-22", "models": {
        "m-cheap": [{"input": 1, "output": 5, "cache_read": 0.1}],
        "m-dear": [{"input": 10, "output": 50, "cache_read": 1, "cache_write_5m": 12}]}},
    "openai": {"source": "t", "fetched": "2026-12-22", "models": {"o-1": [{"input": 100, "output": 500, "cache_read": 10}]}}}}


def call(model, provider="anthropic", inp=1000, w5=200, w1=100, read=5000, out=300):
    return {"source": "claude-code", "session": "s", "ts": "2026-12-22T10:00:00Z", "model": model, "provider": provider,
            "input": inp, "cache_write_5m": w5, "cache_write_1h": w1, "cache_read": read, "output": out, "geo": None, "speed": None}


def test_unknown_model_counts_at_the_dearest_row_of_its_own_table():
    c = sc.price_call(call("brand-new"), TABLE)
    # 1000*10 + 200*12 + 100*10 (no 1h price: the row's input) + 5000*1 + 300*50 = 33400 per million
    assert c["usd"] == 0.0 and abs(c["usd_at_most"] - 0.0334) < 1e-12
    s = sc.summarize([c])
    assert s["usd"] == 0.0 and abs(s["usd_at_most"] - 0.0334) < 1e-9 and "brand-new" in s["unpriced"]
    want = (1000 * 100 + 200 * 100 + 100 * 100 + 5000 * 10 + 300 * 500) / 1e6
    o = sc.price_call(call("brand-new", provider="openai"), TABLE)          # another provider: its own table
    assert abs(o["usd_at_most"] - want) < 1e-12
    n = sc.price_call(call("x", provider="nobody"), TABLE)                  # no table: the dearest row of the file
    assert abs(n["usd_at_most"] - want) < 1e-12
    assert "at most $" in sc.cost_words(s) and "brand-new" in sc.cost_words(s)


def test_a_decider_reads_the_upper_bound():
    from fieldkit.tokens import rotate
    base = {"session": "s", "source": "claude-code", "context_last": 1000, "calls": 5, "unpriced_calls": 5,
            "usd": 0.0, "usd_at_most": 90.0}
    cfg = {**rotate.DEFAULTS, "usd_rotate": 75.0}
    out = rotate.judged(dict(base), cfg=cfg, compact=False)
    assert out["level"] != "OK" and "90.00" in " ".join(out["why"])
    quiet = rotate.judged({**base, "usd_at_most": 0.0}, cfg=cfg, compact=False)
    assert quiet["level"] == "OK"


def test_a_known_model_has_no_difference():
    c = sc.price_call(call("m-cheap"), TABLE)
    assert c["usd"] > 0 and c["usd_at_most"] == c["usd"]
    s = sc.summarize([c])
    assert s["usd_at_most"] == s["usd"] and sc.cost_words(s) == "%.2f" % s["usd"]


def test_the_keeper_says_a_new_model_once_per_name(monkeypatch):
    from fieldkit.lifecycle import keeper, profiles
    monkeypatch.setattr(profiles, "check_prices", lambda *a, **k: [])
    monkeypatch.setattr(sc, "unpriced_models_since", lambda *a, **k: ["brand-new", "other-new"])
    st, ctx = {}, {"now": 1000.0, "wake": []}
    keeper.rule_price_check(None, {"every_h": 24}, st, ctx)
    keys = [w["key"] for w in ctx["wake"]]
    assert keys == ["unpriced:brand-new", "unpriced:other-new"] and "price page" in ctx["wake"][0]["next"]


# ---- round 2: every place that decides or reports ----

def test_the_next_order_brake_gets_the_upper_bound_through_the_real_facts(monkeypatch):
    from fieldkit.lifecycle import nextorder
    from fieldkit.tokens import rotate
    monkeypatch.setattr(sc, "resolve", lambda path, ads: (object(), object()))
    monkeypatch.setattr(rotate, "measure", lambda a, p: {"usd": 0.0, "usd_at_most": 90.0, "task": "t", "pushed_prs": []})
    facts = nextorder.Ports().facts("x.jsonl")
    assert facts["usd_at_most"] == 90.0 and facts["usd"] == 0.0


def test_the_budget_lines_read_the_upper_bound():
    from fieldkit.tokens import budget, rotate
    row = {"source": "claude-code", "usd": 0.0, "usd_at_most": 70.0, "context_last": 1000, "compactable": True}
    cfg = {**rotate.DEFAULTS, "usd_rotate": 75.0}
    assert abs(budget.fraction(row, cfg) - 70.0 / 75.0) < 1e-9
    assert "at most $70.00" in budget.used_text(row, cfg)
    known = {**row, "usd": 70.0}
    assert "at most" not in budget.used_text(known, cfg)


def test_the_brain_pause_text_says_at_most():
    from fieldkit.tokens import brain
    assert "at most $80.00" in brain.paused_text(80.0, 75, at_most=True)
    assert "at most" not in brain.paused_text(80.0, 75)


def test_the_keeper_says_a_new_model_once_over_three_passes_and_a_day(monkeypatch):
    from fieldkit.lifecycle import keeper, profiles
    monkeypatch.setattr(profiles, "check_prices", lambda *a, **k: [])
    monkeypatch.setattr(sc, "unpriced_models_since", lambda *a, **k: ["brand-new"])
    monkeypatch.setattr(sc, "has_price_row", lambda n, table=None: False)
    st = {"done": {}, "wake": {}, "woken": {}}
    said = 0
    for now in (1000.0, 1300.0, 1000.0 + 86400 + 10):
        ctx = {"now": now, "wake": [], "watch": [], "actions": [], "led": {}, "dry": True}
        keeper.rule_price_check(None, {"every_h": 24}, st, ctx)
        said += sum(1 for w in ctx["wake"] if w["key"] == "unpriced:brand-new")
        keeper.rule_wake(None, {}, st, ctx)
    assert said == 1
    monkeypatch.setattr(sc, "has_price_row", lambda n, table=None: True)      # a price row appears: the name is forgotten
    monkeypatch.setattr(sc, "unpriced_models_since", lambda *a, **k: [])
    ctx = {"now": 3 * 86400.0, "wake": [], "watch": [], "actions": [], "led": {}, "dry": True}
    keeper.rule_price_check(None, {"every_h": 24}, st, ctx)
    assert "brand-new" not in st["done"]["unpriced_said"]


def test_the_daily_report_prints_both_figures():
    from fieldkit.tokens import cost_daily
    r = {"date": "2026-12-22", "machine": "m", "usd": 10.0, "usd_at_most": 25.5, "sessions": 1, "unpriced_calls": 3,
         "unpriced_models": ["brand-new"], "top": None}
    t = cost_daily.line(r)
    assert "$10.00" in t and "at most $25.50" in t and "brand-new" in t
    assert "at most" not in cost_daily.line({**r, "usd_at_most": 10.0})


def test_the_cost_report_prints_the_upper_bound():
    from fieldkit.tokens import cost_report
    base = {"since": "2026-12-22T00:00", "until": "2026-12-23T00:00", "machine": "m", "peer_machine": "", "days": {},
            "usd_mine": 10.0, "usd_peer": 0.0, "usd_both": 10.0, "peer_days_missing": [], "by_source_mine": {},
            "unpriced_calls": 3, "usd_at_most_mine": 25.5, "unpriced_models": ["brand-new"], "prices_fetched": {}, "bill": None}
    t = cost_report.text(base)
    t = t if isinstance(t, str) else "\n".join(t)
    assert "at most, this machine is $25.50" in t and "brand-new" in t


def test_an_old_spend_cache_entry_is_read_again(tmp_path, monkeypatch):
    import json
    import time
    from fieldkit.lifecycle import costguard
    monkeypatch.setenv("FIELDKIT_COSTGUARD_HOME", str(tmp_path))
    f = tmp_path / "s.jsonl"
    f.write_text("x", encoding="utf-8")
    st = f.stat()
    stamp = [[str(f), st.st_size, int(st.st_mtime)]]

    class Ad:
        name = "claude-code"
        def sessions(self):
            return [f]
        def read(self, p, state):
            return [{"ts": "2026-12-22T10:00:00Z", "provider": "anthropic", "model": "brand-new", "input": 1000, "output": 1000,
                     "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0, "source": "claude-code", "session": "s"}]
    (tmp_path / "spend-files.json").write_text(json.dumps({str(f): {"stamp": stamp, "days": {"anthropic": {"2026-12-22": 0.0}}}}), encoding="utf-8")
    out = costguard.read_spend(now=time.mktime((2026, 12, 23, 0, 0, 0, 0, 0, 0)), adapters=[Ad()])
    assert out["anthropic"]["2026-12-22"] > 0.0


def test_the_paused_brain_is_told_the_upper_bound():
    from fieldkit.tokens import rotate
    text = rotate.paused_line({"usd": 0.0, "usd_at_most": 80.0, "ceiling": 75})
    assert "at most $80.00" in text
    assert "at most" not in rotate.paused_line({"usd": 80.0, "ceiling": 75})


# ---- round 2, after the second review: the readers it named ----

def test_the_job_budget_hook_stops_at_the_upper_bound(tmp_path, monkeypatch):
    from fieldkit.autopilot import budget
    measured = {"usd": 0.0, "usd_at_most": 90.0}
    monkeypatch.setattr(budget, "transcript_summary", lambda t: dict(measured))
    monkeypatch.setattr(budget, "rotate_verdict", lambda t: None)
    budget.start(tmp_path, budget.merge({"cost_usd": 10}))
    why = budget.hook_pre(tmp_path, "Bash", {"command": "make"}, transcript="t.jsonl")
    m = budget._read(tmp_path / "meter.json")
    assert why and "BUDGET EXHAUSTED (cost" in why and "cost at most $90.00 of $10.00" in why
    assert (m["usd"], m["usd_at_most"], m["exhausted"]) == (0.0, 90.0, "cost") and m["mark80"]
    measured.update(usd=5.0, usd_at_most=5.0)                                 # every model has a price: no "at most"
    budget.start(tmp_path, budget.merge({"cost_usd": 10}))
    assert budget.hook_pre(tmp_path, "Bash", {"command": "make"}, transcript="t.jsonl") is None
    assert "at most" not in budget.describe({**budget.DEFAULT, "cost_usd": 10}, budget._read(tmp_path / "meter.json"))


def _run_metered(tmp_path, monkeypatch, runs):
    """Play job attempts: each run is (the agent's own total_cost_usd, the meter's usd, its usd_at_most, how it ended)."""
    import json
    from fieldkit.autopilot import checkpoint, job
    from fieldkit.lifecycle import batchrows
    monkeypatch.setattr(checkpoint, "wip_commit", lambda *a, **k: {})
    monkeypatch.setattr(checkpoint, "handoff", lambda *a, **k: None)
    monkeypatch.setattr(checkpoint, "session_context", lambda *a, **k: 1000)
    monkeypatch.setattr(batchrows, "go_on", lambda *a, **k: [])
    jd, todo, resumed, charged = tmp_path / "job", list(runs), [], []

    def claude(prompt, resume=None, **k):
        own, known, most, subtype = todo.pop(0)
        resumed.append(resume)
        m = json.loads((jd / "meter.json").read_text(encoding="utf-8"))
        (jd / "meter.json").write_text(json.dumps({**m, "usd": known, "usd_at_most": most}), encoding="utf-8")
        return {"rc": 0, "seconds": 1, "result": {"is_error": subtype != "success", "subtype": subtype, "result": "ended",
                                                  "session_id": "S1", "num_turns": 3, "total_cost_usd": own}}
    out = job._run_job(jd, "BRIEF", tmp_path, claude=claude, say=lambda m: None, stop_file=tmp_path / "no-stop",
                       max_rotations=0, on_spend=lambda usd, who: charged.append(usd))
    assert out["status"] == "done", out
    return charged, resumed


def test_a_goal_is_charged_the_upper_bound_when_the_agent_names_no_cost(tmp_path, monkeypatch):
    # the second run resumes the same session: its meter holds the first run's dollars too, counted once
    charged, resumed = _run_metered(tmp_path, monkeypatch, [(None, 0.0, 6.0, "error_max_turns"), (0, 0.0, 10.0, "success")])
    assert resumed == [None, "S1"] and charged == [6.0, 4.0]


def test_a_goal_is_charged_the_agents_own_cost_when_every_call_has_a_price(tmp_path, monkeypatch):
    assert _run_metered(tmp_path, monkeypatch, [(1.5, 2.0, 2.0, "success")])[0] == [1.5]


def test_a_goal_is_charged_the_upper_bound_when_only_some_calls_have_a_price(tmp_path, monkeypatch):
    # 0.50 is the priced part only; the resumed run adds 5.00 to the same session's meter and is charged that, not 65.00
    runs = [(0.5, 0.5, 60.0, "error_max_turns"), (0.25, 0.75, 65.0, "success")]
    assert _run_metered(tmp_path, monkeypatch, runs)[0] == [60.0, 5.0]


def test_a_goal_is_charged_the_agents_own_cost_when_it_is_above_the_upper_bound(tmp_path, monkeypatch):
    assert _run_metered(tmp_path, monkeypatch, [(70.0, 0.5, 60.0, "success")])[0] == [70.0]


def test_the_owner_is_asked_with_the_figure_the_brain_reads():
    from fieldkit.tokens import rotate
    asked = []
    row = {"session": "s", "title": "t", "usd": 0.0, "usd_at_most": 80.0, "ceiling": 75}
    rotate.ask_ceiling(row, add=lambda title, why, *a, **k: asked.append(why))
    rotate.ask_ceiling({**row, "usd": 80.0}, add=lambda title, why, *a, **k: asked.append(why))
    assert "spent at most $80.00." in asked[0] and "spent $80.00." in asked[1]


def test_the_keeper_keeps_a_name_that_only_another_provider_prices(monkeypatch):
    """The real has_price_row: the name has a row under anthropic, the calls came through a provider with no table."""
    from fieldkit.lifecycle import keeper, profiles
    monkeypatch.setattr(profiles, "check_prices", lambda *a, **k: [])
    monkeypatch.setattr(sc, "prices", lambda *a, **k: TABLE)
    assert sc.has_price_row("m-dear") and not sc.price_call(call("m-dear", provider="nobody"), TABLE)["priced"]
    monkeypatch.setattr(sc, "unpriced_models_since", lambda *a, **k: ["m-dear"])
    st, said = {"done": {}, "wake": {}, "woken": {}}, []
    for now in (1000.0, 87410.0, 173820.0):
        ctx = {"now": now, "wake": [], "watch": [], "actions": [], "led": {}, "dry": True}
        keeper.rule_price_check(None, {"every_h": 24}, st, ctx)
        said += [w["key"] for w in ctx["wake"]]
        keeper.rule_wake(None, {}, st, ctx)
    assert said == ["unpriced:m-dear"]


def test_a_one_line_report_says_at_most_only_when_a_price_is_missing():
    assert sc.dollars({"usd": 0.0, "usd_at_most": 90.0}) == "$0.00 (at most $90.00: a model has no price yet)"
    assert sc.dollars({"usd": 3.5, "usd_at_most": 3.5}) == sc.dollars({"usd": 3.5}) == "$3.50"


def test_the_process_list_and_the_board_print_both_figures(monkeypatch):
    from datetime import date
    from fieldkit.lifecycle import aiprocs, board
    from fieldkit.tokens import cost_daily

    class Ad:
        name = "claude-code"
    monkeypatch.setattr(sc, "touched_since", lambda ads, since: [(Ad(), "a"), (Ad(), "b")])
    monkeypatch.setattr(sc, "measure", lambda ad, path, since=None: ([], {"usd": 1.0, "usd_at_most": 20.0}))
    usd, most = aiprocs.spend(adapters=[Ad()])
    assert (usd, most) == ({"Anthropic": 2.0}, {"Anthropic": 40.0})
    row = {"provider": "Anthropic", "kind": "visible", "pid": 1, "agent": "claude", "started_by": "x", "age_s": 1, "rss_mb": 1}
    assert "spend $2.00 (at most $40.00" in "\n".join(aiprocs.render([row], usd, 24, most))
    monkeypatch.setattr(cost_daily, "from_cable", lambda *a, **k: (None, None))
    rows = board.cost_rows(date(2026, 12, 22), measure=lambda d: {"machine": "m", "usd": 1.0, "usd_at_most": 20.0, "sessions": 1, "calls": 2})
    assert "$1.00 (at most $20.00" in rows[0][2]


def test_the_most_expensive_session_is_picked_by_the_upper_bound(tmp_path, monkeypatch):
    from datetime import date
    from fieldkit.tokens import cost_daily
    rows = {"known": (5.0, 5.0), "unpriced": (0.0, 60.0)}

    class Ad:
        name = "generic"
    monkeypatch.setattr(sc, "touched_since", lambda ads, since: [(Ad(), k) for k in rows])
    monkeypatch.setattr(sc, "measure", lambda ad, path, *a: ([1], {"session": path, "title": path, "usd": rows[path][0], "calls": 1,
                        "usd_at_most": rows[path][1], "unpriced": {"brand-new": {"calls": 1}} if path == "unpriced" else {}}))
    r = cost_daily.measure_day(date(2026, 12, 22), [Ad()], plan=tmp_path / "none.md")
    assert r["top"]["session"] == "unpriced" and (r["usd"], r["usd_at_most"]) == (5.0, 65.0)
    assert '"unpriced" $0.00 (at most $60.00' in cost_daily.line(r)


def test_unreadable_cost_is_not_remeasured_while_the_transcript_is_unchanged(tmp_path, monkeypatch):
    import json
    from fieldkit.autopilot import budget
    (tmp_path / "budget.json").write_text(json.dumps({"cost_usd": 5}), encoding="utf-8")
    tr = tmp_path / "t.jsonl"
    tr.write_text("{}\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(budget, "transcript_dollars", lambda p: seen.append(p) or {})
    for _ in range(4):
        budget.hook_pre(tmp_path, "Read", {}, transcript=str(tr), read_tool=True)
    assert len(seen) == 1                      # call 1 only; calls 2-4 see the same size and mtime
    tr.write_text("{}\\n{}\n", encoding="utf-8")
    budget.hook_pre(tmp_path, "Read", {}, transcript=str(tr), read_tool=True)
    assert len(seen) == 2
