"""A resting keeper still starts the merge train. 2026-12-26: a round of 309 CPU-seconds rested 43 minutes; nothing else
started a batch and nothing merged for 51 minutes with 10 pull requests queued."""
from fieldkit.hog import registry
from fieldkit.lifecycle import keeper, quietlook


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
    monkeypatch.setattr(registry, "note_loop", lambda name, *a, part=False: noted.append(name) if part else None)
    monkeypatch.setattr(registry, "count_children", lambda: True)
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert port.started == 1, capsys.readouterr().out
    assert noted == [keeper.MAIN_LOOK, quietlook.NAME, keeper.TRAIN_LOOK, keeper.FLIP_LOOK, keeper.RED_LOOK, keeper.SLOT_LOOK], "each billed under its own name: the round's rest does not grow"
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert port.started == 1, "the same set is not started again within the pause"


def test_a_resting_train_look_asks_nothing(monkeypatch):
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 30)
    monkeypatch.setattr(registry, "note_loop", lambda *a, **k: None)
    monkeypatch.setattr(registry, "count_children", lambda: True)
    monkeypatch.setattr(keeper, "Ports", lambda: None)
    monkeypatch.setattr(keeper, "train_look", lambda *a: (_ for _ in ()).throw(AssertionError("asked while resting")))
    monkeypatch.setattr(keeper, "slot_look", lambda *a: [])       # G19.545: the free-place look alone never rests
    monkeypatch.setattr(keeper, "main_look", lambda: (_ for _ in ()).throw(AssertionError("asked while resting")))
    monkeypatch.setattr(keeper, "flip_look", lambda *a: (_ for _ in ()).throw(AssertionError("asked while resting")))
    monkeypatch.setattr(keeper, "red_look", lambda *a: (_ for _ in ()).throw(AssertionError("asked while resting")))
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
    monkeypatch.setattr(registry, "note_loop", lambda name, *a, part=False: noted.append(name) if part else None)
    monkeypatch.setattr(registry, "count_children", lambda: True)
    return filled, noted


def test_a_resting_keeper_fills_a_free_job_place(monkeypatch, tmp_path):
    """2026-12-27 15:17: the keeper rested 33 minutes after a round of 236 CPU-seconds; seven of eight job places stood
    free with 128 plan rows open."""
    filled, noted = _resting(monkeypatch, tmp_path, Places(free=7))
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert filled == [{"tasks": []}], "the starters of a pass ran once, on a fresh ledger"
    assert keeper.SLOT_LOOK in noted, "billed under its own name"


def test_g19_491_a_resting_keeper_takes_in_the_rows_freed_by_hand(monkeypatch, tmp_path):
    """2026-12-28 04:14: twelve rows freed with `fk queue retry` waited for a whole round with six places free."""
    from fieldkit.lifecycle import slotfill
    asked = []
    monkeypatch.setattr(slotfill, "apply_retry_requests", lambda st, now=None: asked.append("read") or True)
    monkeypatch.setattr(slotfill, "clear_retry_requests", lambda: asked.append("cleared"))
    filled, _ = _resting(monkeypatch, tmp_path, Places(free=7))
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert asked == ["read", "cleared"] and filled, "read before the starters run, and the file is emptied"


def test_a_resting_keeper_with_no_free_place_starts_nothing(monkeypatch, tmp_path):
    filled, _ = _resting(monkeypatch, tmp_path, Places(free=0))
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert filled == []


# ---------------------------------------------------------------- G19.462: starting jobs is no reason for the look to rest

START = {"rule": "slot_fill", "key": "row:F4:1", "what": "free slot: started row F4 (Fieldkit): task T-20261227-181100-aaaaaa started", "ok": True}
WOKE = {"rule": "slot_fill", "key": "idle", "what": "woke Zero: SLOTS IDLE (keeper): a job slot is free and nothing could be started", "ok": True}
REFUSED = {"rule": "slot_fill", "key": "row:F4:1", "what": "free slot: task T-20261227-181100-aaaaaa started", "ok": False}


