"""A resting keeper still starts the merge train. 2026-12-26: a round of 309 CPU-seconds rested 43 minutes; nothing else
started a batch and nothing merged for 51 minutes with 10 pull requests queued."""
from fieldkit.hog import registry
from fieldkit.lifecycle import keeper


class Port:
    def __init__(self):
        self.started = 0

    def prs(self):
        return [{"number": n, "headRefOid": str(n) * 8, "headRefName": f"fix/{n}", "baseRefName": "main",
                 "autoMergeRequest": {"mergeMethod": "MERGE"}, "mergeStateStatus": "BEHIND", "labels": []} for n in (1, 2)]

    def ci_state(self, sha):
        return ("green", "")

    def parked(self, branch):
        return False

    def batch_start(self):
        self.started += 1
        return {"ok": True, "pid": 4242}

    def room(self, *a):
        pass


def test_a_resting_keeper_starts_the_batch_and_only_once(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))      # never the computer's own batch marker
    port, noted = Port(), []
    monkeypatch.setattr(keeper, "Ports", lambda *a, **k: port)
    monkeypatch.setattr(keeper, "tick", lambda **k: (_ for _ in ()).throw(AssertionError("a resting keeper ran a round")))
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 900 if name == "keeper tick" else 0)
    monkeypatch.setattr(registry, "note_loop", lambda name, *a: noted.append(name))
    monkeypatch.setattr(registry, "count_children", lambda: True)
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert port.started == 1, capsys.readouterr().out
    assert noted == [keeper.TRAIN_LOOK, keeper.SLOT_LOOK], "each billed under its own name: the round's rest does not grow"
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert port.started == 1, "the same set is not started again within the pause"


def test_a_resting_train_look_asks_nothing(monkeypatch):
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 30)
    monkeypatch.setattr(keeper, "train_look", lambda: (_ for _ in ()).throw(AssertionError("asked while resting")))
    monkeypatch.setattr(keeper, "slot_look", lambda: (_ for _ in ()).throw(AssertionError("asked while resting")))
    assert keeper.main(["tick", "--scheduled"]) == 0


class Places(Port):
    """A port with job places: `free` of them stand empty."""
    def __init__(self, free):
        super().__init__()
        self.free = free

    def prs(self):
        return []

    def ledger(self):
        return {"tasks": []}

    def free_slots(self, led):
        return self.free


def _resting(monkeypatch, tmp_path, port):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    filled, noted = [], []
    monkeypatch.setattr(keeper, "Ports", lambda *a, **k: port)
    monkeypatch.setattr(keeper, "tick", lambda **k: (_ for _ in ()).throw(AssertionError("a resting keeper ran a round")))
    monkeypatch.setattr(keeper, "refill", lambda p, cfg, st, ctx: filled.append(ctx["led"]))
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 1900 if name == "keeper tick" else 0)
    monkeypatch.setattr(registry, "note_loop", lambda name, *a: noted.append(name))
    monkeypatch.setattr(registry, "count_children", lambda: True)
    return filled, noted


def test_a_resting_keeper_fills_a_free_job_place(monkeypatch, tmp_path):
    """2026-12-27 15:17: the keeper rested 33 minutes after a round of 236 CPU-seconds; seven of eight job places stood
    free with 128 plan rows open."""
    filled, noted = _resting(monkeypatch, tmp_path, Places(free=7))
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert filled == [{"tasks": []}], "the starters of a pass ran once, on a fresh ledger"
    assert keeper.SLOT_LOOK in noted, "billed under its own name"


def test_a_resting_keeper_with_no_free_place_starts_nothing(monkeypatch, tmp_path):
    filled, _ = _resting(monkeypatch, tmp_path, Places(free=0))
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert filled == []
