"""fieldkit models scorecard --cost: the money per finished job, from small made-up records.

Inside Fieldkit the module is fieldkit.lifecycle.scorecard_cost; in the standalone copy it lies next to this file.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

try:
    from fieldkit.lifecycle import scorecard as sc, scorecard_cost as cc
except ImportError:
    sys.path.insert(0, str(Path(__file__).parent))
    import scorecard as sc
    import scorecard_cost as cc

SONNET, OPUS, HAIKU = "claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"
NOW = dt.datetime(2026, 3, 10, tzinfo=dt.timezone.utc)
SINCE = NOW - dt.timedelta(days=30)
CFG = sc.config()
TABLE = cc.prices()
MILLION = 1_000_000


def reply(mid, model, effort="medium", inp=0, out=0, write=0, read=0, at="2026-03-02T10:00:00Z"):
    return {"type": "assistant", "timestamp": at, "effort": effort,
            "message": {"id": mid, "model": model, "content": [],
                        "usage": {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
                                  "cache_creation_input_tokens": write,
                                  "cache_creation": {"ephemeral_1h_input_tokens": write}}}}


class World:
    """A ledger and transcripts in one folder."""

    def __init__(self, root):
        self.root, self.tasks, self.sessions, self.n = Path(root), {}, [], 0

    def job(self, plan, replies, status="done", title="fix the bug", at="2026-03-02 09:00:00", stitle=""):
        self.n += 1
        tid = f"T-20260302-0900{self.n:02d}-abcdef"
        self.tasks[tid] = {"id": tid, "title": title, "plan": plan, "status": status, "at": at, "project": "p"}
        if replies is not None:
            folder = self.root / f"wt-job-{tid}"
            folder.mkdir(parents=True)
            path = folder / f"s{self.n}.jsonl"
            lines = [{"type": "user", "message": {"content": "do it"}, "timestamp": replies[0]["timestamp"]}]
            if stitle:
                lines.append({"type": "custom-title", "customTitle": stitle})
            path.write_text("\n".join(json.dumps(r) for r in lines + replies), encoding="utf-8")
            self.sessions.append(sc.read_transcript(path))
        return tid

    def records(self):
        return {"tasks": self.tasks, "sessions": self.sessions, "desktop": {}, "github": {}}

    def data(self):
        cc.report(sc, self.records(), CFG, NOW, SINCE, self.root / "out")
        return cc.report(sc, self.records(), CFG, NOW, SINCE, self.root / "out")


def row(data, table="owner", kind="python-fix"):
    return next(r for r in data["tables"][table] if r["Category"] == kind)


def scenario(w):
    """One pass ($0.20 of sonnet), one chain failed on sonnet and finished on opus, one job started on opus."""
    w.job("P1", [reply("a", SONNET, out=20_000)])
    w.job("P2", [reply("b", SONNET, out=30_000)], status="failed", title="fix the crash")
    w.job("P2", [reply("c", OPUS, write=100_000, out=10_000)], title="fix the crash")
    w.job("P3", [reply("d", OPUS, out=50_000)], title="fix the hang")


def test_prices_by_hand():
    price = cc.price_of(TABLE, OPUS)
    tok = cc.tokens(reply("x", OPUS, inp=MILLION, out=MILLION, write=MILLION, read=MILLION)["message"]["usage"])
    assert cc.dollars(tok, price) == pytest.approx(4 + 20 + 8 + 0.2)
    assert cc.price_of(TABLE, "claude-opus-5-5[1m]") == price
    assert cc.price_of(TABLE, "claude-sonnet-5-5-20260101") == cc.price_of(TABLE, SONNET)
    assert cc.price_of(TABLE, "some-other-model") is None


def test_a_long_haiku_prompt_costs_the_over_price():
    price = cc.price_of(TABLE, HAIKU)
    small = {"input": 1000, "output": 1000, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0}
    big = dict(small, input=200_000)
    assert cc.dollars(small, price) == pytest.approx((1000 * 0.1 + 1000 * 0.5) / 1e6)
    assert cc.dollars(big, price) == pytest.approx((200_000 * 0.5 + 1000 * 2.5) / 1e6)


def test_the_owners_formulas(tmp_path):
    w = World(tmp_path)
    scenario(w)
    r = row(w.data())
    c_sp, c_sf, c_esc = 0.2, 0.3, (100_000 * 8 + 10_000 * 20) / 1e6
    assert (r["N"], r["N_pass"], r["N_fail"], r["N_o_dir"]) == (2, 1, 1, 1)
    assert r["p_f"] == 0.5
    assert r["C_sp"] == pytest.approx(c_sp)
    assert r["C_sf"] == pytest.approx(c_sf)
    assert r["C_o_esc_tot"] == pytest.approx(c_esc)              # the first turn was read in: nothing added
    assert r["C_o_base"] == pytest.approx(c_esc)                 # one direct job only: the upper bound
    e_a = 0.5 * c_sp + 0.5 * (c_sf + c_esc)
    assert r["E_A"] == pytest.approx(e_a)
    assert r["p_f_star"] == pytest.approx((c_esc - c_sp) / (c_esc + c_sf - c_sp))
    assert r["Total_Savings"] == pytest.approx(2 * (e_a - c_esc))
    assert r["Waste_Sonnet"] == pytest.approx(c_sf)
    assert r["Waste_Ctx"] == pytest.approx(200_000 * 8 / 1e6)
    assert r["Route"] == "SONNET_FIRST"
    assert r["Flags"] == ["LOW_SAMPLE", "BIASED_CO", "CTX_INCLUDED"]


def test_ten_direct_jobs_give_the_direct_cost_and_the_route(tmp_path):
    w = World(tmp_path)
    scenario(w)
    for i in range(9):
        w.job(f"D{i}", [reply(f"d{i}", OPUS, out=1000)], title=f"fix thing number {i} alpha{i} beta{i}")
    r = row(w.data())
    assert r["N_o_dir"] == 10 and "BIASED_CO" not in r["Flags"]
    assert r["C_o_base"] == pytest.approx((50_000 * 20 + 9 * 1000 * 20) / 10 / 1e6)
    assert r["Route"] == "DIRECT_OPUS" and r["Total_Savings"] > 0


def test_a_restart_that_read_nothing_in_gets_the_context_added(tmp_path):
    w = World(tmp_path)
    w.job("P2", [reply("b", SONNET, out=30_000)], status="failed")
    w.job("P2", [reply("c", OPUS, read=100_000, out=10_000)])
    r = row(w.data())
    assert r["C_o_esc_tot"] == pytest.approx((100_000 * 0.2 + 10_000 * 20) / 1e6 + 1.6)
    assert "CTX_ADDED" in r["Flags"]


def test_no_record_is_no_number(tmp_path):
    w = World(tmp_path)
    w.job("P1", [reply("a", SONNET, out=20_000)])
    data = w.data()
    r = row(data)
    assert r["E_A"] == pytest.approx(0.2) and r["E_B"] is None and r["Total_Savings"] is None
    assert r["Route"] is None and "NO_DATA" in r["Flags"]
    assert data["route"]["python-fix"] == "n/a"
    assert "| n/a |" in (tmp_path / "out" / "cost.routing.md").read_text(encoding="utf-8")


def test_a_try_without_tokens_leaves_the_chain_out(tmp_path):
    w = World(tmp_path)
    w.job("P1", None, status="failed")
    w.job("P1", [reply("a", SONNET, out=20_000)])
    data = w.data()
    assert data["chains"] == 0 and data["left_out"] == {"a try has no token record": 1}


def test_a_running_job_is_not_counted_as_never_finished(tmp_path):
    w = World(tmp_path)
    w.job("P1", [reply("a", SONNET, out=20_000)], status="started")
    data = w.data()
    assert data["chains"] == 0 and data["left_out"] == {"still open, no result yet": 1}


def test_a_message_on_two_lines_is_paid_once(tmp_path):
    w = World(tmp_path)
    w.job("P1", [reply("a", SONNET, out=5_000), reply("a", SONNET, out=20_000)])
    assert row(w.data())["C_sp"] == pytest.approx(0.2)


def test_subagent_tokens_are_part_of_the_job(tmp_path):
    w = World(tmp_path)
    w.job("P1", [reply("a", SONNET, out=20_000)])
    sub = Path(w.sessions[0]["path"]).with_suffix("") / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text(json.dumps(reply("z", HAIKU, out=100_000)), encoding="utf-8")
    assert row(w.data())["C_sp"] == pytest.approx(0.2 + 0.05)


@pytest.mark.parametrize("stitle, at", [("[PC] Zero (command post)", "2026-03-02 09:00:00"),
                                        ("work", "2026-03-02 12:00:00")])       # began before the job was given out
def test_a_session_that_only_names_the_job_is_not_its_work(tmp_path, stitle, at):
    w = World(tmp_path)
    w.job("P1", [reply("a", SONNET, out=20_000)], stitle=stitle, at=at)
    assert w.data()["chains"] == 0


def test_the_money_table(tmp_path):
    w = World(tmp_path)
    w.job("P2", [reply("b", SONNET, out=30_000)], status="failed")
    w.job("P2", [reply("c", OPUS, write=100_000, out=10_000)])
    w.job("P9", [reply("e", SONNET, out=10_000)], status="failed", title="fix the leak gamma delta")
    data = w.data()
    r = data["real"][0]
    assert (r["chains"], r["finished"], r["never"], r["tries_max"]) == (2, 1, 1, 2)
    assert r["spent"] == pytest.approx(0.3 + 1.0 + 0.1)
    assert r["per_finished"] == pytest.approx(1.4)               # the money of the dead chain stays on top
    assert r["wasted"] == pytest.approx(0.4)
    assert r["reread"] == pytest.approx(0.8)
    text = (tmp_path / "out" / "cost.routing.md").read_text(encoding="utf-8")
    assert "- sonnet-medium>opus-medium: 1 chains, 1 finished, $1.30 per finished job" in text
    assert text.index("Real money") < text.index("| Category | N |")


def test_the_haiku_ladder_and_the_opus_high_table(tmp_path):
    w = World(tmp_path)
    w.job("H", [reply("a", HAIKU, out=100_000)], status="failed")
    w.job("H", [reply("b", SONNET, out=30_000)], status="failed")
    w.job("H", [reply("c", OPUS, write=100_000)])
    w.job("S", [reply("d", SONNET, out=30_000)], status="failed", title="fix the storm epsilon")
    w.job("S", [reply("e", OPUS, "high", write=100_000)], title="fix the storm epsilon")
    data = w.data()
    haiku = row(data, "haiku")
    assert haiku["N_fail"] == 1 and haiku["C_sf"] == pytest.approx(0.05 + 0.3)
    assert haiku["Waste_Ctx"] == pytest.approx(2 * 1.6)          # two steps up, two cold reads
    high = row(data, "opus_high")
    assert high["N_fail"] == 1 and high["C_o_esc_tot"] == pytest.approx(0.8)
    assert row(data)["N_fail"] == 0 if data["tables"]["owner"][0]["Category"] == "python-fix" else True


def test_the_total_row_and_the_order(tmp_path):
    w = World(tmp_path)
    scenario(w)
    w.job("T", [reply("t1", SONNET, out=30_000)], status="failed", title="test run one zeta")
    w.job("T", [reply("t2", OPUS, write=200_000)], title="test run one zeta")
    rows = w.data()["tables"]["owner"]
    assert rows[-1]["Category"] == "TOTAL" and rows[-1]["N"] == 3
    assert rows[-1]["Total_Savings"] == pytest.approx(sum(r["Total_Savings"] for r in rows[:-1]))
    savings = [r["Total_Savings"] for r in rows[:-1]]
    assert savings == sorted(savings, reverse=True)


def test_the_standalone_copy_prices_without_fieldkit(tmp_path):
    if not (Path(sc.__file__).parent / "scorecard_standalone").is_dir():
        pytest.skip("this is the standalone copy")
    target = tmp_path / "tool"
    names = sc.export(target)
    assert {"scorecard_cost.py", "prices.json"} <= set(names)
    out = tmp_path / "out"
    out.mkdir()
    (out / "github.json").write_text("{}", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "CLAUDE_CONFIG_DIR")}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path), APPDATA=str(tmp_path), LOCALAPPDATA=str(tmp_path))
    r = subprocess.run([sys.executable, "-s", str(target / "scorecard.py"), "--cost", "--offline", "--out", str(out)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "cost.routing.md").is_file() and (out / "cost.routing.yaml").is_file()


def test_start_rows_group_by_first_try():
    from fieldkit.lifecycle import scorecard_cost as sc
    t = lambda f, e, c: {"family": f, "effort": e, "cost": c}  # noqa: E731
    chains = [{"tries": [t("sonnet", "low", 1.0)], "finished": True, "total": 1.0},
              {"tries": [t("sonnet", "low", 1.0), t("opus", "high", 3.0)], "finished": False, "total": 4.0},
              {"tries": [t("opus", "high", 2.0)], "finished": True, "total": 2.0}]
    rows = {r["Start"]: r for r in sc.start_rows(chains)}
    assert rows["sonnet-low"]["spent"] == 5.0 and rows["sonnet-low"]["per_finished"] == 5.0
    assert rows["opus-high"]["per_finished"] == 2.0
