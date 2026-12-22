"""G17.29 wave 5 round 3: the Rust `harvest discover` and the capture readers give the same answers as the old Python
readers (fieldkit/harvest, fieldkit/capture) on synthetic fixtures (no owner data)."""
import importlib.util
import json
import os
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
        if c and "harvest discover" in subprocess.run([str(c), "help", "harvest"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 round-3 verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args, env=None, stdin=None):
    e = dict(os.environ)
    e.update({k: str(v) for k, v in (env or {}).items()})
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin, env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


# ---------------------------------------------------------------- harvest discover

SQLITE = b"SQLite format 3\x00" + b"\x00" * 100


def _tree(tmp_path):
    home = tmp_path / "home"
    def put(rel, data=b"x"):
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p
    put(".claude/projects/proj-a/s1.jsonl", b'{"a":1}\n')
    put(".claude/projects/proj-a/tool-results/out.txt", b"text")
    put(".claude/history.jsonl", b"{}\n")
    put(".claude/.credentials.json", b"{}")                      # denied by the agent file
    put(".claude/projects/proj-a/token.jsonl", b"{}\n")          # a secret by its name
    put(".claude/shell-snapshots/snap1", b"echo")
    put(".codex/sessions/2026/a.jsonl", b"{}\n")
    put(".codex/sessions/2026/b.jsonl.zst", b"\x28\xb5\x2f\xfd" + b"0" * 20)
    put(".codex/sessions/2026/c.jsonl.zst", b"not zstd at all")
    put(".codex/auth.json", b"{}")
    put(".codex/state_5.sqlite", SQLITE)
    put(".codex/thread_history_1.sqlite", SQLITE)
    put("stuff/unknown.sqlite", SQLITE)                          # unclaimed, by its header
    put("stuff/fake.db", b"this is not a database")             # marked by name, no header: not listed
    put("stuff/trace.pb", b"\x08\x01")
    put("stuff/ADMIN.PBTXT", b"a: 1")
    put("stuff/x.db-wal", b"wal")
    put("work/sessions/nodot", SQLITE)                           # hinted folder, no extension, SQLite header
    put("work/sessions/nodot2", b"plain")
    put("work/plain.txt", b"nothing")
    put("work/node_modules/m/lost.jsonl", b"{}\n")               # skipped folder
    put("work/Local Storage/leveldb/CURRENT", b"MANIFEST-000001\n")  # a secret folder name: never walked
    put("ldb/CURRENT", b"MANIFEST-000001\n")                     # a LevelDB folder
    put("ldb/MANIFEST-000001", b"m")
    put("ldb/000003.log", b"l")
    put("deep/a/b/c/id_rsa", b"k")
    put("deep/a/b/c/ok.jsonl", b"{}\n")
    put(".gemini/settings.json", b"{}")
    put(".gemini/tmp/h1/chats/session-1.json", b"{}")
    try:                                                         # a link is never followed (a folder with a store behind it)
        os.symlink(home / "ldb", home / "stuff" / "linked", target_is_directory=True)
        os.symlink(home / ".claude" / "history.jsonl", home / "stuff" / "linked.jsonl")
    except (OSError, NotImplementedError):
        pass
    return home


def _strip(d):
    d = dict(d)
    d.pop("seconds", None)
    d.pop("new", None)
    return d


def test_discover_same_stores(tmp_path):
    from fieldkit.harvest import discover
    home = _tree(tmp_path)
    for roots in ([str(home)], [str(home / ".claude"), str(home / "stuff")], [str(home), str(home / "stuff")]):
        want = discover.discover(home=home, roots=roots)
        args = ["harvest", "discover", "--home", home] + [x for r in roots for x in ("--root", r)]
        code, out, err = rust(*args)
        assert code == 0, err
        got = json.loads(out)
        assert _strip(got) == _strip(want), roots
        assert got["denied"] == want["denied"] >= 1 and want["unclaimed"] and want["stores"]


def test_discover_without_roots_uses_the_default_ones(tmp_path):
    from fieldkit.harvest import discover
    home = _tree(tmp_path)
    want = discover.discover(home=home)
    code, out, err = rust("harvest", "discover", "--home", home)
    assert code == 0, err
    assert _strip(json.loads(out)) == _strip(want)


def test_discover_new_counts_what_changed(tmp_path):
    from fieldkit.harvest import discover
    home = _tree(tmp_path)
    out_dir = tmp_path / "out"
    first = discover.run(home=home, roots=[str(home)], out=out_dir)
    assert first["new"] == len(first["stores"])
    saved = out_dir / "discovery.json"
    code, out, err = rust("harvest", "discover", "--home", home, "--root", home, "--previous", saved)
    assert code == 0, err
    assert json.loads(out)["new"] == 0 == discover.run(home=home, roots=[str(home)], out=out_dir)["new"]
    (home / ".codex/sessions/2026/a.jsonl").write_bytes(b'{"changed": true, "longer": 1}\n')
    (home / ".claude/projects/proj-a/s2.jsonl").write_bytes(b"{}\n")
    code, out, err = rust("harvest", "discover", "--home", home, "--root", home, "--previous", saved)
    got = json.loads(out)
    prev = json.loads(saved.read_text(encoding="utf-8"))
    again = discover.discover(home=home, roots=[str(home)], previous=prev)
    assert _strip(got) == _strip(again)
    assert got["new"] == 2 == sum((r["path"], r["size"], r["mtime"]) not in {(p["path"], p["size"], p["mtime"]) for p in prev["stores"]} for r in again["stores"])


def test_discover_roots_from_the_local_file(tmp_path, monkeypatch):
    from fieldkit.core import settings
    from fieldkit.harvest import discover
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "a.jsonl").write_text("{}\n", encoding="utf-8")
    local = tmp_path / "fieldkit.local.json"
    local.write_text(json.dumps({"harvest": {"roots": [str(mine), "$HARVEST_TEST_ROOT/sub"]}}), encoding="utf-8")
    monkeypatch.setenv("HARVEST_TEST_ROOT", str(tmp_path))
    monkeypatch.setattr(settings, "local_settings", lambda: json.loads(local.read_text(encoding="utf-8")))
    want = discover.extra_roots()
    code, out, err = rust("harvest", "roots", "--local", local, env={"HARVEST_TEST_ROOT": tmp_path})
    assert code == 0, err
    got = json.loads(out)
    assert got["extra"] == want and len(want) == 2
    stores, _ = discover.agents.compile_stores(discover.agents.load(), None)
    assert got["default"] == discover.default_roots(stores)


