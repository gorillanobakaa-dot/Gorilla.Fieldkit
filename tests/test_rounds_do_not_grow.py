"""Endurance (owner, 2026-12-30): a background round is one of thousands. What it holds and what it writes must not grow
with the number of rounds, and a program that works for weeks is never stopped for it."""
import pytest
from memhelp import peak
from test_lifecycle_keeper import NOW, ledger_row
from test_slotfill import CFG, SlotFake

from fieldkit import hog
from fieldkit.hog import rules
from fieldkit.lifecycle import aarwake, keeper
from fieldkit.reports import fill

pytestmark = pytest.mark.usefixtures("loop_parts_empty")

ROUND_S = 300
OLD_JOBS = 1454                       # the finished jobs in the real ledger on 2026-12-30
KB_A_ROUND = 2                        # a diary line and a note; 950 old jobs noted again are 33 KB
ALL_RULES = {**CFG, "rules": {**CFG["rules"], "milestone_aar": {"enabled": True, "batch_min": 3}}}


def _on_disk(folder):
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    monkeypatch.setattr(fill, "_git", lambda *a, **k: "")
    monkeypatch.setattr(fill, "merges", lambda *a, **k: [])

    def draft(path, _fill):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("facts\n[WRITE] why\n", encoding="utf-8")
    monkeypatch.setattr(aarwake, "_write", draft)
    fake = SlotFake(tmp_path)
    fake.repo, fake.slot = str(tmp_path), False          # no place is free: the rounds are quiet
    fake.led = {f"T-{i}": ledger_row(f"T-{i}", "done", tmp_path / "b.md", tmp_path) for i in range(OLD_JOBS)}
    return fake


def test_forty_rounds_hold_and_write_no_more_than_ten(world, tmp_path):
    n = [0]

    def one():
        n[0] += 1
        if n[0] % 5 == 0:                                # now and then a job ends, as on a real day
            world.led[f"T-new{n[0]}"] = ledger_row(f"T-new{n[0]}", "done", tmp_path / "b.md", tmp_path)
        keeper.tick(world, ALL_RULES, NOW + n[0] * ROUND_S)

    while n[0] < 9:
        one()
    early, disk = peak(one, float("inf")), _on_disk(tmp_path)
    while n[0] < 39:
        one()
    limit = early * 1.25 + 200_000
    late = peak(one, limit)
    grown = (_on_disk(tmp_path) - disk) / (n[0] - 10) / 1024
    assert grown < KB_A_ROUND, f"{grown:.1f} KB more on disk at every round: some list or file never ends"
    assert late < limit, f"round 10 held {early} bytes at its peak, round 40 holds {late}"


def test_a_program_that_works_for_weeks_is_told_of_and_never_stopped():
    """Registered, 60 days old, past its cap, one core full, memory growing, its session alive: findings, no action."""
    born, gb = NOW - 60 * 24 * 3600, 2 ** 30
    history = [{"t": NOW - 60 * (40 - m), "procs": [[50, born, "python.exe", gb + m * 60 * 2 ** 20, m * 60.0]]} for m in range(0, 40, 5)]
    facts = {"t": NOW, "ram": {"total": 64 * gb, "used": 10 * gb}, "commit": {"used": 10 * gb, "limit": 64 * gb}, "lms": {},
             "ollama": {}, "disks": [], "temp": {"c": None}, "alive": [[50, born], [40, born]],
             "procs": [{"pid": 50, "ctime": born, "name": "python.exe", "rss": gb + 40 * 60 * 2 ** 20, "cpu_s": 2400.0}],
             "loops": [{"name": "long build", "cpu_s": 9000, "mb": 900, "starts": 900}] * 3}
    entry = {"pid": 50, "ctime": born, "cls": "bash", "name": "python.exe", "session": "s1", "owner_pid": 40, "owner_ctime": born,
             "cap_s": 3600, "source": "register", "t": born}
    found = rules.evaluate(facts, history, [entry], hog.config(), NOW)
    assert {"leak", "cpu", "orphan", "loop_cost", "loop_starts"} <= {f["check"] for f in found}, "each is said"
    assert [f["line"] for f in found if f.get("action")] == [], "none of them stops a program"
    assert hog.act(hog.config(), facts, found, settle=0, do=lambda a: pytest.fail(f"stopped: {a}")) == []
