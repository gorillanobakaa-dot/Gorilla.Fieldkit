"""e2e: the real `fieldkit agent-sessions` entry point on this OS, over synthetic stores of every agent: each one is
found, read and exported, and no store is changed. No network, no real transcript."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
import agent_sessions_fixtures as fx  # noqa: E402

home = Path(tempfile.mkdtemp())
fixtures = fx.build(home, sys.platform)
before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in home.rglob("*") if p.is_file()}
common = ["--home", str(home), "--chatgpt", str(fixtures["chatgpt"].kwargs["chatgpt"]),
          "--database", str(fixtures["gorilla-opencode"].kwargs["database"])]


def fk(*args, expect=0):
    done = subprocess.run([sys.executable, "-m", "fieldkit", "agent-sessions", *args], capture_output=True, text=True,
                          encoding="utf-8")
    print(done.stdout, done.stderr)
    assert done.returncode == expect, f"{args}: exit {done.returncode}, wanted {expect}"
    return done


for agent, fixture in fixtures.items():
    out = json.loads(fk("find", fixture.sid, "--agent", agent, *common, "--json").stdout)
    assert [r["id"] for r in out["sessions"]] == [fixture.sid], (agent, out)
    text = json.loads(fk("read", fixture.sid, "--agent", agent, *common, "--json").stdout)["text"]
    assert fixture.user in text and fixture.assistant in text, (agent, text)

into = Path(tempfile.mkdtemp()) / "all"
fk("export-all", "--into", str(into), *common)
manifest = json.loads((into / "manifest.json").read_text(encoding="utf-8"))
assert {r["agent"] for r in manifest["sessions"] if "file" in r} == set(fx.BUILDERS), manifest
assert before == {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in home.rglob("*") if p.is_file()}, "a store changed"
fk("agents", *common)
print("PASS: agent-sessions e2e")
