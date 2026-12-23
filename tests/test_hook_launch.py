"""G17.86: every guard hook starts from the copy that started the job, never `-m` from the work folder."""
import json
import subprocess
import sys

from fieldkit.autopilot import room, run, shell_hook


def test_no_hook_text_starts_by_module_name():
    texts = [shell_hook.config("kiro"), shell_hook.config("opencode"), room.ANCHOR_CMD, room.STOP_CMD]
    texts += [v[2] for v in room.EXTRA_HOOKS.values() if v[0] == "Stop"]
    for t in texts:
        assert "-m fieldkit." not in t and ("hook_launch" in t or "{launch}" in t)


def test_launcher_runs_module_from_its_own_copy(tmp_path):
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "__init__.py").write_text("<<<<<<< broken merge\n")   # the work folder's fieldkit is broken
    cmd = run.module_hook_command("fieldkit.autopilot.shell_hook", "--command git push --force", python=sys.executable)
    r = subprocess.run(cmd, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert "SyntaxError" not in r.stderr and r.returncode == 2, r.stderr
    ok = subprocess.run(run.module_hook_command("fieldkit.autopilot.shell_hook", "--print kiro"), shell=True,
                        cwd=tmp_path, capture_output=True, text=True)
    assert "preToolUse" in json.loads(ok.stdout)["hooks"]
