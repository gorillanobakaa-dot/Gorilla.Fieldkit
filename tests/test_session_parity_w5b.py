"""G17.29 wave 5, handoff: `handoff --list` and `handoff ... --dry-run` run from gorilla-audit (Rust) with the same
answers as fieldkit/handoff.py, field by field, on synthetic session stores (no owner data)."""
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and subprocess.run([str(c), "help", "handoff"], capture_output=True, text=True).stdout.count("handoff --list"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 handoff verb is not here (fieldkit emerge run gorilla-audit)")

SID1 = "11111111-aaaa-4bbb-8ccc-000000000001"
SID2 = "22222222-aaaa-4bbb-8ccc-000000000002"
SID3 = "33333333-aaaa-4bbb-8ccc-000000000003"


def rust(home, *args):
    r = subprocess.run([str(EXE), "handoff", *map(str, args), "--home", str(home)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def py(home, monkeypatch, capsys, *args):
    from fieldkit import handoff
    monkeypatch.setattr(handoff, "HOME", home)
    monkeypatch.setattr(handoff, "HANDOFF_DIR", home / ".agent-handoff")
    monkeypatch.setattr(handoff, "CARD_DIR", home / ".agent-handoff" / "cards")
    monkeypatch.setattr(handoff, "CONFIG_PATH", home / ".agent-handoff" / "config.json")
    monkeypatch.setattr(handoff, "fieldkit_scan", lambda p: ("clean", ""))
    capsys.readouterr()
    code = handoff.main([*map(str, args)])
    return code, capsys.readouterr().out


def _jsonl(path, records, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    os.utime(path, (mtime, mtime))


@pytest.fixture()
def home(tmp_path):
    h = tmp_path / "home"
    proj = h / ".claude" / "projects" / "-demo-app"
    _jsonl(proj / f"{SID1}.jsonl", [
        {"type": "user", "cwd": "/srv/demo/app", "message": {"role": "user", "content": "Fix the fieldkit parser for tabs"}},
        {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "text", "text": "Looking at it now."},
            {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "git status", "description": "st"}},
            {"type": "thinking", "text": "hidden"}]}},
        {"type": "user", "message": {"role": "user", "content": "<system-reminder>skip me</system-reminder>"}},
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "Thanks, now add a test \u00e9"}]}},
        "not-a-record",
    ], 1_766_400_000)
    _jsonl(h / ".codex" / "sessions" / "2026" / f"rollout-{SID2}.jsonl", [
        {"payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Plan the migration of widgets"}]}},
        {"payload": {"type": "function_call", "name": "shell", "arguments": "{\"cmd\": \"ls\"}"}},
        {"payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done planning."}]}},
    ], 1_766_300_000)
    (h / ".codex" / "session_index.jsonl").write_text(json.dumps({"id": SID2, "thread_name": "Widget migration plan"}) + "\n", encoding="utf-8")
    kiro = h / ".kiro" / "sessions" / f"{SID3}.json"
    kiro.parent.mkdir(parents=True, exist_ok=True)
    kiro.write_text(json.dumps({"history": [{"role": "user", "content": "hello kiro world"}, {"role": "assistant", "content": "hi there"}]}), encoding="utf-8")
    os.utime(kiro, (1_766_200_000, 1_766_200_000))
    return h


def _norm(res, keep_card=False):
    res = dict(res)
    res.pop("privacy_scan", None)
    if "command" in res:
        res["command"] = [re.sub(r"card at .*? and resume", "card at CARD and resume", c) for c in res["command"]]
    if "preview" in res:
        res["preview"] = re.sub(r"- Card: card-\S+", "- Card: CARD", res["preview"])
    return res


def test_list_same_rows(home, monkeypatch, capsys):
    a = json.loads(py(home, monkeypatch, capsys, "--list", "--json")[1])
    code, out, _ = rust(home, "--list", "--json")
    assert code == 0
    assert json.loads(out) == a
    assert a["total"] == 3


@pytest.mark.parametrize("extra", [["--provider", "codex"], ["-p", "widgets"], ["--limit", "2"], ["--limit", "1", "--offset", "1"], ["--offset", "5"], ["--provider", "opencode"]])
def test_list_filters_same(home, monkeypatch, capsys, extra):
    a = json.loads(py(home, monkeypatch, capsys, "--list", "--json", *extra)[1])
    code, out, _ = rust(home, "--list", "--json", *extra)
    assert code == 0 and json.loads(out) == a


