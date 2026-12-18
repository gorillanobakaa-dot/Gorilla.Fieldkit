"""P59 step 2: in-flight cap, one shared hold, the gh shim, masked headers, peer hold, fewer calls, ci-wait --run."""
import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from fieldkit import ghpace, proc


@pytest.fixture
def pace(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_GH_PACE", raising=False)
    monkeypatch.delenv("FIELDKIT_GH_PEER", raising=False)
    return tmp_path


def _run_callers(n, what, hold_s=0.05):
    now, peak, lock = [0], [0], threading.Lock()

    def one():
        with ghpace.slot(what):
            with lock:
                now[0] += 1
                peak[0] = max(peak[0], now[0])
            time.sleep(hold_s)
            with lock:
                now[0] -= 1
    ts = [threading.Thread(target=one) for _ in range(n)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    return peak[0]


def test_ten_callers_in_flight_never_above_the_cap(pace):
    assert _run_callers(10, "read") <= ghpace.caps()["read"] == 2
    assert _run_callers(10, "write") <= 1


def test_a_peer_halves_this_machines_slots(pace, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PEER", "1")
    assert ghpace.caps()["read"] == 1
    assert _run_callers(6, "read") <= 1


def test_a_slot_of_a_dead_process_is_taken_over_but_never_by_age(pace):
    d = pace / "slots"
    d.mkdir()
    (d / "write0.lock").write_text("99999999")          # no such process: proof it is gone
    with ghpace.slot("write"):
        assert (d / "write0.lock").read_text() == str(os.getpid())
    import sys
    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])   # a live holder, however old the file
    try:
        (d / "write0.lock").write_text(str(live.pid))
        old = time.time() - 10_000
        os.utime(d / "write0.lock", (old, old))
        _wait_must_block(d)
    finally:
        live.kill()
        live.wait()


def _wait_must_block(d):
    n = [0]

    def must_wait(_):                                    # a freed slot is taken on the very next pass: waiting twice = held
        n[0] += 1
        if n[0] >= 2:
            raise KeyboardInterrupt("still waiting: the holder is alive")
    with pytest.raises(KeyboardInterrupt):
        with ghpace.slot("write", sleep=must_wait):
            pass


def test_one_refusal_makes_all_ten_callers_hold(pace):
    t = [1000.0]
    clock = lambda: t[0]                                 # noqa: E731
    h = ghpace.note_refusal(403, "API rate limit exceeded for user ID 1", None, "ci", clock=clock, rnd=lambda: 0.0,
                            send_peer=False)
    assert h and h["secs"] == 60.0
    waited = []

    def sleeper(s):
        t[0] += s

    for _ in range(10):
        t[0] = 1000.0
        waited.append(ghpace.wait_hold(clock=clock, sleep=sleeper))
    assert min(waited) >= 60.0
    assert ghpace.hold_left(clock) == 0.0 or t[0] >= 1060.0


def test_hold_rules(pace):
    c = lambda: 5000.0                                   # noqa: E731
    assert ghpace.note_refusal(403, "Resource not accessible by personal access token", clock=c, send_peer=False) is None
    assert ghpace.note_refusal(500, "rate limit", clock=c, send_peer=False) is None
    h = ghpace.note_refusal(429, "You have exceeded a secondary rate limit", "30", clock=c, rnd=lambda: 0.0,
                            send_peer=False)
    assert h["secs"] == 30.0
    for _ in range(5):                                   # inside the hold: no second hold, no second log line
        ghpace.note_refusal(403, "abuse detection", clock=c, send_peer=False)
    assert len((pace / "hold.log").read_text().splitlines()) == 1
    later = lambda: 5000.0 + 31                          # noqa: E731
    h2 = ghpace.note_refusal(403, "rate limit", clock=later, rnd=lambda: 0.0, send_peer=False)
    assert h2["n"] == 2 and h2["secs"] == 120.0          # repeat: doubles from 60 s
    assert len((pace / "hold.log").read_text().splitlines()) == 2


def test_proc_run_gh_refusal_writes_the_hold_and_next_call_waits(pace, monkeypatch):
    calls = []

    def fake(*a, **kw):
        calls.append(a[0])
        return SimpleNamespace(returncode=1, stdout="", stderr="HTTP 403: API rate limit exceeded for user ID 1")
    monkeypatch.setattr(proc.subprocess, "run", fake)
    proc.run(["gh", "pr", "view", "1"], capture_output=True, text=True)
    assert (pace / "hold.json").exists()
    (pace / "hold.json").write_text(json.dumps({"until": time.time() + 0.6, "n": 1}))   # shorten it for the test
    t0 = time.time()
    proc.run(["gh", "pr", "view", "1"], capture_output=True, text=True)
    assert time.time() - t0 >= 0.5                       # the second caller waited for the hold


def test_proc_run_marks_gh_paced_and_shims_other_children(pace, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(proc.subprocess, "run", lambda *a, **kw: seen.append(kw.get("env")) or
                        SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(ghpace, "shim_dir", lambda: tmp_path / "shim")
    (tmp_path / "shim").mkdir()
    proc.run(["gh", "pr", "view"], capture_output=True)
    assert seen[-1]["FIELDKIT_GH_PACED"] == "1"
    proc.run(["python", "-c", "1"], capture_output=True)
    assert seen[-1]["PATH"].split(os.pathsep)[0] == str(tmp_path / "shim")


def test_shim_files_and_first_on_path(pace, monkeypatch, tmp_path):
    monkeypatch.setattr(ghpace, "shim_dir", lambda: tmp_path / "shim")
    d = ghpace.install_shim()
    assert (d / "gh.cmd").exists() and (d / "gh").read_text().startswith("#!/bin/sh")
    other = tmp_path / "other"
    other.mkdir()
    (other / "gh.exe").write_text("")
    assert ghpace.shim_first(os.pathsep.join([str(d), str(other)]))
    assert not ghpace.shim_first(os.pathsep.join([str(other), str(d)]))
    assert ghpace.with_shim({"PATH": str(other)})["PATH"].startswith(str(d))


def test_headers_are_captured_and_tokens_masked(pace):
    err = ("* Request to https://api.github.com\n> GET /x HTTP/1.1\n> Authorization: token gho_abcdefghijklmnop12345\n"
           "< HTTP/2.0 403 Forbidden\n< X-Ratelimit-Resource: core\n< x-ratelimit-used: 41\n< Retry-After: 45\n")
    info = ghpace.parse_debug(err)
    assert info["status"] == 403 and info["x-ratelimit-resource"] == "core" and info["retry-after"] == "45"
    m = ghpace.mask(err)
    assert "gho_abcdef" not in m and "Authorization: ***" in m


def test_paced_call_records_headers_and_holds(pace):
    stderr = "< HTTP/2.0 403 Forbidden\n< retry-after: 45\n< x-ratelimit-resource: core\nAPI rate limit exceeded\n"
    r = ghpace.paced_call(["gh", "run", "view", "1"], runner=lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="", stderr=stderr), caller="t", debug=True)
    assert r.returncode == 1
    row = json.loads((pace / "api.jsonl").read_text().splitlines()[0])
    assert row["retry-after"] == "45" and row["caller"] == "t"
    assert 44 < ghpace.hold_left() <= 60
    rep = ghpace.api_report()
    assert rep["hold_left_s"] > 0 and rep["last_refusal"]["status"] == 403
    from fieldkit.github import limits
    assert any("HOLD now" in x for x in limits.api_lines(rep))


def test_peer_hold_is_honoured_here(pace):
    until = time.time() + 90
    assert ghpace.accept_peer_hold("GHHOLD " + json.dumps({"until": until, "n": 2}))
    assert ghpace.hold_left() > 80
    assert not ghpace.accept_peer_hold("hello")


def test_shared_read_one_call_for_many_waiters(pace):
    n = [0]

    def fetch():
        n[0] += 1
        return 0, "ok", ""
    for _ in range(10):
        assert ghpace.shared_read(("o/n", "run", "view", "1"), fetch) == (0, "ok", "")
    assert n[0] == 1
    assert ghpace.pollable(["run", "view", "1"]) and not ghpace.pollable(["pr", "view", "1"])
    assert not ghpace.pollable(["pr", "merge", "1"])


def test_ci_wait_run_any_repo():
    from fieldkit.method import train

    class G:
        slug = "o/n"
        n = 0

        def _json(self, *a):
            self.n += 1
            return {"status": "completed" if self.n > 1 else "in_progress", "conclusion": "success", "head_sha": "ab",
                    "head_branch": "main", "html_url": "u"}
    t = [0]
    r = train.wait_run(G(), 77, 600, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
    assert r["ok"] and r["state"] == "green" and r["run"] == 77
    r = train.wait_run(SimpleNamespace(slug="o/n", _json=lambda *a: {"status": "queued"}), 5, 0, sleep=lambda s: None,
                       clock=lambda: 1)
    assert r["state"] == "pending" and not r["ok"]


def test_auth_status_hint_is_no_signout():
    from fieldkit.autopilot import toolrouter
    h = toolrouter.gh_auth_hint({"tool_name": "Bash", "tool_input": {"command": "gh auth status"}})
    assert "NOT a sign-out" in h
    assert toolrouter.gh_auth_hint({"tool_name": "Bash", "tool_input": {"command": "git status"}}) == ""


def test_the_shim_passes_a_paced_call_straight_through(pace, monkeypatch):
    monkeypatch.setenv("FIELDKIT_GH_PACED", "1")
    monkeypatch.setattr(ghpace, "real_gh", lambda: "gh")
    ran = []
    monkeypatch.setattr(ghpace.subprocess, "run", lambda argv, **k: ran.append(argv) or SimpleNamespace(returncode=0))
    assert ghpace.shim_main(["pr", "view"]) == 0 and ran == [["gh", "pr", "view"]]
    assert not (pace / "calls.jsonl").exists()
