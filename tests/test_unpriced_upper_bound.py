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
