"""G17.29 stage B: one Rust reader for every agent's sessions (rust/gorilla-audit: cost.rs, adapters/, mixes.yaml,
blocks.yaml). The counting is tested in Rust; here: the Fieldkit side (the verbs, the short names, the data files) and one
end to end run against the built program when it is there (CI builds it in e2e-gorilla-audit)."""
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from fieldkit.desk import audit, relapse

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"
AGENTS = {"claude-code", "claude-desktop", "codex", "antigravity", "agy", "gemini", "gorilla-opencode", "kiro", "ibm-bob",
          "copilot", "cursor", "chatgpt"}


def test_every_agent_is_one_yaml_file_and_says_what_it_reads_or_why_not():
    files = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (CRATE / "adapters").glob("*.yaml")}
    assert set(files) == AGENTS
    for name, a in files.items():
        assert a["agent"] == name and a["label"] and set(a["roots"]) == {"windows", "linux", "macos"}, name
        reads = bool((a.get("read") or {}).get("input") or (a.get("read") or {}).get("output"))
        assert reads or a.get("not_read"), f"{name}: a store that is not read must say why"
        assert not (reads and a.get("not_read")), f"{name}: reads and says it does not"


# What the cost of a week hangs on in each adapter, and what goes wrong without it. The end to end tests below prove it where
# the program is built; where it is not (the test audit swaps one line and builds nothing) they are skipped, so the four
# swaps of tests/session_agents_mutations.yaml went unseen (whole audit run of 2026-12-27). These lines are seen with no build.
HANGS_ON = {
    "codex": ("cumulative", "true", "a running total is added up as if each line were new"),
    "claude-desktop": ("id", "message.id", "a message found in Claude Code and in Claude Desktop is counted twice"),
    "antigravity": ("usage_when", "type=PLANNER_RESPONSE", "Antigravity IDE sessions drop out of the week with no word"),
    "agy": ("usage_when", "type=PLANNER_RESPONSE", "agy sessions drop out of the week with no word"),
}


def test_each_adapter_keeps_the_line_its_count_hangs_on():
    for agent, (key, value, without) in HANGS_ON.items():
        read = yaml.safe_load((CRATE / "adapters" / f"{agent}.yaml").read_text(encoding="utf-8"))["read"]
        assert str(read.get(key)) == value, f"{agent}: read.{key} is {read.get(key)!r}, not {value!r}: {without}"


def test_the_mixes_and_block_patterns_are_data_with_their_proof():
    mixes = yaml.safe_load((CRATE / "mixes.yaml").read_text(encoding="utf-8"))
    for key in ("advisor-opus-haiku", "fable-orchestrator-opus-worker", "opus-haiku", "sonnet-haiku"):
        assert {"orchestrator", "worker", "helper"} <= set(mixes["mixes"][key]), key
    prices = json.loads((ROOT / "fieldkit" / "tokens" / "prices.json").read_text(encoding="utf-8"))["providers"]["anthropic"]["models"]
    named = {m[k] for m in mixes["mixes"].values() for k in ("orchestrator", "worker", "helper")} | set(mixes["alone"])
    assert not [m for m in named if m not in prices], "every model of a mix has a price in prices.json"
    blocks = yaml.safe_load((CRATE / "blocks.yaml").read_text(encoding="utf-8"))["patterns"]
    for name, p in blocks.items():
        assert p["example"] and any(m.lower() in p["example"].lower() for m in p["match"]), f"{name}: its example must match"


def test_the_short_names_exist_and_have_a_plain_line():
    aliases = yaml.safe_load((ROOT / "fieldkit" / "desk" / "aliases.yaml").read_text(encoding="utf-8"))
    table = aliases.get("aliases", aliases)
    for name, verb in {"cost.week": "relapse cost", "cost.mixes": "--mixes", "cost.models": "relapse models", "cost.keep": "relapse archive"}.items():
        assert verb in table[name]["run"] and len(table[name]["does"]) > 20, name