def test_list_day_filter_same(home, monkeypatch, capsys):
    day = __import__("datetime").datetime.fromtimestamp(1_766_400_000).strftime("%Y-%m-%d")
    a = json.loads(py(home, monkeypatch, capsys, "--list", "--json", "--day", day)[1])
    assert json.loads(rust(home, "--list", "--json", "--day", day)[1]) == a
    assert json.loads(rust(home, "--list", "--json", "--day", "1999-01-01")[1])["total"] == 0


def test_list_opencode_rows_same(home, monkeypatch, capsys):
    import sqlite3
    db = home / ".gorilla-opencode" / "gorilla-opencode.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("create table sessions (id text primary key, title text, started_in text, updated_at integer)")
    con.execute("insert into sessions values ('oc-1', 'Port the thing', ?, 1766500000000)", (str(home / "work"),))
    con.execute("insert into sessions values ('oc-2', 'Other', '', 1766100000)")
    con.commit()
    con.close()
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    a = json.loads(py(home, monkeypatch, capsys, "--list", "--json")[1])
    b = json.loads(rust(home, "--list", "--json")[1])
    assert b == a
    assert {r["provider"] for r in a["sessions"]} >= {"gorilla-opencode", "claude"}
    assert json.loads(rust(home, "--list", "--json", "-p", "port")[1]) == json.loads(py(home, monkeypatch, capsys, "--list", "--json", "-p", "port")[1])


@pytest.mark.parametrize("query", [SID1, "rollout", "widget migration", "fielkit parser tabs", "hello kiro", SID1[:8].upper() + "-nothing"])
def test_dry_run_preview_same_card(home, monkeypatch, capsys, query):
    args = [query, "--dry-run", "--json", "--provider", "claude"]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))


@pytest.mark.parametrize("flags", [
    ["--provider", "codex", "--thinking", "high"],
    ["--provider", "kiro"],
    ["--provider", "antigravity", "--no-economy", "--model", "Gemini 4 Neon"],
    ["--provider", "opencode", "--model", "Opus 5.5", "--light-model", "Haiku 4.5"],
    ["--provider", "lmstudio"],
    ["--provider", "claude", "--approve", "--thinking", "low"],
    ["--provider", "claude", "--no-economy", "--model", "Fable 5.2"],
])
def test_dry_run_policy_and_command_same(home, monkeypatch, capsys, flags):
    args = [SID1, "--dry-run", "--json", *flags]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))


@pytest.mark.parametrize("args", [
    ["no-such-session-anywhere", "--dry-run", "--json", "--provider", "claude"],
    [SID1, "--dry-run", "--json"],
    [SID1, "--dry-run", "--json", "--provider", "claude", "--no-economy"],
    ["--use-card", "missing.md", "--dry-run", "--json", "--provider", "claude"],
])
def test_dry_run_refusals_same(home, monkeypatch, capsys, args):
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc and rc != 0
    assert json.loads(rout) == json.loads(pout)


def test_dry_run_file_and_card_same(home, tmp_path, monkeypatch, capsys):
    f = tmp_path / "chat.txt"
    f.write_text("User: hi\nAssistant: hello there\n", encoding="utf-8")
    args = ["--file", f, "--dry-run", "--json", "--provider", "codex"]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc == 0
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))
    card = tmp_path / "card-x.md"
    card.write_text("# SESSION HANDOFF CARD\n", encoding="utf-8")
    args = ["--use-card", card, "--dry-run", "--json", "--provider", "claude", "-p", "demo"]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc == 0
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))


def test_bad_usage_and_launch_stay_in_python(home):
    assert rust(home, "--provider", "nope", "--list")[0] == 2
    assert rust(home, "--list", "--thinking", "extreme")[0] == 2
    assert rust(home, "--dry-run")[0] == 2
    r = subprocess.run([str(EXE), "handoff", SID1, "--home", str(home)], capture_output=True, text=True)
    assert "handoff --list" not in r.stdout     # no --dry-run, no --list: not taken by this verb


# ---------- more stores, config, refusals and the human text ----------

SID4 = "44444444-aaaa-4bbb-8ccc-000000000004"
SID5 = "55555555-aaaa-4bbb-8ccc-000000000005"


