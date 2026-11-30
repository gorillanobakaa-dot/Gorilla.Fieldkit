"""End to end: test and build gorilla-audit, then drive it only through `fieldkit audit` (help, md, deps,
sessions on a made-up Gorilla OpenCode database)."""
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
subprocess.run(["cargo", "test", "--release"], cwd=ROOT / "rust" / "gorilla-audit", check=True)
subprocess.run(["cargo", "build", "--release"], cwd=ROOT / "rust" / "gorilla-audit", check=True)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "audit", *args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8")
    print(f"$ fieldkit audit {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


h = fk("deps", "--help")
assert h.returncode == 0 and "EXAMPLES" in h.stdout and "ga deps install" in h.stdout, "deps help"
with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d) / "note.txt"
    src.write_text("gorilla e2e line\n", encoding="utf-8")
    out = pathlib.Path(d) / "note.md"
    m = fk("md", str(src), "--out", str(out))
    assert m.returncode == 0 and "gorilla e2e line" in out.read_text(encoding="utf-8"), "md"
s = fk("deps", "scan")
assert s.returncode in (0, 3) and "git" in s.stdout, "deps scan"
i = fk("deps", "install", "000000000000")
assert i.returncode != 0, "install of an unknown plan must fail"
with tempfile.TemporaryDirectory() as d:
    data = pathlib.Path(d) / ".local" / "share" / "gorilla-opencode"
    data.mkdir(parents=True)
    mail = "jane.doe" + "@" + "corp.io"  # assembled: a made-up address
    db = sqlite3.connect(data / "gorilla-opencode.db")
    db.execute("PRAGMA journal_mode=WAL")  # rows stay in the -wal file while the app holds it open
    db.execute("CREATE TABLE sessions(id TEXT, title TEXT, created_at INTEGER)")
    db.execute("CREATE TABLE messages(session_id TEXT, role TEXT, parts TEXT, model TEXT, created_at INTEGER)")
    db.execute("INSERT INTO sessions VALUES('e2e-session', 'fixture', 1)")
    parts = json.dumps([{"type": "text", "data": {"text": "gorilla reply to " + mail}}])
    db.execute("INSERT INTO messages VALUES('e2e-session', 'user', ?, 'm', 2)", (parts,))
    db.commit()
    os.environ["USERPROFILE"] = os.environ["HOME"] = d
    x = fk("sessions", "export", "e2e-session")
    assert x.returncode == 0 and "gorilla reply" in x.stdout and mail not in x.stdout, "redacted export"
    assert mail in fk("sessions", "export", "e2e-session", "--raw").stdout, "raw export"
    c = fk("sessions", "scan", "e2e-session")
    assert c.returncode == 3 and "email: 1" in c.stdout and mail not in c.stdout, "scan"
    db.close()
print("E2E gorilla-audit: PASS")
