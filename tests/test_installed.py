"""Installed-copy sync (fieldkit/core/installed.py): detached worktree follows origin/main, fast-forward only."""
import os
import subprocess
import sys

import pytest

from fieldkit.core import editable
from fieldkit.core import installed as inst


@pytest.fixture(autouse=True)
def _no_real_runtime_probe(monkeypatch, tmp_path):
    """G15.46: sync probes what Python imports; these tests use fake runners and temp trees (tests/test_installed_runtime.py)."""
    monkeypatch.setattr(inst, "runtime_check", lambda tree, run=None: [])
    # on a computer with a wheel these tests wrote their temp folder into the real stamp (2026-12-22)
    monkeypatch.setattr(editable, "stamp_path", lambda: tmp_path / "fieldkit-wheel.json")


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repos(tmp_path):
    origin, work, tree = tmp_path / "origin.git", tmp_path / "work", tmp_path / "inst"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    (work / "a.txt").write_text("1")
    git(work, "add", "."); git(work, "commit", "-qm", "one"); git(work, "push", "-q", "origin", "HEAD:main")
    subprocess.run(["git", "clone", "-q", str(origin), str(tree)], check=True)
    git(tree, "checkout", "-q", "--detach")

    def advance(text="2", name="a.txt"):
        (work / name).write_text(text)
        git(work, "add", "."); git(work, "commit", "-qm", "next"); git(work, "push", "-q", "origin", "HEAD:main")
    return origin, work, tree, advance


class FakeRun:
    """Stands in for the subprocess runner of the smoke test and pip: records calls, always succeeds."""
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "fieldkit 0.0.0\n", "")


def test_level_is_ok(repos):
    _, _, tree, _ = repos
    row = inst.inspect(tree)
    assert row["verdict"] == "OK" and inst.line(row).startswith("installed copy: PASS")


def test_behind_is_fail_and_names_last_fetch(repos):
    _, _, tree, advance = repos
    advance(); git(tree, "fetch", "-q", "origin", "main")
    row = inst.inspect(tree)
    assert row["verdict"] == "BEHIND" and row["behind"] == 1
    assert inst.line(row).startswith("installed copy: FAIL") and "last fetched ref" in row["why"]


def test_sync_fast_forwards_and_skips_pip_when_pyproject_same(repos):
    _, _, tree, advance = repos
    advance()
    fake = FakeRun()
    row = inst.sync(tree, run=fake)
    assert row["ok"] and git(tree, "rev-parse", "HEAD") == git(tree, "rev-parse", "origin/main")
    assert not any("pip" in c for c in fake.calls)
    assert inst.sync_line(row).startswith("installed copy sync: PASS")


def test_sync_reruns_pip_when_pyproject_changed(repos):
    _, _, tree, advance = repos
    advance("x", "pyproject.toml")
    fake = FakeRun()
    assert inst.sync(tree, run=fake)["ok"]
    assert any("pip" in c for c in fake.calls)


def test_dirty_tree_refused_and_untouched_when_the_change_cannot_be_kept(repos, tmp_path):
    _, _, tree, advance = repos
    advance()
    (tree / "a.txt").write_text("mine")
    (tmp_path / "inst.stray").write_text("a file where the folder of kept changes would go")
    row = inst.sync(tree, run=FakeRun())
    assert not row["ok"] and "uncommitted" in row["why"] and (tree / "a.txt").read_text() == "mine"


def test_an_uncommitted_file_the_update_does_not_change_is_carried(repos):
    """2026-12-23: one line written into a plan row held the installed copy on old code for the night."""
    _, work, tree, advance = repos
    (work / "b.txt").write_text("1")
    advance()                                          # main now has b.txt and a new a.txt
    git(tree, "fetch", "-q", "origin", "main"); git(tree, "checkout", "-q", "--detach", "origin/main")
    (tree / "b.txt").write_text("mine")                # a person's (or a program's) own change, not committed
    advance("3")                                       # the update changes a.txt only
    row = inst.sync(tree, run=FakeRun())
    assert row["ok"] and git(tree, "rev-parse", "HEAD") == git(tree, "rev-parse", "origin/main")
    assert (tree / "b.txt").read_text() == "mine" and (tree / "a.txt").read_text() == "3"
    assert row["carried"] == ["b.txt"] and "b.txt" in row["why"]