def test_state_dir_follows_a_worktree(tmp_path):
    from fieldkit.core.settings import state_root
    from fieldkit.harvest import discover
    main = tmp_path / "main"
    (main / "fieldkit").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt1").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt1" / "commondir").write_text("../..", encoding="utf-8")
    wt = tmp_path / "wt1"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'wt1'}\n", encoding="utf-8")
    for root in (main, wt):
        code, out, _ = rust("harvest", "state-dir", "--root", root)
        assert code == 0 and Path(out.strip()).resolve() == (state_root(root) / "state" / "harvest").resolve(), root
    assert discover.state_dir().name == "harvest"


# the pieces of discover.py, one by one

def test_pieces_marker_secret_skip_outermost(tmp_path):
    from fieldkit.harvest import discover
    home = _tree(tmp_path)
    names = ["auth.json", "my-token.txt", "tokens", "x.token", "oauth_creds.json", "authx", "cookies.sqlite", ".env", ".env.local", "env",
             "a.key", "KEY", "id_rsa.pub", "id_ed25519", "Login Data", "login data.bak", "accounts-db", "myaccount", "secret", "a_secret_b",
             "passwords.csv", "normal.jsonl", "credentials", "credential.json", "x.pem", "x.kdbx"]
    code, out, err = rust("harvest", "pieces", "--is-secret", *names)
    assert code == 0, err
    assert json.loads(out) == [discover.is_secret(n) for n in names]
    paths = [str(home / p).replace("\\", "/") for p in ["stuff/unknown.sqlite", "stuff/fake.db", "stuff/trace.pb", "stuff/ADMIN.PBTXT", "stuff/x.db-wal",
             "work/sessions/nodot", "work/sessions/nodot2", ".codex/sessions/2026/b.jsonl.zst", ".codex/sessions/2026/c.jsonl.zst",
             ".claude/history.jsonl", "work/plain.txt", "missing/file.db"]]
    code, out, err = rust("harvest", "pieces", "--marker", *paths)
    assert code == 0, err
    assert json.loads(out) == [discover.marker(p) for p in paths]
    dirs = [("node_modules", "/x/node_modules"), ("Cache", "/a/Cache"), ("OneDrive - Corp", "/a"), ("harvest", "/a/state/harvest"), ("Network", "/a/Network"),
            ("projects", "/a/projects"), (".SSH", "/a/.SSH"), ("$Recycle.Bin", "/a")]
    code, out, err = rust("harvest", "pieces", "--skip-dir", *[f"{n}={p}" for n, p in dirs])
    assert code == 0, err
    assert json.loads(out) == [discover.skip_dir(n, p) for n, p in dirs]
    hint = ["/a/brain/x", "/a/Sessions/x", "/a/b/x", "/a/tmp", "/a/projects/z/q"]
    code, out, err = rust("harvest", "pieces", "--under-hint", *hint)
    assert code == 0, err
    assert json.loads(out) == [discover._under_hint(h.lower()) for h in hint]
    roots = [str(home), str(home / "stuff"), str(home / ".claude"), str(home / ".claude" / "projects"), str(tmp_path / "missing"), str(home) + "/"]
    code, out, err = rust("harvest", "pieces", "--outermost", *roots)
    assert code == 0, err
    assert json.loads(out) == discover._outermost(roots)
    for sub in ("ldb", "deep/a", "work", "nothing-here"):
        code, out, err = rust("harvest", "pieces", "--scan-dir", home / sub)
        assert code == 0, err
        got = json.loads(out)
        d, f, ldb = discover.scan_dir(discover.agents.posix(home / sub))
        assert (sorted(got["dirs"]), sorted(map(tuple, got["files"])), got["leveldb"]) == (sorted(d), sorted(f), ldb), sub
    assert discover.scan_dir(discover.agents.posix(home / "ldb"))[2] is True


