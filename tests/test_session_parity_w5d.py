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
