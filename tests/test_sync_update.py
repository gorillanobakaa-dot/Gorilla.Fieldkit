"""I-45: sync --apply moves a clean detached primary checkout, and nothing else; the session hook's update."""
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


@pytest.mark.parametrize("spoil", ["red", "dirty", "own-commit", "branch"])
def test_detached_move_refuses(pair, spoil):
    here, _ = pair
    if spoil == "dirty":
        (here / "a").write_text("changed", encoding="utf-8")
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
