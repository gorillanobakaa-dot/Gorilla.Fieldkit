"""The resident hook server: one call at a time, on 127.0.0.1, only for a client that holds this user's key.

Between calls every Fieldkit module is dropped and imported again, so a hook never sees what an earlier call left in a
module, and code changed on disk is picked up. The standard library, yaml and psutil stay loaded: that is the saving."""
import contextlib
import importlib
import io
import marshal
import os
import socket
import sys

from fieldkit.hookd import client as C

IDLE_S = 7200
KEEP = ("fieldkit", "fieldkit.proc", "fieldkit.core", "fieldkit.core.nowindow", "fieldkit.hookd", "fieldkit.hookd.client")
SETTLED = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")     # and FIELDKIT_*: read when a module is imported


def settled(env):
    return sorted((k, v) for k, v in env.items() if k in SETTLED or k.startswith("FIELDKIT_"))


def key():
    path = os.path.join(C.home(), "key")
    try:
        with open(path, "rb") as f:
            k = f.read()
        if len(k) == 32:
            return k
        os.remove(path)
    except FileNotFoundError:
        pass
    os.makedirs(C.home(), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    k = os.urandom(32)
    os.write(fd, k)
    os.close(fd)
    return k


def drop():
    """Forget the Fieldkit modules (and the names their parents hold). -> the names, to import again."""
    names = [n for n in sys.modules if (n == "fieldkit" or n.startswith("fieldkit.")) and n not in KEEP
             and n != __name__]
    for name in names:
        sys.modules.pop(name, None)
        parent, _, child = name.rpartition(".")
        if parent in sys.modules:
            sys.modules[parent].__dict__.pop(child, None)
    return names


def preload(names):
    for name in names:
        with contextlib.suppress(Exception):
            importlib.import_module(name)


def run(module, data, cwd, env, pid, ppid):
    """The hook as its own process would run it: the caller's environment, folder, stdin and process ids (the session a
    process belongs to is found from them). -> (code, stdout, stderr); raises on any failure."""
    if module not in C.HOOKS:
        raise ValueError("not a hook")
    out, err = io.StringIO(), io.StringIO()
    before_env, before_cwd, real = dict(os.environ), os.getcwd(), (os.getpid, os.getppid, sys.stdin)
    try:
        os.environ.clear()
        os.environ.update(env)
        os.chdir(cwd)
        os.getpid, os.getppid = lambda: pid, lambda: ppid
        encoding = env.get("PYTHONIOENCODING", "").split(":")[0] or ("utf-8" if env.get("PYTHONUTF8") == "1" else "locale")
        stdin = io.TextIOWrapper(io.BytesIO(data), encoding=encoding)
        sys.stdin = stdin
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = importlib.import_module(module).hook(stdin)
        return code or 0, out.getvalue(), err.getvalue()
    finally:
        os.getpid, os.getppid, sys.stdin = real
        os.environ.clear()
        os.environ.update(before_env)
        os.chdir(before_cwd)                      # never hold a folder: a worktree must stay removable


def serve_one(conn, secret, warmed):
    """One call. -> the settings the modules are now imported under."""
    conn.settimeout(2.0)
    theirs = C.read(conn, 16)
    mine = os.urandom(16)
    conn.sendall(mine + C.mac(secret, b"server" + theirs + mine))
    size = int.from_bytes(C.read(conn, 4), "big")
    if size > 32 * 1024 * 1024:
        return warmed
    proof, body = C.read(conn, 32), C.read(conn, size)
    if proof != C.mac(secret, b"client" + theirs + mine + body):
        return warmed                             # only an authenticated body is ever unmarshalled
    module, data, cwd, env, pid, ppid = marshal.loads(body)
    if settled(env) != warmed:
        drop()                                    # imported under other settings: import again under these
        warmed = settled(env)
    reply = marshal.dumps(run(module, data, cwd, env, pid, ppid))
    conn.sendall(len(reply).to_bytes(4, "big") + C.mac(secret, b"reply" + theirs + mine + reply) + reply)
    return warmed


def main():
    sock = socket.socket()
    if os.name == "nt":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", C.port()))
    except OSError:
        return 0                                  # another server (or a stranger) has the port
    sock.listen(16)
    sock.settimeout(IDLE_S)
    from fieldkit.core import nowindow
    nowindow.prepare()
    secret, home = key(), os.getcwd()
    warmed = settled(os.environ)
    preload(C.HOOKS)
    while True:
        try:
            conn, _ = sock.accept()
        except socket.timeout:
            return 0
        with conn:
            try:
                warmed = serve_one(conn, secret, warmed)
            except Exception:
                pass                              # the closed connection sends the client down the cold path
        names = drop()
        os.chdir(home)
        preload(names or C.HOOKS)


if __name__ == "__main__":
    sys.exit(main())
