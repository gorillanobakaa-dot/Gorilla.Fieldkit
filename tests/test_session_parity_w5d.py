"""G17.29 wave 5 round 2: the Rust readers of gorilla-audit give the same answers as the old Python readers
(fieldkit/handoff.py, fieldkit/lifecycle/roundup.py, fieldkit/harvest, fieldkit/capture), on synthetic fixtures (no owner data)."""
import importlib.util
import json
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
        if c and subprocess.run([str(c), "help", "handoff"], capture_output=True, text=True).stdout.count("redact-card"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 round-2 verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args, stdin=None):
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin)
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


# ---------------------------------------------------------------- handoff

def ho(*args, stdin=None):
    return rust("handoff", *args, stdin=stdin)


TEXT = "\n".join([
    "path C:\\Users\\bob\\Documents\\x and C:\\\\Users\\\\amy\\y and D:/Users/cy/z and C:\\Users\\Public\\ok and C:\\Users\\<name>",  # privacy-scan: allow (fake)
    "linux /home/dave/proj and /home/_x-1/q and /home/ ",  # privacy-scan: allow (fake)
    "mail a.b@corp.io, noreply@x.org, a@b.c, x_y@sub.dom.example.museum.",  # privacy-scan: allow (fake)
    "keys ghp_" + "A" * 30 + " github_pat_" + "b" * 41 + " sk-" + "c" * 22 + " sk-proj-" + "d" * 21 + " sk-ant-" + "e" * 25,
    "AIza" + "f" * 35 + " GOCSPX-" + "g" * 28 + " AKIA" + "H" * 16 + " xoxb-1234567890 xoxp-12",
    "-----BEGIN RSA PRIVATE KEY----- and -----BEGIN PRIVATE KEY----- and -----begin ec private key-----",  # privacy-scan: allow (fake)
    "url https://user:pw@host.example/p and http://tok@h/ and https://@x",  # privacy-scan: allow (fake)
    "Bearer abcdefghijklmnopqrstuvwxyz and API_KEY = 'abcdefgh1' and Token:short and PASSWORD=\"abcdefgh\" and secret abcdefghi",
    "terms Zorbax and zorbaxy and ZORBAX-x and lumen and xlumenx and ab",
    "home HOMEDIR/sub and HOMEDIR\\\\sub",
    "unicode \u00e9mail a@b\u00e9.com sk-" + "k" * 19 + "\u00e9 end",
])


