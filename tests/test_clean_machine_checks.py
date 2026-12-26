"""G19.151: the three checks of 2026-12-25 that were never made, made on the clean machines of CI.
Linux readers of `who storm` and `who startup`, `who tools install` on a computer without Sysinternals, and a
first-screen question answered by typed keys at a pseudo terminal. Each runs the real command as a program."""
import json
import os
import subprocess
import sys
import time

import pytest

from fieldkit import asking

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINUX = sys.platform.startswith("linux")


def _run(args, home, extra_path="", stdin=subprocess.DEVNULL):
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": ROOT}
    if extra_path:
        env["PATH"] = extra_path + os.pathsep + env["PATH"]
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True,
                          env=env, timeout=300, cwd=str(home), stdin=stdin)


@pytest.mark.skipif(not LINUX, reason="the Linux reader: ubuntu-latest is the clean machine")
def test_storm_runs_on_linux_and_says_what_it_could_not_read(tmp_path):
    """The real program, no stand-in. ubuntu-latest has no auditd: the reader must say so in words, never print an
    empty table as if nothing had started. Real auditd records are NOT proven here (left, see row G19.151)."""
    r = _run(["who", "storm", "--json"], tmp_path)
    assert r.returncode in (0, 3), r.stdout + r.stderr
    out = json.loads(r.stdout)
    assert out["total"] == 0, out                   # the case was there: no exec records on this machine
    assert any("auditd" in m for m in out["missing"]), out["missing"]


@pytest.mark.skipif(not LINUX, reason="the Linux reader: ubuntu-latest is the clean machine")
def test_startup_lists_what_the_runner_really_starts(tmp_path):
    """Nothing planted: ubuntu-latest runs systemd, so its enabled units are real entries."""
    r = _run(["who", "startup", "--all", "--json"], tmp_path)
    assert r.returncode in (0, 3), r.stdout + r.stderr
    out = json.loads(r.stdout)
    assert out["total"] >= 1 and out["entries"], out
    assert any(e["kind"] == "systemd unit" for e in out["entries"]), out["entries"][:5]

@pytest.mark.skipif(sys.platform != "win32", reason="Sysinternals are for Windows")
def test_tools_install_without_the_mandate_line_says_what_is_missing_and_installs_nothing(tmp_path):
    from fieldkit.who import fetch
    if not fetch.missing():
        pytest.skip("this runner image already carries the Sysinternals programs: not a clean machine")
    r = _run(["who", "tools", "install"], tmp_path)
    lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    assert r.returncode == 3, r.stdout + r.stderr  # refused: no mandate line is in force on a new computer
    assert lines[0].startswith("TOOLS: refused; missing:"), lines
    assert len(lines) <= asking.MOST and any(ln.startswith("NEXT:") for ln in lines)
    assert fetch.missing(), "refused means nothing was installed"


@pytest.mark.skipif(not LINUX, reason="a pseudo terminal (pty) exists on Linux")
def test_the_real_goal_question_is_answered_by_typed_keys(tmp_path):
    """The real first-screen question of `goal approve` (fieldkit.autopilot.goal._asked), typed at a pty."""
    import pty
    import select
    prog = ("from fieldkit.autopilot import goal\n"
            "ok = goal._asked('g1', {'d': [{'id': 'A1', 'what': 'one thing'}]}, 'THE-WHOLE-TEXT', print, True)\n"
            "print('ANSWER=' + str(ok))\n")
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["PYTHONPATH"] = ROOT
        os.execv(sys.executable, [sys.executable, "-c", prog])
    seen = b""

    def until(word, count=1):
        nonlocal seen
        end = time.monotonic() + 25
        while seen.count(word) < count and time.monotonic() < end:
            if select.select([fd], [], [], 0.2)[0]:
                try:
                    seen += os.read(fd, 4096)
                except OSError:
                    break
        assert seen.count(word) >= count, seen

    prompt = b"Approve every decision of goal g1? Type yes: "
    until(prompt)                                   # keys typed before the prompt are flushed by the program
    assert b"APPROVE the decisions of goal g1" in seen   # the question is on the first screen
    os.write(fd, b"list\r")
    until(prompt, 2)                                # the second prompt is printed after the program's flush
    assert b"THE-WHOLE-TEXT" in seen                # the full text is behind the word `list`
    os.write(fd, b"yes\r")
    until(b"ANSWER=True")
    os.waitpid(pid, 0)
