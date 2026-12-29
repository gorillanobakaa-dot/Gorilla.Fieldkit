"""G18.108: the plan pull request is sent beside the keeper loop, one at a time, and a refused one loses no row."""
import json
import os

import pytest

from fieldkit.lifecycle import flipship, keeper


class P:
    def __init__(self, repo):
        self.repo = str(repo)
        self.started = []

    def ship_flips(self, files, rows):
        return flipship.start(self.repo, files, rows, lambda argv: self.started.append(argv) or os.getpid(),
                              stamp=f"s{len(self.started)}")


def work(p, cfg, st, ctx):
    """A stand-in for the rule's own work: it closes X1 and hands the change over."""
    if st["rows"]["X1"].get("closed"):
        return []
    st["rows"]["X1"]["closed"] = 1
    ok, why = p.ship_flips({"docs/plan/rows/X1.md": "state: DONE\n"}, ["X1"])
    return [keeper._act("plan_flip", "ship:X1", why, ok)]


@pytest.fixture
def sent(tmp_path):
    p, st = P(tmp_path), {"rows": {"X1": {"job": "J1"}}}
    flipship.rule(p, {}, st, {}, work)
    return p, st


def shipment(p):
    return next(flipship.folder(p.repo).glob("*.json"))


def test_the_rule_starts_a_process_and_ends(sent):
    p, st = sent
    assert len(p.started) == 1 and p.started[0][-1] == str(shipment(p))
    assert json.loads(shipment(p).read_text(encoding="utf-8"))["rows"] == ["X1"]


def test_while_one_is_being_sent_no_second_starts(sent):
    p, st = sent
    st["rows"]["X1"].pop("closed")
    assert flipship.rule(p, {}, st, {}, work, alive=lambda pid: True) == [] and len(p.started) == 1


def test_a_sent_one_is_said_and_forgotten(sent):
    p, st = sent
    flipship._write(shipment(p).with_suffix(".done"), {"ok": True, "why": "PR opened"})
    out = flipship.rule(p, {}, st, {}, work, alive=lambda pid: False)
    assert [a["ok"] for a in out] == [True] and "PR opened" in out[0]["what"]
    assert st["rows"]["X1"]["closed"] and not list(flipship.folder(p.repo).iterdir()) and st["flip_was"] == {}


@pytest.mark.parametrize("result", [{"ok": False, "why": "REFUSED: a gate"}, None])
def test_a_refused_one_or_a_process_that_died_puts_its_rows_back(sent, result):
    p, st = sent
    if result:
        flipship._write(shipment(p).with_suffix(".done"), result)
    moving, said = flipship.settle(p.repo, st, alive=lambda pid: False)
    assert not moving and said[0][1] is False and st["rows"]["X1"] == {"job": "J1"}


def test_the_process_writes_its_result_even_when_it_crashes(tmp_path, monkeypatch):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"files": {"a": "b"}, "rows": ["X1"]}), encoding="utf-8")
    from fieldkit.hog import registry
    monkeypatch.setattr(registry, "count_children", lambda: None)
    monkeypatch.setattr(registry, "note_loop", lambda name, **k: None)
    monkeypatch.setattr(keeper.Ports, "ship_flips_now", lambda self, files, rows: 1 / 0)
    assert flipship.main([str(f)]) == 1
    done = json.loads(f.with_suffix(".done").read_text(encoding="utf-8"))
    assert done["ok"] is False and "ZeroDivisionError" in done["why"]


def test_the_keepers_own_port_starts_the_process_and_does_not_push(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(keeper, "detached", lambda argv, cwd, **k: seen.append(argv) or os.getpid())
    monkeypatch.setattr(keeper.Ports, "ship_flips_now", lambda *a: pytest.fail("the loop waited for the push"))
    assert keeper.Ports(tmp_path).ship_flips({"a": "b"}, ["X1"])[0] and "fieldkit.lifecycle.flipship" in seen[0]


def test_the_looks_between_rules_are_counted_with_their_time(monkeypatch):
    monkeypatch.setattr(keeper, "_look_between", lambda *a: None)
    st, ctx = {}, {}
    keeper.between_rules(None, {}, st, ctx)
    keeper.between_rules(None, {}, st, ctx)
    assert st["between"]["looks"] == 2 and st["between"]["seconds"] >= 0


def test_g19_518_the_shipment_process_counts_its_children_and_writes_its_loop_row(tmp_path, monkeypatch):
    """G19.518 step 3: the process that ships a plan flip is a loop of its own: children counted, one row written."""
    from fieldkit.hog import registry
    from fieldkit.lifecycle import flipship, keeper
    calls = []
    monkeypatch.setattr(registry, "count_children", lambda: calls.append("count"))
    monkeypatch.setattr(registry, "note_loop", lambda name, **k: calls.append(name))
    monkeypatch.setattr(keeper.Ports, "ship_flips_now", lambda self, files, rows: (True, "ok"))
    f = tmp_path / "a.json"
    f.write_text('{"files": [], "rows": ["X"]}', encoding="utf-8")
    assert flipship.main([str(f)]) == 0
    assert calls == ["count", flipship.LOOP]
