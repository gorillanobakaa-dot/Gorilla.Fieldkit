"""G15.46: `installed check` measures what RUNS (what Python imports), not only the installed tree."""
import subprocess

import pytest

from fieldkit.core import installed as inst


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

    def advance():
        (work / "a.txt").write_text("2")
        git(work, "add", "."); git(work, "commit", "-qm", "next"); git(work, "push", "-q", "origin", "HEAD:main")
    return origin, work, tree, advance


def _fake_import(path):
    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, str(path) + "\n", "")


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(inst, "_site_copies", lambda: [])
    monkeypatch.setattr(inst, "_main_checkout", lambda t: None)


def test_runtime_passes_when_import_is_the_installed_tree(repos, quiet):
    tree = repos[2]
    assert inst.runtime_check(tree, _fake_import(tree / "fieldkit" / "__init__.py")) == []


def test_runtime_fails_when_import_is_elsewhere(repos, quiet, tmp_path):
    bad = inst.runtime_check(repos[2], _fake_import(tmp_path / "site" / "fieldkit" / "__init__.py"))
    assert len(bad) == 1 and "not the installed tree" in bad[0]


def test_runtime_fails_on_a_plain_site_packages_copy(repos, monkeypatch, tmp_path):
    tree = repos[2]
    monkeypatch.setattr(inst, "_site_copies", lambda: [tmp_path / "fieldkit-0.10.30.dist-info"])
    monkeypatch.setattr(inst, "_main_checkout", lambda t: None)
    bad = inst.runtime_check(tree, _fake_import(tree / "fieldkit" / "__init__.py"))
    assert any("plain fieldkit copy" in b for b in bad)


@pytest.fixture
def own_wheel(monkeypatch, tmp_path):
    """Fieldkit installed as a wheel on purpose, for a sandboxed agent; -> set(commit)."""
    from fieldkit.core import editable
    monkeypatch.setattr(inst, "_site_copies", lambda: [tmp_path / "site" / "fieldkit"])
    monkeypatch.setattr(inst, "_main_checkout", lambda t: None)
    monkeypatch.setattr(editable, "install_mode", lambda *a, **k: ("wheel", None))
    return lambda commit: monkeypatch.setattr(editable, "read_stamp", lambda *a: {"commit": commit})


def test_fieldkits_own_wheel_is_no_leftover_while_level(repos, own_wheel, tmp_path):
    """2026-12-20: the repair turned the wheel of the sandboxed agent into an editable install."""
    tree, run = repos[2], _fake_import(tmp_path / "site" / "fieldkit" / "__init__.py")
    own_wheel(git(tree, "rev-parse", "HEAD"))
    assert inst.runtime_check(tree, run) == []
    own_wheel("0" * 40)
    bad = inst.runtime_check(tree, run)
    assert len(bad) == 1 and "installed wheel runs" in bad[0]


def test_repair_keeps_a_wheel_a_wheel(repos, own_wheel, monkeypatch):
    from fieldkit.core import editable
    own_wheel("0" * 40)
    built = []
    monkeypatch.setattr(editable, "wheel", lambda src, run=None: built.append(src) or 0)
    assert inst.runtime_repair(repos[2], run=lambda *a, **k: pytest.fail("no editable install")) == "wheel rebuilt"
    assert built == [repos[2]]


def test_sync_does_not_reinstall_because_a_checkout_is_behind(repos, monkeypatch):
    monkeypatch.setattr(inst, "runtime_check", lambda t, run=None: ["the main checkout X is 17 commit(s) behind main"])
    monkeypatch.setattr(inst, "runtime_repair", lambda t, run=None: pytest.fail("a reinstall moves no checkout"))
    monkeypatch.setattr(inst, "_smoke", lambda t, run=None: (True, "fieldkit 0"))
    monkeypatch.setattr(inst, "_wheel_level", lambda *a, **k: "")
    assert inst.sync(repos[2], run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))["ok"]


def test_site_copies_ignores_editable_and_finds_a_folder(tmp_path, monkeypatch):
    import sysconfig
    sp = tmp_path / "sp"
    (sp / "fieldkit-1.dist-info").mkdir(parents=True)
    (sp / "fieldkit-1.dist-info" / "direct_url.json").write_text('{"dir_info": {"editable": true}}')
    monkeypatch.setattr(sysconfig, "get_paths", lambda *a, **k: {"purelib": str(sp), "platlib": str(sp)})
    assert inst._site_copies() == []
    (sp / "fieldkit").mkdir()
    assert inst._site_copies() == [sp / "fieldkit"]


def test_runtime_fails_when_checkout_runs_old_code(repos, monkeypatch):
    origin, _, tree, advance = repos
    co = tree.parent / "co"
    subprocess.run(["git", "clone", "-q", str(origin), str(co)], check=True)
    (co / "fieldkit").mkdir()
    advance()
    git(co, "fetch", "-q", "origin")
    monkeypatch.setattr(inst, "_site_copies", lambda: [])
    monkeypatch.setattr(inst, "_main_checkout", lambda t: co)

    def run(cmd, **kw):
        p = tree if "-I" in cmd else co
        return subprocess.CompletedProcess(cmd, 0, str(p / "fieldkit" / "__init__.py") + "\n", "")
    bad = inst.runtime_check(tree, run)
    assert len(bad) == 1 and "main checkout" in bad[0] and "behind" in bad[0]


def test_running_behind_names_old_code_and_is_silent_when_level(repos):
    tree, advance = repos[2], repos[3]
    assert inst.running_behind(tree) == ""
    advance()
    git(tree, "fetch", "-q", "origin")
    said = inst.running_behind(tree)
    assert "OLD code" in said and "1 commit" in said


def test_sync_repairs_the_runtime_when_it_is_wrong(repos, monkeypatch):
    tree = repos[2]
    monkeypatch.setattr(inst, "runtime_check", lambda t, run=None: ["fieldkit imports from X"])
    monkeypatch.setattr(inst, "runtime_repair", lambda t, run=None: "editable install ok")
    monkeypatch.setattr(inst, "_smoke", lambda t, run=None: (True, "fieldkit 0"))
    monkeypatch.setattr(inst, "_join_hook_server", lambda t: None)
    monkeypatch.setattr(inst, "_wheel_level", lambda *a, **k: "")
    row = inst.sync(tree, fetch=True, run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    assert "runtime repaired: editable install ok" in row["why"]


def test_rows_only_dirt_does_not_block_a_fast_forward(repos):
    from fieldkit.core import sync
    tree = repos[2]
    rows = tree / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "X.md").write_text("a")
    git(tree, "add", "."); git(tree, "commit", "-qm", "row")
    (rows / "X.md").write_text("b")
    assert sync._rows_only(tree)
    (tree / "a.txt").write_text("changed")
    assert not sync._rows_only(tree)


def test_runtime_check_can_be_switched_off_for_the_e2e_tree(repos, monkeypatch, tmp_path):
    """The e2e uses a throwaway tree that is no Fieldkit checkout (main red 934268a6); only the env switch skips."""
    run = _fake_import(tmp_path / "site" / "fieldkit" / "__init__.py")
    assert inst.runtime_check(repos[2], run)
    monkeypatch.setenv("FIELDKIT_NO_RUNTIME_CHECK", "1")
    assert inst.runtime_check(repos[2], run) == []
