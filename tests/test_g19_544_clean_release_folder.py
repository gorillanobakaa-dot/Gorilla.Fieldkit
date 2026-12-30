"""G19.544: the release stages read only what git would publish, and start from a clean folder."""
import subprocess
from pathlib import Path

from fieldkit.build import failure_checks
from fieldkit.emerge import cleanfolder

ROLLING_LINE = "curl https://example.org/x/releases/download/latest/a.zip\n"


def _git(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def _repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "ok.md").write_text("fine\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    nested = root / ".claude" / "worktrees" / "old"
    nested.parent.mkdir(parents=True)
    _git(root, "worktree", "add", "--detach", str(nested), "HEAD")
    (nested / "bad.md").write_text(ROLLING_LINE, encoding="utf-8")
    return root


def test_rolling_scan_ignores_a_nested_work_folder(tmp_path):
    root = _repo(tmp_path)
    assert (root / ".claude/worktrees/old/bad.md").is_file()          # the case is there
    assert failure_checks.rolling_url({"root": str(root)}) == []
    (root / "ok.md").write_text(ROLLING_LINE, encoding="utf-8")
    assert len(failure_checks.rolling_url({"root": str(root)})) == 1  # a tracked line is still found


def test_a_folder_that_is_no_repository_is_read_whole(tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "a.md").write_text(ROLLING_LINE, encoding="utf-8")
    assert len(failure_checks.rolling_url({"root": str(tmp_path / "d")})) == 1


def test_clean_folder_is_made_at_the_same_commit_when_clutter_stands(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    (root / "untracked").mkdir()
    (root / "untracked" / "f.txt").write_text("x", encoding="utf-8")
    from fieldkit import scratch
    monkeypatch.setattr(scratch, "root", lambda: tmp_path / "scratch")
    found = cleanfolder.clutter(root)
    assert ".claude/worktrees/old/" in found and "untracked/" in found
    said = []
    work = Path(cleanfolder.clean_folder(root, say=said.append))
    assert (work / "ok.md").is_file() and not (work / ".claude").exists()
    assert cleanfolder.clutter(work) == [] and "clean work folder" in said[0]


def test_a_clean_tree_has_no_clutter(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a").write_text("a", encoding="utf-8")
    assert cleanfolder.clutter(root) == []


def test_findings_outside_the_tracked_tree_are_clutter_not_the_release(tmp_path):
    root = _repo(tmp_path)
    out = root / ".claude" / "worktrees" / "old" / "bad.md"
    tail = f"stored check rolling-url: x\n  found: {out}:1 downloads from a rolling tag: y"
    assert cleanfolder.outside_tree(root, tail) == [".claude/worktrees/old/bad.md"]
    both = tail + f"\n  found: {root / 'ok.md'}:1 downloads from a rolling tag: y"
    assert cleanfolder.outside_tree(root, both) == []                  # one tracked finding: a real failure
    assert cleanfolder.outside_tree(root, "no findings here") == []


def test_telemetry_stage_reads_only_tracked_files(tmp_path):
    from fieldkit.emerge import stages
    root = _repo(tmp_path)
    (root / "untracked.py").write_text("import posthog\n", encoding="utf-8")  # telemetry-ok: test fixture, text written to a temp file; nothing is imported or sent
    assert (root / "untracked.py").is_file()                          # the case is there
    assert stages.telemetry_scan(None, str(root))["ok"] is True       # untracked file: not read
    (root / "ok.py").write_text("import posthog\n", encoding="utf-8")  # telemetry-ok: test fixture, text written to a temp file; nothing is imported or sent
    _git(root, "add", "ok.py")
    assert stages.telemetry_scan(None, str(root))["ok"] is False      # tracked file: still a finding


def test_a_plain_folder_is_no_repository_and_has_no_clutter_answer(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert cleanfolder.clutter(plain) is None                         # git cannot say: never read as clean


def test_a_failure_with_a_real_line_beside_the_findings_is_no_clutter(tmp_path):
    root = _repo(tmp_path)
    out = root / ".claude" / "worktrees" / "old" / "bad.md"
    tail = f"  found: {out}:1 downloads from a rolling tag: y\nok.py:1: AssertionError real failure"
    assert cleanfolder.outside_tree(root, tail) == []


def test_the_fixer_is_not_started_for_clutter_only(tmp_path):
    from fieldkit.emerge.runner import Emerge
    root = _repo(tmp_path)
    out = root / ".claude" / "worktrees" / "old" / "bad.md"
    tail = f"stored check rolling-url: x\n  found: {out}:1 downloads from a rolling tag: y"
    stub = type("Stub", (), {"_source_root": lambda self: root, "say": lambda self, m: None})()
    assert Emerge._fixable(stub, {"fix": True}, tail) is False
    assert Emerge._fixable(stub, {"fix": True}, "2 failed\nok.py:1: AssertionError") is True


def test_release_mode_builds_from_the_clean_folder_and_other_modes_do_not(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from fieldkit.emerge import Recipe, _from_clean_folder
    root = _repo(tmp_path)
    made = []
    monkeypatch.setattr(cleanfolder, "clean_folder", lambda src, say=print: made.append(src) or str(tmp_path / "w"))
    loaded = []
    monkeypatch.setattr(Recipe, "load", classmethod(lambda cls, name, overrides=None, strict=True:
                                                    loaded.append(overrides) or "RECIPE"))
    r = SimpleNamespace(vars={"src": str(root)})
    assert _from_clean_folder(r, SimpleNamespace(mode="release", var=[], recipe="x"), say=lambda m: None) == "RECIPE"
    assert made == [str(root)] and loaded[0]["src"] == str(tmp_path / "w")
    assert _from_clean_folder(r, SimpleNamespace(mode="iterate", var=[], recipe="x")) is r
    assert made == [str(root)]                                        # the other mode built nothing


def test_a_failed_git_read_starts_no_stage(tmp_path, monkeypatch):
    import pytest
    from fieldkit.emerge import _from_clean_folder
    root = _repo(tmp_path)
    monkeypatch.setattr(cleanfolder, "_git", lambda src, *a: None)    # every git read fails
    from types import SimpleNamespace
    with pytest.raises(cleanfolder.CleanFolderError):
        _from_clean_folder(SimpleNamespace(vars={"src": str(root)}),
                           SimpleNamespace(mode="release", var=[], recipe="x"))
