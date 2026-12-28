"""The pager never waits for a key that nobody can press (2026-12-15: the merge train stopped for 3 h)."""
import io
import os

from fieldkit import pager
from fieldkit.method import batchwatch


def test_the_null_device_is_not_a_person_s_screen():
    """Windows says NUL isatty(); a detached `ship batch run` waited at --More-- and no PR merged by the train."""
    with open(os.devnull, "w") as nul:
        assert pager.is_terminal(nul) is False


def test_a_detached_batch_run_never_pages(monkeypatch, tmp_path):
    seen = {}

    class P:
        pid = 2_000_000_001

    monkeypatch.setattr(batchwatch.fkproc, "Popen", lambda argv, **kw: seen.update(kw) or P())
    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    assert batchwatch.start(str(tmp_path))["ok"]
    assert seen["env"]["FIELDKIT_BUDGET"] == "off"


def test_read_key_returns_at_once_without_a_console(monkeypatch):
    monkeypatch.setattr(pager, "is_terminal", lambda s: False)
    assert pager.read_key() == "q"


def test_a_detached_child_gets_the_pager_off(monkeypatch):
    import subprocess
    from fieldkit import proc
    seen = {}
    monkeypatch.setattr(proc.subprocess, "Popen", lambda *a, **kw: seen.update(kw))
    proc.Popen(["x"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert seen["env"]["FIELDKIT_BUDGET"] == "off"


def test_a_detached_command_with_long_output_exits():
    """stdout=DEVNULL, output over a page, paging forced on: it must not wait for a key."""
    import subprocess
    import sys
    code = "from fieldkit import pager\n" \
           "with pager.budget([]):\n    [print('line', i) for i in range(200)]\n"
    r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env={**os.environ, "FIELDKIT_BUDGET": "on"}, timeout=60)
    assert r.returncode == 0


def test_a_marker_without_console_is_proof_and_stops(tmp_path, monkeypatch):
    from fieldkit import hung
    monkeypatch.setenv("FIELDKIT_HUNG_DIR", str(tmp_path))
    monkeypatch.setattr(hung, "_start_of", lambda pid: 100.0)
    p = hung.mark(False)
    found = hung.scan(is_alive=lambda r: True, installed_at=1e12)
    assert [h["pid"] for h in found] == [os.getpid()] and found[0]["stale"]
    killed = []
    done = hung.stop(found, kill=lambda pid: killed.append(pid) or 0)
    assert killed == [os.getpid()] and done[0]["stopped"] and not p.exists()


def test_a_waiting_person_or_dead_process_is_never_stopped(tmp_path, monkeypatch):
    from fieldkit import hung
    monkeypatch.setenv("FIELDKIT_HUNG_DIR", str(tmp_path))
    monkeypatch.setattr(hung, "_start_of", lambda pid: 100.0)
    hung.mark(True)
    assert hung.scan(is_alive=lambda r: True) == []          # a console: a person can press a key
    hung.mark(False)
    assert hung.scan(is_alive=lambda r: False) == []         # gone: only the marker is removed


def test_g18_18_only_the_harness_capture_file_is_trimmed(tmp_path, monkeypatch):
    """L44: `fieldkit ship preflight > FILE` keeps every line; only a temp `*.output` file of an agent is trimmed."""
    from fieldkit import pager
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "agent_shell", lambda *a, **k: "agent environment (test)")
    mine = tmp_path / "preflight.txt"
    cap = tmp_path / "abc.output"
    for f in (mine, cap):
        f.write_text("x", encoding="utf-8")
    with open(mine) as m, open(cap) as c:
        assert pager.agent_capture_file(m, tmp=str(tmp_path)) is False
        assert pager.agent_capture_file(c, tmp=str(tmp_path)) is True
    monkeypatch.setattr(task, "agent_shell", lambda *a, **k: "")
    with open(cap) as c:
        assert pager.agent_capture_file(c, tmp=str(tmp_path)) is False        # a person's terminal: whole


