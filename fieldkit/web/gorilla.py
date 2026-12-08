"""Bridge to the native Gorilla.Web program (`gorilla-web`) over CLI `--json` and `agent --stdio` JSONL."""
import json
import os
import queue
import shutil
import subprocess
import threading
from pathlib import Path

from .. import proc as fkproc


class GorillaWebError(RuntimeError):
    """Structured failure returned by Gorilla.Web or raised when the binary is absent/broken."""

    def __init__(self, status, detail, retryable=False, retry_after=None):
        super().__init__(f"{status}: {detail}" if detail else status)
        self.status = status
        self.detail = detail
        self.retryable = bool(retryable)
        self.retry_after = retry_after


def installed():
    """Return the path to the installed `gorilla-web` binary, or None."""
    local = os.environ.get("LOCALAPPDATA")
    usual = (
        Path(local) / "Programs" / "Gorilla.Web" / "gorilla-web.exe"
        if local
        else Path.home() / ".local/bin/gorilla-web"
    )
    return shutil.which("gorilla-web") or (str(usual) if usual.is_file() else None)


def _require_program(program):
    exe = program or installed()
    if not exe:
        raise GorillaWebError("NOT_INSTALLED", "gorilla-web is not installed on this computer")
    return exe


def render_blocks(blocks):
    """Render Gorilla.Web block objects into plain text."""
    parts = []
    for b in blocks or ():
        text = str(b.get("text", ""))
        if b.get("kind") == "code":
            lang = str(b.get("lang", ""))
            parts.append(f"```{lang}\n{text}\n```")
        elif text:
            parts.append(text)
    return "\n\n".join(parts)


def _parse_response(raw_text):
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    if not lines:
        raise GorillaWebError("NETWORK_ERROR", "gorilla-web produced no output")
    try:
        said = json.loads(lines[-1])
    except ValueError as e:
        raise GorillaWebError("NETWORK_ERROR", f"invalid JSON from gorilla-web: {e}") from None
    if not isinstance(said, dict):
        raise GorillaWebError("NETWORK_ERROR", "unexpected JSON payload from gorilla-web")
    status = str(said.get("status") or "NETWORK_ERROR")
    if status not in ("OK", "PARTIAL"):
        raise GorillaWebError(
            status,
            str(said.get("detail") or status),
            retryable=said.get("retryable", False),
            retry_after=said.get("retry_after"),
        )
    return said


def _normalize_doc(said):
    blocks = list(said.get("blocks") or [])
    url = str(said.get("url") or "")
    return {
        "ok": True,
        "via": "gorilla-web",
        "status": str(said.get("status") or "OK"),
        "url": url,
        "final_url": url,
        "title": str(said.get("title") or ""),
        "retrieved_at": str(said.get("retrieved_at") or ""),
        "notes": list(said.get("notes") or []),
        "tokens_estimate": said.get("tokens_estimate"),
        "tokenizer": str(said.get("tokenizer") or ""),
        "blocks": blocks,
        "text": render_blocks(blocks),
        "next": said.get("next"),
    }


def _normalize_download(said):
    return {
        "ok": True,
        "via": "gorilla-web",
        "status": str(said.get("status") or "OK"),
        "url": str(said.get("url") or ""),
        "file": str(said.get("file") or ""),
        "bytes": int(said.get("bytes") or 0),
        "content_type": str(said.get("content_type") or ""),
        "sha256": str(said.get("sha256") or ""),
    }