def test_cost_passes_the_price_table_and_the_result_folder_and_defaults_to_a_week(tmp_path):
    seen = []
    relapse_dir = tmp_path / "r"
    assert relapse.cost(relapse_dir, ["cost"], lambda a: seen.append(a) or 0) == 0
    args = seen[0]
    assert args[:2] == ["relapse", "cost"] and "--week" in args
    assert args[args.index("--prices") + 1] == str(relapse.PRICES) and args[args.index("--out") + 1] == str(relapse_dir)
    seen.clear()
    relapse.cost(relapse_dir, ["cost", "--from", "2026-12-10", "--to", "2026-12-20"], lambda a: seen.append(a) or 0)
    assert "--week" not in seen[0], "an explicit window is kept"
    seen.clear()
    relapse.cost(relapse_dir, ["archive"], lambda a: seen.append(a) or 0)
    assert seen[0][seen[0].index("--dest") + 1] == str(relapse_dir / "logs") and "--week" not in seen[0]


def test_the_relapse_screen_hands_cost_to_the_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_RELAPSE_DIR", str(tmp_path))
    seen = []
    assert relapse.main(["models"], run=lambda a: seen.append(a) or 0) == 0
    assert seen[0][:2] == ["relapse", "models"]


def test_the_build_recipe_watches_the_data_files():
    recipe = (ROOT / "fieldkit" / "emerge" / "recipes" / "gorilla-audit.yaml").read_text(encoding="utf-8")
    for needle in ("adapters/*.yaml", "mixes.yaml", "blocks.yaml"):
        assert recipe.count(needle) >= 2, f"{needle}: a changed data file must change the build key of the test and build stages"


@pytest.fixture
def engine():
    exe = CRATE / "target" / "release" / audit.EXE
    if not exe.is_file():
        pytest.skip("gorilla-audit is not built here (CI builds it: e2e-gorilla-audit); build with fieldkit emerge run gorilla-audit")
    return exe


