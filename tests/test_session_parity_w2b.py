"""G17.29 wave 2b: session-read, session-where, session-id of rust/gorilla-audit give the same answers as the old
Python (`fieldkit agent-sessions read | agents | current`), field by field, on synthetic stores (tests/agent_sessions_fixtures.py:
no owner data). Needs the built program (fieldkit emerge run gorilla-audit); skipped, said so, when it is not built."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_sessions_fixtures as fx  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"
EXE = next((p for n in ("gorilla-audit.exe", "gorilla-audit") for p in [CRATE / "target" / "release" / n] if p.is_file()), None)
needs_exe = pytest.mark.skipif(EXE is None, reason="gorilla-audit is not built: fieldkit emerge run gorilla-audit")
ENV_DROP = ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_HOST_SESSION_ID", "CODEX_THREAD_ID", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
            "KIRO_HOME", "APPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
    env.update(extra)
    return env


def py(args, **env):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "agent-sessions", *args], capture_output=True, text=True,
                       encoding="utf-8", cwd=ROOT, env=clean_env(**env), timeout=120)
    return r.returncode, r.stdout


def rs(args, **env):
    r = subprocess.run([str(EXE), *args], capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
                       env=clean_env(**env), timeout=120)
    return r.returncode, r.stdout


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    return home, fx.build(home)


def norm(p):
    return os.path.normcase(os.path.normpath(p))


@needs_exe
@pytest.mark.parametrize("agent", ["claude", "codex"])
@pytest.mark.parametrize("depth", ["dialogue"])
def test_read_same_agent_id_and_messages(world, agent, depth):
    home, fixtures = world
    sid = fixtures[agent].sid
    rc1, a = py(["read", sid, "--home", str(home), "--depth", depth, "--json"])
    rc2, b = rs(["session-read", sid, "--home", str(home), "--depth", depth, "--json"])
    assert rc1 == rc2 == 0, (a, b)
    a, b = json.loads(a), json.loads(b)
    assert (a["agent"], a["id"]) == (b["agent"], b["id"])
    body = lambda t: t[t.index("\n## "):]          # the title line differs by design for agents with no title record
    assert body(a["text"]) == body(b["text"])
    assert fixtures[agent].user in b["text"] and fixtures[agent].assistant in b["text"]
    assert (fixtures[agent].tool or "NO-TOOL-MARK") not in b["text"]          # dialogue: no tool calls


@needs_exe
def test_read_claude_title_and_secret_redaction_match(world):
    home, fixtures = world
    sid = fixtures["claude"].sid
    a = json.loads(py(["read", sid, "--home", str(home), "--json"])[1])["text"]
    b = json.loads(rs(["session-read", sid, "--home", str(home), "--json"])[1])["text"]
    assert a == b
    assert fx.FAKE_TOKEN not in b and "[REDACTED]" in b


@needs_exe
def test_read_max_chars_and_full_and_unknown_id(world):
    home, fixtures = world
    sid = fixtures["claude"].sid
    _, full = rs(["session-read", sid, "--home", str(home), "--depth", "full"])
    assert fixtures["claude"].tool in full
    _, short = rs(["session-read", sid, "--home", str(home), "--max-chars", "40"])
    assert len(short.strip("\n")) <= 40
    assert rs(["session-read", "no-such-id-anywhere", "--home", str(home)])[0] == 1


@needs_exe
def test_where_same_agents_labels_presence_and_paths(world):
    home, _ = world
    rc1, a = py(["agents", "--home", str(home), "--json"])
    rc2, b = rs(["session-where", "--home", str(home), "--json"])
    assert rc1 == rc2 == 0
    pick = lambda rows: [(r["agent"], r["what"], [(s["label"], s["present"], norm(s["path"])) for s in r["stores"]]) for r in rows]
    assert pick(json.loads(a)) == pick(json.loads(b))
    assert any(s["present"] for r in json.loads(b) for s in r["stores"])          # the fixture stores exist


@needs_exe
def test_where_agent_filter_and_extra_stores(world, tmp_path):
    home, _ = world
    extra = str(tmp_path / "export")
    a = json.loads(py(["agents", "--home", str(home), "--agent", "bob", "--dir", extra, "--json"])[1])
    b = json.loads(rs(["session-where", "--home", str(home), "--agent", "bob", "--dir", extra, "--json"])[1])
    assert [r["agent"] for r in b] == ["bob"]
    assert [(s["label"], norm(s["path"])) for s in a[0]["stores"]] == [(s["label"], norm(s["path"])) for s in b[0]["stores"]]


@needs_exe
def test_id_from_the_environment_matches(world):
    home, _ = world
    env = dict(CLAUDE_CODE_SESSION_ID="abc-123", CODEX_THREAD_ID="thread-9")
    rc1, a = py(["current", "--home", str(home), "--json"], **env)
    rc2, b = rs(["session-id", "--home", str(home), "--json"], **env)
    assert rc1 == rc2 == 0
    assert json.loads(a) == json.loads(b)
    assert json.loads(b)["how"] == "environment" and {r["agent"] for r in json.loads(b)["ids"]} == {"claude", "codex"}


@needs_exe
@pytest.mark.parametrize("agent,cwd", [("claude", "/syn/proj"), ("codex", "/syn/codex")])
def test_id_guess_by_folder_matches(world, agent, cwd):
    home, fixtures = world
    rc1, a = py(["current", "--home", str(home), "--cwd", cwd, "--agent", agent, "--json"])
    rc2, b = rs(["session-id", "--home", str(home), "--cwd", cwd, "--agent", agent, "--json"])
    assert rc1 == rc2 == 0, (a, b)
    a, b = json.loads(a), json.loads(b)
    assert a["how"] == b["how"] == "guess"
    assert [(r["agent"], r["id"], r["kind"]) for r in a["ids"]] == [(r["agent"], r["id"], r["kind"]) for r in b["ids"]]
    assert [r["from"] for r in a["ids"]] == [r["from"] for r in b["ids"]]          # same folder, same file time


@needs_exe
def test_id_says_so_when_nothing_is_found(world, tmp_path):
    home, _ = world
    rc, out = rs(["session-id", "--home", str(home), "--cwd", str(tmp_path / "nowhere"), "--json"])
    assert rc == 3 and json.loads(out) == {"how": "guess", "ids": []}


@needs_exe
def test_help_and_aliases_exist(world):
    for verb in ("session-read", "session-where", "session-id", "sessions-read", "sessions-where", "id"):
        rc, out = rs(["help", verb])
        assert rc == 0 and "ga session-" in out or "ga session-id" in out, verb
