"""G13.10 (unhobbling 8, 11, 12): a when-and-why line at every core rule, an elapsed-time line on a long step,
a second opinion from the official tool that is never counted as a pass when it did not run."""
import copy
from pathlib import Path

from fieldkit import rules_lint as L, second_opinion as so
from fieldkit.core import preflight

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ROOT = Path(L.__file__).resolve().parents[1]


def test_every_core_rule_says_when_and_why_and_a_missing_line_is_a_finding():
    data = copy.deepcopy(L.load(ROOT))
    assert not [f for f in L.lint(data, ROOT) if f["kind"] == "whywhen"]
    data["core"][0]["why"] = ""
    data["core"][1]["when"] = "soon"
    found = {(f["kind"], f["rule"]) for f in L.lint(data, ROOT)}
    assert ("whywhen", data["core"][0]["id"]) in found
    assert ("whywhen", data["core"][1]["id"]) in found


def test_why_table_lists_each_rule_with_both_lines():
    data = L.load(ROOT)
    t = L.why_table(data)
    assert len(t) == len(data["core"]) and all("when:" in x and "why:" in x for x in t)


def test_elapsed_line_names_time_against_limit_and_never_says_stop():
    assert "12 of 120 min, 108 min left" in preflight.elapsed_line("t", 12 * 60, 120 * 60)
    over = preflight.elapsed_line("t", 130 * 60, 120 * 60)
    assert "past the limit, still running" in over and "0 min left" in over
    assert "no time limit set" in preflight.elapsed_line("t", 60, None)


def test_sampler_tells_the_elapsed_line_every_tell_s_seconds():
    now = [0.0]
    said = []
    s = preflight.Sampler(ram=lambda: (1, 2), clock=lambda: now[0], tell=said.append, tell_s=300, limit_s=3600,
                          label="suite")
    s.tick(0)
    assert said == []
    now[0] = 301
    s.tick(0)
    now[0] = 400
    s.tick(0)
    assert len(said) == 1 and "5 of 60 min" in said[0]


def test_second_opinion_runs_found_tools_and_reports_missing_ones_as_not_run():
    data = {"k": {"files": ["a"], "tools": [{"name": "have", "argv": ["fieldkit", "x", "{files}"]},
                                           {"name": "gone", "argv": ["no-such-tool-xyz"]}]}}

    class P:
        returncode, stdout = 1, "boom\n"
    out = []
    res = so.run("k", data, runner=lambda *a, **k: P(), say=out.append)
    assert res == [{"name": "have", "verdict": "FINDINGS"}, {"name": "gone", "verdict": "NOT RUN"}]
    assert any("it is not a pass" in x for x in out)


def test_the_repository_second_opinion_data_has_the_prompt_audit_for_the_rules():
    names = [t["name"] for t in so.plan("rules")]
    assert names == ["prompt-audit"] and so.plan("rules")[0]["found"]


def test_done_protocol_steps_1_to_3_only_for_code_changes():
    """G14.102 (unhobbling 8): a job that changed no code skips commit, push and release; a code job keeps them."""
    from fieldkit.lifecycle import protocol
    code = protocol.done_protocol("T-1", headless=True)
    assert "1. commit" in code and "ship push --auto" in code and "1-3 if code changed" in code
    none = protocol.done_protocol("T-1", headless=True, code=False)
    assert "commit" not in none and "ship push" not in none and "release" not in none
    assert "4. `fieldkit size recycle`" in none and "6. exit" in none