def _look_did(monkeypatch, tmp_path, actions):
    _, noted = _resting(monkeypatch, tmp_path, Places(free=7))
    monkeypatch.setattr(keeper, "refill", lambda p, cfg, st, ctx: ctx["actions"].extend(actions))
    assert keeper.main(["tick", "--scheduled"]) == 0
    return noted


def test_g19_462_a_look_that_started_jobs_is_billed_as_work_and_does_not_rest(monkeypatch, tmp_path):
    """2026-12-27 18:11: five jobs started, 183 CPU-seconds, 25 minutes of rest, one of eight places worked."""
    noted = _look_did(monkeypatch, tmp_path, [WOKE, START])
    assert keeper.SLOT_START in noted and keeper.SLOT_LOOK not in noted, noted
    assert keeper.TRAIN_LOOK in noted, "the other look keeps its own name"


def test_g19_462_a_look_that_started_nothing_rests_for_what_it_cost(monkeypatch, tmp_path):
    for actions in ([], [WOKE], [REFUSED]):
        noted = _look_did(monkeypatch, tmp_path, actions)
        assert keeper.SLOT_LOOK in noted and keeper.SLOT_START not in noted, (actions, noted)


def test_g19_462_the_words_of_a_start_are_the_ones_the_starters_write():
    assert keeper.started_a_job([WOKE, START]) and not keeper.started_a_job([WOKE]) and not keeper.started_a_job([REFUSED])


# ---------------------------------------------------------------- G19.483: a red main is run again while the keeper rests

RED = {"state": "red", "pending": 0, "newest_red": "23c3654e" * 5, "first_red": "23c3654e" * 5, "newest_attempt": 1,
       "newest_url": "https://github.com/o/r/actions/runs/52191463564"}


class RedMain(Places):
    def __init__(self, main):
        super().__init__(free=0)
        self.main, self.reran = main, []

    def main_state(self):
        return self.main

    def rerun_failed(self, sha):
        self.reran.append(sha)
        return True, [1], "1 failed job started again"


def test_g19_483_a_resting_keeper_runs_a_red_main_again_once(monkeypatch, tmp_path, capsys):
    """2026-12-28: main failed at 00:02 on a flaky check; the resting keeper ran it again at 00:26 and it passed."""
    port = RedMain(dict(RED))
    _, noted = _resting(monkeypatch, tmp_path, port)
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert port.reran == [RED["newest_red"]], capsys.readouterr().out
    assert keeper.MAIN_LOOK in noted, "billed under its own name"
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert len(port.reran) == 1, "one re-run per red run: the second look remembers the first"


def test_g19_483_the_look_leaves_a_green_main_and_a_second_attempt_alone(monkeypatch, tmp_path):
    for main in ({**RED, "state": "green"}, {**RED, "newest_attempt": 2}, {**RED, "pending": 1}):
        port = RedMain(main)
        _resting(monkeypatch, tmp_path, port)
        assert keeper.main(["tick", "--scheduled"]) == 0
        assert port.reran == [], main


# ---------------------------------------------------------------- G19.486: a resting keeper ticks merged rows off


def test_g19_486_a_resting_keeper_ticks_merged_rows_off_before_it_fills_places(monkeypatch, tmp_path):
    """2026-12-28 01:08: twelve rows waited behind pull requests merged up to three hours before; the keeper rested."""
    order = []
    filled, noted = _resting(monkeypatch, tmp_path, Places(free=6))
    monkeypatch.setattr(keeper, "refill", lambda p, cfg, st, ctx: order.append("fill"))

    def flip(p, cfg, st, ctx):
        order.append("flip")
        st.setdefault("rows", {})["G1.1"] = {"closed": True, "job": "T-1"}
        return [keeper._act("plan_flip", "row:G1.1", "row G1.1: DONE, PR 7, merge abcdef12", True)]
    monkeypatch.setattr(keeper, "rule_plan_flip", flip)
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert order == ["flip", "fill"], "the row is ticked off first: the free place can take its next step in the same run"
    assert keeper.FLIP_LOOK in noted, "billed under its own name"
    assert keeper.load_state()["rows"]["G1.1"]["closed"], "what the look ticked off is kept"


