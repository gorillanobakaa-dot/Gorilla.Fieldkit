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