def _py_redact(tmp_path, monkeypatch, text, terms_re_terms, configured_terms):
    from fieldkit import handoff
    from fieldkit.core import privacy
    local = tmp_path / "fieldkit.local.json"
    local.write_text(json.dumps({"privacy": {"terms": terms_re_terms}}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(handoff, "_TERMS_RE", handoff._UNLOADED)
    handoff.configured_private_terms.cache_clear()
    monkeypatch.setattr(privacy, "private_terms", lambda local_=None: [t for t in configured_terms if t and len(t) > 2])
    monkeypatch.setattr(handoff, "HOME", tmp_path / "HOMEDIR")
    try:
        return handoff.redact(text), local
    finally:
        handoff.configured_private_terms.cache_clear()


def test_redact_same_text(tmp_path, monkeypatch):
    terms = ["Zorbax", "lumen", "ab", "ZorbaxY"]
    home = tmp_path / "HOMEDIR"
    want, local = _py_redact(tmp_path, monkeypatch, TEXT.replace("HOMEDIR", str(home).replace("\\", "/")), terms, terms)
    code, out, err = ho("redact", "--home", home, "--local", local, stdin=TEXT.replace("HOMEDIR", str(home).replace("\\", "/")))
    assert code == 0, err
    assert out == want


def test_redact_without_terms(tmp_path, monkeypatch):
    want, local = _py_redact(tmp_path, monkeypatch, TEXT, [], [])
    code, out, _ = ho("redact", "--home", tmp_path / "HOMEDIR", "--local", local, stdin=TEXT)
    assert (code, out) == (0, want)


def test_terms_both_readers(tmp_path, monkeypatch):
    from fieldkit import handoff
    from fieldkit.core import privacy
    terms = ["Zorbax", "ab", "lumen", "Zorbax", "lumens", 7, "", "xyz"]
    local = tmp_path / "fieldkit.local.json"
    local.write_text(json.dumps({"privacy": {"terms": terms}}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(handoff, "_TERMS_RE", handoff._UNLOADED)
    rx = handoff._private_terms_re()
    want_re = [p for p in rx.pattern.split("|")] if rx else []
    code, out, _ = ho("terms", "re", "--local", local)
    got = json.loads(out)
    # equal-length terms come out in set order in Python (random per run): same terms, longest first
    assert code == 0 and sorted(re.escape(t) for t in got) == sorted(want_re)
    assert [len(t) for t in got] == sorted((len(t) for t in got), reverse=True)
    monkeypatch.setattr(privacy, "private_terms", lambda local_=None: [t for t in terms if isinstance(t, str) and t and len(t) > 2])
    handoff.configured_private_terms.cache_clear()
    want = list(handoff.configured_private_terms())
    handoff.configured_private_terms.cache_clear()
    code, out, _ = ho("terms", "configured", "--local", local)
    assert (code, json.loads(out)) == (0, want)
    code, out, _ = ho("terms", "re", "--local", tmp_path / "none.json")
    assert json.loads(out) == []


def test_local_json_found_in_a_parent(tmp_path, monkeypatch):
    from fieldkit import handoff
    (tmp_path / "fieldkit.local.json").write_text("{}", encoding="utf-8")
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)
    want = handoff.find_local_json()
    code, out, _ = ho("local-json", "--cwd", deep)
    assert code == 0 and Path(out.strip()).resolve() == Path(want).resolve() == (tmp_path / "fieldkit.local.json").resolve()
    (tmp_path / "fieldkit.local.json").write_text("{}", encoding="utf-8")
    code, out, _ = ho("local-json", "--cwd", deep)
    assert code == 0


def test_now_has_the_same_shape(tmp_path):
    from fieldkit import handoff
    code, out, _ = ho("now")
    assert code == 0
    shape = lambda s: re.sub(r"\d", "9", s)
    assert shape(out.strip()) == shape(handoff._now())
    code, out, _ = ho("now-of", 1766500000, 123456)
    import datetime as dt
    assert out.strip() == dt.datetime.fromtimestamp(1766500000, dt.timezone.utc).replace(microsecond=123456).isoformat()
    code, out, _ = ho("now-of", 1766500000)
    assert out.strip() == dt.datetime.fromtimestamp(1766500000, dt.timezone.utc).isoformat()


def test_redact_card_hook_same(tmp_path, monkeypatch):
    from fieldkit import handoff
    card = handoff.HandoffCard.__new__(handoff.HandoffCard) if False else None
    data = {"last_messages": [{"role": "user", "content": "mail a.b@corp.io"}, {"role": "assistant", "content": "key sk-" + "c" * 22}],  # privacy-scan: allow (fake)
            "recent_tool_calls": ["ran /home/dave/x"], "artifacts": {"task.md": "ghp_" + "A" * 30}, "project_name": "p@q.com",  # privacy-scan: allow (fake)
            "session_id": "s-1", "original_goal": "see C:\\Users\\bob\\x"}  # privacy-scan: allow (fake)
    import types
    c = types.SimpleNamespace(**data)
    _py_redact(tmp_path, monkeypatch, "", [], [])
    want = handoff.redact_hook(c)
    code, out, err = ho("redact-card", "--home", tmp_path / "HOMEDIR", "--local", tmp_path / "fieldkit.local.json", stdin=json.dumps(data))
    assert code == 0, err
    got = json.loads(out)
    for k in data:
        assert got[k] == getattr(want, k), k


def test_lmstudio_models_from_a_server_and_the_fallback():
    import http.server
    import threading
    from fieldkit import handoff

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"data": [{"id": "m-one"}, {"nope": 1}, {"id": "m-two"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{srv.server_port}/v1"
    try:
        handoff.LMSTUDIO_URL = url
        want = handoff.lmstudio_models()
        code, out, _ = ho("lmstudio-models", "--url", url)
        assert (code, json.loads(out)) == (0, want) and want == ["m-one", "m-two"]
    finally:
        srv.shutdown()
    handoff.LMSTUDIO_URL = url
    want = handoff.lmstudio_models()
    code, out, _ = ho("lmstudio-models", "--url", url)
    assert (code, json.loads(out)) == (0, want) and want == ["auto-detect-local-server"]


# ---------------------------------------------------------------- roundup

import os  # noqa: E402


def ru(*args, env=None, stdin=None):
    e = dict(os.environ)
    e.update({k: str(v) for k, v in (env or {}).items()})
    r = subprocess.run([str(EXE), "roundup", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin, env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


def _desktop(tmp_path):
    app = tmp_path / "app"
    cfg = tmp_path / "cfg"
    store = app / "claude-code-sessions" / "acct" / "org"
    store.mkdir(parents=True)
    proj = cfg / "projects" / "-srv-demo"
    proj.mkdir(parents=True)
    recs = [
        ("local_aaa", {"sessionId": "local_aaa", "title": "Port the parser", "cliSessionId": "cli-a", "lastActivityAt": 1766500000123, "cwd": "/srv/demo",
                       "prs": [{"url": "https://github.com/x/y/pull/1", "state": "open", "branch": "b1"}, "junk", {"url": None}],
                       "spawnedFrom": {"sessionId": "local_parent"}}),
        ("local_bbb", {"sessionId": "local_bbb", "title": "", "cliSessionId": "cli-b", "lastActivityAt": 1766500009000, "isArchived": True}),
        ("local_ccc", {"title": "no id key", "cliSessionId": "cli-c", "lastActivityAt": 1766400000000}),
        ("local_ddd", {"sessionId": "local_ddd", "title": "host", "cliSessionId": "cli-d", "lastActivityAt": 1766500100000}),
        ("local_eee", {"sessionId": "local_eee", "title": "archived by index", "lastActivityAt": 0}),
        ("local_fff", {"sessionId": "local_fff", "title": "never opened", "cliSessionId": "cli-none", "lastActivityAt": 1766499000000}),
    ]
    for stem, d in recs:
        (store / f"{stem}.json").write_text(json.dumps(d), encoding="utf-8")
    (store / "local_bad.json").write_text("{not json", encoding="utf-8")
    (store / "archived-sessions.idx").write_text(json.dumps({"archived": ["local_eee"]}), encoding="utf-8")
    lines = [
        {"type": "user", "message": {"content": "  port it please  "}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}, {"type": "text", "text": "Done: A and B. LEFT: C and the final check of every file."}]}},
        {"type": "assistant", "isSidechain": True, "message": {"content": [{"type": "text", "text": "x" * 80}]}},
    ]
    (proj / "cli-a.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
    (proj / "cli-d.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "<system>meta</system>"}}) + "\n", encoding="utf-8")
    return app, cfg


def _env(app, cfg, tmp_path, host=""):
    return {"FIELDKIT_CLAUDE_APP_DIRS": str(app), "CLAUDE_CONFIG_DIR": str(cfg), "HOME": str(tmp_path / "nohome"), "USERPROFILE": str(tmp_path / "nohome"),
            "CLAUDE_CODE_HOST_SESSION_ID": host}


@pytest.mark.parametrize("all_,host", [(False, ""), (True, ""), (False, "local_ddd")])
def test_gather_desktop_same_rows(tmp_path, all_, host):
    from fieldkit.lifecycle import desktop, roundup
    app, cfg = _desktop(tmp_path)
    env = _env(app, cfg, tmp_path, host)
    desktop._INDEX.clear()
    want = roundup.gather(include_archived=all_, dirs=[app], env=env, source="claude-code")
    code, out, err = ru("gather-desktop", *(["--all"] if all_ else []), env=env)
    assert code == 0, err
    assert json.loads(out) == json.loads(json.dumps(want))
    assert len(want) >= 2


def test_sitreps_gathers_by_itself(tmp_path):
    from fieldkit.lifecycle import desktop, roundup
    app, cfg = _desktop(tmp_path)
    env = _env(app, cfg, tmp_path)
    desktop._INDEX.clear()
    rows = roundup.gather(dirs=[app], env=env, source="claude-code")
    code, out, err = ru("sitreps", "--source", "claude-code", env=env)
    assert code == 0, err
    drop = lambda t: [x for x in t.splitlines() if not x.startswith("# Roundup of")]
    assert drop(out.split("NEXT:")[0]) == drop(roundup.render(rows) + "\n")
    assert out.splitlines()[-1] == f"NEXT: fieldkit roundup handover   ({len(rows)} sessions read, none woken)"


def test_epoch_same_as_python(tmp_path):
    from fieldkit.lifecycle import roundup
    cases = ["12", "12.5", "-3", "true", "null", "2026-12-20T10:00:00Z", "2026-12-20T10:00:00+02:00", "2026-12-20T10:00:00.250-05:30", "2026-12-20 10:00:00+00:00",
             "2026-12-20", "2026-13-20", "2026-02-30", "junk", "", "\"12\"", "2026-12-20T25:00:00Z", "2026-12-20T10:00:00", "2024-02-29T01:02:03Z"]
    for c in cases:
        v = json.loads(c) if c and c[:1] in '0123456789-"tn' and c not in ("2026-12-20", "2026-13-20", "2026-02-30") and not c.startswith("20") else c
        if c.startswith("20"):
            v = c
        code, out, _ = ru("epoch", c, "--fallback", 7)
        assert code == 0, c
        want = roundup._epoch(v, 7.0)
        assert float(out.strip()) == pytest.approx(want), (c, out, want)


def test_midnight_same_as_python():
    from fieldkit.lifecycle import roundup
    for now in (1766500000.0, 1767225540.5, 1709251199.0, 1711846799.0, 1730000000.0):
        code, out, _ = ru("midnight", now)
        assert code == 0 and float(out.strip()) == roundup._midnight(now), now


def test_out_dir_follows_a_worktree_to_the_main_checkout(tmp_path):
    from fieldkit.core.settings import state_root
    main = tmp_path / "main"
    (main / "fieldkit").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt1").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt1" / "commondir").write_text("../..", encoding="utf-8")
    wt = tmp_path / "wt1"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'wt1'}\n", encoding="utf-8")
    plain = tmp_path / "plain"
    plain.mkdir()
    for root in (main, wt, plain):
        code, out, _ = ru("out-dir", "--root", root)
        want = state_root(root) / "state" / "roundup"
        assert code == 0 and Path(out.strip()).resolve() == want.resolve(), root


def test_up_chain_targets_same_set(tmp_path):
    from fieldkit.lifecycle import nested, roundup
    d = tmp_path / "recs"
    d.mkdir()
    for n, r in {"local_s1": {"sessionId": "local_s1", "cliSessionId": "cli-1", "spawnedFrom": {"sessionId": "local_boss"}},
                 "local_s2": {"sessionId": "local_s2", "cliSessionId": "cli-2", "spawnedFrom": "no"},
                 "local_s3": {"sessionId": "local_s3", "spawnedFrom": {"sessionId": ""}}, "local_s4": {"cliSessionId": "x"}}.items():
        (d / f"{n}.json").write_text(json.dumps(r), encoding="utf-8")
    recs = nested.load_records(str(d / "local_*.json"))
    for sender, zero in (("cli-1", "zero-sess"), ("local_s1", ""), ("local_s2", None), ("", "z"), ("nobody", "")):
        want = roundup.up_chain_targets(sender, recs, zero if zero is not None else "")
        args = ["up-chain", sender or "''"] if sender else ["up-chain"]
        code, out, _ = ru(*args, "--records", d, *(["--zero-session", zero] if zero else []))
        assert code == 0 and set(json.loads(out)) == want, (sender, zero)