def test_glob_matching_same_as_the_python_regex(tmp_path):
    from fieldkit.harvest import agents
    cases = [("{home}/.claude/projects/**/*.jsonl", ["{h}/.claude/projects/a/b/c.jsonl", "{h}/.claude/projects/c.jsonl", "{h}/.claude/projects/a/c.txt",
                                                      "{h}/.claude/projectsx/c.jsonl"]),
             ("/tmp/claude-*/**", ["/tmp/claude-1/a/b", "/tmp/claude-/x", "/tmp/claude-1", "/tmp/claudeX/a"]),
             ("{home}/.codex/state_?.sqlite", ["{h}/.codex/state_5.sqlite", "{h}/.codex/state_55.sqlite", "{h}/.codex/state_/.sqlite"]),
             ("{home}/**/.gorilla-opencode/gorilla-opencode.db", ["{h}/.gorilla-opencode/gorilla-opencode.db", "{h}/a/b/.gorilla-opencode/gorilla-opencode.db",
                                                                   "{h}/a/xgorilla-opencode/gorilla-opencode.db"]),
             ("{home}/a.b/*", ["{h}/a.b/x", "{h}/aXb/x", "{h}/a.b/x/y", "{h}/a.b/"])]
    h = str(tmp_path / "H").replace("\\", "/")
    for glob, paths in cases:
        want_rx = agents.regex(agents.expand(glob, {"home": h}))
        ps = [p.replace("{h}", h) for p in paths]
        code, out, err = rust("harvest", "pieces", "--glob", agents.expand(glob, {"home": h}), *ps)
        assert code == 0, err
        assert json.loads(out) == [bool(want_rx.match(p)) for p in ps], glob


def _raw_zst(data: bytes) -> bytes:
    """A zstd frame of one raw block (no compressor needed): magic, single-segment header with a 1-byte size, the block."""
    assert len(data) < 256
    return b"\x28\xb5\x2f\xfd" + bytes([0x20, len(data)]) + (((len(data) << 3) | 1).to_bytes(3, "little")) + data


def test_read_unpacks_a_zst_store_file(tmp_path):
    from fieldkit.harvest import read
    from fieldkit.tokens.session_cost import _zstd_reader
    if _zstd_reader() is None:
        pytest.skip("this Python has no zstd reader (3.14+ or the zstandard package)")
    rows = [{"type": "session_meta", "payload": {"id": "s-zst"}}, {"type": "event_msg", "timestamp": "2026-12-01T00:00:00Z",
            "payload": {"type": "user_message", "message": "hello from zst"}}]
    f = tmp_path / "rollout-1.jsonl.zst"
    f.write_bytes(_raw_zst(("\n".join(json.dumps(r) for r in rows) + "\n").encode()))
    want = list(read.read(str(f), "codex-rollout"))
    code, out, err = rust("harvest", "read", f, "--format", "codex-rollout")
    assert code == (0 if want else 3), err
    assert [json.loads(x) for x in out.splitlines()] == json.loads(json.dumps(want))
    assert list(read._lines(f)) == [json.dumps(r) + "\n" for r in rows[:1]] + [json.dumps(rows[1]) + "\n"]


