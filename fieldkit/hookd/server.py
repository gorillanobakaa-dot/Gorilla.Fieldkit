"""The resident hook server: one call at a time, on 127.0.0.1, only for a client that holds this user's key.

Between calls every Fieldkit module is dropped and imported again, so a hook never sees what an earlier call left in a
module, and code changed on disk is picked up. The standard library, yaml and psutil stay loaded: that is the saving."""
import contextlib
import importlib.machinery
import importlib.util
import io
import marshal
import os
import json
import socket
import sys
import time

from fieldkit.hookd import client as C

IDLE_S = 600           # G19.521: was 7200 (2 h resident after the last hook); a cold start costs about 120 ms
PROTO = 2            # the set of hooks this server answers (hookd.switch retires an older one)
KEEP = ("fieldkit", "fieldkit.proc", "fieldkit.core", "fieldkit.core.nowindow", "fieldkit.core.filecache", "fieldkit.hookd", "fieldkit.hookd.client")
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


CEILING_MB = 80      # = fieldkit/hog/budget.yaml, item hookd (owner yes inbox 735: it needs 51-59 MB) (tests/test_hookd.py keeps the two equal)


def resident_mb():
    """This process's resident memory in MB, or 0 when it cannot be read."""
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1048576
    except Exception:
        return 0.0


# never imported twice. ctypes: each import builds its types again and the old ones are never freed. yaml: its compiled half
# (yaml._yaml) stays loaded and holds the classes of the first import, so a second import of the Python half reads nothing
# (2026-12-24: from the second call on the list of covered repositories was empty, and a hand-typed push passed).
STAY = ("ctypes", "yaml")


def drop_strangers(baseline):
    """Forget the pure-Python modules a hook pulled in on its own (ast, inspect, email ...): they are not
    needed for the next call and hold the most memory. Modules loaded at start (baseline) stay, and so does STAY:
    dropping ctypes cost 0.3 MB that never came back on EVERY call, so the server passed its budget after four calls
    (2026-12-23, measured: 42 MB after the first call, 68 MB after 40; with ctypes kept 48 MB after 55)."""
    import gc
    for name in [n for n in sys.modules if n not in baseline and not n.startswith("fieldkit") and n.split(".")[0] not in STAY]:
        mod = sys.modules.get(name)
        if str(getattr(mod, "__file__", "") or "").endswith(".py"):
            sys.modules.pop(name, None)
    gc.collect()


class KeptCode(importlib.machinery.SourceFileLoader):
    """Finds and runs a Fieldkit module again without looking for it and reading it again: a call imported 40 modules
    for the thousandth time, a third of its cost (2026-12-24). Only the compiled code is kept, never the module; a file
    whose time or size changed, or that is gone, takes the normal way."""
    seen = {}                                     # name -> (file, (time, size), is a package, code)

    @staticmethod
    def stamp(path):
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size

    @classmethod
    def find_spec(cls, name, path=None, target=None):
        if not name.startswith("fieldkit."):
            return None
        kept = cls.seen.get(name)
        with contextlib.suppress(OSError):
            if kept and cls.stamp(kept[0]) == kept[1]:
                return importlib.util.spec_from_file_location(
                    name, kept[0], loader=cls(name, kept[0]),
                    submodule_search_locations=[os.path.dirname(kept[0])] if kept[2] else None)
        cls.seen.pop(name, None)
        spec = importlib.machinery.PathFinder.find_spec(name, path, target)
        if spec and type(spec.loader) is importlib.machinery.SourceFileLoader:
            spec.loader = cls(name, spec.origin)
        return spec

    def get_code(self, name):
        kept = self.seen.get(name)
        if kept:
            return kept[3]
        stamp = self.stamp(self.path)             # before the read: a file changed in between is read again next time
        code = super().get_code(name)
        self.seen[name] = (self.path, stamp, self.is_package(name), code)
        return code


def preload(names):
    for name in names:
        with contextlib.suppress(Exception):
            importlib.import_module(name)


def tidy(baseline, modules):
    """After a call: forget what it loaded, then import what the server had at its start, for the next call.
    Only that: until 2026-12-24 every Fieldkit module any hook had ever loaded was imported again after every call, so
    after one prompt hook each call cost 100 ms more and the server passed its 50 MB (72 calls: 9.6 s, now 4.0 s)."""
    drop()
    drop_strangers(baseline)
    preload(modules)


# how the server calls each hook that is not `module.hook(stdin)`: (module, call)
CALLS = {"fieldkit.tokens.trim": ("fieldkit.tokens.trim", lambda m, stdin, out: m.hook_main()),
         "fieldkit.tokens.rotate --stop-hook": ("fieldkit.tokens.rotate", lambda m, stdin, out: m.stop_hook(stdin)),
         "fieldkit capture hook --agent claude": ("fieldkit.capture.admit", lambda m, stdin, out: m.hook(stdin))}


def target(key):
    """-> (module name, call)."""
    return CALLS.get(key) or (key, lambda m, stdin, out: m.hook(stdin))