def test_g19_486_the_flip_look_stays_off_when_the_rule_is_off(monkeypatch, tmp_path):
    _resting(monkeypatch, tmp_path, Places(free=0))
    monkeypatch.setattr(keeper, "rule_plan_flip", lambda *a: (_ for _ in ()).throw(AssertionError("the rule is off")))
    cfg = keeper.load()
    cfg["rules"]["plan_flip"] = {"enabled": False}
    assert keeper.flip_look(cfg=cfg) == []


# --- G19.488: a red pull request gets its repair job while the keeper rests -------------------------------------------

class RedPort(Places):
    def __init__(self, free, state="red"):
        super().__init__(free=free)
        self.state, self.asked = state, 0

    def prs(self):
        self.asked += 1
        return [{"number": 7, "headRefOid": "7" * 40, "headRefName": "fix/seven", "baseRefName": "main", "labels": []}]

    def ci_state(self, sha):
        return (self.state, "")


def _red_rule(monkeypatch, seen):
    def rule(p, rc, st, ctx):
        seen.append([pr["number"] for pr in ctx["prs"] if ctx["ci"](pr["headRefOid"])[0] == "red"])
        st["done"]["counted:fix/seven:" + "7" * 40] = ctx["stamp"]
        return [keeper._act("red_fix", "fix:fix/seven", "fix job for red PR 7 started")]
    monkeypatch.setattr(keeper, "rule_red_fix", rule)


def test_g19_488_a_resting_keeper_starts_the_repair_of_a_red_pull_request(monkeypatch, tmp_path):
    """2026-12-28 02:45: 14 finished changes stood red for up to 16 hours; only a whole round read them."""
    port, seen = RedPort(free=2), []
    _, noted = _resting(monkeypatch, tmp_path, port)
    _red_rule(monkeypatch, seen)
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert seen == [[7]], "the rule red_fix ran with the red pull request"
    assert keeper.RED_LOOK in noted, "billed under its own name"
    assert noted.index(keeper.RED_LOOK) < noted.index(keeper.SLOT_LOOK), "a repair takes the free place before a new row"
    assert "counted:fix/seven:" + "7" * 40 in keeper.load_state()["done"], "what the rule judged is remembered"


def test_g19_488_no_free_place_or_no_red_asks_nothing(monkeypatch, tmp_path):
    port, seen = RedPort(free=0), []
    _resting(monkeypatch, tmp_path, port)
    _red_rule(monkeypatch, seen)
    assert keeper.red_look(port) == [] and port.asked == 0, "no place for a repair job: GitHub is not asked"
    port = RedPort(free=2, state="green")
    assert keeper.red_look(port) == [] and seen == [], "nothing red: the rule is not run"


def test_g19_545_the_free_place_look_runs_while_every_loop_rests(monkeypatch):
    """Owner 2026-12-29: no rest with places empty. Every loop rests, its own look too: the free-place look still
    runs at each pass; the four other looks keep their rest."""
    asked, noted = [], []
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 900)
    monkeypatch.setattr(registry, "note_loop", lambda name, *a, part=False: noted.append(name))
    monkeypatch.setattr(registry, "count_children", lambda: True)
    monkeypatch.setattr(keeper, "tick", lambda **k: (_ for _ in ()).throw(AssertionError("a resting keeper ran a round")))
    monkeypatch.setattr(keeper, "Ports", lambda: None)
    for other in ("main_look", "train_look", "flip_look", "red_look"):
        monkeypatch.setattr(keeper, other, lambda *a: (_ for _ in ()).throw(AssertionError("asked while resting")))
    monkeypatch.setattr(keeper, "slot_look", lambda *a: asked.append(1) or [])
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert keeper.main(["tick", "--scheduled"]) == 0
    assert asked == [1, 1], "the look for free places ran at both passes"
    assert noted == [quietlook.NAME, keeper.SLOT_LOOK] * 2, "its cost is still written down under its own name"