def test_summary_same_table(tmp_path):
    from fieldkit.harvest import discover
    home = _tree(tmp_path)
    res = discover.discover(home=home, roots=[str(home)])
    f = tmp_path / "d.json"
    f.write_text(json.dumps(res), encoding="utf-8")
    code, out, err = rust("harvest", "summary", f)
    assert code == 0, err
    assert json.loads(out) == json.loads(json.dumps(discover.summary(res))) and "unclaimed" in json.loads(out)


# ---------------------------------------------------------------- harvest index (the readers without a Python parser)

PS = """<#
.SYNOPSIS
  Mends the thing.
.DESCRIPTION
  Longer text
  on two lines.

  And a second paragraph.
.NOTES
  Ignored
#>
param(
  [string]$Name,
  [switch]$force,
  $Name
)
function Get-Thing { 1 }
  function   set_x-y {}
Function Other{}
"""

PS_EMPTY_SYN = "<#\n.SYNOPSIS\n.DESCRIPTION\n  D text\n#>\nparam($a)\nx\n"
PS_PLAIN = "# One line\n# Two line\n\nparam ($Zed, $alpha)\n\nfunction a {}\n"
PS_NOHELP_BLOCK = "<# just a note #>\nWrite-Host hi\n"
RS = "//! Reads the thing.\n//! More.\nuse x;\npub fn alpha() {}\n  pub   fn beta(x: u8) {}\nfn private() {}\n" + "".join(f"pub fn f{i}() {{}}\n" for i in range(40))
SH = "#!/bin/sh\n# Does a job\n# really\n\nfoo() {\n}\nfunction bar() {\n}\nfunction   baz   ()   {\n}\nfunction() {\n}\nnot a func {\n"
BAT = "@echo off\n:: Title line\nREM Second\nrem third\ncall x\n"
JS_BLOCK = "\n  /* A block\n * doc */\nfunction f() {}\n"
JS_LINES = "// First\n// Second =-*\nvar x;\n"
LONG = "word " * 200 + "\n\nsecond paragraph"


@pytest.mark.parametrize("lang,text", [("powershell", PS), ("powershell", PS_EMPTY_SYN), ("powershell", PS_PLAIN), ("powershell", PS_NOHELP_BLOCK),
                                       ("rust", RS), ("shell", SH), ("batch", BAT), ("javascript", JS_BLOCK), ("javascript", JS_LINES),
                                       ("c", ""), ("powershell", ""), ("shell", LONG), ("rust", "//! " + "x " * 300)])
def test_index_doc_same_as_python(lang, text):
    from fieldkit.harvest import index
    want = index._powershell(text) if lang == "powershell" else index._other(text, lang)
    code, out, err = rust("harvest", "index-doc", lang, "--text", text)
    assert code == 0, err
    got = json.loads(out)
    assert got["doc"] == want["doc"]
    assert got["functions"] == want["functions"]
    assert got["options"] == want["options"]
    assert got["first_para"] == index._first_para(want["doc"])
    assert got["leading"] == index._leading_comments(text)


def test_first_para_and_leading_comments_edges():
    from fieldkit.harvest import index
    for text in ["", "  \n ", "a\n\nb", "a\n \t \nb\nc", "a  b\n\n\n\nc", "x" * 401, "word " * 90 + "\n\nnext", "one\ntwo\nthree", "\u00e9" * 450]:
        code, out, err = rust("harvest", "index-doc", "rust", "--text", "//! " + text.replace("\n", "\n//! "))
        assert code == 0, err
        want_doc = index._other("//! " + text.replace("\n", "\n//! "), "rust")["doc"]
        assert json.loads(out)["first_para"] == index._first_para(want_doc)
        code, out, err = rust("harvest", "index-doc", "other", "--text", text)
        assert json.loads(out)["first_para"] == index._first_para(index._other(text, "other")["doc"])