def run(module, data, cwd, env, pid, ppid):
    """The hook as its own process would run it: the caller's environment, folder, stdin and process ids (the session a
    process belongs to is found from them). -> (code, stdout, stderr); raises on any failure."""
    if module not in C.HOOKS:
        raise ValueError("not a hook")
    raw_out, raw_err = io.BytesIO(), io.BytesIO()
    out = io.TextIOWrapper(raw_out, encoding="utf-8", errors="replace", newline="\n", write_through=True)
    err = io.TextIOWrapper(raw_err, encoding="utf-8", errors="replace", newline="\n", write_through=True)
    before_env, before_cwd, real = dict(os.environ), os.getcwd(), (os.getpid, os.getppid, sys.stdin)
    try:
        os.environ.clear()
        os.environ.update(env)
        os.environ["FIELDKIT_HOOKD_SERVING"] = "1"
        os.chdir(cwd)
        os.getpid, os.getppid = lambda: pid, lambda: ppid
        encoding = env.get("PYTHONIOENCODING", "").split(":")[0] or ("utf-8" if env.get("PYTHONUTF8") == "1" else "locale")
        stdin = io.TextIOWrapper(io.BytesIO(data), encoding=encoding)
        sys.stdin = stdin
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            name, call = target(module)
            try:
                code = call(importlib.import_module(name), stdin, out)
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else int(e.code is not None)
        return code or 0, raw_out.getvalue().decode("utf-8", "replace"), raw_err.getvalue().decode("utf-8", "replace")
    finally:
        os.getpid, os.getppid, sys.stdin = real
        os.environ.clear()
        os.environ.update(before_env)
        os.chdir(before_cwd)                      # never hold a folder: a worktree must stay removable


LAST = {}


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
    LAST["module"] = module
    if settled(env) != warmed:
        drop()                                    # imported under other settings: import again under these
        warmed = settled(env)
    reply = marshal.dumps(run(module, data, cwd, env, pid, ppid))
    conn.sendall(len(reply).to_bytes(4, "big") + C.mac(secret, b"reply" + theirs + mine + reply) + reply)
    return warmed


STATS_EVERY_S = 30
SLOW_CALL_S = 0.1                                 # F3.4: a call the server answers in under 100 ms
LIVES = 8                                         # past servers the figures remember: [calls answered, why it ended]


def stats_path():
    return os.path.join(C.home(), "stats.json")


class Stats:
    """CPU the server itself spends (hookd.status shows it, so a regression is visible: 2,743 s in 11 h was found by hand)."""

    def __init__(self, now=time.time, past=()):
        self.started, self.calls, self.cpu, self.by, self.wrote, self.now = now(), 0, 0.0, {}, 0.0, now
        self.wall_max, self.slow = 0.0, 0
        self.past, self.ended = list(past)[-LIVES:], ""

    def end(self, why, path=None):
        """The server ends itself: the reason is written at once, so the next server and `hookd status` can see a
        server that ends after every call (2026-12-23: 61 MB after the first call against a 50 MB budget, one call per
        server for days, and the figures said GO)."""
        self.ended = str(why)
        return self.write(force=True, path=path)

    def add(self, module, cpu_s, wall_s=None, grew_mb=0.0):
        self.calls += 1
        self.cpu += cpu_s
        if wall_s is not None:                    # F3.4: how long a call took the server, and how many passed the 100 ms line
            self.wall_max = max(self.wall_max, wall_s)
            self.slow += wall_s > SLOW_CALL_S
        row = self.by.setdefault(module or "?", [0, 0.0, 0.0])
        row[0] += 1
        row[1] += cpu_s
        row[2] += grew_mb                         # memory that stayed after the call: names the hook that ends the server

    def write(self, force=False, path=None):
        t = self.now()
        if not force and t - self.wrote < STATS_EVERY_S:
            return False
        self.wrote = t
        data = {"proto": PROTO, "pid": os.getpid(), "started": self.started, "updated": t, "calls": self.calls,
                "cpu_s": round(self.cpu, 3), "process_cpu_s": round(time.process_time(), 3),
                "wall_max_s": round(self.wall_max, 3), "slow_calls": self.slow,
                "ended": self.ended, "past": self.past,
                "by_module": {m: {"calls": c, "cpu_s": round(s, 3), "grew_mb": round(g, 1)} for m, (c, s, g) in self.by.items()}}
        path = path or stats_path()
        try:
            tmp = path + f".{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except OSError:
            return False
        return True


def past_lives(path=None):
    """What the servers before this one left, newest last: [[calls answered, why it ended], ...]. Never raises."""
    try:
        with open(path or stats_path(), encoding="utf-8") as f:
            d = json.load(f)
        return (list(d.get("past") or []) + [[int(d.get("calls") or 0), str(d.get("ended") or "")]])[-LIVES:]
    except (OSError, ValueError, TypeError):
        return []


def mtimes():
    out = []
    for path in (__file__, C.__file__):
        with contextlib.suppress(OSError):
            out.append(os.stat(path).st_mtime_ns)
    return out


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
    sys.meta_path.insert(0, KeptCode)
    secret, home = key(), os.getcwd()
    warmed = settled(os.environ)
    modules = [target(k)[0] for k in C.HOOKS]
    preload(modules)
    baseline = set(sys.modules)
    source = mtimes()
    stats = Stats(past=past_lives())
    mb = resident_mb()
    while True:
        try:
            conn, _ = sock.accept()
        except socket.timeout:
            stats.end("idle")
            return 0
        cpu0, wall0 = time.process_time(), time.monotonic()
        with conn:
            try:
                warmed = serve_one(conn, secret, warmed)
            except Exception:
                pass                              # the closed connection sends the client down the cold path
        wall = time.monotonic() - wall0           # the call itself, before the re-import for the next one
        os.chdir(home)
        tidy(baseline, modules)
        before, mb = mb, resident_mb()
        stats.add(LAST.get("module"), time.process_time() - cpu0, wall, mb - before)
        stats.write()
        if mtimes() != source:
            stats.end("its own code changed on disk")
            return 0                              # this file or the client changed on disk: the next call starts anew
        if mb > CEILING_MB:
            stats.end(f"{mb:.0f} MB resident, over its {CEILING_MB} MB budget")
            return 0                              # over its listener budget: end; the next call starts a fresh, small server


if __name__ == "__main__":
    sys.exit(main())
