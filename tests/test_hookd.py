"""F3.4: the resident hook server answers as the hook process does, and every failure of it ends in the cold path."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from fieldkit.hookd import client, switch

ROOT = Path(__file__).resolve().parent.parent
ROUTER = "fieldkit.autopilot.toolrouter"
COMMANDS = ["grep -rn needle /", "python -m pytest -q tests", "git status", "echo ș"]     # the first is refused anywhere


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def env(tmp_path):
    return dict(os.environ, FIELDKIT_HOOKD_DIR=str(tmp_path / "hookd"), FIELDKIT_HOOKD_PORT=str(free_port()),
                FIELDKIT_HOOKD_NOSPAWN="1", FIELDKIT_HOOKD_TRACE="1", FIELDKIT_ROOM_DIR=str(tmp_path / "room"),
                FIELDKIT_HOG_DIR=str(tmp_path / "hog"), FIELDKIT_REFUSALS_DIR=str(tmp_path / "refusals"),
                HOME=str(tmp_path), USERPROFILE=str(tmp_path), PYTHONPATH=str(ROOT))


def call(command, env, thin=True):
    data = json.dumps({"session_id": "hookd-test", "cwd": str(ROOT), "hook_event_name": "PreToolUse",
                       "tool_name": "Bash", "tool_input": {"command": command}}).encode()
    argv = [sys.executable, "-S", str(Path(client.__file__)), ROUTER, "--hook"] if thin else \
        [sys.executable, "-m", ROUTER, "--hook"]
    r = subprocess.run(argv, input=data, capture_output=True, env=env, cwd=ROOT, timeout=60)
    out = json.loads(r.stdout) if r.stdout.strip() else {}
    verdict = out.get("hookSpecificOutput", {})
    return (r.returncode, verdict.get("permissionDecision"), verdict.get("permissionDecisionReason")), \
        r.stderr.decode(errors="replace")


def start_server(env):
    p = subprocess.Popen([sys.executable, "-m", "fieldkit.hookd.server"], env=env, cwd=ROOT)
    key = Path(env["FIELDKIT_HOOKD_DIR"]) / "key"
    for _ in range(200):
        if key.is_file() and key.stat().st_size == 32:
            time.sleep(2)                         # the first imports
            return p
        time.sleep(0.05)
    p.kill()
    pytest.fail("the server did not start")


def test_the_same_verdicts_through_both_paths(env):
    direct = [call(c, env, thin=False)[0] for c in COMMANDS]
    assert any(v[1] == "deny" for v in direct)
    cold = [call(c, env) for c in COMMANDS]
    assert all("hookd: cold" in e for _, e in cold)
    assert [v for v, _ in cold] == direct
    p = start_server(env)
    try:
        warm = 0
        for c, want in zip(COMMANDS * 2, direct * 2):
            time.sleep(1)
            got, err = call(c, env)
            assert got == want, c
            warm += "hookd: warm" in err
        assert warm >= 4                          # the server really answered, not only the fallback
    finally:
        p.kill()
        p.wait()


@pytest.mark.parametrize("behaviour", ["stranger", "silent"])
def test_a_bad_server_gets_nothing_and_the_refusal_still_happens(env, behaviour):
    key = Path(env["FIELDKIT_HOOKD_DIR"])
    key.mkdir(parents=True)
    (key / "key").write_bytes(b"k" * 32)
    listener, received, held = socket.socket(), [], []
    listener.bind(("127.0.0.1", int(env["FIELDKIT_HOOKD_PORT"])))
    listener.listen(1)

    def serve():
        conn, _ = listener.accept()
        held.append(conn)
        received.append(conn.recv(16))
        if behaviour == "stranger":
            conn.sendall(b"x" * 48)               # a proof made without the key
            received.append(conn.recv(65536))
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        got, err = call(COMMANDS[0], env)
        assert "hookd: cold" in err and got[1] == "deny"
        t.join(5)
        assert len(received[0]) == 16 and b"".join(received[1:]) == b""      # the call itself was never sent
    finally:
        for c in held:
            c.close()
        listener.close()


def test_the_switch_changes_only_the_two_hooks_and_undoes_itself(tmp_path):
    cmds = ['"C:\\p\\pythonw.exe" -m fieldkit.autopilot.toolrouter --hook',
            '"C:\\p\\pythonw.exe" -m fieldkit.autopilot.room --hook',
            '"C:\\p\\pythonw.exe" -P -m fieldkit voice hook --event stop']
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"hooks": {"E": [{"hooks": [{"command": c} for c in cmds]}]}}), encoding="utf-8")

    def now():
        return [h["command"] for h in json.loads(f.read_text(encoding="utf-8"))["hooks"]["E"][0]["hooks"]]
    assert switch.apply(f, True) == 2
    assert "client.py" in now()[0] and "fieldkit.autopilot.room" in now()[1] and now()[2] == cmds[2]
    assert switch.apply(f, True) == 0
    assert switch.apply(f, False) == 2
    back = now()            # G17.86: off goes back to this copy's launcher, never `-m` from the session's folder
    assert back[0] == f'"C:\\p\\pythonw.exe" "{switch.LAUNCH}" fieldkit.autopilot.toolrouter --hook'
    assert "-m fieldkit.autopilot" not in back[1] and back[2] == cmds[2]
    assert switch.apply(f, True) == 2 and "client.py" in now()[0]      # the launcher form converts again


def test_room_doctor_wires_no_hook_by_module_name(tmp_path):
    """G17.86: `-m` takes the code of the folder the session stands in (a job's work folder with conflict marks
    stops its guard). Every hook room doctor writes starts from this copy's hook_launch.py."""
    from fieldkit.autopilot import room
    r = room.doctor(tmp_path / "none.json", python="py")
    cmds = [h["command"] for groups in list(r["snippet"].values()) + list(r["extra"].values())
            for g in groups for h in g["hooks"]]
    assert cmds and all(" -m " not in c and "hook_launch.py" in c for c in cmds), cmds