def test_a_report_saved_to_a_named_file_keeps_every_line(tmp_path, monkeypatch):
    """The whole question, not only its last step: `> report.txt` of an agent is never cut to one page."""
    import sys
    from fieldkit import pager
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "agent_shell", lambda *a, **k: "agent environment (test)")
    with open(tmp_path / "report.txt", "w", encoding="utf-8") as f:
        monkeypatch.setattr(sys, "__stdout__", f)
        assert pager.wanted([], f, env={}) is False


def test_the_verdict_of_a_proof_is_never_on_a_hidden_page():
    """2026-12-24: 26 rows were caught, the total was on page 3, and the script that waited for it did not send the work."""
    from fieldkit import pager
    hidden = ["CAUGHT   a.py: one", "SURVIVED a.py: two", "ordinary words", "1 caught, 1 survived, 0 refused"]
    assert pager.must_keep(hidden) == [hidden[1], hidden[3]]


def test_a_command_inside_a_script_never_waits_for_a_key(monkeypatch):
    """2026-12-24: `fieldkit ship push` inside the owner's one approval script waited 20 minutes for a key."""
    asked = []

    def shown(script):
        out = io.StringIO()
        monkeypatch.setattr(pager, "in_a_script", lambda: script)
        b = pager.Budget(out, True, key=lambda: asked.append(1) or "q")
        b.write("\n".join(f"line {i}" for i in range(80)) + "\n")
        b.close_page()
        return out.getvalue()

    assert "line 79" in shown(True) and not asked              # all of it, no key asked
    shown(False)
    assert asked                                               # a person at a prompt still reads page by page


def test_which_shell_runs_a_script():
    yes = pager.script_shell
    assert yes("powershell.exe", ["-ExecutionPolicy", "Bypass", "-File", "C:\\x\\approve.ps1"])
    assert yes("cmd.exe", ["/c", "fk.cmd"]) and yes("bash", ["build.sh"]) and yes("sh", ["-c", "fk ship push"])
    assert not yes("powershell.exe", []) and not yes("bash", ["-l"]) and not yes("bash", ["-i"])
    assert not yes("powershell.exe", ["-NoExit", "-Command", "cd x"]) and not yes("cmd.exe", ["/k", "x.bat"])
    assert not yes("python.exe", ["x.py"]) and not yes("powershell.exe", ["-ExecutionPolicy", "Bypass"])


class Up:
    def __init__(self, *up):
        self.up = up

    def parents(self):
        return [type("P", (), {"name": lambda s, n=n: n, "cmdline": lambda s, a=a: a})() for n, a in self.up]


def test_the_nearest_shell_decides_and_our_own_starter_is_no_script():
    typed = ("powershell.exe", ["powershell.exe"])
    script = ("powershell.exe", ["powershell.exe", "-File", "approve.ps1"])
    assert pager.in_a_script(Up(("fieldkit.exe", ["fieldkit.exe", "ship"]), script, typed))
    assert not pager.in_a_script(Up(("fieldkit.exe", ["fieldkit.exe", "ship"]), typed))
    assert not pager.in_a_script(Up(("cmd.exe", ["cmd.exe", "/c", "C:\\bin\\fk.cmd", "next"]), typed))
    assert not pager.in_a_script(Up(("sh", ["sh", "/usr/bin/fk", "next"]), ("bash", ["bash"])))
    assert not pager.in_a_script(Up())


def test_a_letter_that_does_nothing_at_a_page_line_says_so_and_waits_again():
    """owner 2026-12-26: `a` turned the page without a word. The key after it is the one that counts."""
    keys = iter(["a", "7", "q"])
    asked = []
    out = io.StringIO()
    b = pager.Budget(out, True, key=lambda: asked.append(1) or next(keys))
    assert b._live_key("-- page --") == "q"
    assert len(asked) == 3                                     # a and 7 were read and waited past, q ended it
    assert "[a] does nothing here." in out.getvalue() and "[7] does nothing here." in out.getvalue()