def test_one_run_counts_each_message_once_and_names_what_it_cannot_read(engine, tmp_path):
    home = tmp_path / "home"
    proj = home / ".claude" / "projects" / "p"
    proj.mkdir(parents=True)
    (home / ".kiro" / "sessions").mkdir(parents=True)
    (home / ".kiro" / "sessions" / "x.json").write_text("{}", encoding="utf-8")

    def msg(i, model, inp):
        return json.dumps({"type": "assistant", "timestamp": "2026-12-12T10:00:00Z", "cwd": "C:/p", "requestId": "r" + i,
                           "message": {"id": i, "model": model, "content": [], "usage": {"input_tokens": inp, "output_tokens": 0}}})

    (proj / "a.jsonl").write_text("\n".join([msg("1", "claude-opus-5-5", 1_000_000), msg("2", "unpriced-model", 3)]) + "\n", encoding="utf-8")
    (proj / "b.jsonl").write_text(msg("1", "claude-opus-5-5", 1_000_000) + "\n", encoding="utf-8")   # the same message in a second file
    out = tmp_path / "out"
    r = subprocess.run([str(engine), "relapse", "cost", "--from", "2026-12-10", "--to", "2026-12-20", "--home", str(home), "--out", str(out),
                        "--prices", str(relapse.PRICES), "--mixes"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "$4.00" in r.stdout and "unpriced-model: NO PRICE" in r.stdout and "Kiro: not read:" in r.stdout, r.stdout
    data = json.loads((out / "cost.json").read_text(encoding="utf-8"))
    assert data["messages"] == 2 and data["duplicates_dropped"] == 1
    assert re.search(r"^\ufeffagent,model,day", (out / "cost.csv").read_text(encoding="utf-8"))
    assert any(m["mix"] == "claude-haiku-5-5-alone" for m in data["mixes"])


def _opencode_store(path, rows):
    import sqlite3
    path.parent.mkdir(parents=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT, parent_session_id TEXT, cost REAL, updated_at INTEGER)")
    con.executemany("INSERT INTO sessions VALUES (?, ?, ?, strftime('%s', ?))", rows)
    con.commit()
    con.close()


def test_gorilla_opencode_is_in_the_cost_of_the_week_once(tmp_path):
    a, b = (tmp_path / x for x in relapse.OPENCODE)
    main = ("s1", None, 1.5, "2026-12-20 10:00:00")
    _opencode_store(a, [main, ("old", None, 9, "2026-11-01 10:00:00")])
    _opencode_store(b, [main, ("s2", None, 0.25, "2026-12-24 23:00:00"), ("helper", "s1", 0.5, "2026-12-20 10:00:00")])
    assert "$1.75 by its own count, 2 session(s)" in relapse.opencode_line("2026-12-18", "2026-12-24", tmp_path)
    assert relapse.opencode_line("2025-01-01", "2025-01-02", tmp_path) == ""
    assert relapse.opencode_line("2026-12-18", "2026-12-24", tmp_path / "nobody") == ""
    b.write_text("not a database", encoding="utf-8")
    assert "not read" in relapse.opencode_line("2026-12-18", "2026-12-24", tmp_path)


# G17.29 point 3: every agent the adapters name is counted once, or says in its own words why it is not read.
STORES = ROOT / "tests" / "fixtures" / "agent_stores"
ADAPTERS = CRATE / "adapters"
COUNTED = {   # agent id -> (fixture, where it sits under a made-up home, label in cost.csv, dollars of the fixture)
    "codex": ("codex/rollout.jsonl", ".codex/sessions/2026/12/12/rollout.jsonl", "Codex", 1.00),
    "antigravity": ("antigravity/transcript.jsonl", ".gemini/antigravity/brain/c1/transcript.jsonl", "Antigravity IDE", 3.00),
    "agy": ("agy/transcript.jsonl", ".gemini/antigravity-cli/brain/c1/transcript.jsonl", "agy (Antigravity CLI)", 4.50),
}
DESKTOP_ROOT = {"win32": "AppData/Roaming/Claude/local-agent-mode-sessions", "darwin": "Library/Application Support/Claude/local-agent-mode-sessions"}
NOT_READ = {  # agent id -> a file of its own shape, so that the store is found and the reason is said
    "gemini": ".gemini/tmp/x/chat.json", "chatgpt": "Downloads/chatgpt-export/conversations.json", "ibm-bob": ".bob/sessions/s1/session.json",
    "kiro": ".kiro/sessions/s1/session.json", "copilot": ".copilot/session-state/s1/events.jsonl",
}


def _put(home, rel, source):
    to = home / rel
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_bytes(source.read_bytes())


def _week_of_every_agent(engine, tmp_path):
    import csv
    import sys

    home, out = tmp_path / "home", tmp_path / "out"
    for fixture, rel, _label, _usd in COUNTED.values():
        _put(home, rel, STORES / fixture)
    _put(home, ".claude/projects/p/session.jsonl", STORES / "claude-code" / "session.jsonl")
    _put(home, DESKTOP_ROOT.get(sys.platform, ".config/Claude/local-agent-mode-sessions") + "/p/session.jsonl", STORES / "claude-desktop" / "session.jsonl")
    for rel in NOT_READ.values():
        _put(home, rel, STORES / "not-read" / "store.json")
    r = subprocess.run([str(engine), "relapse", "cost", "--from", "2026-12-10", "--to", "2026-12-20", "--home", str(home), "--out", str(out),
                        "--prices", str(relapse.PRICES)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    rows = list(csv.DictReader((out / "cost.csv").read_text(encoding="utf-8-sig").splitlines()))
    return r.stdout, json.loads((out / "cost.json").read_text(encoding="utf-8")), rows


def test_every_agent_that_has_a_reader_is_counted_once(engine, tmp_path):
    import yaml

    _stdout, data, rows = _week_of_every_agent(engine, tmp_path)
    assert {a: yaml.safe_load((ADAPTERS / f"{a}.yaml").read_text(encoding="utf-8")).get("not_read") for a in COUNTED} == dict.fromkeys(COUNTED), "a counted agent has no not_read"
    for agent, (_f, _rel, _label, usd) in COUNTED.items():
        mine = [x for x in rows if x["agent"] == agent]
        assert mine, f"{agent}: no row in cost.csv; agents seen: {sorted({x['agent'] for x in rows})}"
        assert round(sum(float(x["usd"]) for x in mine), 2) == usd, (agent, mine)
    claude = [x for x in rows if x["agent"].startswith("claude-")]
    assert round(sum(float(x["usd"]) for x in claude), 2) == 6.00 and sum(int(x["messages"]) for x in claude) == 2, claude   # the same message in both stores: once
    assert data["duplicates_dropped"] == 1, data["duplicates_dropped"]
    assert not any("NO PRICE" in x["usd"] for x in rows)


def test_every_agent_with_no_reader_says_why(engine, tmp_path):
    import yaml

    stdout, _data, _rows = _week_of_every_agent(engine, tmp_path)
    for agent in NOT_READ:
        card = yaml.safe_load((ADAPTERS / f"{agent}.yaml").read_text(encoding="utf-8"))
        assert card["not_read"].strip(), f"{agent}: the adapter holds no sentence that says why it is not read"
        assert f"{card['label']}: not read: {card['not_read']}" in stdout, (agent, stdout)