def test_an_uncommitted_file_the_update_changes_is_put_aside_whole_and_the_copy_moves(repos, tmp_path):
    """G18.116: a line a program wrote into the installed copy held it on old code until a person looked (18:38)."""
    _, work, tree, advance = repos
    (work / "b.txt").write_text("1")
    advance()
    git(tree, "fetch", "-q", "origin", "main"); git(tree, "checkout", "-q", "--detach", "origin/main")
    (tree / "a.txt").write_text("mine")                # the update changes this one
    (tree / "b.txt").write_text("also mine")           # and not this one: carried as before
    advance("3")
    row = inst.sync(tree, run=FakeRun())
    assert row["ok"] and git(tree, "rev-parse", "HEAD") == git(tree, "rev-parse", "origin/main")
    assert (tree / "a.txt").read_text() == "3" and (tree / "b.txt").read_text() == "also mine"
    kept = list((tmp_path / "inst.stray").glob("*.patch"))
    assert len(kept) == 1 and row["aside"] == str(kept[0]) and str(kept[0]) in row["why"] and row["carried"] == ["b.txt"]
    text = kept[0].read_text()
    assert "+mine" in text and "a.txt" in text and "b.txt" not in text      # the whole change of that file, only that file


def test_a_new_file_the_update_brings_too_does_not_hold_the_copy(repos, tmp_path):
    """2026-12-23: a plan row written here before it reached main refused the update twice in one evening."""
    _, work, tree, advance = repos
    (tree / "row.md").write_text("written here first")
    (tree / "other.md").write_text("only here")
    (work / "row.md").write_text("from main")
    advance("2")
    row = inst.sync(tree, run=FakeRun())
    assert row["ok"] and git(tree, "rev-parse", "HEAD") == git(tree, "rev-parse", "origin/main"), row["why"]
    assert (tree / "row.md").read_text() == "from main" and (tree / "other.md").read_text() == "only here"
    kept = list((tmp_path / "inst.stray").rglob("*.md"))
    assert [k.read_text() for k in kept] == ["written here first"] and str(kept[0].parent) in row["why"]


def test_diverged_refused(repos):
    _, _, tree, advance = repos
    (tree / "b.txt").write_text("local"); git(tree, "add", "."); git(tree, "commit", "-qm", "local")
    advance()
    row = inst.sync(tree, run=FakeRun())
    assert not row["ok"] and row["verdict"] == "DIVERGED" and "refused" in row["why"]


def test_offline_uses_last_ref_and_says_so(repos):
    _, _, tree, advance = repos
    advance(); git(tree, "fetch", "-q", "origin", "main")
    git(tree, "remote", "set-url", "origin", str(tree / "nowhere"))
    row = inst.inspect(tree, fetch=True)
    assert row["verdict"] == "BEHIND" and row["fetched"] is False and "OFFLINE" in row["why"]
    assert not inst.sync(tree, run=FakeRun())["ok"]


def test_not_found_is_quiet_in_the_hook(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(tmp_path / "nothing"))
    assert inst.hook_line({}, "SessionStart") == ""
    assert inst.inspect(inst.locate())["verdict"] == "NOT-FOUND"


def test_hook_reports_only_at_session_start(repos, monkeypatch):
    _, _, tree, advance = repos
    advance(); git(tree, "fetch", "-q", "origin", "main")
    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(tree))
    assert "FIELDKIT INSTALLED COPY" in inst.hook_line({}, "SessionStart")
    assert inst.hook_line({}, "UserPromptSubmit") == ""
    assert git(tree, "rev-parse", "HEAD") != git(tree, "rev-parse", "origin/main")   # report only