def test_hookd_ceiling_equals_the_listener_budget_and_drops_strangers():
    """R9: hookd ran at 165 MB against a 50 MB listener budget. The ceiling in the server is the budget in budget.yaml,
    the server ends over it, and modules a hook pulled in on its own are dropped after every call."""
    import sys

    import yaml

    from fieldkit.hookd import server
    from pathlib import Path
    data = yaml.safe_load((Path(__file__).resolve().parent.parent / "fieldkit" / "hog" / "budget.yaml").read_text(encoding="utf-8"))
    hookd = next(i for i in data["items"] if i["name"] == "hookd")
    assert server.CEILING_MB == hookd["resident_mb"] == 80          # G19.518 3b: its own number, not the kind's 50
    assert data["kinds"]["listener"]["resident_mb"] == 50, "every other listener keeps the 50"
    base = set(sys.modules)
    import colorsys                                   # a pure-Python stranger
    assert "colorsys" in sys.modules
    server.drop_strangers(base)
    assert "colorsys" not in sys.modules


def test_the_covered_repositories_are_read_again_after_every_call():
    """2026-12-24: the compiled half of yaml stayed and its Python half was dropped, so from the second call on the list of
    covered repositories was empty and a hand-typed push passed. In its own process: it forgets modules for good."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import sys\nfrom fieldkit.hookd import server as S\nbase = set(sys.modules)\nseen = []\n"
            "for _ in range(3):\n"
            "    from fieldkit.autopilot import toolrouter\n    seen.append(len(toolrouter.covered_names() or ()))\n"
            "    del toolrouter\n    S.drop()\n    S.drop_strangers(base)\n"
            "print(*seen)\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
    seen = [int(n) for n in r.stdout.split()]
    assert len(seen) == 3 and seen[0] > 0 and len(set(seen)) == 1, (seen, r.stderr[-500:])


def test_hookd_e2e_polls_its_port():
    """G19.57: the e2e waited a fixed 5 s for the warm server."""
    import pathlib
    script = (pathlib.Path(__file__).resolve().parents[1] / ".github" / "e2e" / "hookd.py").read_text(encoding="utf-8")
    assert "time.sleep(5)" not in script and "create_connection" in script


def test_g19_518_a_program_with_its_own_memory_number_is_judged_by_it():
    from fieldkit.hog import budget
    lim = {"factor": 1.0, "kinds": {"listener": {"resident_mb": 50}}}
    assert budget.item_mb({"kind": "listener", "resident_mb": 80}, lim) == 80
    assert budget.item_mb({"kind": "listener"}, lim) == 50
    assert budget.item_mb({"kind": "listener", "resident_mb": 80}, {**lim, "factor": 0.5}) == 40, "scaled down on a small computer"
