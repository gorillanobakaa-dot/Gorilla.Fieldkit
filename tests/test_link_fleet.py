"""G14.33 stage 1: the fixed read-only fleet probes (update-status, git-status, file-read) are in the probe set and
file-read never leaves its folders nor reads a secret. Nothing here touches the network."""
import types

import pytest

from fieldkit.peers import link_fleet, link_probe


def test_fleet_probes_are_in_the_fixed_set():
    for name in ("update-status", "git-status", "file-read"):
        assert name in link_probe.PROBES


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "state" / "jobs" / "T-1").mkdir(parents=True)
    (tmp_path / "state" / "jobs" / "T-1" / "report.md").write_text("all done\n", encoding="utf-8")
    (tmp_path / "state" / "jobs" / "T-1" / "token.txt").write_text("x", encoding="utf-8")
    (tmp_path / "fieldkit.local.json").write_text("{}", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "big.md").write_text("a" * (link_fleet.MAX_BYTES + 10), encoding="utf-8")
    return tmp_path


def test_file_read_reads_an_allowed_file(tree):
    lines, data = link_fleet.file_read("state/jobs/T-1/report.md", root=tree)
    assert lines == ["all done"] and data["cut"] is False


@pytest.mark.parametrize("bad", ["fieldkit.local.json", "state/jobs/../../fieldkit.local.json", "/etc/passwd",
                                 "C:/Windows/win.ini", "state/jobs/T-1/token.txt", "", None,
                                 "state/jobs/T-1/nope.md"])
def test_file_read_refuses(tree, bad):
    with pytest.raises(ValueError):
        link_fleet.file_read(bad, root=tree)


def test_file_read_cuts_big_files(tree):
    lines, data = link_fleet.file_read("docs/big.md", root=tree)
    assert data["cut"] is True and lines[-1].startswith("... cut at")


def test_probe_run_refuses_outside_the_folders():
    r = link_probe.run("file-read", "fieldkit.local.json")
    assert r["ok"] is False


def _fake_git(answers):
    def run(argv, **_):
        key = " ".join(argv[3:])
        return types.SimpleNamespace(returncode=0, stdout=answers.get(key, ""), stderr="")
    return run


def test_update_status_says_behind_and_last_update(tmp_path):
    link_fleet.record_update("left alone: tracked changes in the checkout", home=tmp_path, now=lambda: 0)
    run = _fake_git({"rev-parse HEAD": "a" * 40, "branch --show-current": "main", "rev-parse origin/main": "b" * 40,
                     "rev-list --count HEAD..origin/main": "7"})
    lines, data = link_fleet.update_status(root=tmp_path, run=run, home=tmp_path)
    assert data["behind"] == 7 and "BEHIND 7" in lines[0]
    assert "tracked changes" in lines[1]


def test_git_status_counts_changes(tmp_path):
    run = _fake_git({"branch --show-current": "main", "rev-parse --short HEAD": "abc",
                     "status --porcelain --untracked-files=no": " M a.py\n M b.py", "log --oneline -5": "abc one\nabd two"})
    lines, data = link_fleet.git_status(root=tmp_path, run=run)
    assert data["changed"] == 2 and lines[0].startswith("git: main at abc")