def test_cli_exit_codes(repos, monkeypatch, capsys):
    _, _, tree, advance = repos
    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(tree))
    assert inst.main(["check"]) == 0
    advance(); git(tree, "fetch", "-q", "origin", "main")
    assert inst.main(["check"]) == 3 and "FAIL" in capsys.readouterr().out
    assert inst.main([]) == 2


# ---- in-process reads and caches (hog churn: SessionStart started 12 processes, 2026-11-22) ------------------------
def _revparse(tree):
    return git(tree, "rev-parse", "HEAD"), git(tree, "rev-parse", "origin/main")


def test_read_heads_matches_git(repos):
    _, _, tree, advance = repos
    advance()
    git(tree, "fetch", "-q")
    head, main, _ = inst.read_heads(tree)
    assert (head, main) == _revparse(tree)


def test_read_heads_reads_packed_refs_and_worktrees(repos, tmp_path):
    _, _, tree, advance = repos
    advance()
    git(tree, "fetch", "-q")
    git(tree, "pack-refs", "--all")
    assert inst.read_heads(tree)[:2] == _revparse(tree)
    wt = tmp_path / "wt"
    git(tree, "worktree", "add", "-q", "--detach", str(wt), "origin/main")
    assert inst.read_heads(wt)[:2] == _revparse(wt)


def test_inspect_cached_reuses_the_row_until_head_moves(repos, tmp_path, monkeypatch):
    _, _, tree, advance = repos
    env = {"FIELDKIT_INSTALLED_CACHE": str(tmp_path / "cache.json")}
    calls = []
    real = inst.inspect
    monkeypatch.setattr(inst, "inspect", lambda t, fetch=False: calls.append(t) or real(t))
    first = inst.inspect_cached(tree, env, now=1000)
    again = inst.inspect_cached(tree, env, now=1001)
    assert len(calls) == 1 and again.get("cached") and again["verdict"] == first["verdict"]
    advance()
    git(tree, "fetch", "-q")
    inst.inspect_cached(tree, env, now=1002)
    assert len(calls) == 2
    inst.inspect_cached(tree, env, now=1002 + inst.VERDICT_TTL + 1)
    assert len(calls) == 3


def test_locate_cached_runs_python_once_a_day(repos, tmp_path):
    _, _, tree, _ = repos
    env = {"FIELDKIT_INSTALLED_CACHE": str(tmp_path / "cache.json")}
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, str(tree / "fieldkit" / "__init__.py") + "\n", "")
    assert inst.locate_cached(env, now=1000, run=run) == tree.resolve()
    assert inst.locate_cached(env, now=2000, run=run) == tree.resolve()
    assert len(calls) == 1
    inst.locate_cached(env, now=1000 + inst.LOCATE_TTL + 1, run=run)
    assert len(calls) == 2


def test_sync_also_updates_sibling_fieldkit_installed_and_precompiles_pyc(repos):
    _, work, tree, advance = repos
    (work / "fieldkit").mkdir()
    (work / "fieldkit" / "__init__.py").write_text('__version__ = "0.1.0"\n', encoding="utf-8")
    git(work, "add", ".")
    git(work, "commit", "-qm", "add pkg")
    git(work, "push", "-q", "origin", "HEAD:main")
    git(tree, "fetch", "-q", "origin", "main")
    git(tree, "checkout", "-q", "--detach", "origin/main")

    sib = tree.parent / "Fieldkit-installed"
    git(tree, "worktree", "add", "-q", "--detach", str(sib), "HEAD")

    (work / "fieldkit" / "mod.py").write_text("X = 42\n", encoding="utf-8")
    git(work, "add", ".")
    git(work, "commit", "-qm", "add mod")
    git(work, "push", "-q", "origin", "HEAD:main")

    row = inst.sync(tree, run=FakeRun())
    assert row["ok"]
    assert git(tree, "rev-parse", "HEAD") == git(tree, "rev-parse", "origin/main")
    assert git(sib, "rev-parse", "HEAD") == git(tree, "rev-parse", "HEAD")
    assert "Fieldkit-installed moved" in row["why"]
    assert list((tree / "fieldkit" / "__pycache__").glob("mod.*.pyc"))
    assert list((sib / "fieldkit" / "__pycache__").glob("mod.*.pyc"))


