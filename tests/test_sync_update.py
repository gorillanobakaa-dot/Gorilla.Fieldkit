"""I-45: sync --apply moves a clean detached primary checkout, and nothing else; the session hook's update."""
import json
import subprocess

import pytest

from fieldkit.core import sync


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, name):
    (repo / name).write_text(name, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def pair(tmp_path, monkeypatch):
    up, here = tmp_path / "up", tmp_path / "here"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    commit(up, "a")
    subprocess.run(["git", "clone", "-q", str(up), str(here)], check=True)
    git(here, "checkout", "-q", "--detach")
    tip = commit(up, "b")
    git(here, "fetch", "-q", "origin")
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    return here, tip


def green(slug, sha):
    return True, "green"


def test_detached_primary_checkout_is_moved(pair):
    here, tip = pair
    row = sync.apply(sync.state(here), ci=green)
    assert row["verdict"] == "TAKEN" and git(here, "rev-parse", "HEAD") == tip
    assert git(here, "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"
    assert sync.state(here)["verdict"] == "IN-SYNC"


@pytest.mark.parametrize("spoil", ["red", "own-commit", "branch"])
def test_detached_move_refuses(pair, spoil):
    here, _ = pair
    if spoil == "own-commit":
        commit(here, "mine")
    row = sync.state(here)
    if spoil == "branch":                      # checked out after state() read it
        git(here, "checkout", "-q", "-b", "work")
    before = git(here, "rev-parse", "HEAD")
    sync.apply(row, ci=(lambda s, h: (False, "red")) if spoil == "red" else green)
    assert git(here, "rev-parse", "HEAD") == before


def test_detached_linked_worktree_is_left_to_installed(pair, tmp_path):
    here, _ = pair
    git(here, "worktree", "add", "-q", "--detach", str(tmp_path / "wt"))
    assert sync.state(tmp_path / "wt")["verdict"] == "NO-UPSTREAM"
    assert sync.main_checkout(tmp_path / "wt").resolve() == here.resolve()


def test_a_branch_the_fetch_rule_leaves_out_never_gets_an_upstream(pair):
    """G19.132: the answer without a fetch is the answer after one, and a wider fetch rule ends it."""
    here, _ = pair
    assert sync.never_upstream(here) is None, "a detached checkout: the full work"
    git(here, "checkout", "-q", "main")
    assert sync.never_upstream(here) is None, "main has an upstream"
    git(here, "checkout", "-q", "-b", "fix/x")
    git(here, "push", "-q", "origin", "fix/x")
    git(here, "update-ref", "-d", "refs/remotes/origin/fix/x")
    git(here, "config", "branch.fix/x.remote", "origin")
    git(here, "config", "branch.fix/x.merge", "refs/heads/fix/x")
    git(here, "config", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main")
    quick, full = sync.never_upstream(here), sync.state(here)
    assert quick.pop("quick") and quick == full and full["verdict"] == "NO-UPSTREAM"
    git(here, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    assert sync.never_upstream(here) is None, "a fetch can bring it now"
    assert sync.state(here)["verdict"] == "IN-SYNC"


def test_reinstall_only_when_packaging_changed(pair):
    here, _ = pair
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    old = git(here, "rev-parse", "HEAD")
    new = commit(here, "c")
    assert sync.reinstall(here, old, new, run=run, installed_from=here) == (True, "") and not calls
    newer = commit(here, "pyproject.toml")
    assert sync.reinstall(here, new, newer, run=run, installed_from=here)[0] and "--no-deps" in calls[0]


def test_packaging_change_from_another_folder_still_checks_the_wheel(pair, monkeypatch, tmp_path):
    here, _ = pair
    from fieldkit.core import installed
    seen = []
    monkeypatch.setattr(installed, "_wheel_level", lambda run, tree=None: seen.append(tree) or "; wheel rebuilt (x)")
    old = git(here, "rev-parse", "HEAD")
    new = commit(here, "pyproject.toml")
    assert sync.reinstall(here, old, new, run=None, installed_from=tmp_path) == (True, "wheel rebuilt (x)")
    assert seen == [here]


def test_auto_update_starts_once(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_AUTO_UPDATE", raising=False)
    monkeypatch.delenv("FIELDKIT_AUTOPILOT", raising=False)
    calls = []
    spawn = lambda cmd, **kw: calls.append(cmd)  # noqa: E731
    assert sync.auto_update(spawn=spawn, home=tmp_path) is True
    assert sync.auto_update(spawn=spawn, home=tmp_path) is False
    assert len(calls) == 1 and calls[0][-2:] == ["sync", "--apply"]


def test_card_file_is_parsed_once_per_content(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    import yaml
    spec = importlib.util.spec_from_file_location("install_skills", Path(sync.ROOT) / "install_skills.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls, real = [], yaml.safe_load
    monkeypatch.setattr(yaml, "safe_load", lambda text: calls.append(1) or real(text))
    card = tmp_path / "tools.yaml"
    card.write_text("tools: []", encoding="utf-8")
    assert mod._parsed(card) == mod._parsed(card) == {"tools": []} and len(calls) == 1
    card.write_text("tools: [1]", encoding="utf-8")
    assert mod._parsed(card) == {"tools": [1]} and len(calls) == 2


def test_merged_rules_reach_the_agents_by_themselves_but_never_the_first_time_or_unmerged(pair, tmp_path):
    """Owner 2026-12-08: a change of the one source reaches every agent's file with the update."""
    here = tmp_path / "here"
    git(here, "checkout", "-q", "--detach", "origin/main")
    home, calls = tmp_path / "home", []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, '[{"path": "x/CLAUDE.md", "done": "updated (backup b)"}]\nNEXT: x', "")

    (home / ".claude").mkdir(parents=True)
    assert sync.rules_row(here, home, run) is None and not calls                  # no rules here: a person decides
    (home / ".claude" / "CLAUDE.md").write_text("<!-- fieldkit-core-rules v1 -->\nx\n<!-- /fieldkit-core-rules -->\n",
                                                encoding="utf-8")
    row = sync.rules_row(here, home, run)
    assert row["verdict"] == "WRITTEN" and "CLAUDE.md" in row["why"] and "install" in calls[0]
    (here / "rules").mkdir()
    commit(here, "rules/rules.yaml")
    assert sync.rules_row(here, home, run)["verdict"] == "SKIPPED" and len(calls) == 1


def test_a_release_folder_gets_the_new_rules_and_hooks_too(tmp_path, monkeypatch):
    """2026-12-24: it has no git, git was asked whether its rules are merged, and every update skipped them as "[ok]"."""
    from fieldkit import portable, rules
    folder, calls = tmp_path / "Fieldkit", []
    folder.mkdir()
    monkeypatch.setattr(rules, "carried", lambda home=None: {"claude-code": "x"})
    run = lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, '[{"path": "CLAUDE.md", "done": "updated"}]', "")  # noqa: E731
    assert sync.rules_row(folder, tmp_path, run)["verdict"] == "WRITTEN" and calls
    state = {"ok": False}
    monkeypatch.setattr(sync, "ROOT", folder)
    monkeypatch.setattr(portable, "check", lambda home: [{"id": "guard-hooks", "ok": state["ok"]}])
    monkeypatch.setattr(portable, "apply", lambda home: state.update(ok=True))
    assert sync.portable_row(tmp_path)["verdict"] == "WRITTEN" and state["ok"]
    alone = tmp_path / "site-packages"                          # a wheel without its source folder: nothing to write from
    alone.mkdir()
    state["ok"], before = False, len(calls)
    monkeypatch.setattr(sync, "ROOT", alone)
    for row in (lambda: sync.portable_row(tmp_path), lambda: sync.rules_row(alone, tmp_path, run)):
        with pytest.raises(RuntimeError, match="source folder is gone"):
            row()
    assert not state["ok"] and len(calls) == before


def test_a_wheel_lets_the_folder_it_was_built_from_do_the_update(tmp_path, monkeypatch):
    src, wheel, stamp = _fieldkit_tree(tmp_path / "src"), tmp_path / "site-packages", tmp_path / "stamp.json"
    wheel.mkdir()
    stamp.write_text(json.dumps({"source": str(src)}), encoding="utf-8")
    assert sync.source_tree(wheel, stamp) == src and sync.source_tree(src, stamp) is None
    stamp.write_text(json.dumps({"source": str(wheel)}), encoding="utf-8")
    monkeypatch.setattr("fieldkit.core.installed._sibling_installed", lambda env: None)
    assert sync.source_tree(wheel, stamp) is None               # a stamp that names a package folder is no source
    other = tmp_path / "other" / "site-packages"                # a package folder that does hold sync.py is still no source
    (other / "fieldkit" / "core").mkdir(parents=True)
    (other / "fieldkit" / "core" / "sync.py").write_text("", encoding="utf-8")
    stamp.write_text(json.dumps({"source": str(other)}), encoding="utf-8")
    assert sync.source_tree(wheel, stamp) is None
    ran = []
    run = lambda cmd, **kw: ran.append((cmd, kw)) or subprocess.CompletedProcess(cmd, 3)  # noqa: E731
    monkeypatch.setattr(sync, "cwd_checkout", lambda cwd=None: tmp_path / "mine")
    assert sync.from_source(["--apply"], src, run, {"A": "1"}) == 3
    (cmd, kw), = ran
    assert cmd[1:] == ["-m", "fieldkit", "sync", "--apply", "--repo", str(tmp_path / "mine")] and kw["cwd"] == str(src)
    assert sync.from_source(["--apply"], src, run, kw["env"]) is None and len(ran) == 1      # never a second time
    assert kw["env"]["A"] == "1"
    import argparse
    from fieldkit import cli
    monkeypatch.setattr(sync, "from_source", lambda words: ran.append(words) or 7)
    asked = argparse.Namespace(apply=True, repo=["x"], no_fetch=True, json=True)
    assert cli.cmd_sync(asked) == 7 and ran[-1] == ["--apply", "--no-fetch", "--json", "--repo", "x"]


def test_a_part_that_could_not_be_looked_at_is_not_ok(monkeypatch):
    from fieldkit import rules_song

    def gone(*a, **k):
        raise FileNotFoundError("rules/song.yaml")
    monkeypatch.setattr(sync, "repos", lambda extra=(): [])
    monkeypatch.setattr("fieldkit.core.relupdate.row", lambda *a, **k: None)
    monkeypatch.setattr("fieldkit.core.installed.locate", gone)
    monkeypatch.setattr(sync, "skills_row", lambda apply: {"repo": "agent skills", "ok": True, "verdict": "OK", "why": ""})
    monkeypatch.setattr(rules_song, "inventory", gone)
    monkeypatch.setattr(rules_song, "store_apply", lambda *a, **k: [])
    monkeypatch.setattr(sync, "rules_row", gone)
    monkeypatch.setattr(sync, "portable_row", gone)
    monkeypatch.setattr("fieldkit.compileonce.build", lambda root: None)
    rows = {r["repo"]: r for r in sync.run(do_apply=True, fetch=False)}
    assert not any(rows[n]["ok"] for n in ("installed copy", "instruction files", "agent rules", "portable items")), rows
    assert "song.yaml" in rows["instruction files"]["why"] and sync.exit_code(rows.values()) == 3


def _fieldkit_tree(root):
    (root / "fieldkit" / "core").mkdir(parents=True)
    (root / "fieldkit" / "core" / "sync.py").write_text("", encoding="utf-8")
    (root / ".git").mkdir()
    return root


def test_a_release_folder_syncs_the_checkout_it_runs_in(tmp_path, monkeypatch):
    """G15.15: `fieldkit` from a release folder (no .git) listed no repository and said SYNC: OK while the main
    checkout it ran in was 18 commits behind."""
    co = _fieldkit_tree(tmp_path / "Fieldkit")
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    (co / "fieldkit.local.json").write_text(json.dumps({"sync": {"repos": [str(other)]}}), encoding="utf-8")
    (co / "docs").mkdir()
    monkeypatch.setattr(sync, "ROOT", tmp_path / "site-packages")
    monkeypatch.setattr("fieldkit.core.settings.local_settings", lambda: {})
    got = {p.resolve() for p in sync.repos(cwd=co / "docs")}
    assert co.resolve() in got and other.resolve() in got


def test_a_release_folder_outside_a_checkout_syncs_nothing_else(tmp_path, monkeypatch):
    plain = tmp_path / "proj"
    (plain / ".git").mkdir(parents=True)                       # a git tree, but not Fieldkit's
    monkeypatch.setattr(sync, "ROOT", tmp_path / "site-packages")
    monkeypatch.setattr("fieldkit.core.settings.local_settings", lambda: {})
    assert sync.repos(cwd=plain) == [] and sync.cwd_checkout(tmp_path) is None


def test_a_git_checkout_root_does_not_add_the_cwd(tmp_path, monkeypatch):
    root = _fieldkit_tree(tmp_path / "root")
    co = _fieldkit_tree(tmp_path / "Fieldkit")
    monkeypatch.setattr(sync, "ROOT", root)
    monkeypatch.setattr("fieldkit.core.settings.local_settings", lambda: {})
    assert co.resolve() not in {p.resolve() for p in sync.repos(cwd=co)}


def test_a_wheel_copy_is_rebuilt_when_it_runs_another_commit():
    """2026-12-15: the wheel ran 11:49 code until 22:50; a rebuild came only when pyproject.toml changed."""
    from fieldkit.core import installed
    fixed = []
    row = {"kind": "install", "mode": "wheel", "detail": "fk and fieldkit run a wheel built from c32c2f05, not X's"}
    txt = installed._wheel_level(check=lambda run: row, fix=lambda r, run: fixed.append(r) or 0)
    assert fixed == [row] and "wheel rebuilt" in txt and "c32c2f05" in txt and "FAILED" not in txt
    assert installed._wheel_level(check=lambda run: None, fix=lambda r, run: fixed.append(r)) == ""
    assert "FAILED" in installed._wheel_level(check=lambda run: row, fix=lambda r, run: 1)
    assert installed._wheel_level(check=lambda run: dict(row, mode=None), fix=lambda r, run: fixed.append(r)) == ""


def test_a_wheel_whose_stamp_folder_is_gone_is_rebuilt_and_says_so(tmp_path, monkeypatch):
    """G19.256: a stamp naming a folder that is gone was read as nothing to rebuild; the copy ran old code."""
    from fieldkit.core import editable, installed
    gone = str(tmp_path / "moved-away")
    monkeypatch.setattr(editable, "read_stamp", lambda *a, **k: {"source": gone})
    fixed = []
    row = {"kind": "install", "mode": "wheel", "detail": "a wheel built from c32c2f05, not X's"}
    txt = installed._wheel_level(check=lambda run: row, fix=lambda r, run: fixed.append(r) or 0, tree=tmp_path)
    assert fixed == [row] and "moved-away" in txt and "wheel rebuilt" in txt


def test_g17_30_dirty_main_checkout_is_a_finding_naming_the_files(pair):
    here, _ = pair
    (here / "a").write_text("edited", encoding="utf-8")
    row = sync.state(here)
    assert row["dirty_files"] == ["a"]
    assert "FINDING" in row["why"] and "a" in row["why"] and not row["ok"]


def test_g17_30_keeper_flips_write_nothing_in_the_main_checkout(tmp_path):
    from fieldkit.lifecycle import slotfill
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    row = tmp_path / "docs" / "plan" / "rows" / "X1.md"
    row.write_text("OPEN", encoding="utf-8")
    shipped = {}

    class P:
        repo = str(tmp_path)

        def ship_flips(self, files, rows):
            shipped.update(files)
            return True, "pr"

    pend = slotfill._Pending(P())
    pend.write(row, "DONE", "X1")
    assert row.read_text(encoding="utf-8") == "OPEN"
    assert pend.flush() is not None
    assert shipped == {"docs/plan/rows/X1.md": "DONE"} and row.read_text(encoding="utf-8") == "OPEN"


def _flip_ports(tmp_path, text):
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    master = tmp_path / "docs" / "plan" / "MASTER.md"
    master.write_text("| X1 | do it | OPEN |\n", encoding="utf-8")
    row = tmp_path / "docs" / "plan" / "rows" / "X1.md"
    row.write_text("| X1 | do it | OPEN |\n", encoding="utf-8")
    shipped = []

    class P:
        repo = str(tmp_path)

        def plan_files(self):
            return str(master), ""

        def row_file(self, r):
            return str(row)

        def pr_merged(self, n):
            return {"merged": True, "sha": "abcdef1234", "text": text}

        def ship_flips(self, files, rows):
            shipped.append((dict(files), list(rows)))
            return True, "pr"

    st = {"rows": {"X1": {"job": "J1"}}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/7"}}, "now": 1}
    return P(), st, ctx, master, row, shipped


def test_g17_30_keeper_rule_ships_a_done_mark_and_never_writes_the_main_checkout(tmp_path):
    from fieldkit.lifecycle import slotfill
    p, st, ctx, master, row, shipped = _flip_ports(tmp_path, "X1: the fix")
    before = {f: f.read_text(encoding="utf-8") for f in (master, row)}
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert {f: f.read_text(encoding="utf-8") for f in (master, row)} == before
    assert len(shipped) == 1 and shipped[0][1] == ["X1"]
    assert "DONE" in shipped[0][0]["docs/plan/MASTER.md"]


def test_g17_30_keeper_part_note_is_shipped_not_written(tmp_path):
    from fieldkit.lifecycle import slotfill
    p, st, ctx, master, row, shipped = _flip_ports(tmp_path, "X1: stage 1 of the fix")
    before = row.read_text(encoding="utf-8")
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert row.read_text(encoding="utf-8") == before
    assert shipped and "PR 7" in shipped[0][0]["docs/plan/rows/X1.md"]


def test_the_part_note_goes_to_the_keepers_repository_not_to_the_folder_of_the_code(tmp_path):
    """2026-12-23: the real keeper has no row_file(); the path was then built from the code's own folder and the line
    was written into the installed copy, which refused every update after it."""
    from fieldkit.lifecycle import slotfill
    p, st, ctx, master, row, shipped = _flip_ports(tmp_path, "X1: stage 1 of the fix")
    real = type("Real", (), {k: v for k, v in vars(type(p)).items() if k != "row_file"})()
    assert not hasattr(real, "row_file")
    before = row.read_text(encoding="utf-8")
    slotfill.rule_plan_flip(real, {}, st, ctx)
    assert row.read_text(encoding="utf-8") == before
    assert shipped and "PR 7" in shipped[0][0]["docs/plan/rows/X1.md"]


def test_a_row_with_its_own_file_is_marked_there_and_the_generated_copy_is_left_alone(tmp_path):
    """2026-12-22: the mark went into the owner's generated copy; adopt() took it for an edit by hand and wrote it into
    the main checkout, which then stayed dirty and behind main."""
    from fieldkit.lifecycle import slotfill
    p, st, ctx, _, row, shipped = _flip_ports(tmp_path, "X1: the fix")
    row.write_text("---\nstate: PARTLY\nplan: a\n---\nFirst line.\nSecond line.\n", encoding="utf-8")
    copy = tmp_path.parent / (tmp_path.name + "-owner-copy.md")
    copy.write_text("| X1 | do it | PARTLY |\n", encoding="utf-8")
    p.plan_files = lambda: (str(copy), "")
    before = row.read_bytes()
    slotfill.rule_plan_flip(p, {}, st, ctx)
    assert copy.read_text(encoding="utf-8") == "| X1 | do it | PARTLY |\n" and row.read_bytes() == before
    text = shipped[0][0]["docs/plan/rows/X1.md"]
    assert "state: DONE: PR 7 (merge abcdef12), NOT verified until released" in text
    assert "First line.\nSecond line." in text and st["rows"]["X1"]["closed"]


def test_a_row_main_already_calls_done_is_not_shipped_again(tmp_path):
    from fieldkit.lifecycle import slotfill
    p, st, ctx, _, row, shipped = _flip_ports(tmp_path, "X1: the fix")
    row.write_text("---\nstate: DONE: by hand\n---\nText.\n", encoding="utf-8")
    assert slotfill.rule_plan_flip(p, {}, st, ctx) and not shipped and st["rows"]["X1"]["closed"]
