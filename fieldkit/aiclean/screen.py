# -*- coding: utf-8 -*-
"""What the person sees while the cleaner works: colors, and one live line with a gorilla, the time that passed,
how far it got and the exact place it is looking at right now. Nobody stares at a blinking cursor.

NO_COLOR=1 turns colors off. A screen that cannot show the gorilla gets a plain spinner instead."""

import os
import shutil
import sys
import re
import threading
import time

COLOR = False
EMOJI = False
BIG = False
LINKS = False        # paths on screen are links (Ctrl+click opens them), where the screen knows links
LAST_LIST = None     # the newest full-list file the screen named: L at any question opens it          # the live line (with the gorilla) drawn twice as tall and wide, where the screen can
_LOCK = threading.RLock()
CODES = {"bold": "1", "dim": "2", "red": "1;31", "green": "1;32", "yellow": "1;33", "blue": "1;34",
         "magenta": "1;35", "cyan": "36", "gray": "90", "white": "1;37",
         # the line you are on in a list: true black, bold, on light pink - crisp on dark and on white screens
         "bar": "1;38;5;16;48;5;218"}


def enable():
    """Colors and the gorilla only where the screen shows them."""
    global COLOR, EMOJI
    tty = hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
    if os.name == "nt" and tty:
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 0x0004)       # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        except Exception:
            tty = False
    COLOR = tty and not os.environ.get("NO_COLOR") and os.environ.get("TERM") != "dumb"
    enc = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
    # the old Windows console window draws emoji as empty boxes; Windows Terminal, macOS and Linux draw them
    modern = os.name != "nt" or bool(os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM"))
    EMOJI = tty and enc.startswith("utf") and modern
    global BIG
    # double-size lines: Windows Terminal, the Windows console, macOS Terminal, VTE (GNOME, Xfce...) and xterm
    # draw them; some others would show the line twice, so only where it is known
    known = os.name == "nt" or os.environ.get("WT_SESSION") or os.environ.get("VTE_VERSION") or \
        os.environ.get("TERM_PROGRAM") == "Apple_Terminal" or os.environ.get("XTERM_VERSION")
    BIG = bool(tty and COLOR and known and not os.environ.get("AI_CLEANER_SMALL"))
    global LINKS
    # links: Windows Terminal, VTE (GNOME...), iTerm2, WezTerm, Konsole, VS Code; the classic console window
    # does not know them (there: L opens the full list, C copies in the lists)
    LINKS = bool(COLOR and (os.environ.get("WT_SESSION") or os.environ.get("VTE_VERSION") or
                            os.environ.get("KONSOLE_VERSION") or os.environ.get("WEZTERM_EXECUTABLE") or
                            os.environ.get("TERM_PROGRAM") in ("iTerm.app", "WezTerm", "vscode")))
    if os.name == "nt" and tty and not os.environ.get("WT_SESSION") and not os.environ.get("AI_CLEANER_SMALL"):
        bigger_font()
    if os.name == "nt" and tty and os.environ.get("WT_SESSION") and not os.environ.get("AI_CLEANER_SMALL"):
        terminal_zoom()


ZOOMED = 0


def terminal_zoom(steps=4):
    """Windows Terminal: the program cannot set the letter size, so it presses Ctrl and + for the person,
    a few times, only when the window in front is Windows Terminal (the one just opened for the cleaner).
    At the end, Ctrl 0 puts the size back (only if the program made it bigger)."""
    global ZOOMED
    try:
        import atexit
        import ctypes
        u = ctypes.windll.user32
        if not _terminal_in_front(u):
            return
        for _ in range(steps):
            _ctrl_key(u, 0xBB)                   # VK_OEM_PLUS: the key with + and =
        ZOOMED = steps
        atexit.register(_unzoom)
    except Exception:
        pass


def _terminal_in_front(u):
    import ctypes
    name = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(u.GetForegroundWindow(), name, 64)
    return name.value == "CASCADIA_HOSTING_WINDOW_CLASS"


def _ctrl_key(u, vk):
    u.keybd_event(0x11, 0, 0, 0)                 # Ctrl down
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)                   # key up
    u.keybd_event(0x11, 0, 2, 0)                 # Ctrl up


def _unzoom():
    try:
        import ctypes
        u = ctypes.windll.user32
        if ZOOMED and _terminal_in_front(u):
            _ctrl_key(u, 0x30)                   # Ctrl 0: back to the size it had
    except Exception:
        pass


def can_zoom():
    """Windows: + and - typed at any question make the letters bigger or smaller (no mouse, no key combination)."""
    return os.name == "nt" and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def zoom(step):
    """One step bigger (+1) or smaller (-1). Windows Terminal: the program presses Ctrl and + (or -) for the
    person; the classic console window: the program sets the letter size itself. Returns True if done."""
    if not can_zoom():
        return False
    try:
        import ctypes
        if os.environ.get("WT_SESSION"):
            u = ctypes.windll.user32
            if not _terminal_in_front(u):
                return False
            for _ in range(2):
                _ctrl_key(u, 0xBB if step > 0 else 0xBD)      # VK_OEM_PLUS / VK_OEM_MINUS
            return True
        return bool(bigger_font(step=step))
    except Exception:
        return False


