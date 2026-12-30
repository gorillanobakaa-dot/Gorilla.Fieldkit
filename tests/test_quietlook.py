"""fieldkit/lifecycle/quietlook.py (G19.518): a pass of a resting keeper asks GitHub one question and ends there when
nothing moved; every look of a pass reads the same list."""
import pytest

from fieldkit.hog import registry
from fieldkit.lifecycle import keeper, quietlook, tasks

LOOKS = ["train_look", "flip_look", "red_look", "slot_look"]


class Port:
    def __init__(self):
        self.lists, self.free, self.head, self.fails = 0, 3, "a" * 40, False

    def gh(self):
        return type("GH", (), {"slug": "me/x"})

    def prs(self):
        self.lists += 1
        if self.fails:
            raise RuntimeError("GitHub did not answer")
        return [{"number": 1, "headRefOid": self.head, "labels": [], "statusCheckRollup": []}]

    def ledger(self):
        return {}

    def free_slots(self, led):
        return self.free


class Pass:
    """A resting keeper on a made-up clock; `ran` holds the looks of the last pass."""

    def __init__(self, monkeypatch):
        self.port, self.now, self.ran, self.does, self.rests = Port(), 1e6, [], {}, set()
        monkeypatch.setattr(keeper, "Ports", lambda: self.port)
        monkeypatch.setattr(keeper.time, "time", lambda: self.now)
        monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 60 if name in self.rests else 0)
        monkeypatch.setattr(registry, "note_loop", lambda *a, **k: None)
        monkeypatch.setattr(registry, "count_children", lambda: True)
        monkeypatch.setattr(keeper, "main_look", lambda: [])
        for name in LOOKS:
            monkeypatch.setattr(keeper, name, self._look(name))

    def _look(self, name):
        def look(p):
            p.prs()
            self.ran.append(name)
            return self.does.get(name, [])
        return look

    def __call__(self, minutes=5):
        self.ran, self.port.lists = [], 0
        keeper._resting_look()
        self.now += minutes * 60
        return self.ran


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    monkeypatch.setattr(tasks, "ledger_path", lambda: tmp_path / "tasks.jsonl")
    return Pass(monkeypatch)


def test_every_look_of_a_pass_reads_one_list(run):
    assert run() == LOOKS and run.port.lists == 1


def test_a_pass_where_nothing_moved_asks_one_question(run):
    run()
    assert run() == [] and run.port.lists == 1
    assert run() == []
    assert run() == LOOKS, "after a quarter of an hour the looks run again: a pause or a date may be over"


def test_what_moved_brings_the_looks_back(run, tmp_path):
    run()
    run.port.head = "b" * 40
    assert run() == LOOKS, "a new head"
    assert run() == []
    run.port.free = 4
    assert run() == LOOKS, "a job place got free"
    (tmp_path / "tasks.jsonl").write_text("{}\n", encoding="utf-8")
    assert run() == LOOKS, "the job list was written"


def test_a_look_that_did_something_is_followed_by_a_whole_pass(run):
    run.does["train_look"] = [{"rule": "batch_join", "what": "started"}]
    assert run() == LOOKS and run.port.lists == 2, "the list is asked again after a change"
    run.does.clear()
    assert run() == LOOKS and run() == []


def test_a_look_that_rested_or_a_list_nobody_could_read_proves_nothing(run):
    run.rests = {keeper.RED_LOOK}
    run()
    run.rests = set()
    assert run() == LOOKS
    run.port.fails = True
    unread = run()
    run.port.fails = False
    assert unread == [] and run() == [], "the looks failed with the list; the last quiet answer still stands"
