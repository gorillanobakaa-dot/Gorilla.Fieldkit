"""The thin hook client: `pythonw -S client.py fieldkit.autopilot.toolrouter --hook`. Runs with -S and imports only
built-ins until it needs more, because a start of Python is most of what it costs.

Fail closed: whatever goes wrong with the server, the hook runs here, the way it always did."""
import _socket
import marshal
import os
import sys

HOOKS = ("fieldkit.autopilot.toolrouter", "fieldkit.autopilot.room")
PORT = 47613
CONNECT_S = 0.4        # the handshake: a server still re-importing after the last call answers within this
REPLY_S = 4.0          # the router hook has 15 s and the room hook 10 s: the cold path still fits after this


def home():
    return os.environ.get("FIELDKIT_HOOKD_DIR") or os.path.join(os.path.expanduser("~"), ".fieldkit", "hookd")


def port():
    return int(os.environ.get("FIELDKIT_HOOKD_PORT") or PORT)


def mac(key, data):
    """HMAC-SHA256 on the built-in hash (importing hmac costs more than the whole exchange)."""
    try:
        from _sha2 import sha256
    except ImportError:
        from hashlib import sha256
    k = key.ljust(64, b"\0")
    inner = sha256(bytes(b ^ 0x36 for b in k) + data).digest()
    return sha256(bytes(b ^ 0x5C for b in k) + inner).digest()


def read(sock, n):
    out = b""
    while len(out) < n:
        part = sock.recv(n - len(out))
        if not part:
            raise OSError("closed")
        out += part
    return out


def warm(module, data):
    """-> (exit code, stdout, stderr) from the server, or None. Nothing about this call is sent before the other end
    proves it holds the key file of this user."""
    sock = None
    try:
        with open(os.path.join(home(), "key"), "rb") as f:
            key = f.read()
        if len(key) != 32:
            return None
        sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        sock.settimeout(CONNECT_S)
        sock.connect(("127.0.0.1", port()))
        mine = os.urandom(16)
        sock.sendall(mine)
        theirs, proof = read(sock, 16), read(sock, 32)
        if proof != mac(key, b"server" + mine + theirs):
            return None
        body = marshal.dumps((module, data, os.getcwd(), dict(os.environ), os.getpid(), os.getppid()))
        sock.settimeout(REPLY_S)
        sock.sendall(len(body).to_bytes(4, "big") + mac(key, b"client" + mine + theirs + body) + body)
        size = int.from_bytes(read(sock, 4), "big")
        proof, reply = read(sock, 32), read(sock, size)
        if proof != mac(key, b"reply" + mine + theirs + reply):
            return None
        code, out, err = marshal.loads(reply)
        return code, out, err
    except Exception:
        return None
    finally:
        if sock is not None:
            sock.close()


def emit(stream, text):
    if text and stream is not None:
        stream.buffer.write(text.encode(stream.encoding or "utf-8", "replace"))
        stream.flush()


def cold(module, data):
    """The hook as `python -m MODULE --hook` runs it, in this process, from the copy this file belongs to."""
    import io
    import runpy
    import site
    package_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path[0] = package_parent
    site.main()
    old = sys.stdin
    sys.stdin = io.TextIOWrapper(io.BytesIO(data), encoding=old.encoding if old else "utf-8",
                                 errors=old.errors if old else "strict")
    sys.argv = [module, "--hook"]
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
        return 0
    except SystemExit as e:
        return e.code
    finally:
        if not os.environ.get("FIELDKIT_HOOKD_NOSPAWN"):
            start_server(package_parent)


def start_server(package_parent):
    """Best effort, detached: a second server cannot take the port and exits."""
    try:
        import subprocess

        from fieldkit import proc as fkproc
        flags = {"creationflags": 0x00000200 | 0x08000000} if os.name == "nt" else {"start_new_session": True}
        fkproc.Popen([sys.executable, "-m", "fieldkit.hookd.server"], cwd=package_parent, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
    except Exception:
        pass


def main(argv):
    if len(argv) != 2 or argv[0] not in HOOKS or argv[1] != "--hook":
        if sys.stderr:
            sys.stderr.write("usage: client.py " + "|".join(HOOKS) + " --hook\n")
        return 2
    data = sys.stdin.buffer.read() if sys.stdin else b""
    reply = warm(argv[0], data)
    if os.environ.get("FIELDKIT_HOOKD_TRACE"):
        emit(sys.stderr, "hookd: " + ("cold" if reply is None else "warm") + "\n")
    if reply is None:
        return cold(argv[0], data)
    emit(sys.stdout, reply[1])
    emit(sys.stderr, reply[2])
    return reply[0]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
