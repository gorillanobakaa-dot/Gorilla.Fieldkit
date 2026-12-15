"""G15.32 (owner yes, inbox 513, 2026-12-15): the plan-item lock accepts master-plan rows that have a row file."""
import json
from pathlib import Path

from fieldkit import plan, planrows
from fieldkit.autopilot import hardlines as hl


def _brief(tmp_path, text):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "user", "message": {"content": text}}) + "\n", encoding="utf-8")
    return t


def _root(tmp_path, monkeypatch, state="OPEN"):
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "G13.3.md").write_text(f"---\nstate: {state}\nplan: docs/P53-ACTION-PLAN.md\n---\nrecorder\n", encoding="utf-8")
    (tmp_path / "docs" / "HARNESS-PLAN.md").write_text("| Step | What | State |\n|---|---|---|\n", encoding="utf-8")
    monkeypatch.setattr(plan, "ROOT", tmp_path)
    monkeypatch.setattr(planrows, "private_dir", lambda root=None: tmp_path / "nope")


def test_a_known_master_row_is_accepted(tmp_path, monkeypatch):
    _root(tmp_path, monkeypatch)
    assert hl.plan_item(_brief(tmp_path, "Row G13.3: the recorder")) == "G13.3"


def test_an_unknown_id_is_refused(tmp_path, monkeypatch):
    _root(tmp_path, monkeypatch)
    assert hl.plan_item(_brief(tmp_path, "Row G99.9: nothing")) is None


def test_a_done_row_is_refused(tmp_path, monkeypatch):
    _root(tmp_path, monkeypatch, state="DONE")
    assert hl.plan_item(_brief(tmp_path, "Row G13.3")) is None


def test_the_proof_test_is_still_demanded(tmp_path, monkeypatch):
    _root(tmp_path, monkeypatch)
    monkeypatch.setattr(hl, "plan_item", lambda t: "G13.3")
    monkeypatch.setattr(hl, "_git", lambda repo, *a: b"fieldkit/autopilot/x.py\n" if "--name-only" in a else b"x")
    from fieldkit.method import mutate
    monkeypatch.setattr(mutate, "proven", lambda f, d: False)
    r = hl._commit_gate("git commit -m x", str(tmp_path), "t")
    assert r and r[0] == "deny" and "no mutate proof" in r[1]