def run_cli(args, timeout=30, program=None, run=fkproc.run):
    """Run `gorilla-web` with `--json` and return the parsed response dict."""
    exe = _require_program(program)
    try:
        r = run(
            [exe, *args, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout + 15,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GorillaWebError("TIMEOUT" if isinstance(e, subprocess.TimeoutExpired) else "NETWORK_ERROR", str(e)) from None
    return _parse_response(r.stdout)


def fetch(url, max_tokens=2000, js="auto", third_party=False, links=False, allow_private=False,
          timeout=30, max_bytes=None, program=None, run=fkproc.run):
    """Fetch and extract a page via `gorilla-web fetch --json`."""
    args = ["fetch", str(url), "--max-tokens", str(int(max_tokens)), "--js", str(js), "--timeout", str(max(1, int(timeout)))]
    if third_party:
        args.append("--third-party")
    if links:
        args.append("--links")
    if allow_private:
        args.append("--allow-private")
    if max_bytes is not None:
        args.extend(["--max-bytes", str(int(max_bytes))])
    return _normalize_doc(run_cli(args, timeout=timeout, program=program, run=run))


def more(cursor, max_tokens=2000, program=None, run=fkproc.run):
    """Fetch the next slice of a saved document via `gorilla-web more --json`."""
    args = ["more", str(cursor), "--max-tokens", str(int(max_tokens))]
    return _normalize_doc(run_cli(args, timeout=30, program=program, run=run))


def download(url, output, max_bytes=None, timeout=600, allow_private=False, program=None, run=fkproc.run):
    """Download a file via `gorilla-web download --json`."""
    args = ["download", str(url), "--output", str(output), "--timeout", str(max(1, int(timeout)))]
    if max_bytes is not None:
        args.extend(["--max-bytes", str(int(max_bytes))])
    if allow_private:
        args.append("--allow-private")
    return _normalize_download(run_cli(args, timeout=timeout, program=program, run=run))


class StdioClient:
    """Persistent `gorilla-web agent --stdio` JSONL client with bounded per-request timeouts."""

    def __init__(self, program=None, timeout=30.0, popen=subprocess.Popen):
        self.program = _require_program(program)
        self.timeout = float(timeout)
        self._proc = popen(
            [self.program, "agent", "--stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._next_id = 0
        self._lines = queue.Queue()
        self._reader = threading.Thread(target=self._pump_stdout, daemon=True)
        self._reader.start()

    def _pump_stdout(self):
        try:
            for line in self._proc.stdout:
                stripped = line.strip()
                if stripped:
                    self._lines.put(stripped)
        finally:
            self._lines.put(None)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def close(self):
        proc = self._proc
        if proc is None:
            return
        self._proc = None
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    pass

    def request(self, op, timeout=None, **params):
        if self._proc is None or self._proc.poll() is not None:
            raise GorillaWebError("NETWORK_ERROR", "gorilla-web stdio process is not running")
        self._next_id += 1
        req_id = self._next_id
        payload = {"id": req_id, "op": op}
        for k, v in params.items():
            if v is not None:
                payload[k] = v
        line = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        try:
            self._proc.stdin.write(line + "\n")
            self._proc.stdin.flush()
        except OSError as e:
            raise GorillaWebError("NETWORK_ERROR", f"cannot write to gorilla-web stdio: {e}") from None
        wait = self.timeout if timeout is None else float(timeout)
        try:
            raw = self._lines.get(timeout=wait + 5.0)
        except queue.Empty:
            raise GorillaWebError("TIMEOUT", f"gorilla-web stdio timed out after {wait}s") from None
        if raw is None:
            raise GorillaWebError("NETWORK_ERROR", "gorilla-web stdio closed stdout")
        return _parse_response(raw)

    def ping(self):
        return self.request("ping")

    def fetch(self, url, max_output_tokens=2000, javascript="auto", third_party=False, links=False,
              allow_private=False, timeout_ms=None, max_bytes=None):
        return _normalize_doc(self.request(
            "fetch",
            timeout=(timeout_ms / 1000.0) if timeout_ms else self.timeout,
            url=str(url),
            max_output_tokens=int(max_output_tokens),
            javascript=javascript,
            third_party=third_party,
            links=links,
            allow_private=allow_private,
            timeout_ms=timeout_ms,
            max_bytes=max_bytes,
        ))

    def search(self, query, provider=None, limit=8, max_output_tokens=2000, timeout_ms=None):
        return _normalize_doc(self.request(
            "search",
            timeout=(timeout_ms / 1000.0) if timeout_ms else self.timeout,
            query=str(query),
            provider=provider,
            limit=int(limit),
            max_output_tokens=int(max_output_tokens),
            timeout_ms=timeout_ms,
        ))

    def more(self, cursor, max_output_tokens=2000):
        return _normalize_doc(self.request(
            "more",
            cursor=str(cursor),
            max_output_tokens=int(max_output_tokens),
        ))

    def download(self, url, output, max_bytes=None, timeout_ms=None, allow_private=False):
        return _normalize_download(self.request(
            "download",
            timeout=(timeout_ms / 1000.0) if timeout_ms else 600.0,
            url=str(url),
            output=str(output),
            max_bytes=max_bytes,
            timeout_ms=timeout_ms,
            allow_private=allow_private,
        ))
