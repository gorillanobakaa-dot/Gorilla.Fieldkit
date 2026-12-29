"""End-to-end check for `fieldkit web` (`browsers`, `fetch`, `more`, `download`, `search`) on CI runners."""
from __future__ import annotations
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


SHIM_PY = """import json, pathlib, sys
args = sys.argv[1:]
verb = args[0] if args else ""
if verb == "fetch":
    print(json.dumps({
        "status": "PARTIAL",
        "url": args[1],
        "title": "E2E Page",
        "retrieved_at": "2026-12-08T00:00:00Z",
        "tokens_estimate": 42,
        "tokenizer": "estimate-v1",
        "blocks": [{"kind": "text", "text": "Hello from Gorilla.Web E2E."}],
        "next": "deadbeefdeadbeef:1.0",
    }))
elif verb == "more":
    print(json.dumps({
        "status": "OK",
        "url": "https://example.invalid/page",
        "title": "E2E Page",
        "retrieved_at": "2026-12-08T00:00:00Z",
        "tokens_estimate": 24,
        "tokenizer": "estimate-v1",
        "blocks": [{"kind": "text", "text": "Second slice."}],
        "next": None,
    }))
elif verb == "download":
    out = pathlib.Path(args[args.index("--output") + 1])
    out.write_bytes(b"e2e-bytes")
    print(json.dumps({
        "status": "OK",
        "url": args[1],
        "file": str(out),
        "bytes": 9,
        "content_type": "application/octet-stream",
        "sha256": "0" * 64,
    }))
elif verb == "search":
    print(json.dumps({
        "status": "OK",
        "url": "search:duckduckgo",
        "blocks": [{"kind": "link", "text": "1. Example [example.org]\\nhttps://example.org/\\nSnippet."}],
    }))
else:
    print(json.dumps({"status": "INVALID_REQUEST", "detail": "bad verb", "retryable": False}))
    sys.exit(1)
"""


def _run(cmd, env):
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    if r.returncode != 0:
        raise AssertionError(f"{cmd} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return json.loads(r.stdout)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="fk-web-e2e-"))
    try:
        shim_py = tmp / "gw_shim.py"
        shim_py.write_text(SHIM_PY, encoding="utf-8")
        if os.name == "nt":
            launcher = tmp / "gorilla-web.cmd"
            launcher.write_text(f'@echo off\r\n"{sys.executable}" "{shim_py}" %*\r\n', encoding="utf-8")
        else:
            launcher = tmp / "gorilla-web"
            launcher.write_text(f'#!/usr/bin/env sh\nexec "{sys.executable}" "{shim_py}" "$@"\n', encoding="utf-8")
            launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)

        env = dict(os.environ)
        env["PATH"] = str(tmp) + os.pathsep + env.get("PATH", "")

        b = subprocess.run([sys.executable, "-m", "fieldkit", "web", "browsers", "--json"], env=env, capture_output=True, text=True, timeout=30)
        assert b.returncode in (0, 3), b.stderr
        assert "browsers" in json.loads(b.stdout)

        f = _run([sys.executable, "-m", "fieldkit", "web", "fetch", "https://example.invalid/page", "--browser", "gorilla-web", "--json"], env)
        assert f["via"] == "gorilla-web" and f["next"] == "deadbeefdeadbeef:1.0"

        m = _run([sys.executable, "-m", "fieldkit", "web", "more", "deadbeefdeadbeef:1.0", "--json"], env)
        assert m["status"] == "OK" and "Second slice." in m["text"]

        dst = tmp / "out.bin"
        d = _run([sys.executable, "-m", "fieldkit", "web", "download", "https://example.invalid/f.bin", "--output", str(dst), "--json"], env)
        assert d["bytes"] == 9 and dst.read_bytes() == b"e2e-bytes"

        s = _run([sys.executable, "-m", "fieldkit", "web", "search", "example query", "--json"], env)
        assert s["via"] == "gorilla-web" and s["results"][0]["url"] == "https://example.org/"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("OK e2e-web")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
