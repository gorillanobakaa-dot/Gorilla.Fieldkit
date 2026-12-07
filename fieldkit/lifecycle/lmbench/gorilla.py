import gzip
import json
import os
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fieldkit import proc as fkproc

ALIAS = "qwen4-l15-isolated"


def run(prompt, identifier, cancel, context, binary, work, http, reasoning_off=True, max_tokens=160,
        host="http://127.0.0.1:1234"):
    workspace = work / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    config = work / "config" / "gorilla-opencode"
    config.mkdir(parents=True, exist_ok=True)
    model = {
        "id": ALIAS, "object": "model", "owned_by": "local",
        "max_context_length": context, "context_length": context,
        "loaded_context_length": context,
    }
    traces = []
    model_stats = []
    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, status, body):
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path == "/v1/models":
                self.send_json(200, {"object": "list", "data": [model]})
            else:
                self.send_json(404, {"error": {"message": "Only the local model is available"}})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                self.send_json(404, {"error": {"message": "Only local chat is available"}})
                return
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 1024**2:
                self.send_json(413, {"error": {"message": "Request is too large"}})
                return
            raw = self.rfile.read(length)
            if self.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            body = json.loads(raw)
            messages = body.get("messages", [])
            def content(item):
                value = item.get("content")
                if isinstance(value, str):
                    return value
                if isinstance(value, list) and all(part.get("type") == "text" for part in value):
                    return "".join(part.get("text", "") for part in value)
                return None
            user = [content(item) for item in messages if item.get("role") == "user"]
            system = [content(item) for item in messages if item.get("role") in ("system", "developer")]
            traces.append({"model": body.get("model"), "tools_received": len(body.get("tools") or []),
                           "system_chars": sum(len(str(item)) for item in system),
                           "user_matches": user == [prompt], "messages": len(messages)})
            if (body.get("model") != ALIAS or user != [prompt] or None in system or
                    len(user) + len(system) != len(messages)):
                self.send_json(400, {"error": {"message": "Unexpected model or messages in benchmark"}})
                return
            payload = {"model": identifier, "input": prompt, "temperature": 0,
                       "max_output_tokens": max_tokens, "store": False, "stream": True}
            if reasoning_off:
                payload["reasoning"] = "off"
            if system:
                payload["system_prompt"] = "\n\n".join(system)
            req = urllib.request.Request(host + "/api/v1/chat",
                                         data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                with http.open(req, timeout=215) as response:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    def emit(delta, reason=None, usage=None):
                        packet = {"id": "chatcmpl-qwen4-local", "object": "chat.completion.chunk",
                                  "created": int(time.time()), "model": ALIAS,
                                  "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                        if usage is not None:
                            packet["usage"] = usage
                        self.wfile.write(("data: " + json.dumps(packet) + "\n\n").encode())
                        self.wfile.flush()
                    emit({"role": "assistant"})
                    for line in response:
                        if cancel.is_set():
                            return
                        if not line.startswith(b"data:"):
                            continue
                        raw = line[5:].strip()
                        if raw == b"[DONE]":
                            break
                        event = json.loads(raw)
                        kind = event.get("type")
                        if kind == "message.delta":
                            emit({"content": event["content"]})
                        elif kind == "chat.end":
                            stats = event["result"]["stats"]
                            model_stats.append(stats)
                            inp = stats.get("input_tokens", 0)
                            out = stats.get("total_output_tokens", 0)
                            emit({}, "stop", {"prompt_tokens": inp, "completion_tokens": out,
                                               "total_tokens": inp + out})
                        elif kind == "error":
                            traces.append({"server_error": True})
                    self.wfile.write(b"data: [DONE]\n\n")
            except Exception as error:
                traces.append({"relay_error": type(error).__name__})
                if isinstance(error, urllib.error.HTTPError):
                    self.send_json(error.code, {"error": {"message": "Local inference refused"}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Relay)
    port = server.server_port
    endpoint = {"name": "isolated-benchmark", "baseURL": f"http://127.0.0.1:{port}/v1"}
    agents = {key: {"model": "local." + ALIAS, "maxTokens": max_tokens} for key in
              ("coder", "title", "summarizer", "task", "subcoder", "plan")}
    (config / "config.json").write_text(json.dumps({
        "localEndpoints": [endpoint],
        "preferredLocalModels": ["local." + ALIAS],
        "agents": agents,
        "autoCompact": False,
    }), encoding="utf-8")
    loadout = (
        "bash edit write view find patch fetch websearch diagnostics agent research dossier sparse review "
        "tool_search bio_lookup patch_port peers usage files windows binary_inspect archive"
    )
    (config / "loadout.json").write_text(json.dumps({
        **{"tool." + key: False for key in loadout.split()},
        "prompt.env": False, "prompt.lsp": False,
    }), encoding="utf-8")
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP")
           if key in os.environ}
    env.update({key: str(work / folder) for key, folder in (
        ("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"),
        ("XDG_CACHE_HOME", "cache"), ("XDG_STATE_HOME", "state"),
        ("APPDATA", "appdata"), ("LOCALAPPDATA", "localappdata"),
        ("HOME", "home"), ("USERPROFILE", "home")
    )})
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        env[key] = env[key.lower()] = "http://127.0.0.1:9"
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    env["GORILLA_OPENCODE_HEADLESS_TIMEOUT"] = "215s"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    start = time.perf_counter()
    try:
        proc = fkproc.Popen([str(binary), "-c", str(workspace), "-q", "-f", "json", "-p", prompt],
                                cwd=workspace, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            while proc.poll() is None:
                if cancel.wait(.10) or time.perf_counter() - start > 230:
                    break
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        return {"exit": proc.returncode, "seconds": round(time.perf_counter() - start, 3),
                "requests": traces, "stats": model_stats}
    finally:
        server.shutdown()
        server.server_close()
