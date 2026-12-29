"""G12.2: the merge train starts by itself; a live train is never doubled or killed; main's red is said; independent PRs skip a CI re-run."""
import os
import subprocess
from pathlib import Path

import pytest

from fieldkit.lifecycle import keeper
from fieldkit.method import mainred, train
from tests.test_lifecycle_keeper import CFG, NOW, Fake, pr

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

TCFG = {"every_min": 5, "hours": 24, "rules": dict(CFG["rules"], train_run={"enabled": True, "again_after_min": 30})}


class TFake(Fake):
    def __init__(self, tmp):
        super().__init__(tmp)
        self.live, self.trains = 0, 0

    def train_running(self): return self.live
    def train_start(self): self.trains += 1; return {"ok": True, "pid": 4242}


@pytest.fixture
def tenv(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    return TFake(tmp_path)


def ready(n, head, **kw):
    return dict(pr(n, head, **kw), labels=[{"name": train.LABEL}])


def test_ready_green_pr_and_no_train_starts_the_train(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", "")}
    r = keeper.tick(tenv, TCFG, NOW)
    assert tenv.trains == 1 and any(a["rule"] == "train_run" and a["ok"] for a in r["actions"])


def test_a_live_train_is_never_doubled_however_old(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", "")}
    tenv.live = 999
    keeper.tick(tenv, TCFG, NOW + 86400 * 30)
    assert tenv.trains == 0


def test_red_pending_draft_unlabelled_or_parked_never_start_a_train(tenv):
    tenv.pr_list = [ready(1, "r"), ready(2, "p"), ready(3, "d", draft=True), pr(4, "u"), ready(5, "k", branch="feat/parked")]
    tenv.parked_set = {"feat/parked"}
    tenv.ci = {"r": ("red", ""), "p": ("pending", ""), "d": ("green", ""), "u": ("green", ""), "k": ("green", "")}
    keeper.tick(tenv, TCFG, NOW)
    assert tenv.trains == 0


def test_same_heads_not_restarted_inside_the_pause_but_new_head_is(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", ""), "h2": ("green", "")}
    keeper.tick(tenv, TCFG, NOW)
    keeper.tick(tenv, TCFG, NOW + 600)
    assert tenv.trains == 1
    tenv.pr_list = [ready(7, "h2")]
    keeper.tick(tenv, TCFG, NOW + 1200)
    assert tenv.trains == 2


def test_reused_pid_is_no_train_run_even_when_caller_brings_alive(tmp_path, monkeypatch):
    # G19.499 step 5: the system gave the lock's number to another program; a caller's own `alive` must not hide it.
    monkeypatch.setattr(train.mp, "state_dir", lambda repo: tmp_path)
    (tmp_path / "queue.lock").write_text("123 1700000000 train", encoding="utf-8")
    monkeypatch.setattr(train, "_started", lambda pid: 1800000000)   # a program started later holds number 123
    assert train.running(".", alive=lambda p: True) == 0
    assert train._take_lock(".", alive=lambda p: True) is True


def test_lock_live_pid_blocks_and_dead_pid_is_stale(tmp_path, monkeypatch):
    monkeypatch.setattr(train.mp, "state_dir", lambda repo: tmp_path)
    (tmp_path / "queue.lock").write_text("2000000001 1700000000 train", encoding="utf-8")   # made-up number, no real program
    assert train.running(".", alive=lambda p: True) == 2000000001
    assert train._take_lock(".", alive=lambda p: True) is False
    assert train.running(".", alive=lambda p: False) == 0
    assert train._take_lock(".", alive=lambda p: False) is True
    train._drop_lock(".")
    assert not (tmp_path / "queue.lock").exists()


def _git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


def test_independent_when_main_changed_other_folders_only(tmp_path):
    r = str(tmp_path)
    _git(r, "init", "-q", "-b", "main")
    for f in ("a/x/one.txt", "b/y/two.txt"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("0")
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "base")
    _git(r, "checkout", "-qb", "pr")
    (tmp_path / "a/x/one.txt").write_text("1")
    _git(r, "commit", "-qam", "pr")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=r, capture_output=True, text=True).stdout.strip()
    _git(r, "checkout", "-q", "main")
    (tmp_path / "b/y/two.txt").write_text("1")
    _git(r, "commit", "-qam", "main moved elsewhere")
    _git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert train.independent(r, head) is True
    (tmp_path / "a/x/other.txt").write_text("1")
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "main touches the PR's folder")
    _git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert train.independent(r, head) is False


def test_red_only_because_main_was_red():
    st = {"main_failed": {"sha1": ["t::a", "t::b"]}}
    assert mainred.fails_like_main(st, {"t::a"}) is True
    assert mainred.fails_like_main(st, {"t::a", "t::own"}) is False, "its own failure counts"
    assert mainred.fails_like_main(st, set()) is False


def test_main_red_said_once_after_fifteen_minutes():
    r = {"state": "red", "first_red": "abcdef123456", "last_green": "1" * 40, "url": "u", "merges": []}
    seen, ctx = {}, {"now": NOW, "wake": []}
    mainred._said_red(r, {}, seen, ctx)
    assert ctx["wake"] == [], "not yet"
    ctx["now"] = NOW + 16 * 60
    mainred._said_red(r, {}, seen, ctx)
    mainred._said_red(r, {}, seen, ctx)
    assert len(ctx["wake"]) == 1 and ctx["wake"][0]["state"] == "RED"
    mainred._said_red(dict(r, state="green"), {}, seen, ctx)
    assert not seen, "a green main forgets the streak"


def test_unmerged_and_unpushed_are_alarms_that_start_a_job():
    import yaml
    states = yaml.safe_load((Path(keeper.__file__).parent / "keeper.yaml").read_text(encoding="utf-8"))["rules"]["wake"]["states"]
    assert "UNMERGED" in states and "UNPUSHED" in states


def test_skip_needs_proof_the_ci_ran_on_current_main():
    class NoProof:                                      # a gh that cannot say when CI ran: never skip
        pass
    assert train._ci_on_current_main(".", NoProof(), "x", "main") is False


def test_a_second_queue_run_says_who_holds_it_and_a_dead_holder_is_replaced(tmp_path, monkeypatch, capsys):
    """G19.145: `ship train` and `ship batch run` share one lock; the second start prints who holds it and exits 0."""
    from fieldkit.method import batch
    monkeypatch.setattr(train.mp, "state_dir", lambda repo: tmp_path)
    (tmp_path / "queue.lock").write_text("123 1700000000 train", encoding="utf-8")
    monkeypatch.setattr(batch, "BatchGH", lambda repo: object())
    monkeypatch.setattr(batch, "run", lambda *a, **k: pytest.fail("a second run must not work"))
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda p: p == 123)
    monkeypatch.setattr(train, "_started", lambda pid: 1700000000)
    assert batch.main(["run", "--repo", "."]) == 0
    assert "held by `fieldkit ship train` (pid 123)" in capsys.readouterr().out
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda p: p == os.getpid())   # the holder died; this run lives
    monkeypatch.setattr(batch, "run", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(batch, "follow", lambda *a, **k: None)
    assert batch.main(["run", "--repo", "."]) == 0
    assert not (tmp_path / "queue.lock").exists()


def test_a_merge_queue_run_records_its_own_cost_with_its_children(tmp_path, monkeypatch):
    """G19.157: the keeper no longer pays for the run it starts, so the run writes its own line, a crashed one too."""
    import sys
    from fieldkit import proc
    from fieldkit.hog import registry
    from fieldkit.method import batch
    monkeypatch.setenv("FIELDKIT_HOG_DIR", str(tmp_path / "hog"))
    monkeypatch.setattr(train.mp, "state_dir", lambda repo: tmp_path)
    monkeypatch.setattr(batch, "BatchGH", lambda repo: object())
    monkeypatch.setattr(batch, "follow", lambda *a, **k: None)
    counted = []
    real = registry.count_children
    monkeypatch.setattr(registry, "count_children", lambda: counted.append(1) or real())
    burn = "import time\ns = time.process_time()\nwhile time.process_time() - s < 0.4: pass"

    def run(*a, **k):
        assert counted, "counted from before the first child"
        assert proc.run([sys.executable, "-c", burn]).returncode == 0
        raise RuntimeError("GitHub said no")
    monkeypatch.setattr(batch, "run", run)
    assert batch.main(["run", "--repo", "."]) == 3
    row = registry.loops()[-1]
    assert row["name"] == "merge queue" and row["starts"] >= 1 and row["kids_cpu_s"] >= 0.3, row
    (tmp_path / "queue.lock").write_text("123 1700000000 train", encoding="utf-8")
    monkeypatch.setattr("fieldkit.method.ci_wake.pid_alive", lambda p: p == 123)
    monkeypatch.setattr(train, "_started", lambda pid: 1700000000)
    assert batch.main(["run", "--repo", "."]) == 0 and len(registry.loops()) == 1, "a start that only says held is no run"


def test_the_keeper_starts_one_queue_run_per_round(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", "")}
    ctx = {"actions": [{"rule": "batch_join", "ok": True}], "prs": tenv.pr_list, "ci": lambda h: tenv.ci[h], "now": NOW}
    assert keeper.rule_train_run(tenv, TCFG["rules"]["train_run"], {}, ctx) == []
    assert tenv.trains == 0


def _one_start(folder, go, out, done):
    """One process: wait for the common start, take the queue lock in `folder`, say so; the holder stays alive until
    every start has answered (a child of the test below)."""
    from pathlib import Path as _P
    from fieldkit.method import train as _tr
    _tr.mp.state_dir = lambda repo: _P(folder)
    go.wait(60)
    got = _tr._take_lock(".", who="batch run")
    out.put(got)
    if got:
        done.wait(60)


def test_two_starts_in_the_same_moment_take_the_queue_once(tmp_path):
    """G19.145: the look and the write were two steps, so two processes started together both held the queue (6 of 6).
    Real processes, no fake: exactly one of four gets it."""
    import multiprocessing as mpx
    ctx = mpx.get_context("spawn")
    out, go, done = ctx.Queue(), ctx.Event(), ctx.Event()
    ps = [ctx.Process(target=_one_start, args=(str(tmp_path), go, out, done)) for _ in range(4)]
    for x in ps:
        x.start()
    go.set()                                              # all four are up: they start in the same moment
    got = [out.get(timeout=60) for _ in ps]
    done.set()
    for x in ps:
        x.join(60)
    assert sorted(got) == [False, False, False, True]


def test_the_held_line_never_crashes_when_the_holder_just_ended():
    assert "same moment" in train.held_line({})
