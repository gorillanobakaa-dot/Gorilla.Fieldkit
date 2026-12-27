"""G19.196: (each test runs the readers as child programs on the made-up home fixture of the parity tests) the unpriced-session lines of the Python cost readers, caught without the built Rust program (the parity tests
of test_session_parity_w1b.py skip when gorilla-audit is missing, and a mutation proof then proves nothing)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_session_parity_w1b import env, proof, unpriced  # noqa: E402,F401  (the made-up home and the unpriced transcript)


def py(env, module, *args):
    return proof.run([sys.executable, "-m", f"fieldkit.tokens.{module}", *args], env)


def test_unpriced_session_over_the_warning_line_exits_3_in_the_python_reader(unpriced):
    env, log, _ = unpriced
    code, out, err = py(env, "session_cost", str(log), "--warn-usd", "1")
    assert code == 3, (out[-300:], err[-300:])
    assert "COST WARNING" in out and "at most $" in out
    assert py(env, "session_cost", str(log), "--warn-usd", "1000")[0] == 0


def test_unpriced_session_warns_on_the_live_line_of_the_python_reader(unpriced):
    env, log, _ = unpriced
    code, out, err = py(env, "session_cost", str(log), "--live", "--interval", "0", "--polls", "1", "--warn-usd", "1")
    assert code == 0 and "COST WARNING" in out, (out[-300:], err[-300:])


def test_unpriced_day_names_its_models_in_the_python_daily_report(unpriced):
    env, _, day = unpriced
    code, out, err = py(env, "cost_daily", "daily", "--date", day, "--json")
    assert code == 0, err[-300:]
    r = json.loads(out)
    assert r["unpriced_models"] == ["internal-model-x"] and r["usd_at_most"] > r["usd"]


def test_unpriced_cost_report_words_the_upper_bound_in_the_python_reader(unpriced):
    env, _, _ = unpriced
    code, out, err = py(env, "cost_report", "--since", "2026-12-19T00:00:00Z", "--until", "2026-12-23T00:00:00Z", "--mine")
    assert code == 0, err[-300:]
    assert "counted at most, this machine is $" in out and ", internal-model-x)" in out
