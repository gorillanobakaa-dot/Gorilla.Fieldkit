"""The OS harness: `fieldkit peers ... --on HOST` - the peers verbs on another computer (macOS or Linux) over SSH.

    peers list --on HOST                        the remote Gorilla OpenCode sessions (pid, tty, folder, version, busy)
    peers send --on HOST [--pid|--newest|--oldest] TEXT     the peer protocol on the remote socket, the ok reply checked
    peers type --on HOST [...] TEXT [--enter] [--shot F]    type into the session's window like a person
    peers shot --on HOST [--out F]                          a screenshot of the remote screen
    peers try  --on HOST --binary BIN                       copy, --version, a NEW 80x24 window, a full-screen one

The same verbs work without --on on this computer (HOST is None: the commands run through the local shell).
Born 2026-12-17 (owner): Zero found by trial how to drive the MacBook Air; this is that, once, as a tool.

Facts that cost an afternoon (so nobody explores again):
  - the Mac has python 2.7 and NO python3: the helper below runs on both and is piped through ssh's stdin;
  - macOS typing = System Events keystroke. Without Accessibility for /usr/libexec/sshd-keygen-wrapper the keys are
    dropped SILENTLY (exit 0, nothing typed): so the text is READ BACK from the Terminal tab before Enter is
    pressed, and a missing text says "Accessibility not granted" plus the steps. Never Enter on dropped text.
  - FAILS, never try: Terminal `do script "TEXT" in tab` while a TUI runs (text never reaches it); TIOCSTI (root).
  - Linux typing = tmux send-keys when the session's tty is a tmux pane (read back with capture-pane); else xdotool
    into the FOCUSED window (no read-back possible: check with --shot).
  - ssh prints a post-quantum WARNING on every call: filtered here.
"""
import base64
import json
import re
import shlex
import subprocess

from .. import proc as fkproc
import sys
import time

STEPS = ("System Settings (System Preferences) > Privacy & Security > Accessibility > + > press Cmd-Shift-G, "
         "type /usr/libexec/sshd-keygen-wrapper > Open > switch it on. Then run the same command again.")
NOISE = re.compile(r"post-quantum|store now|decrypt later|openssh\.com/pq|^\*\*|^$", re.I)

HELPER = r'''
import json, os, socket, subprocess, sys
d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "gorilla-opencode", "peers")
def alive(p):
    try:
        os.kill(p, 0)
        return True
    except OSError:
        return False
def tty(p):
    try:
        return subprocess.Popen(["ps", "-o", "tty=", "-p", str(p)], stdout=subprocess.PIPE).communicate()[0].decode().strip()
    except Exception:
        return ""
def listing():
    out = []
    for f in (sorted(os.listdir(d)) if os.path.isdir(d) else []):
        if not f.endswith(".json"):
            continue
        try:
            e = json.load(open(os.path.join(d, f)))
        except Exception:
            continue
        p = e.get("pid")
        if not isinstance(p, int) or f[:-5] != str(p) or not alive(p):
            continue
        e["tty"] = tty(p)
        e["endpoint"] = os.path.join(d, str(p) + ".sock")
        out.append(e)
    return out
if sys.argv[1] == "list":
    print(json.dumps(listing()))
else:
    import base64
    pid = int(sys.argv[2])
    text = base64.b64decode(sys.argv[3]).decode("utf-8")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    s.connect(os.path.join(d, str(pid) + ".sock"))
    req = {"type": "message", "from": {"name": "fieldkit", "pid": os.getpid(), "folder": os.path.expanduser("~")}, "text": text}
    s.sendall((json.dumps(req) + "\n").encode("utf-8"))
    print(s.recv(4096).decode("utf-8", "replace").strip())
'''

def local_runner(argv, stdin=None, timeout=90):
    try:
        r = fkproc.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)
    except FileNotFoundError:
        return 127, f"{argv[0]}: not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: no answer in {timeout} s"

def clean(out):
    return "\n".join(l for l in out.splitlines() if not NOISE.search(l.strip()) or l.strip().startswith("{")).strip()