def bigger_font(size=None, step=0):
    """The classic Windows console window: the program sets the letter size itself. At the start: about 40%
    bigger (at least 28 pixels tall); then 4 pixels per + or - the person types."""
    try:
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class FONT(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.ULONG), ("nFont", wintypes.DWORD), ("dwFontSize", COORD),
                        ("FontFamily", wintypes.UINT), ("FontWeight", wintypes.UINT),
                        ("FaceName", ctypes.c_wchar * 32)]
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        f = FONT()
        f.cbSize = ctypes.sizeof(FONT)
        if not k.GetCurrentConsoleFontEx(h, False, ctypes.byref(f)):
            return 0
        now = f.dwFontSize.Y
        new = max(8, min(72, now + 4 * step)) if step else max(size or 28, min(36, round(now * 1.4)))
        if new == now or (not step and now >= new):
            return 0
        f.dwFontSize.X, f.dwFontSize.Y = 0, new
        return new if k.SetCurrentConsoleFontEx(h, False, ctypes.byref(f)) else 0
    except Exception:
        return 0


def c(text, color):
    return "\x1b[%sm%s\x1b[0m" % (CODES[color], text) if COLOR else text


def width():
    return max(40, shutil.get_terminal_size((100, 20)).columns - 1)


def clock(seconds):
    s = int(seconds)
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


