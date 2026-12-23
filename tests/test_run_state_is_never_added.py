"""G18.33 (session.read-the-list-before-add-all): run state a local run leaves at the top of a work folder never goes
into a commit, even by `git add -A`. Incident 2026-12-22: lifecycle/reap.stamp was committed and pushed."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_STATE = ("state/autopilot/x.json", "lifecycle/reap.stamp", "lifecycle/anything.json", "reap.stamp",
             "fieldkit/lifecycle/reap.stamp")


def _ignored(path):
    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT, capture_output=True)
    return r.returncode == 0


def test_every_run_state_path_is_ignored_so_add_all_skips_it():
    assert [p for p in RUN_STATE if not _ignored(p)] == []


def test_the_package_code_folder_of_the_same_name_is_still_tracked():
    assert not _ignored("fieldkit/lifecycle/keeper.py")          # /lifecycle/ is the top folder only


def test_no_run_state_is_tracked_now():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    assert [f for f in tracked if f.startswith(("state/", "lifecycle/")) or f.endswith(".stamp")] == []