class Host:
    """One place commands run: a named ssh host, or (host None) this computer. `runner(argv, stdin)` is replaceable."""
    def __init__(self, host=None, runner=None):
        self.host, self.runner = host, runner or local_runner

    def sh(self, command, stdin=None, timeout=90):
        if self.host:
            try:
                from ..mac import macssh
                ssh = macssh.exe("ssh")
            except Exception:  # noqa: BLE001
                ssh = "ssh"
            argv = [ssh, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", self.host, command]
        else:
            argv = ["sh", "-c", command]
        rc, out = self.runner(argv, stdin)
        return rc, clean(out) if self.host else out.strip()

    def scp(self, src, dst):
        return self.runner(["scp", "-q", "-o", "BatchMode=yes", src, dst], None)

    def py(self, *args):
        """The helper on the remote python (python3, else python 2.7), the script on stdin."""
        words = " ".join(shlex.quote(a) for a in args)
        return self.sh(f'"$(command -v python3 || command -v python)" - {words}', stdin=HELPER)

    def os(self):
        rc, out = self.sh("uname -s")
        return out.strip().split()[-1] if rc == 0 and out.strip() else "?"

def sessions(h):
    rc, out = h.py("list")
    if rc != 0:
        return {"ok": False, "status": "ssh-failed", "error": f"could not list on {h.host or 'this computer'}: {out}"}
    try:
        return {"ok": True, "sessions": json.loads(out.splitlines()[-1])}
    except (ValueError, IndexError):
        return {"ok": False, "status": "bad-reply", "error": f"unreadable answer from {h.host}: {out[:200]}"}

def pick(sess, pid=None, newest=False, oldest=False):
    if pid is not None:
        hit = [s for s in sess if s.get("pid") == pid]
    elif newest or oldest:
        hit = sorted(sess, key=lambda s: str(s.get("started", "")), reverse=newest)[:1]
    else:
        hit = sess if len(sess) == 1 else []
    if len(hit) == 1:
        return hit[0], None
    names = ", ".join(f"{s.get('pid')}({s.get('folder')})" for s in sess) or "none running"
    return None, f"say which session: --pid P, --newest or --oldest. Sessions: {names}"

def _chosen(h, a):
    r = sessions(h)
    if not r["ok"]:
        return None, r
    s, why = pick(r["sessions"], a.get("pid"), a.get("newest"), a.get("oldest"))
    return (s, None) if s else (None, {"ok": False, "status": "which-session", "error": why})

def send(h, text, **sel):
    s, bad = _chosen(h, sel)
    if bad:
        return bad
    if not text or not text.strip():
        return {"ok": False, "status": "bad-text", "error": "the text is empty"}
    rc, out = h.py("send", str(s["pid"]), base64.b64encode(text.encode("utf-8")).decode())
    try:
        rep = json.loads(out.splitlines()[-1])
    except (ValueError, IndexError):
        rep = {}
    if rc == 0 and rep.get("ok") is True:
        return {"ok": True, "status": "sent", "pid": s["pid"], "detail": f"sent to {s.get('name')} (pid {s['pid']}): ok"}
    return {"ok": False, "status": "refused", "pid": s["pid"], "error": f"not acknowledged: {rep or out[:200]}"}

# ── typing like a person ────────────────────────────────────────────────────

def _osa(script):
    return "osascript " + " ".join("-e " + shlex.quote(l) for l in script)

def _mac_find_tab(tty, then):
    return ['tell application "Terminal"', 'repeat with w in windows', 'repeat with t in tabs of w',
            f'if tty of t is "/dev/{tty}" then', *then, 'end if', 'end repeat', 'end repeat', 'end tell']

def mac_raise(tty):
    return _osa(_mac_find_tab(tty, ["set selected of t to true", "set index of w to 1"]) +
                ['tell application "Terminal" to activate'])

def mac_read(tty):
    return _osa(['set r to ""'] + _mac_find_tab(tty, ["set r to contents of t"]) + ["return r"])

def mac_type(text, enter=False):
    t = text.replace("\\", "\\\\").replace('"', '\\"')
    lines = ['delay 1', f'tell application "System Events" to keystroke "{t}"']
    if enter:
        lines += ['delay 0.5', 'tell application "System Events" to key code 36']
    return _osa(lines)

def _tail(text, n=20):
    return " ".join(text.split())[-n:]

def type_text(h, text, enter=False, shot=None, out_dir=None, **sel):
    s, bad = _chosen(h, sel)
    if bad:
        return bad
    tty, kind = s.get("tty") or "", h.os()
    if kind == "Darwin":
        h.sh(mac_raise(tty))
        time.sleep(0.5)
        h.sh(mac_type(text))
        time.sleep(0.5)
        rc, seen = h.sh(mac_read(tty))
        how = "System Events keystroke, read back from the Terminal tab"
    elif kind == "Linux":
        rc, panes = h.sh("tmux list-panes -a -F '#{pane_tty} #{pane_id}' 2>/dev/null")
        pane = next((p.split()[1] for p in panes.splitlines() if p.split()[:1] == [f"/dev/{tty}"]), None)
        if pane:
            h.sh(f"tmux send-keys -t {shlex.quote(pane)} -l {shlex.quote(text)}")
            rc, seen = h.sh(f"tmux capture-pane -p -t {shlex.quote(pane)}")
            how = "tmux send-keys, read back with capture-pane"
        else:
            rc, _ = h.sh(f"xdotool type --delay 20 -- {shlex.quote(text)}")
            seen, how = None, "xdotool into the FOCUSED window (no read-back: check with --shot)"
            if rc != 0:
                return {"ok": False, "status": "no-typer", "error": "neither tmux (session not in tmux) nor xdotool works here"}
    else:
        return {"ok": False, "status": "unsupported", "error": f"typing is not supported on {kind}"}
    if seen is not None and _tail(text) not in " ".join(seen.split()):
        why = ("Accessibility not granted: the keys were dropped silently. " + STEPS) if kind == "Darwin" \
            else "the text did not reach the pane"
        return {"ok": False, "status": "dropped", "pid": s["pid"], "error": why}
    if enter:
        h.sh("osascript -e 'tell application \"System Events\" to key code 36'" if kind == "Darwin" else
             (f"tmux send-keys -t {shlex.quote(pane)} Enter" if pane else "xdotool key Return"))
    r = {"ok": True, "status": "typed", "pid": s["pid"], "verified": seen is not None, "how": how,
         "detail": f"typed into pid {s['pid']} ({tty}){' and Enter' if enter else ''}: {how}"}
    if shot:
        time.sleep(1)
        r["shot"] = take_shot(h, shot)
    return r

# ── screenshots ─────────────────────────────────────────────────────────────

def capture_cmd(remote, kind):
    if kind == "Darwin":      # caffeinate -u wakes a sleeping display; screencapture otherwise writes nothing
        from ..mac import macssh
        return macssh.capture_cmd(remote)
    return (f"(scrot {remote} || import -window root {remote} || gnome-screenshot -f {remote}) 2>/dev/null "
            f"&& test -s {remote} || {{ echo 'no screenshot tool worked'; exit 3; }}")

def take_shot(h, out):
    kind = h.os()
    remote = f"/tmp/fieldkit-shot-{int(time.time())}.png"
    rc, msg = h.sh(capture_cmd(remote, kind))
    if rc != 0:
        return {"ok": False, "status": "shot-failed", "error": msg}
    if h.host:
        rc, msg = h.scp(f"{h.host}:{remote}", out)
        h.sh(f"rm -f {remote}")
        if rc != 0:
            return {"ok": False, "status": "fetch-failed", "error": msg}
    else:
        h.sh(f"cp {remote} {shlex.quote(out)} && rm -f {remote}")
    return {"ok": True, "status": "shot", "file": out, "detail": f"{out}  (next: fieldkit shot grid {out})"}

# ── try a binary ────────────────────────────────────────────────────────────

def try_binary(h, binary, out_prefix="try", settle=6):
    """Copy, --version, start in a NEW window (80x24, then full screen), type /help and /model, a shot each time.
    Only the new session is typed into: the sessions that were open before are never touched."""
    kind = h.os()
    if kind != "Darwin":
        return {"ok": False, "status": "unsupported", "error": "try opens a Terminal window: macOS only so far"}
    name = binary.replace("\\", "/").rsplit("/", 1)[-1]
    remote = f"/tmp/{name}"
    steps = []
    def step(label, r):
        steps.append({"step": label, **{k: r[k] for k in ("ok", "status", "detail", "error", "file") if k in r}})
        return r.get("ok")
    if h.host:
        rc, msg = h.scp(binary, f"{h.host}:{remote}")
    else:
        rc, msg = h.sh(f"cp {shlex.quote(binary)} {remote}")
    if not step("copy", {"ok": rc == 0, "status": "copied", "error": msg}):
        return {"ok": False, "steps": steps, "error": f"copy failed: {msg}"}
    rc, ver = h.sh(f"chmod +x {remote} && {remote} --version")
    if not step("version", {"ok": rc == 0, "status": "version", "detail": ver, "error": ver}):
        return {"ok": False, "steps": steps, "error": f"--version failed: {ver}"}
    before = {s["pid"] for s in sessions(h).get("sessions", [])}
    for label, bounds in (("80x24", ["set number of columns of front window to 80", "set number of rows of front window to 24"]),
                          ("fullscreen", ["set zoomed of front window to true"])):
        h.sh(_osa(['tell application "Terminal"', "activate", f'do script "{remote}"', *bounds, "end tell"]))
        time.sleep(settle)
        new = [s for s in sessions(h).get("sessions", []) if s["pid"] not in before]
        if not step(f"start {label}", {"ok": bool(new), "status": "started", "detail": f"new session {new[0]['pid']}" if new else "",
                                       "error": "no new Gorilla OpenCode session appeared"}):
            return {"ok": False, "steps": steps, "error": f"{label}: the new window did not register"}
        pid = new[0]["pid"]
        step(f"shot {label}", take_shot(h, f"{out_prefix}-{label}.png"))
        for cmd in ("/help", "/model"):
            r = type_text(h, cmd, enter=True, shot=f"{out_prefix}-{label}-{cmd[1:]}.png", pid=pid)
            step(f"type {cmd} ({label})", r)
            if r.get("status") == "dropped":
                return {"ok": False, "steps": steps, "error": r["error"]}
        before.add(pid)
    return {"ok": True, "steps": steps, "detail": "all steps done; look at the shots"}

# ── the command line (called from peers.main) ───────────────────────────────

def lines(r):
    if r.get("steps"):
        return [f"{'ok ' if s.get('ok') else 'FAIL'} {s['step']}: {s.get('detail') or s.get('file') or s.get('error') or ''}"
                for s in r["steps"]] + [r.get("detail") or f"Failed: {r.get('error')}"]
    if "sessions" in r:
        return [f"{s.get('pid')}  {s.get('tty') or '-'}  {s.get('folder')}  v{s.get('version')}  "
                f"{'busy' if s.get('busy') else 'idle'}  {s.get('started')}" for s in r["sessions"]] or ["no sessions"]
    return [r["detail"]] if r.get("ok") else [f"Failed: {r.get('error')}"]

def run(a, runner=None):
    """a: the parsed peers arguments. Returns (result, exit code)."""
    h = Host(a.on, runner)
    sel = {"pid": a.pid, "newest": a.newest, "oldest": a.oldest}
    text = a.text if a.text is not None else (a.to if a.action in ("send", "type") else None)
    if a.action == "list":
        r = sessions(h)
    elif a.action == "send":
        r = send(h, text, **sel)
    elif a.action == "type":
        r = type_text(h, text or "", a.enter, a.shot, **sel) if text else {"ok": False, "status": "ask", "error": "give the text"}
    elif a.action == "shot":
        r = take_shot(h, a.out or f"peers-shot-{int(time.time())}.png")
    else:
        r = try_binary(h, a.binary, a.out or "try") if a.binary else {"ok": False, "status": "ask", "error": "give --binary BIN"}
    return r, (0 if r.get("ok") else 2 if r.get("status") in ("ask", "bad-text", "which-session") else 3)