def test_keeper_syncs_a_behind_copy_and_the_check_says_behind_without_it(repos, tmp_path):
    """W3: a merged fix goes live with no person: the keeper rule moves the installed copy; without the step the check says BEHIND."""
    from fieldkit.lifecycle import keeper
    _, _, tree, advance = repos
    advance()

    class P:
        repo = str(tmp_path)

        def installed_sync(self):
            row = inst.inspect(tree, fetch=True)
            return inst.sync(tree, fetch=False, run=FakeRun()) if row["verdict"] == "BEHIND" else row

    row = inst.inspect(tree, fetch=True)                   # the step disabled: the copy is behind, said plainly
    assert row["verdict"] == "BEHIND" and "1 commit behind main" in inst.plain_line(row)
    ctx = {"now": 1.0, "retry": []}
    acts = keeper.rule_installed_sync(P(), {}, {}, ctx)    # the step enabled: one tick moves it
    assert acts and acts[0]["ok"] and inst.inspect(tree)["verdict"] == "OK"
    assert keeper.rule_installed_sync(P(), {}, {}, ctx) == [], "level: the next tick says nothing"
    assert "installed_sync" in keeper.RULES


def test_stale_checkout_rule_fast_forwards_then_tells_zero_once_when_it_cannot():
    """G13.12: a checkout left on old code is moved by the keeper; one that stays stale is told to Zero once, never reset."""
    from fieldkit.lifecycle import keeper
    assert "stale_checkout" in keeper.RULES and "stale_checkout" in keeper.load()["rules"]
    moved = {"repo": "/r/a", "verdict": "TAKEN", "ok": True, "upstream_sha": "a" * 40}
    stuck = {"repo": "/r/b", "verdict": "BEHIND", "ok": False, "why": "2 upstream commit(s); refused: dirty", "upstream_sha": "b" * 40}

    class P:
        rows = [moved, stuck]

        def checkout_rows(self):
            return self.rows

    st, ctx = {}, {"now": 1000.0, "wake": [], "retry": []}
    cfg = {"stale_after_min": 30}
    acts = keeper.rule_stale_checkout(P(), cfg, st, ctx)
    assert [a["rule"] for a in acts] == ["stale_checkout"] and ctx["wake"] == [], "young: only the fast-forward is said"
    ctx["now"] = 1000.0 + 31 * 60
    keeper.rule_stale_checkout(P(), cfg, st, ctx)
    assert len(ctx["wake"]) == 1 and ctx["wake"][0]["state"] == "STALE" and "b" in ctx["wake"][0]["line"]
    P.rows = [dict(stuck, verdict="IN-SYNC", ok=True)]
    keeper.rule_stale_checkout(P(), cfg, st, ctx)
    assert not any(k.startswith("stale_checkout_since") for k in st["done"]), "level again: the clock is cleared"


def test_locate_finds_sibling_installed_without_env(tmp_path):
    """G15.27: a plain site-packages copy has no .git; the Fieldkit-installed worktree is found with no env variable."""
    home = tmp_path / "h"
    tree = home / "Documents" / "Scripts" / "Fieldkit-installed"
    (tree / ".git").mkdir(parents=True)
    (tree / "fieldkit").mkdir()
    site = tmp_path / "site" / "fieldkit"
    site.mkdir(parents=True)
    (site / "__init__.py").write_text("")

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, str(site / "__init__.py") + "\n", "")
    assert inst.locate({"HOME": str(home)}, run) == tree