def _extra_stores(h):
    import sqlite3
    ag = h / ".gemini" / "antigravity"
    (ag / "conversations").mkdir(parents=True)
    pb = ag / "conversations" / f"{SID4}.pb"
    pb.write_bytes(b"\x00\x01" + b"A printable run that is long enough to be kept as text by the reader: alpha." + b"\x02\xff" + b"A second printable run that is also long enough to be kept as text: omega." + b"\x00")
    brain = ag / "brain" / SID4
    (brain / ".system_generated" / "logs").mkdir(parents=True)
    recs = [{"type": "USER_INPUT", "content": "<USER_REQUEST>do the antigravity thing</USER_REQUEST>"}, {"type": "PLANNER_RESPONSE", "content": "planning it now"}]
    (brain / ".system_generated" / "logs" / "transcript.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")
    (brain / "task.md").write_text("# task\n- [ ] one\n", encoding="utf-8")
    (ag / "brain" / SID5).mkdir(parents=True)
    (ag / "brain" / SID5 / "walkthrough.md").write_text("walked through\n", encoding="utf-8")
    os.utime(brain / ".system_generated" / "logs" / "transcript.jsonl", (1_766_100_000, 1_766_100_000))
    db = h / ".kiro" / "sessions" / "chat.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute("create table ItemTable (key text, value text)")
    con.execute("insert into ItemTable values ('chat.session.1', ?)", (json.dumps({"messages": [{"role": "user", "content": "sqlite hello"}, {"role": "assistant", "content": "sqlite reply"}]}),))
    con.execute("insert into ItemTable values ('unrelated', 'zzz')")
    con.execute("insert into ItemTable values ('agent.note', 'plain note text')")
    con.execute("create table notes (id integer, body text)")
    con.execute("insert into notes values (1, 'a body line')")
    con.commit()
    con.close()
    os.utime(db, (1_766_150_000, 1_766_150_000))
    blob = h / ".kiro" / "sessions" / "blob.pb"
    blob.write_bytes(b"\x00" + b"x" * 70 + b"\x01" + b"y" * 65 + b"\x00")
    os.utime(blob, (1_766_160_000, 1_766_160_000))


@pytest.mark.parametrize("query", [SID4, SID5, "chat.db", "blob.pb"])
def test_dry_run_other_stores_same_card(home, monkeypatch, capsys, query):
    _extra_stores(home)
    args = [query, "--dry-run", "--json", "--provider", "codex"]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc == 0
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))


def test_list_other_stores_same(home, monkeypatch, capsys):
    _extra_stores(home)
    a = json.loads(py(home, monkeypatch, capsys, "--list", "--json")[1])
    assert json.loads(rust(home, "--list", "--json")[1]) == a and a["total"] == 6


def test_config_overrides_same(home, monkeypatch, capsys):
    (home / ".agent-handoff").mkdir()
    (home / ".agent-handoff" / "config.json").write_text(json.dumps({
        "economy_models": {"codex": {"main": "GPT-6 Sol", "light": "GPT-6 Luna"}}, "extra_models": {"codex": ["GPT-X"]},
        "binaries": {"codex": "mycodex"}, "model_ids": {"codex": {"GPT-6 Sol": "sol-id"}}}), encoding="utf-8")
    for extra in ([], ["--model", "GPT-X"], ["--no-economy", "--model", "GPT-6.2 Sol"]):
        args = [SID1, "--dry-run", "--json", "--provider", "codex", *extra]
        pc, pout = py(home, monkeypatch, capsys, *args)
        rc, rout, _ = rust(home, *args)
        assert rc == pc == 0
        assert _norm(json.loads(rout)) == _norm(json.loads(pout))


@pytest.mark.parametrize("args", [
    ["aaaa-4bbb", "--dry-run", "--json", "--provider", "claude"],
    [SID1, "--dry-run", "--json", "--provider", "antigravity", "--model", "Orchestrator (Gemini 4 Neon High)"],
    [SID1, "--dry-run", "--json", "--provider", "claude", "--model", "Brand New 9"],
])
def test_ambiguity_and_validation_same(home, monkeypatch, capsys, args):
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc
    assert _norm(json.loads(rout)) == _norm(json.loads(pout))


def test_human_text_is_the_same(home, monkeypatch, capsys):
    norm = lambda t: re.sub(r"card at .*? and resume", "card at CARD and resume", re.sub(r"provider: .*", "provider: X", t)).replace(str(home), "HOME")
    args = [SID1, "--dry-run", "--provider", "codex", "--thinking", "high"]
    pc, pout = py(home, monkeypatch, capsys, *args)
    rc, rout, _ = rust(home, *args)
    assert rc == pc == 0
    drop = lambda t: [l for l in norm(t).splitlines() if "card-" not in l and "This sends the redacted card" not in l]
    assert drop(rout.replace("\\", "/")) == drop(pout.replace("\\", "/"))


def test_card_id_has_the_python_shape(home):
    out = json.loads(rust(home, SID1, "--dry-run", "--json", "--provider", "claude")[1])
    assert re.search(r"- Card: card-\d{8}-\d{6}-[0-9a-f]{6}\n", out["preview"])
