"""G18.108: the scan of the work folders runs beside the keeper loop; no finding is lost while it runs."""
import json
import os

import pytest

from fieldkit.lifecycle import keeper, permanence, permscan

FOUND = [{"kind": "UNPUSHED", "root": "R", "branch": "b", "age_h": 5.0, "detail": "d", "next": "n"}]


def test_the_first_ask_starts_one_scan_and_the_next_does_not_start_another(tmp_path):
    started = []
    ask = lambda alive: permscan.findings(tmp_path, lambda argv: started.append(argv) or os.getpid(), alive=lambda pid: alive)
    assert ask(True) is None and ask(True) is None and len(started) == 1
    assert ask(False) is None and len(started) == 2           # its process is gone and left no answer: once more


def test_an_answer_is_told_once(tmp_path, monkeypatch):
    monkeypatch.setattr(permanence, "scan", lambda now, keeper: FOUND)
    f = tmp_path / "state" / "keeper" / "permscan.json"
    f.parent.mkdir(parents=True)
    assert permscan.main([str(f)]) == 0
    assert permscan.findings(tmp_path, lambda argv: pytest.fail("no second scan")) == FOUND
    assert not f.exists()


def test_a_scan_that_failed_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(permanence, "scan", lambda now, keeper: 1 / 0)
    f = tmp_path / "state" / "keeper" / "permscan.json"
    f.parent.mkdir(parents=True)
    assert permscan.main([str(f)]) == 1 and "ZeroDivisionError" in json.loads(f.read_text(encoding="utf-8"))["error"]
    with pytest.raises(RuntimeError, match="ZeroDivisionError"):
        permscan.findings(tmp_path, None)


def test_while_it_runs_the_last_findings_are_said_again_and_the_beat_does_not_start(tmp_path, monkeypatch):
    class P:
        def permanence(self, now):
            return None
    st, ctx = {"permanence_wake": [{"key": "stale:x"}]}, {"now": 10_000, "wake": []}
    assert keeper.rule_permanence(P(), {}, st, ctx) == []
    assert ctx["wake"] == [{"key": "stale:x"}] and "permanence_scanned_at" not in st


def test_the_keepers_own_port_starts_the_process(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(keeper, "detached", lambda argv, cwd, **k: seen.append(argv) or os.getpid())
    monkeypatch.setattr(permanence, "scan", lambda *a, **k: pytest.fail("the loop waited for the scan"))
    assert keeper.Ports(tmp_path).permanence(now=1) is None and "fieldkit.lifecycle.permscan" in seen[0]