def test_locate_finds_sibling_installed_when_fieldkit_not_importable(tmp_path):
    """G15.27: a clean `python -I` that cannot import fieldkit still finds the Fieldkit-installed tree."""
    tree = tmp_path / "Documents" / "Scripts" / "Fieldkit-installed"
    (tree / ".git").mkdir(parents=True)
    (tree / "fieldkit").mkdir()

    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, "\n", "")
    assert inst.locate({"HOME": str(tmp_path)}, run) == tree


def test_a_live_copy_left_on_a_branch_goes_back_to_main_and_the_branch_keeps_its_commit(repos):
    """2026-12-20: a repair session left the live copy on an old fix/ branch; every hook was gone until a person came."""
    _, _, tree, advance = repos
    git(tree, "checkout", "-q", "-b", "fix/x")
    (tree / "b.txt").write_text("local"); git(tree, "add", "."); git(tree, "commit", "-qm", "local")
    advance()
    row = inst.sync(tree, run=FakeRun())
    assert row["ok"] and row["parked"] == "fix/x" and not (tree / "b.txt").exists()
    git(tree, "cat-file", "-e", "fix/x:b.txt")


def test_no_step_of_an_update_is_cut_off_by_a_clock(repos, monkeypatch):
    """2026-12-22 19:00: the update died after 60 seconds inside `git checkout` on a busy disk."""
    _, _, tree, advance = repos
    advance("[project]\n", name="pyproject.toml")
    seen, real = [], inst.fkproc.run

    def run(cmd, **kw):
        seen.append((cmd, kw.get("timeout")))
        return real(cmd, **kw)
    monkeypatch.setattr(inst.fkproc, "run", run)
    row = inst.sync(tree, run=FakeRun())
    assert row["verdict"] == "OK"
    git_calls = [(c, t) for c, t in seen if c[0] == "git"]
    assert any("checkout" in c for c, _ in git_calls) and any("fetch" in c for c, _ in git_calls)
    assert [c for c, t in git_calls if t is not None] == []


def test_a_fetch_that_receives_nothing_ends_itself():
    assert "http.lowSpeedLimit=1" in inst.FETCH and "http.lowSpeedTime=120" in inst.FETCH


def test_nothing_is_loaded_from_the_new_tree_after_the_move(repos, monkeypatch):
    """2026-12-24: new core/sync.py loaded beside the old core/settings.py after the move: ImportError in the middle."""
    _, _, tree, advance = repos
    advance()
    order, real, load = [], inst._git, inst._load_the_rest
    monkeypatch.setattr(inst, "_load_the_rest", lambda: (order.append("load"), load()))
    monkeypatch.setattr(inst, "_git", lambda t, *a, **k: (order.append(a[0]), real(t, *a, **k))[1])
    assert inst.sync(tree, run=FakeRun())["ok"]
    assert "load" in order and order.index("load") < order.index("checkout")
    code = ("import sys\nfrom fieldkit.core import installed\ninstalled._load_the_rest()\n"
            "print(*[m for m in ('core.sync', 'core.editable', 'hookd.switch', 'hookd.hookprogram') if 'fieldkit.' + m not in sys.modules])")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "", r.stdout + r.stderr[-300:]


def test_the_checkout_of_an_update_leaves_the_bytecode_to_the_update_itself(repos, monkeypatch):
    """G19.132: git's hook started a second Python that compiled the same files the update compiles next."""
    _, _, tree, advance = repos
    advance()
    monkeypatch.delenv("FIELDKIT_COMPILE_LATER", raising=False)
    seen, real = [], inst._git
    monkeypatch.setattr(inst, "_git", lambda t, *a, **k: (seen.append((a[0], os.environ.get("FIELDKIT_COMPILE_LATER"))), real(t, *a, **k))[1])
    assert inst.sync(tree, run=FakeRun())["ok"]
    assert ("checkout", "1") in seen and ("checkout", None) not in seen
    assert "FIELDKIT_COMPILE_LATER" not in os.environ
