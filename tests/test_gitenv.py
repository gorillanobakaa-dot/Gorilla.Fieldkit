"""G10.4c: every git Fieldkit starts runs without the fsmonitor daemon (fieldkit/core/gitenv.py)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.core import gitenv


def test_adds_the_setting_once_after_existing_entries():
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "x"}
    assert gitenv.no_fsmonitor(env) and gitenv.no_fsmonitor(env)
    assert env["GIT_CONFIG_COUNT"] == "2"
    assert (env["GIT_CONFIG_KEY_1"], env["GIT_CONFIG_VALUE_1"]) == ("core.fsmonitor", "false")


def test_the_owner_can_keep_the_daemon_and_a_bad_list_is_left_alone():
    assert not gitenv.no_fsmonitor({"FIELDKIT_GIT_FSMONITOR": "1"})
    bad = {"GIT_CONFIG_COUNT": "x"}
    assert not gitenv.no_fsmonitor(bad) and bad == {"GIT_CONFIG_COUNT": "x"}


def test_an_explicit_true_is_reported_not_overwritten():
    env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "true"}
    assert not gitenv.no_fsmonitor(env) and env["GIT_CONFIG_VALUE_0"] == "true"


def test_importing_fieldkit_sets_it_for_child_git_processes():
    """In a fresh Python: conftest.py clears GIT_CONFIG_* for the test process itself, so check the import there."""
    if not shutil.which("git"):
        pytest.skip("no git")
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_CONFIG_KEY_") and not k.startswith("GIT_CONFIG_VALUE_")
           and k not in ("GIT_CONFIG_COUNT", "FIELDKIT_GIT_FSMONITOR")}
    env["PYTHONPATH"] = str(root)
    code = ("import fieldkit, subprocess; print(subprocess.run(['git', 'config', '--get', 'core.fsmonitor'], "
            "capture_output=True, text=True).stdout.strip())")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=root, timeout=120)
    assert out.stdout.strip() == "false", out.stderr
