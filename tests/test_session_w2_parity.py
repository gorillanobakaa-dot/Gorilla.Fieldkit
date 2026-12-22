"""G17.29 wave 2: the Rust `agent-sessions` (agents, list, read, current) gives the same answers as the old Python
reader on a synthetic home (tests/fixtures/session_w2, no owner data). Field by field, not a diff of text."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "tests" / "fixtures" / "session_w2" / "home"
EXE = next((p for n in ("gorilla-audit.exe", "gorilla-audit")
            for p in [ROOT / "rust" / "gorilla-audit" / "target" / "release" / n] if p.is_file()), None)
pytestmark = pytest.mark.skipif(EXE is None, reason="gorilla-audit is built first (fieldkit emerge run gorilla-audit)")
ID_A, ID_B = "11111111-aaaa-4bbb-8ccc-000000000001", "22222222-bbbb-4ccc-8ddd-000000000002"
CLEAN = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_HOST_SESSION_ID",
                                                           "CODEX_THREAD_ID", "CLAUDE_CONFIG_DIR", "CODEX_HOME")}


def run(cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env or CLEAN, cwd=ROOT, timeout=120)
    return r.returncode, r.stdout, r.stderr


def old(*a, env=None):
    return run([sys.executable, "-m", "fieldkit", "agent-sessions", *a], env)


def new(*a, env=None):
    return run([str(EXE), "agent-sessions", *a], env)


def same_path(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def test_list_json_is_the_same_field_by_field():
    args = ("list", "--agent", "claude", "--home", str(HOME), "--json")
    (rc1, o1, _), (rc2, o2, _) = old(*args), new(*args)
    assert rc1 == rc2 == 0
    a, b = json.loads(o1), json.loads(o2)
    assert [s["id"] for s in a["sessions"]] == [s["id"] for s in b["sessions"]] and len(a["sessions"]) == 3
    assert a["problems"] == b["problems"] == []
    for x, y in zip(a["sessions"], b["sessions"]):
        assert set(x) == set(y)
        for k in x:
            if k == "store":
                assert same_path(x[k], y[k])
            elif k == "updated":
                assert x[k][:19] == y[k][:19]
            else:
                assert x[k] == y[k], k


def test_list_options_project_and_limit_and_plain_text():
    def cut(t):
        return [ln.split("\t")[:2] + ln.split("\t")[3:] for ln in t.splitlines()]
    for args in (("--project", "beta"), ("--limit", "1"), ()):
        a = ("list", "--agent", "claude", "--home", str(HOME), *args)
        o, n = old(*a)[1], new(*a)[1]
        assert cut(o) == cut(n) and cut(o), args


@pytest.mark.parametrize("depth", ["dialogue", "full"])
def test_read_text_is_the_same(depth):
    for sid in (ID_A, ID_B, ID_A[:8]):
        a = ("read", sid, "--agent", "claude", "--home", str(HOME), "--depth", depth, "--json")
        (rc1, o1, _), (rc2, o2, _) = old(*a), new(*a)
        assert rc1 == rc2 == 0, sid
        assert json.loads(o1) == json.loads(o2), (sid, depth)
    if depth == "full":
        assert "[tool_call]" in json.loads(o2)["text"] or sid != ID_A


def test_read_plain_and_max_chars():
    a = ("read", ID_A, "--agent", "claude", "--home", str(HOME), "--depth", "full", "--max-chars", "200")
    o, n = old(*a)[1], new(*a)[1]
    assert o == n and len(o.strip()) == 200


def test_read_errors_are_the_same():
    for sid in ("nosuchid", "22222222-bbbb"):     # none, and two sessions match
        a = ("read", sid, "--agent", "claude", "--home", str(HOME))
        (rc1, _, e1), (rc2, _, e2) = old(*a), new(*a)
        assert rc1 == rc2 == 1 and e1 == e2, sid


def test_current_from_the_environment_and_as_a_guess():
    env = dict(CLEAN, CLAUDE_CODE_SESSION_ID=ID_A, CODEX_THREAD_ID="cx-1")
    a = ("current", "--home", str(HOME), "--json")
    assert json.loads(old(*a, env=env)[1]) == json.loads(new(*a, env=env)[1])
    g = ("current", "--agent", "claude", "--home", str(HOME), "--cwd", "/syn/beta", "--json")
    x, y = json.loads(old(*g)[1]), json.loads(new(*g)[1])
    assert x["how"] == y["how"] == "guess" and x["ids"][0]["id"] == y["ids"][0]["id"] == ID_B
    nothing = ("current", "--agent", "claude", "--home", str(HOME), "--cwd", "/nowhere")
    assert old(*nothing)[0] == new(*nothing)[0] == 3


def test_agents_names_the_same_stores():
    a = ("agents", "--agent", "claude", "--agent", "codex", "--agent", "agy", "--agent", "antigravity",
         "--home", str(HOME), "--json")
    x, y = json.loads(old(*a)[1]), json.loads(new(*a)[1])
    assert len(x) == len(y) == 4
    for p, q in zip(sorted(x, key=lambda r: r["agent"]), sorted(y, key=lambda r: r["agent"])):
        assert p["agent"] == q["agent"] and p["what"] == q["what"]
        assert [(s["label"], s["present"]) for s in p["stores"]] == [(s["label"], s["present"]) for s in q["stores"]]
        assert all(same_path(s["path"], t["path"]) for s, t in zip(p["stores"], q["stores"]))


def test_an_agent_nobody_reads_exits_2_in_both_so_the_caller_stops_there():
    # the Rust program now reads every agent the old one names (kiro and bob too); a name neither knows is a bad usage in both
    assert old("list", "--agent", "nobody", "--home", str(HOME))[0] == 2
    rc, _, err = new("list", "--agent", "nobody", "--home", str(HOME))
    assert rc == 2 and "--agent nobody" in err
    assert new("list", "--agent", "kiro", "--home", str(HOME))[0] == old("list", "--agent", "kiro", "--home", str(HOME))[0] == 0