class Status:
    """One line at the bottom that redraws itself 4 times a second, even while one big folder is being read."""

    FRAMES_EMOJI = ["\U0001F98D", "\U0001F98D.", "\U0001F98D..", "\U0001F98D..."]
    FRAMES_PLAIN = ["|", "/", "-", "\\"]

    def __init__(self):
        self.on = False
        self.phase = ""
        self.done = 0
        self.total = 0
        self.where = ""
        self.began = time.time()
        self.drawn = 0
        self._t = None
        self.out = None          # the real screen, even while something else borrows sys.stdout

    def start(self, phase, total=0):
        with _LOCK:
            self.phase, self.total, self.done, self.where = phase, total, 0, ""
            self.began = time.time()
            if not (hasattr(sys.stdout, "isatty") and sys.stdout.isatty()):
                return self
            self.on = True
        if self._t is None or not self._t.is_alive():
            self._t = threading.Thread(target=self._loop, daemon=True)
            self._t.start()
        return self

    def tick(self, where=None, done=None, total=None):
        self.where = where if where is not None else self.where
        if done is not None:
            self.done = done
        else:
            self.done += 1
        if total is not None:
            self.total = total

    def _line(self, n):
        frames = self.FRAMES_EMOJI if EMOJI else self.FRAMES_PLAIN
        head = "  %s %s  %s" % (frames[n % len(frames)], c(clock(time.time() - self.began), "yellow"), self.phase)
        if self.total:
            head += "  %s/%s" % (format(self.done, ","), format(self.total, ","))
        elif self.done:
            head += "  %s" % format(self.done, ",")
        plain = len(head) - (len(c("", "yellow")) if COLOR else 0) + (1 if EMOJI else 0)   # the gorilla is 2 cells
        room = (width() // 2 if BIG else width()) - plain - 3
        where = self.where or ""
        if room > 10 and where:
            if len(where) > room:                    # the live line only: every list keeps the whole path
                where = "..." + where[-(room - 3):]
            head += "  " + c(where, "cyan")
        return head, plain + (2 + len(where) if room > 10 and where else 0)

    def _loop(self):
        n = 0
        while self.on:
            with _LOCK:
                if self.on:
                    text, size = self._line(n)
                    out = self.out or sys.stdout
                    if BIG:                       # top half and bottom half of a double-size line
                        out.write("\r\x1b[2K\x1b#3" + text + "\n\r\x1b[2K\x1b#4" + text + "\x1b[1A\r")
                    else:
                        out.write("\r" + text + " " * max(0, self.drawn - size))
                    out.flush()
                    self.drawn = max(size, 1)
            n += 1
            time.sleep(0.25)

    def clear(self):
        with _LOCK:
            if self.drawn:
                out = self.out or sys.stdout
                if BIG:                           # both rows back to normal size, empty
                    out.write("\r\x1b[2K\x1b#5\n\r\x1b[2K\x1b#5\x1b[1A\r")
                else:
                    out.write("\r\x1b[2K\r" if COLOR else "\r" + " " * self.drawn + "\r")
                out.flush()
                self.drawn = 0

    def stop(self):
        with _LOCK:
            self.on = False
            self.clear()
        return time.time() - self.began


STATUS = Status()


_PATH = re.compile(r"(?:[A-Za-z]:\\|\\\\[^\\\s]|~[/\\]|/(?:home|Users|root|tmp|var|opt|usr|mnt|media|"
                   r"Applications|Library|private|etc|srv|snap)/)")
LIST_ENDS = (".txt", ".log", ".md", ".csv", ".json")


def find_paths(text):
    """Every real path in a line of text: (start, end, path). A path may have spaces; it ends where the color
    ends, at an arrow, or where the rest is not part of it (the longest piece that exists on disk wins)."""
    out = []
    for m in _PATH.finditer(text):
        if out and m.start() < out[-1][1]:
            continue
        stop = len(text)
        for mark in ("\x1b", " -> ", " <- ", "\t", "  "):
            j = text.find(mark, m.start())
            if j != -1:
                stop = min(stop, j)
        piece = text[m.start():stop].rstrip(" .,;:)")
        while piece:
            real = os.path.expanduser(piece)
            if os.path.lexists(real):
                out.append((m.start(), m.start() + len(piece), real))
                break
            cut = max(piece.rfind(" "), piece.rfind("("))
            if cut <= 3:
                break
            piece = piece[:cut].rstrip(" .,;:")
    return out


def link(path, shown=None):
    """A path as a link the screen opens on Ctrl+click (OSC 8); the plain path where links are not known."""
    shown = path if shown is None else shown
    if not LINKS:
        return shown
    from urllib.parse import quote
    url = "file:///" + quote(path.replace("\\", "/").lstrip("/"), safe=":/")
    return "\x1b]8;;%s\x1b\\%s\x1b]8;;\x1b\\" % (url, shown)


def mark_paths(msg):
    """Make every real path in a line a link, and remember the newest full-list file (L opens it)."""
    global LAST_LIST
    if not msg or ("\\" not in msg and "/" not in msg):
        return msg
    found = find_paths(msg)
    for a, b, real in reversed(found):
        if real.lower().endswith(LIST_ENDS) and os.path.isfile(real):
            if not LAST_LIST or LAST_LIST[0] != real:
                LAST_LIST = [real, False]                  # [file, hint already shown]
        msg = msg[:a] + link(real, msg[a:b]) + msg[b:]
    return msg


def say(msg=""):
    """Print a whole line; the live line steps aside and comes back under it. Paths become links."""
    with _LOCK:
        STATUS.clear()
        try:
            msg = mark_paths(msg)
        except Exception:
            pass
        print(msg, flush=True)


def open_path(path, select=True):
    """Show a file or folder in the file manager (the file selected). True if the file manager was asked."""
    import subprocess
    from fieldkit import proc as fkproc
    real = os.path.expanduser(path)
    while real and not os.path.lexists(real):           # gone or a registry key: its nearest real folder
        up = os.path.dirname(real)
        if up == real:
            return False
        real, select = up, False
    if not real:
        return False
    try:
        if os.name == "nt":
            if select:
                fkproc.Popen('explorer /select,"%s"' % real)
            else:
                os.startfile(real)
        elif sys.platform == "darwin":
            fkproc.Popen(["open", "-R", real] if select else ["open", real])
        else:
            fkproc.Popen(["xdg-open", real if os.path.isdir(real) else os.path.dirname(real)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def open_file(path):
    """Open a text file (a full list) in the usual text editor."""
    import subprocess
    from fieldkit import proc as fkproc
    try:
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            fkproc.Popen(["open", "-t", path])
        else:
            fkproc.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def copy_text(text):
    """Put text on the clipboard. True when it worked."""
    import subprocess
    from fieldkit import proc as fkproc
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            u, k = ctypes.windll.user32, ctypes.windll.kernel32
            k.GlobalAlloc.restype = ctypes.c_void_p
            k.GlobalLock.restype = ctypes.c_void_p
            k.GlobalLock.argtypes = [ctypes.c_void_p]
            k.GlobalUnlock.argtypes = [ctypes.c_void_p]
            u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
            u.SetClipboardData.restype = ctypes.c_void_p
            data = ctypes.create_unicode_buffer(text)
            size = ctypes.sizeof(data)
            if not u.OpenClipboard(None):
                return False
            try:
                u.EmptyClipboard()
                h = k.GlobalAlloc(0x0002, size)                 # GMEM_MOVEABLE
                p = k.GlobalLock(h)
                ctypes.memmove(p, data, size)
                k.GlobalUnlock(h)
                return bool(u.SetClipboardData(13, h))          # CF_UNICODETEXT
            finally:
                u.CloseClipboard()
        except Exception:
            return False
    for prog in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-b", "-i"]):
        try:
            r = fkproc.run(prog, input=text.encode("utf-8"), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5)  # waiter: a copy to the clipboard that has not answered in 5 s is given up by the person waiting, nothing is lost
            if r.returncode == 0:
                return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False
