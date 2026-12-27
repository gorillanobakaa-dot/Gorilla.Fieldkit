"""Terminal interface with in-place redraw, clamped scrolling, and provider comparison."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import textwrap
from pathlib import Path
from typing import Any

from fieldkit import asking

from .actions import _app_root, apply_action, list_undo, undo_operation
from .analytics import REPORT_FORMATS, compute_analytics, format_api_estimate, save_report, summarize_report
from .desktop_launcher import resolve_desktop_dir
from .discovery import AGENT_LABELS, ALL_AGENTS, DiscoveredItem, ScanAborted, discover_all, resolve_user_home
from .help_docs import GORILLA, HELP_CARDS, SLASH_COMMANDS
from .clipboard import copy_text
from .timeparse import describe_period, parse_window
from .tui_theme import DEFAULT_THEME, THEMES, load_theme, save_theme, style

_QUICK_WINDOWS = ["10m", "20m", "30m", "60m", "6h", "12h", "24h", "3d", "7d", "1mo", "6mo", "1y", "5y", "10y"]
_SCREEN_ORDER = ["home", "plugins", "skills", "costs", "undo", "help"]
_COST_ACTIONS = ("e", "p", "b", "w", "l")
_PROVIDER_PAIRS: list[tuple[str, str]] = [
    ("antigravity-ide", "codex"),
    ("claude-code", "agy-cli"),
    ("gemini-cli", "claude-desktop"),
]
_ANSI_RE = re.compile(r"\033\[[0-9;?]*[A-Za-z]")

# Use the same roles in the main screens, panels, and dialogs.
STYLE_BANNER = "masthead"
STYLE_TAB_ACTIVE = "section"
STYLE_COMMAND = "command"
STYLE_FOCUS = "row_focus"
STYLE_EXPORT = STYLE_TAB_ACTIVE
STYLE_EXPORT_FOCUSED = "primary_focus"
STYLE_REPORT_FOCUSED = "control_focus"
STYLE_GREEN = "success"
STYLE_AMBER = "warning"
STYLE_RED = "error"
STYLE_CYAN = "info"
STYLE_MAGENTA = "protected"
STYLE_MUTED = "muted"
STYLE_DIVIDER = "divider"

_ACTIVE_THEME = DEFAULT_THEME
_PAINT_SURFACE = False
_LAST_SURFACE = ""
_CURRENT_FONT_PX = 22
_LAST_PROGRESS_DRAW = 0.0
_LAST_FRAME: tuple[os.terminal_size, list[str]] | None = None
_WINDOWS_INPUT = None
_WINDOWS_CELL: tuple[int, int] | None = None


def set_console_font_size(height_px: int) -> int:
    """Set crisp TrueType Consolas font height on Windows conhost (14px..36px) for live [+] / [-] zoom."""
    global _CURRENT_FONT_PX, _WINDOWS_CELL
    clamped = max(14, min(38, height_px))
    if sys.platform == "win32":
        try:
            import ctypes

            class COORD(ctypes.Structure):
                _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

            class CONSOLE_FONT_INFOEX(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_ulong),
                    ("nFont", ctypes.c_ulong),
                    ("dwFontSize", COORD),
                    ("FontFamily", ctypes.c_uint),
                    ("FontWeight", ctypes.c_uint),
                    ("FaceName", ctypes.c_wchar * 32),
                ]

            from ctypes import wintypes

            api = ctypes.WinDLL("kernel32")
            # The inherited stdout handle can still identify the original screen
            # buffer after the application has opened its alternate screen.
            api.CreateFileW.argtypes = [
                wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
            ]
            api.CreateFileW.restype = wintypes.HANDLE
            api.CloseHandle.argtypes = [wintypes.HANDLE]
            for function in (api.GetCurrentConsoleFontEx, api.SetCurrentConsoleFontEx):
                function.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(CONSOLE_FONT_INFOEX)]
            cfi = CONSOLE_FONT_INFOEX()
            cfi.cbSize = ctypes.sizeof(cfi)
            handle = api.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)
            if handle == ctypes.c_void_p(-1).value:
                return _CURRENT_FONT_PX
            try:
                if api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi)):
                    _CURRENT_FONT_PX = cfi.dwFontSize.Y or _CURRENT_FONT_PX
                    original = CONSOLE_FONT_INFOEX.from_buffer_copy(cfi)
                    for face in ("Consolas", "Lucida Console"):
                        cfi.nFont = 0
                        cfi.dwFontSize = COORD(0, clamped)
                        cfi.FontFamily = 0x36  # Modern, fixed-pitch TrueType.
                        cfi.FontWeight = 400
                        cfi.FaceName = face
                        if (api.SetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi))
                                and api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi))
                                and cfi.FaceName.casefold() == face.casefold() and cfi.FontFamily & 0x04):
                            _CURRENT_FONT_PX = cfi.dwFontSize.Y
                            break
                    else:
                        api.SetCurrentConsoleFontEx(handle, False, ctypes.byref(original))
                    if api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi)):
                        _WINDOWS_CELL = (cfi.dwFontSize.X, cfi.dwFontSize.Y)
            finally:
                api.CloseHandle(handle)
        except Exception:
            pass
    else:
        # XTerm / kitty / VTE font zoom escape fallback where supported
        _CURRENT_FONT_PX = clamped
    return _CURRENT_FONT_PX


def toggle_window_maximize(force_maximize: bool = False) -> str:
    """Toggle Maximize / Restore window on Windows ([z] key) so text & 2-column view have maximum room."""
    if sys.platform == "win32":
        try:
            import ctypes

            u32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            hwnd = k32.GetConsoleWindow()
            if hwnd:
                if force_maximize or not u32.IsZoomed(hwnd):
                    u32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
                    return "Window Maximized"
                u32.ShowWindow(hwnd, 9)  # SW_RESTORE
                return "Window Restored"
        except Exception:
            pass
    return "Resize your terminal window with your OS maximize button"


def enable_ansi_and_utf8() -> bool:
    """Enable UTF-8 (CP 65001), VT100 ANSI sequences, readable 22px TrueType font & maximized window."""
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            import ctypes

            k32 = ctypes.windll.kernel32
            k32.SetConsoleOutputCP(65001)
            k32.SetConsoleCP(65001)
            if not sys.stdout.isatty():
                return False
            handle = k32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if k32.GetConsoleMode(handle, ctypes.byref(mode)) and k32.SetConsoleMode(handle, mode.value | 0x0004):
                return not os.environ.get("NO_COLOR")
            return False
        except Exception:
            return False

    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(text: str, role: str, use_color: bool, *, theme: str | None = None) -> str:
    if not use_color:
        return text
    return f"\033[{style(role, theme or _ACTIVE_THEME)}m{text}\033[0m"


def _vis_len(s: str) -> int:
    """Visible character width ignoring ANSI color codes."""
    clean = _ANSI_RE.sub("", s)
    # Wide emoji like U+1F98D occupies 2 terminal columns in modern fonts
    extra = sum(1 for ch in clean if ord(ch) >= 0x1F300)
    return len(clean) + extra


def _pad_col(s: str, width: int) -> str:
    """Pad or truncate an ANSI-colored string to exact visible `width` columns for side-by-side layout."""
    vlen = _vis_len(s)
    if vlen <= width:
        return s + (" " * (width - vlen))
    # Safe plain truncation if wider than column
    plain = _ANSI_RE.sub("", s)
    return plain[: max(1, width - 1)] + " "


def _enter_alt_screen() -> None:
    """Enter the alternate screen and reset the frame cache."""
    global _LAST_FRAME, _LAST_PROGRESS_DRAW, _LAST_SURFACE
    _LAST_FRAME = None
    _LAST_SURFACE = ""
    _LAST_PROGRESS_DRAW = 0.0
    if sys.stdout.isatty():
        sys.stdout.write("\033[?1049h\033[?25l\033[H\033[J")
        sys.stdout.flush()


def _leave_alt_screen() -> None:
    """Restore cursor & normal screen buffer cleanly on exit."""
    if sys.stdout.isatty():
        sys.stdout.write("\033[0m\033[?25h\033[?1049l")
        sys.stdout.flush()


def _fit_line(line: str, width: int) -> str:
    """Clip to the viewport and reset styling if a color span is cut."""
    if _vis_len(line) <= width:
        return line
    remaining = width - 1
    parts: list[str] = []
    position = 0
    for escape in _ANSI_RE.finditer(line):
        content = line[position:escape.start()]
        if _vis_len(content) > remaining:
            break
        parts.extend((content, escape.group()))
        remaining -= _vis_len(content)
        position = escape.end()
    content = _ANSI_RE.split(line[position:], maxsplit=1)[0]
    for char in content:
        remaining -= _vis_len(char)
        if remaining < 0:
            break
        parts.append(char)
    reset = "\033[0m" if _ANSI_RE.search(line) else ""
    return "".join(parts) + "…" + reset


def _focused_row(text: str, width: int, use_color: bool) -> str:
    """Fill the visible row after clipping the text to its available width."""
    return _c(_pad_col(_fit_line(text, width), width), STYLE_FOCUS, use_color)


def _inset_focus_row(text: str, cols: int, use_color: bool) -> str:
    return "  " + _focused_row(text.removeprefix("  "), max(1, cols - 5), use_color)


def _command_hint(key: str, label: str, use_color: bool, *, primary: bool = False) -> str:
    button = f" [{key}] {label} " if primary else f" [{key}] "
    token = _c(button, STYLE_TAB_ACTIVE if primary else STYLE_COMMAND, use_color)
    return token if primary else f"{token} {label} "


def _viewport_size(fallback: tuple[int, int] = (130, 34)) -> os.terminal_size:
    size = shutil.get_terminal_size(fallback)
    if sys.platform != "win32" or not _WINDOWS_CELL or min(_WINDOWS_CELL) <= 0:
        return size
    try:
        import ctypes
        from ctypes import wintypes

        api = ctypes.windll.kernel32
        api.GetConsoleWindow.restype = wintypes.HWND
        window = api.GetConsoleWindow()
        user32 = ctypes.windll.user32
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        rect = wintypes.RECT()
        if window and user32.IsWindowVisible(window) and user32.GetClientRect(window, ctypes.byref(rect)):
            columns = (rect.right - rect.left) // _WINDOWS_CELL[0]
            rows = (rect.bottom - rect.top) // _WINDOWS_CELL[1]
            if columns > 0 and rows > 0:
                return os.terminal_size((min(size.columns, columns), min(size.lines, rows)))
    except (AttributeError, OSError):
        pass
    return size


def _flush_frame(lines: list[str], footer_rows: int = 0, *, dock_footer: bool = False) -> None:
    """Write changed frames in place, leaving room for the navigation footer."""
    global _LAST_FRAME, _LAST_SURFACE
    if not sys.stdout.isatty():
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
        return
    size = _viewport_size((130, 34))
    max_rows = max(1, size.lines - 1)
    if footer_rows and (dock_footer or len(lines) > max_rows):
        footer_rows = min(footer_rows, max_rows)
        body_rows = max_rows - footer_rows
        body = lines[:-footer_rows][:body_rows]
        lines = body + [""] * (body_rows - len(body)) + lines[-footer_rows:]
    width = max(1, size.columns - 1)
    visible = [_fit_line(line, width) for line in lines[:max_rows]]
    old_size, old_lines = _LAST_FRAME or (None, [])
    surface = f"\033[{style('body', _ACTIVE_THEME)}m" if _PAINT_SURFACE else ""
    repaint = surface != _LAST_SURFACE or (bool(surface) and old_size != size)
    limit = size.lines if repaint else min(max_rows, max(len(visible), len(old_lines)))
    updates = []
    for i in range(limit):
        line = visible[i] if i < len(visible) else ""
        if repaint or old_size != size or i >= len(old_lines) or line != old_lines[i]:
            if surface:
                line = line.replace("\033[0m", surface)
            updates.append(f"\033[{i + 1};1H{surface}{line}{surface}\033[K")
    if updates:
        sys.stdout.write("".join(updates))
        sys.stdout.flush()
    _LAST_FRAME = (size, visible)
    _LAST_SURFACE = surface


def _user_pressed_abort() -> bool:
    """Non-blocking check if the user pressed Esc or Ctrl+C to abort a running operation."""
    if not sys.stdin.isatty():
        return False
    if sys.platform == "win32":
        try:
            import msvcrt

            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x1b", "\x03"):
                    return True
                if ch in ("\x00", "\xe0") and msvcrt.kbhit():
                    msvcrt.getwch()
        except Exception:
            return False
        return False
    try:
        import select

        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.read(1) in ("\x1b", "\x03")
    except Exception:
        pass
    return False


def render_abortable_progress(
    app_label: str,
    detail: str,
    elapsed: float,
    done: int,
    total: int,
    use_color: bool = True,
) -> bool:
    """Show changed scan progress at most once per second and check for Esc."""
    global _LAST_PROGRESS_DRAW
    if _user_pressed_abort():
        return False
    if not sys.stdout.isatty():
        return True

    now = time.monotonic()
    if (now - _LAST_PROGRESS_DRAW) < 1.0:
        return True
    _LAST_PROGRESS_DRAW = now

    pct = min(100, int((done / max(1, total)) * 100))
    filled = pct // 5
    bar = "#" * filled + "." * (20 - filled)

    lines = [
        _c(f"  {GORILLA}  GORILLA PSUA  —  SCANNING SAFELY (ZERO FLICKER)...                        ", STYLE_BANNER, use_color),
        "",
        f"    AI Application :  {_c(app_label, STYLE_AMBER, use_color)}",
        f"    Current Step   :  {_c(detail, STYLE_CYAN, use_color)}",
        f"    Progress       :  {_c(f'[{bar}]  {pct:>3}%', STYLE_GREEN, use_color)}",
        f"    Time Elapsed   :  {elapsed:.1f} seconds",
        "",
        "    " + _c(" WANT TO STOP?  Press [Esc] right now to ABORT immediately! ", STYLE_COMMAND, use_color),
    ]
    _flush_frame(lines)
    return not _user_pressed_abort()


def _read_key(preserve_case: bool = False) -> str:
    """Read a single keypress cross-platform, including +, -, PgUp/PgDn, Home/End, Tab, Shift+Tab, Esc."""
    if sys.platform == "win32":
        if _WINDOWS_INPUT is not None:
            return _WINDOWS_INPUT.read(preserve_case)
        import msvcrt

        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            ext = msvcrt.getwch()
            mapped = {
                "H": "UP",
                "P": "DOWN",
                "K": "LEFT",
                "M": "RIGHT",
                "I": "PGUP",
                "Q": "PGDN",
                "G": "HOME_KEY",
                "O": "END_KEY",
                "\x0f": "SHIFT_TAB",
                ";": "F1",
                "<": "F2",
            }.get(ext, "")
            return mapped
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\x01":
            return "MARK_ALL"
        if ch == "\x1a":
            return "UNDO"
        if ch == "\r":
            return "ENTER"
        if ch == "\t":
            return "TAB"
        if ch in ("\x08", "\x7f"):
            return "BACKSPACE"
        if ch == "\x1b":
            return "ESC"
        if ch == " ":
            return "SPACE"
        return ch if preserve_case else ch.lower()

    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\x01":
            return "MARK_ALL"
        if ch == "\x1a":
            return "UNDO"
        if ch == "\x1b":
            if select.select([sys.stdin], [], [], 0.03)[0]:
                seq = sys.stdin.read(2)
                if seq in ("[5", "[6") and select.select([sys.stdin], [], [], 0.02)[0]:
                    sys.stdin.read(1)
                return {
                    "[A": "UP",
                    "[B": "DOWN",
                    "[D": "LEFT",
                    "[C": "RIGHT",
                    "[Z": "SHIFT_TAB",
                    "[5": "PGUP",
                    "[6": "PGDN",
                    "[H": "HOME_KEY",
                    "[F": "END_KEY",
                    "OP": "F1",
                    "OQ": "F2",
                }.get(seq, "ESC")
            return "ESC"
        if ch in ("\r", "\n"):
            return "ENTER"
        if ch == "\t":
            return "TAB"
        if ch in ("\x08", "\x7f"):
            return "BACKSPACE"
        if ch == " ":
            return "SPACE"
        return ch if preserve_case else ch.lower()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _prefs_path() -> Path:
    return _app_root() / "psua_prefs.json"


def load_preferred_report_dir() -> Path | None:
    p = _prefs_path()
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("report_dir"):
                return Path(d["report_dir"])
        except Exception:
            pass
    return None


def save_preferred_report_dir(path: Path) -> None:
    _prefs_path().write_text(json.dumps({"report_dir": str(path)}, indent=2), encoding="utf-8")


def _zoom_key(key: str, *, bare: bool = True) -> str | None:
    if key == "ZOOM_IN" or (bare and key in ("+", "=")):
        amount = 2
    elif key == "ZOOM_OUT" or (bare and key in ("-", "_")):
        amount = -2
    else:
        return None
    return f"Text size: {set_console_font_size(_CURRENT_FONT_PX + amount)} px"


def _screen_text(lines: list[str]) -> list[str]:
    return [re.sub(r"[\x00-\x1f\x7f]", "", _ANSI_RE.sub("", line)).rstrip() for line in lines]


def _copy_screen(lines: list[str], use_color: bool, *, copy_now: bool = False) -> str:
    """Select displayed text independently of plugin marks."""
    rows = _screen_text(lines)
    if not any(rows):
        return "No text to copy on this screen."
    cursor: int | None = None
    while not copy_now:
        size = _viewport_size((120, 30))
        page_size = max(1, size.lines - 7)
        first = cursor // page_size * page_size if cursor is not None else 0
        selected_label = f"Line {cursor + 1} of {len(rows)}" if cursor is not None else f"All {len(rows)} lines"
        frame = [
            _c("  Copy text", STYLE_BANNER, use_color),
            f"  Selected: {selected_label}",
            "",
        ]
        for index in range(first, min(first + page_size, len(rows))):
            selected_row = cursor is None or index == cursor
            marker = ">" if selected_row else " "
            row = f"  {marker} {index + 1:>3}  {rows[index]}"
            if selected_row:
                row = _focused_row(row, size.columns - 1, use_color)
            frame.append(row)
        frame += ["  Up / Down: choose one line    A: select all",
                  "  Enter or Ctrl+Shift+C: copy    Esc: go back"]
        _flush_frame(frame, footer_rows=2)
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return "Copy cancelled."
        if key in ("a", "MARK_ALL", "SELECT_TEXT"):
            cursor = None
        elif key in ("UP", "DOWN"):
            cursor = 0 if cursor is None else max(0, min(len(rows) - 1, cursor + (1 if key == "DOWN" else -1)))
        elif key in ("ENTER", "COPY_TEXT"):
            break
        else:
            _zoom_key(key)
    text = "\n".join(rows).strip("\n") if cursor is None else rows[cursor]
    if not copy_text(text):
        return "Could not copy text. Try again from Copy text [F2]."
    return "Text copied. Paste it with Ctrl+V."


def _cost_action_label(key: str, label: str, focused_key: str, use_color: bool) -> str:
    focused = key == focused_key
    marker = ">" if focused else " "
    if key == "e":
        style = STYLE_EXPORT_FOCUSED if focused else STYLE_EXPORT
    else:
        style = STYLE_REPORT_FOCUSED if focused else ""
    control = f" {marker} [{key.upper()}] {label}  "
    return _c(control, style, use_color) if style else control


def _choose_cost_period(current: str, use_color: bool) -> str | None:
    active_seconds = parse_window(current).seconds
    options = {parse_window(spec).seconds: spec for spec in _QUICK_WINDOWS}
    options[active_seconds] = current
    ordered = sorted(options)
    index = ordered.index(active_seconds)
    while True:
        size = _viewport_size((120, 30))
        page = max(1, size.lines - 6)
        start = min(index, max(0, len(ordered) - page))
        frame = [
            _c("  Choose a report period", STYLE_BANNER, use_color),
            "  Up / Down to move. Enter to apply. Esc to go back.",
            f"  {index + 1} of {len(ordered)}",
        ]
        for pos in range(start, min(start + page, len(ordered))):
            seconds = ordered[pos]
            marker = ">>" if pos == index else "  "
            active = " (current)" if seconds == active_seconds else ""
            label = f"  {marker} Last {describe_period(options[seconds])}{active}"
            frame.append(_focused_row(label, size.columns - 1, use_color) if pos == index else label)
        _flush_frame(frame)
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return None
        if key == "ENTER":
            return options[ordered[index]]
        if key in ("UP", "DOWN"):
            index = max(0, min(len(ordered) - 1, index + (1 if key == "DOWN" else -1)))
        elif key == "HOME_KEY":
            index = 0
        elif key == "END_KEY":
            index = len(ordered) - 1
        else:
            _zoom_key(key)


def _adjacent_cost_period(current: str, key: str) -> str | None:
    seconds = parse_window(current).seconds
    choices = reversed(_QUICK_WINDOWS) if key == "b" else _QUICK_WINDOWS
    for spec in choices:
        candidate = parse_window(spec).seconds
        if (candidate < seconds if key == "b" else candidate > seconds):
            return spec
    return None


def _prompt_text_with_esc(prompt_title: str, use_color: bool) -> str | None:
    """Zero-flicker raw-key text entry box where [Esc] cancels immediately."""
    buf = ""
    while True:
        lines = [
            _c(f"  {GORILLA}  {prompt_title:<76}", STYLE_BANNER, use_color),
            "",
            "  Type folder path -> press " + _c(" [Enter] ", STYLE_GREEN, use_color)
            + " to confirm, or " + _c(" [Esc] ", STYLE_COMMAND, use_color) + " to Cancel & Go Back.",
            "",
            "    Path:  " + _c(f"  {buf}_  ", STYLE_COMMAND, use_color),
        ]
        _flush_frame(lines)
        k = _read_key(preserve_case=True)
        if _zoom_key(k, bare=False) is not None:
            continue
        if k == "ESC":
            return None
        if k == "ENTER":
            val = buf.strip().strip('"')
            return val or None
        if k == "BACKSPACE":
            buf = buf[:-1]
        elif k == "SPACE":
            buf += " "
        elif len(k) == 1 and k.isprintable():
            buf += k


def _theme_path(sandbox: Path | None, user_home: Path | None) -> Path:
    profile = sandbox if sandbox is not None else resolve_user_home(user_home)
    return profile / ".psua" / "theme.json"


def _choose_theme(current: str, use_color: bool) -> str | None:
    keys = tuple(THEMES)
    index = keys.index(current)
    while True:
        size = _viewport_size((100, 30))
        page = max(1, size.lines - 8)
        start = min(index, max(0, len(keys) - page))
        candidate = keys[index]
        lines = [
            _c("  Theme", STYLE_BANNER, use_color),
            f"  Current: {THEMES[current]['name']}",
            "  Up / Down: Choose   Enter: Apply and save   Esc: Back",
        ]
        for position in range(start, min(start + page, len(keys))):
            option = keys[position]
            marker = ">" if position == index else " "
            status = " (current)" if option == current else ""
            if option == DEFAULT_THEME:
                status += " (default)"
            row = f"  {marker} {THEMES[option]['name']}{status}"
            lines.append(_focused_row(row, size.columns - 1, use_color) if position == index else row)
        status = (
            "  Preview "
            + _c(" [E] Export report ", STYLE_EXPORT_FOCUSED, True, theme=candidate)
            + "  "
            + _c(" > Focused row ", STYLE_FOCUS, True, theme=candidate)
            if use_color else "  Terminal color is off. Your choice is still saved."
        )
        lines.extend(["", status])
        _flush_frame(lines, footer_rows=2)
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return None
        if key == "ENTER":
            return candidate
        if key in ("UP", "DOWN"):
            index = max(0, min(len(keys) - 1, index + (1 if key == "DOWN" else -1)))
        elif key == "HOME_KEY":
            index = 0
        elif key == "END_KEY":
            index = len(keys) - 1
        else:
            _zoom_key(key)


def _choose_report_format(period: str, use_color: bool) -> tuple[str, bool] | None:
    options = [(fmt, label, False) for fmt, label in REPORT_FORMATS.items()]
    options.append(("json", "AI summary (.json) - just totals and app usage", True))
    index = 0
    while True:
        width = _viewport_size((120, 30)).columns
        lines = [
            _c("  Export report", STYLE_BANNER, use_color),
            f"  Report period  Last {describe_period(period)}",
            "  Up / Down to choose a file type. Enter to pick a folder.",
            "  Esc to go back.",
            "",
        ]
        for position, (_, label, _) in enumerate(options):
            focused = position == index
            row = f"  {'>' if focused else ' '} {label}"
            lines.append(_focused_row(row, width - 1, use_color) if focused else row)
        lines.append(f"  Ctrl + / Ctrl -  Resize text  ({_CURRENT_FONT_PX} px)")
        _flush_frame(lines, footer_rows=1)
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return None
        if key == "ENTER":
            fmt, _, summary = options[index]
            return fmt, summary
        if key in ("UP", "DOWN"):
            index = max(0, min(len(options) - 1, index + (1 if key == "DOWN" else -1)))
        else:
            _zoom_key(key)


def ask_report_dir_interactive(user_home: Path | None = None, use_color: bool | None = None) -> Path | None:
    """Choose a report destination while preserving the current console font."""
    if use_color is None:
        use_color = enable_ansi_and_utf8()
    home = resolve_user_home(user_home)
    desk = resolve_desktop_dir(home)
    docs = home / "Documents"
    saved = load_preferred_report_dir()

    options: list[tuple[str, Path | None]] = [
        (f"Save to Desktop    ({desk})", desk),
        (f"Save to Documents  ({docs})", docs),
    ]
    if saved and saved not in (desk, docs):
        options.insert(0, (f"Save to Last Used  ({saved})", saved))
    options.append(("Type a custom folder path...", None))
    options.append(("Cancel and Go Back", Path("__CANCEL__")))

    idx = 0
    while True:
        cols = _viewport_size((120, 30)).columns
        lines = [
            _c("  Where would you like to save the report?", STYLE_BANNER, use_color),
            "",
            "  Up / Down chooses a folder. Enter saves. Esc goes back.",
            "",
        ]
        for i, (label, _p) in enumerate(options):
            if i == idx:
                lines.append(_focused_row(f"  > {label}", cols - 1, use_color))
            else:
                lines.append(f"       {label}")
            lines.append("")
        lines.append(f"  Ctrl + / Ctrl -  Resize text  ({_CURRENT_FONT_PX} px)")
        _flush_frame(lines, footer_rows=1)

        k = _read_key()
        if _zoom_key(k) is not None:
            continue
        if k in ("ESC", "BACKSPACE", "0", "m"):
            return None
        if k == "UP":
            idx = max(0, idx - 1)
        elif k == "DOWN":
            idx = min(len(options) - 1, idx + 1)
        elif k == "ENTER":
            chosen = options[idx][1]
            if chosen == Path("__CANCEL__"):
                return None
            if chosen is None:
                custom = _prompt_text_with_esc("TYPE CUSTOM REPORT FOLDER PATH", use_color)
                if not custom:
                    return None
                chosen = Path(custom)
            save_preferred_report_dir(chosen)
            return chosen


def filter_slash_suggestions(buf: str) -> list[tuple[str, str]]:
    q = buf.strip().lstrip("/").lower()
    if not q:
        return SLASH_COMMANDS[:8]
    prefix_hits = [c for c in SLASH_COMMANDS if c[0].lstrip("/").startswith(q)]
    sub_hits = [c for c in SLASH_COMMANDS if c not in prefix_hits and (q in c[0].lower() or q in c[1].lower())]
    return (prefix_hits + sub_hits)[:8]


def run_slash_command_palette(use_color: bool) -> str | None:
    """Zero-flicker `/` command bar with live dropdown suggestions, TAB autocomplete & clamped Up/Down."""
    buf = ""
    sug_idx = 0

    while True:
        matches = filter_slash_suggestions(buf)
        sug_idx = max(0, min(sug_idx, len(matches) - 1)) if matches else 0

        lines = [
            _c(f"  {GORILLA}  QUICK COMMAND BAR  (Live Suggestions + TAB Autocomplete)                  ", STYLE_BANNER, use_color),
            "",
            "  Type letters -> " + _c(" [Tab] ", STYLE_COMMAND, use_color) + " Autocomplete  |  "
            + _c(" [Enter] ", STYLE_GREEN, use_color) + " Run  |  " + _c(" [Esc] ", STYLE_AMBER, use_color) + " Cancel",
            "",
            "    Command:  " + _c(f"  /{buf}_  ", STYLE_COMMAND, use_color),
            "",
            _c("  SUGGESTIONS (Use Up/Down Arrows to pick, or press TAB):", STYLE_CYAN, use_color),
            "",
        ]
        if not matches:
            lines.append("     No exact match — press Backspace or try: plugins, skills, codex, claude, 10m, 24h, save, undo")
        else:
            for i, (cmd_name, cmd_desc) in enumerate(matches):
                if i == sug_idx:
                    lines.append(_focused_row(f"  > {cmd_name:<20}  {cmd_desc}", _viewport_size((120, 30)).columns - 1, use_color))
                else:
                    lines.append(f"       {_c(f'{cmd_name:<20}', STYLE_GREEN, use_color)}  {cmd_desc}")
        _flush_frame(lines)

        k = _read_key(preserve_case=False)
        if k == "ESC":
            return None
        if k == "UP" and matches:
            sug_idx = max(0, sug_idx - 1)
        elif k == "DOWN" and matches:
            sug_idx = min(len(matches) - 1, sug_idx + 1)
        elif k == "TAB" and matches:
            completed = matches[sug_idx][0].lstrip("/")
            if buf.strip().lower() == completed.lower() and sug_idx + 1 < len(matches):
                sug_idx += 1
                completed = matches[sug_idx][0].lstrip("/")
            buf = completed
        elif k == "BACKSPACE":
            if buf:
                buf = buf[:-1]
                sug_idx = 0
            else:
                return None
        elif k == "ENTER":
            typed = buf.strip().lower()
            if matches and (not typed or any(m[0].lstrip("/").startswith(typed) for m in matches)):
                if typed.startswith("analytics ") and not any(m[0].lstrip("/") == typed for m in matches):
                    return typed
                return matches[sug_idx][0].lstrip("/")
            return typed or None
        elif k == "SPACE":
            buf += " "
            sug_idx = 0
        elif len(k) == 1 and k.isprintable() and k != "/":
            buf += k
            sug_idx = 0


def _format_dollar_short(it: DiscoveredItem, use_color: bool) -> str:
    if it.status != "enabled" or it.est_context_tokens == 0:
        return _c("$0.00/mo (OFF)", STYLE_MUTED, use_color)
    mo = it.est_usd_per_month
    if mo < 0.01:
        return _c("<$0.01/mo", STYLE_GREEN, use_color)
    if mo < 0.25:
        return _c(f"~${mo:.2f}/mo", STYLE_GREEN, use_color)
    if mo < 0.65:
        return _c(f"~${mo:.2f}/mo", STYLE_AMBER, use_color)
    return _c(f"~${mo:.2f}/mo", STYLE_RED, use_color)


def _confirm_change(action: str, items: list[DiscoveredItem], use_color: bool) -> bool:
    providers = sorted({item.agent_label for item in items})
    lines = [
        _c(f"  {action} {len(items)} item(s)", STYLE_BANNER, use_color),
        "  Providers: " + ", ".join(providers),
        *[f"    {item.agent_label} · {item.name}" for item in items[:5]],
    ]
    if len(items) > 5:
        lines.append(f"    Plus {len(items) - 5} more.")
    if any(item.item_type == "native_plugin" for item in items):
        lines.append("  Native uninstall uses the provider's registry. PSUA Undo cannot reinstall these plugins.")
    cancel = _c(" > [Enter / Esc] Cancel ", STYLE_FOCUS, use_color)
    confirm = _c("[Y] Confirm change", STYLE_RED, use_color)
    lines += ["", f"  {cancel}  {confirm}"]
    _flush_frame(lines, footer_rows=1)
    return _read_key() == "y"


def _default_tip_for_screen(screen: str) -> str:
    tips = {
        "home": "Move with [Up/Down] and open with [Enter]. [Left/Right] changes sections.",
        "plugins": "[Tab/Shift+Tab] Provider focus   [f] Next pair   [v] Single list",
        "skills": "[Tab/Shift+Tab] Provider focus   [f] Next pair   [v] Single list",
        "costs": "Press E to export, or use Tab to move and Enter to choose.",
        "undo": "Use [Up/Down] + [Enter] to restore any disabled, paused, or recycled item.",
        "help": "Up / Down changes topic. Page Up / Page Down reads more.",
    }
    return tips.get(screen, "")


def _hairline(cols: int, use_color: bool) -> str:
    return "  " + _c("─" * max(1, cols - 5), STYLE_DIVIDER, use_color)


def _footer_surface(text: str, cols: int, use_color: bool, *, success: bool = False) -> str:
    width = max(1, cols - 5)
    role = "footer_success" if success else "footer"
    return "  " + _c(_pad_col(_fit_line(text, width), width), role, use_color)


def _navigation_footer(cols: int, use_color: bool) -> str:
    long = (("Esc", "Back/Abort"), ("0", "Main Menu"), ("←/→", "Sections"),
            ("/", "Commands"), ("+/-", "Text size"), ("z", "Maximize"), ("q", "Quit"))
    short = (("Esc", "Back"), ("0", "Home"), ("←/→", "Tabs"), ("/", "Menu"), ("q", "Quit"))
    width = max(1, cols - 5)
    controls = long if sum(len(key) + len(label) + 5 for key, label in long) <= width else short
    result = "".join(
        _c(f"[{key}]", STYLE_COMMAND, use_color) + _c(f" {label}  ", "footer", use_color)
        for key, label in controls
    )
    if _vis_len(result) > width:
        return _footer_surface("  ".join(f"[{key}] {label}" for key, label in controls), cols, use_color)
    return "  " + result + _c(" " * (width - _vis_len(result)), "footer", use_color)


def _home_usage_rows(providers: dict, use_color: bool) -> list[str]:
    labels = f"  {'AI app':<18} {'Plugins':>9} {'Skills':>9} {'Usage records':>13}"
    rows = [_c(labels, "body_bold", use_color)]
    for agent in ALL_AGENTS:
        data = providers.get(agent, {})
        app = data.get("label", AGENT_LABELS[agent])
        plugins = f"{data.get('plugins_enabled', 0)}/{data.get('plugins_total', 0)}"
        skills = f"{data.get('skills_enabled', 0)}/{data.get('skills_total', 0)}"
        records = data.get("window_calls", 0)
        count = _c(f"{records:>13,}", STYLE_MUTED, use_color) if not records else f"{records:>13,}"
        rows.append(f"  {app:<18} {plugins:>9} {skills:>9} {count}")
    return rows


def _build_top_lines(screen: str, cols: int, use_color: bool) -> list[str]:
    width = max(1, cols - 5)
    title_txt = f"  {GORILLA}  GORILLA PSUA — AI Plugin, Skill & Dollar Cost Manager   |   TEXT SIZE ({_CURRENT_FONT_PX}px): [Ctrl + / Ctrl -] Zoom  [z] Maximize"
    if _vis_len(title_txt) > width:
        title_txt = f"  {GORILLA} GORILLA PSUA   {_CURRENT_FONT_PX}px   Ctrl +/- Zoom   [z] Maximize"
    banner = "  " + _c(_pad_col(_fit_line(title_txt.strip(), width), width), STYLE_BANNER, use_color)
    tabs = [
        ("home", "0. Main Menu"),
        ("plugins", "1. Plugins"),
        ("skills", "2. Skills"),
        ("costs", "3. Dollar Costs"),
        ("undo", "4. Undo"),
        ("help", "5. Guide"),
    ]
    if width < 89:
        compact_labels = ("0 Home", "1 Plugins", "2 Skills", "3 Dollar Costs", "4 Undo", "5 Guide")
        bar = " ".join(
            _c(f"[{label.upper()}]", STYLE_TAB_ACTIVE, use_color) if key == screen else label
            for (key, _), label in zip(tabs, compact_labels)
        )
        guidance = "  [T] Theme  Left/Right: Sections  Tab: Fields  Up/Down"
    else:
        bar = " ".join(
            _c(f" [ * {label.upper()} * ] ", STYLE_TAB_ACTIVE, use_color) if key == screen else f"  {label}  "
            for key, label in tabs
        )
        guidance = "  [T] Theme  |  Left/Right: Sections  |  Tab/Shift+Tab: Fields  |  Up/Down: Scroll"
    div = _hairline(cols, use_color)
    hint = "  " + _c(" [T] Theme ", STYLE_TAB_ACTIVE, use_color) + _c(guidance.removeprefix("  [T] Theme"), STYLE_MUTED, use_color)
    return ["", banner, "  " + bar, hint, div]


def _render_provider_pane_lines(
    pane_agent: str,
    pane_items: list[DiscoveredItem],
    is_active_pane: bool,
    pane_cursor: int,
    selected: set[str],
    col_w: int,
    max_rows: int,
    use_color: bool,
) -> list[str]:
    """Build lines for one AI Provider column in Side-by-Side 2-Provider mode."""
    lbl = AGENT_LABELS.get(pane_agent, pane_agent)
    on_cnt = sum(1 for i in pane_items if i.status == "enabled")
    mo_usd = sum(i.est_usd_per_month for i in pane_items if i.status == "enabled")
    marked_count = sum(i.id in selected for i in pane_items)
    hdr_txt = f" {lbl} ({on_cnt}/{len(pane_items)} ON | ~${mo_usd:.2f}/mo | {marked_count} marked)"
    if is_active_pane:
        hdr = _c(_pad_col(">> ACTIVE PANEL: " + hdr_txt, col_w), STYLE_TAB_ACTIVE, use_color)
    else:
        hdr = _c(_pad_col("   " + hdr_txt, col_w), STYLE_COMMAND, use_color)

    out = [hdr]
    if not pane_items:
        out.append(_pad_col(_c("   No items loaded for this app.", STYLE_MUTED, use_color), col_w))
        while len(out) < max_rows + 2:
            out.append(" " * col_w)
        return out

    cur = max(0, min(pane_cursor, len(pane_items) - 1))
    page_num = (cur // max_rows) + 1
    tot_pages = max(1, (len(pane_items) + max_rows - 1) // max_rows)
    start = (page_num - 1) * max_rows
    end = min(len(pane_items), start + max_rows)

    pos_tag = "TOP" if cur == 0 else ("END" if cur == len(pane_items) - 1 else f"#{cur + 1}")
    out.append(_pad_col(_c(f"   Item {cur + 1}/{len(pane_items)} [{pos_tag}] (Page {page_num}/{tot_pages})", STYLE_MUTED, use_color), col_w))

    name_w = max(14, col_w - 30)
    for idx in range(start, end):
        it = pane_items[idx]
        mark = "[x]" if it.id in selected else ("[ ]" if it.removable else "[–]")
        st = "NATIVE" if it.item_type == "native_plugin" else (
            "MANAGED" if not it.removable and it.status != "builtin" else
            "ON" if it.status == "enabled" else it.status.upper()
        )
        st_c = STYLE_GREEN if it.status == "enabled" else (STYLE_MAGENTA if it.status == "builtin" else STYLE_MUTED)
        badge = _c(f"[{st:<7}]", st_c, use_color)
        d_str = _format_dollar_short(it, use_color)
        short_n = it.name[:name_w]

        if is_active_pane and idx == cur:
            row = _focused_row(f" >> {mark} [{st:<7}] {short_n:<{name_w}} {_format_dollar_short(it, False)}", col_w, use_color)
        else:
            row = f"     {mark} {badge} {short_n:<{name_w}} {d_str}"
        out.append(_pad_col(row, col_w))

    while len(out) < max_rows + 2:
        out.append(" " * col_w)
    return out


def run_tui(sandbox: Path | None = None, user_home: Path | None = None) -> int:
    """Launch Flicker-Free, Epilepsy-Safe, Zoomable, 2-Column Side-by-Side TUI."""
    global _WINDOWS_INPUT, _ACTIVE_THEME, _PAINT_SURFACE
    use_color = enable_ansi_and_utf8()
    previous_theme, previous_surface = _ACTIVE_THEME, _PAINT_SURFACE
    _ACTIVE_THEME = load_theme(_theme_path(sandbox, user_home))
    _PAINT_SURFACE = use_color
    toggle_window_maximize(force_maximize=True)
    try:
        if sys.platform == "win32":
            from .win_console import ConsoleInput

            try:
                _WINDOWS_INPUT = ConsoleInput()
            except OSError:
                _WINDOWS_INPUT = None
        asking.flush_typed()  # a key pressed before the screen stood there chooses nothing
        _enter_alt_screen()
        set_console_font_size(_CURRENT_FONT_PX)
        return _run_tui_loop(sandbox=sandbox, user_home=user_home, use_color=use_color)
    except KeyboardInterrupt:
        return 130
    finally:
        if _WINDOWS_INPUT is not None:
            _WINDOWS_INPUT.restore()
            _WINDOWS_INPUT = None
        _leave_alt_screen()
        _ACTIVE_THEME, _PAINT_SURFACE = previous_theme, previous_surface


def _run_tui_loop(sandbox: Path | None, user_home: Path | None, use_color: bool) -> int:
    global _ACTIVE_THEME
    screen = "home"
    history: list[str] = []
    home_cursor = 0
    cursor = 0
    pair_idx = 0
    active_col = 0  # 0 = Left Provider Column, 1 = Right Provider Column
    cursors_by_col = [0, 0]
    split_view = True
    single_filter_idx = 0
    cost_scroll = 0
    cost_focus = "e"
    undo_cursor = 0
    help_card_idx = 0
    help_scroll = 0
    window_spec = "24h"
    show_ladder = False
    selected: set[str] = set()
    undo_selected: set[str] = set()
    status_msg = _default_tip_for_screen("home")

    items: list[DiscoveredItem] = []
    analytics_data: dict[str, Any] = {}

    def _navigate_to(target: str, custom_status: str | None = None) -> None:
        nonlocal screen, cursor, cost_scroll, cost_focus, status_msg
        if target != screen:
            history.append(screen)
            screen = target
            cursor = 0
            cursors_by_col[0] = 0
            cursors_by_col[1] = 0
            cost_scroll = 0
            cost_focus = "e"
        status_msg = custom_status if custom_status else _default_tip_for_screen(target)

    def _go_back() -> None:
        nonlocal screen, status_msg
        if history:
            screen = history.pop()
            status_msg = f"Back at {screen.capitalize()}. " + _default_tip_for_screen(screen)
        elif screen != "home":
            screen = "home"
            status_msg = _default_tip_for_screen("home")
        else:
            status_msg = "At 0. Main Menu. Press [Tab] for Tabs, [+]/[-] for Text Size, or [q] to exit."

    def _refresh_all(win_spec: str, ladder: bool, rescan_items: bool = True) -> bool:
        nonlocal items, analytics_data, status_msg, window_spec, show_ladder
        try:
            if rescan_items or not items:
                items = discover_all(
                    sandbox=sandbox,
                    user_home=user_home,
                    progress=lambda ap, dt, el, dn, tot: render_abortable_progress(ap, dt, el, dn, tot, use_color),
                )
            analytics_data = compute_analytics(
                items,
                window_spec=win_spec,
                sandbox=sandbox,
                user_home=user_home,
                include_ladder=ladder,
                progress=lambda ap, dt, el, dn, tot: render_abortable_progress(ap, dt, el, dn, tot, use_color),
            )
            window_spec = analytics_data.get("primary_window", win_spec)
            show_ladder = ladder
            return True
        except ScanAborted:
            status_msg = f"{GORILLA} Scan aborted cleanly by [Esc] — ready for your next choice!"
            return False

    def _change_theme() -> None:
        nonlocal status_msg
        global _ACTIVE_THEME
        selection = _choose_theme(_ACTIVE_THEME, use_color)
        if selection is None:
            return
        try:
            save_theme(_theme_path(sandbox, user_home), selection)
        except OSError:
            status_msg = "Could not save the theme. Your current theme is still active."
            return
        _ACTIVE_THEME = selection
        status_msg = f"Theme saved: {THEMES[selection]['name']}."

    def _export_current_report() -> None:
        nonlocal status_msg
        if not analytics_data:
            status_msg = "There is no report to save yet. Choose a period to read usage."
            return
        selected_format = _choose_report_format(window_spec, use_color)
        if selected_format is None:
            status_msg = "Export cancelled."
            return
        out_dir = ask_report_dir_interactive(user_home=user_home, use_color=use_color)
        if out_dir is None:
            status_msg = "Export cancelled."
            return
        try:
            file_format, summary = selected_format
            report = summarize_report(analytics_data) if summary else analytics_data
            saved_path = save_report(report, out_dir, fmt=file_format)
            status_msg = f"Report saved to: {saved_path}"
        except OSError as exc:
            status_msg = f"Could not save the report. {exc.strerror or exc}"

    _refresh_all(window_spec, show_ladder, rescan_items=True)

    home_cards = [
        ("1. Plugins", "Manage installed plugins", "plugins"),
        ("2. Skills", "Manage installed skills", "skills"),
        ("3. Dollar Costs", "Review estimates by app and period", "costs"),
        ("4. Export Report", "Choose a file format and destination", "save_now"),
        ("5. Undo / Restore", "Restore supported local changes", "undo"),
        ("6. Guide", "Learn the controls by task", "help"),
        ("7. Theme", "Choose colors for the whole app", "theme"),
    ]

    provider_filters = ["all", *ALL_AGENTS]

    while True:
        cols, rows = _viewport_size((132, 34))
        wide_ok = cols >= 104
        col_w = max(46, (cols - 9) // 2)
        list_rows = max(1, min(12, rows - 19))
        frame: list[str] = _build_top_lines(screen, cols, use_color)

        providers = analytics_data.get("providers", {})
        action_lines: list[str] = []

        # ==================== SCREEN 0: MAIN MENU (2-COLUMN SIDE-BY-SIDE PROVIDER GRID!) ====================
        if screen == "home":
            frame.append("  Main menu  " + _command_hint("Enter", "Open", use_color, primary=True) + "  Up / Down: Move")
            for idx, (title, subtitle, _target) in enumerate(home_cards):
                focused = idx == home_cursor
                row = f"  {'>' if focused else ' '} {title:<20} {subtitle}"
                frame.append(_inset_focus_row(row, cols, use_color) if focused else row)
            if rows >= 22:
                frame.append("")
            cur_w = describe_period(window_spec)
            frame.append(_c(f"  Usage records by app  ·  Last {cur_w}", "body_bold", use_color))

            frame.extend(_home_usage_rows(providers, use_color))

        # ==================== SCREENS 1 & 2: PLUGINS / SKILLS (2 PROVIDERS SIDE-BY-SIDE!) ====================
        elif screen in ("plugins", "skills"):
            target_kind = "plugin" if screen == "plugins" else "skill"
            all_kind = [i for i in items if i.kind == target_kind]

            frame.extend([
                "  " + _command_hint("Enter", "Details", use_color, primary=True)
                + _command_hint("Space", "Mark one", use_color) + _command_hint("R", "Remove", use_color),
                "  " + _command_hint("A / Ctrl+A", "Mark all in column", use_color)
                + _command_hint("N", "Clear", use_color) + _command_hint("U", "Undo", use_color),
            ])

            if split_view and wide_ok:
                left_ag, right_ag = _PROVIDER_PAIRS[pair_idx]
                left_items = [i for i in all_kind if i.agent == left_ag]
                right_items = [i for i in all_kind if i.agent == right_ag]
                cursors_by_col[0] = max(0, min(cursors_by_col[0], max(0, len(left_items) - 1)))
                cursors_by_col[1] = max(0, min(cursors_by_col[1], max(0, len(right_items) - 1)))

                pair_badges = []
                for pi, (la, ra) in enumerate(_PROVIDER_PAIRS):
                    plbl = f"{AGENT_LABELS[la]} + {AGENT_LABELS[ra]}"
                    pair_badges.append(_c(f" [{plbl}] ", STYLE_TAB_ACTIVE, use_color) if pi == pair_idx else plbl)
                frame.append("  [Tab / Shift+Tab] Change provider   [f] Next pair   [v] Single list")
                frame.append("  " + "   ".join(pair_badges))

                left_lines = _render_provider_pane_lines(left_ag, left_items, active_col == 0, cursors_by_col[0], selected, col_w, list_rows, use_color)
                right_lines = _render_provider_pane_lines(right_ag, right_items, active_col == 1, cursors_by_col[1], selected, col_w, list_rows, use_color)
                for l_ln, r_ln in zip(left_lines, right_lines):
                    gutter = _c("  │  ", STYLE_DIVIDER, use_color)
                    frame.append(f"  {l_ln}{gutter}{r_ln}")

                foc_list = left_items if active_col == 0 else right_items
                foc_cur = cursors_by_col[active_col]
                if foc_list:
                    cur_it = foc_list[foc_cur]
                    lock_n = "" if cur_it.removable else " [Manage in provider]"
                    frame.append(_c(f"  Focused ({cur_it.agent_label} → {cur_it.name}): {(cur_it.description or 'Bundle') + lock_n}", STYLE_CYAN, use_color))
                active_pane_items = foc_list
            else:
                cur_filter = provider_filters[single_filter_idx]
                active_pane_items = [i for i in all_kind if (cur_filter == "all" or i.agent == cur_filter)]
                cursor = max(0, min(cursor, max(0, len(active_pane_items) - 1)))
                flbl = "ALL 6 APPS" if cur_filter == "all" else AGENT_LABELS[cur_filter]
                frame.append(f"  SINGLE LIST ({_c('[f] Filter: ' + flbl, STYLE_AMBER, use_color)} | {_c('[v] Side-by-Side 2-App View', STYLE_GREEN, use_color)})")
                if not active_pane_items:
                    frame.append(f"    No {screen} for {flbl}. Press [f] for next app or [v] for Side-by-Side view.")
                else:
                    page_num = (cursor // list_rows) + 1
                    tot_p = max(1, (len(active_pane_items) + list_rows - 1) // list_rows)
                    start = (page_num - 1) * list_rows
                    end = min(len(active_pane_items), start + list_rows)
                    pos_tag = "TOP OF LIST" if cursor == 0 else ("END OF LIST" if cursor == len(active_pane_items) - 1 else f"Item {cursor + 1}")
                    frame.append(_c(f"  {pos_tag} ({cursor + 1} of {len(active_pane_items)} — Page {page_num}/{tot_p})", STYLE_MUTED, use_color))
                    for idx in range(start, end):
                        it = active_pane_items[idx]
                        mark = "[x]" if it.id in selected else ("[ ]" if it.removable else "[–]")
                        st_c = STYLE_GREEN if it.status == "enabled" else (STYLE_MAGENTA if it.status == "builtin" else STYLE_MUTED)
                        status = "NATIVE" if it.item_type == "native_plugin" else (
                            "MANAGED" if not it.removable and it.status != "builtin" else it.status.upper()
                        )
                        detail = f"{it.name:<30} | {it.agent_label:<16} | "
                        if idx == cursor:
                            row = f"  >> {mark} [{status:<8}] {detail}{_format_dollar_short(it, False)}"
                            frame.append(_inset_focus_row(row, cols, use_color))
                        else:
                            badge = _c(f"[{status:<8}]", st_c, use_color)
                            frame.append(f"    {mark} {badge} {detail}{_format_dollar_short(it, use_color)}")

            count = sum(i.id in selected for i in all_kind)
            available = sum(i.removable for i in active_pane_items)
            action_lines = [f"  Marked: {count}  |  {available} can be changed in this column"]

        # ==================== SCREEN 3: DOLLAR COSTS ====================
        elif screen == "costs":
            win_rows = analytics_data.get("windows", [])
            primary = win_rows[0] if win_rows else {}
            priced = primary.get("priced_calls", 0)
            total = primary.get("measured_calls", 0)
            compare = "Usage by app" if show_ladder else "Compare periods"
            export = _cost_action_label("e", "EXPORT REPORT", cost_focus, use_color)
            guide = "Tab / Shift+Tab: Move   Enter: Open" if cols >= 64 else "Tab: Move   Enter: Open"
            period = _c(f"Last {describe_period(window_spec)}", "body_bold", use_color)
            choose = _cost_action_label("p", "Choose period", cost_focus, use_color)
            steps = " ".join(
                _cost_action_label(key, label, cost_focus, use_color)
                for key, label in (("b", "Shorter"), ("w", "Longer"), ("l", compare))
            )
            frame.extend([
                f"  {export}  {guide}",
                f"  Report period   {period}   {choose}",
                f"  {steps}",
            ])
            if rows >= 24:
                frame.append("")
            frame.extend([
                "  Actual amount paid   Unavailable (billing data needed)",
                f"  Estimated API value  {format_api_estimate(primary.get('measured_cost_usd', 0), priced)}",
                f"  Records with an estimate  {priced:,} of {total:,}",
                "  Estimate uses published rates for recorded tokens.",
            ])
            if show_ladder:
                comparisons = sorted(win_rows, key=lambda row: row["seconds"])
                compact_comparison = rows < 23
                cost_page_rows = max(1, rows - len(frame) - (7 if compact_comparison else 8))
                max_cost_scroll = max(0, len(comparisons) - cost_page_rows)
                cost_scroll = min(cost_scroll, max_cost_scroll)
                end = min(cost_scroll + cost_page_rows, len(comparisons))
                if compact_comparison:
                    frame.append("  Periods overlap. * Report period. ↑/↓ Scroll")
                else:
                    frame.append("  Periods overlap. * marks the report period.")
                    frame.append(f"  Up / Down to scroll  ({cost_scroll + 1}–{end} of {len(comparisons)})")
                frame.append(f"  {'Period':<17} {'Priced / records':>17}  {'API estimate':>13}")
                for row in comparisons[cost_scroll:end]:
                    label = describe_period(row["window"])
                    coverage = f"{row['priced_calls']:,} / {row['measured_calls']:,}"
                    amount = format_api_estimate(row["measured_cost_usd"], row["priced_calls"])
                    marker = "*" if row is primary else " "
                    frame.append(f"  {marker}{label:<16} {coverage:>17}  {amount:>13}")
            else:
                cost_page_rows = max(1, rows - len(frame) - 7)
                max_cost_scroll = max(0, len(ALL_AGENTS) - cost_page_rows)
                cost_scroll = min(cost_scroll, max_cost_scroll)
                end = min(cost_scroll + cost_page_rows, len(ALL_AGENTS))
                if max_cost_scroll:
                    frame.append(f"  Up / Down to scroll  ({cost_scroll + 1}–{end} of {len(ALL_AGENTS)})")
                frame.append(f"  {'AI app':<21} {'Priced / records':>17}  {'API estimate':>13}")
                for agent in ALL_AGENTS[cost_scroll:end]:
                    row = primary.get("by_agent", {}).get(agent, {})
                    count = row.get("calls", 0)
                    usable = row.get("priced_calls", 0)
                    coverage = f"{usable:,} / {count:,}"
                    amount = format_api_estimate(row.get("cost_usd", 0), usable)
                    frame.append(f"  {AGENT_LABELS[agent]:<21} {coverage:>17}  {amount:>13}")

        # ==================== SCREEN 4: UNDO ====================
        elif screen == "undo":
            entries = list_undo(state_dir=sandbox)
            frame.append("  Restore earlier changes")
            if not entries:
                frame.append("    No changes to restore here. Provider uninstalls do not appear in this list.")
            else:
                frame.extend([
                    "  " + _command_hint("Enter", "Restore marked or focused", use_color, primary=True),
                    "  " + _command_hint("Space", "Mark one", use_color)
                    + _command_hint("A", "Mark all", use_color) + _command_hint("N", "Clear", use_color),
                ])
                undo_cursor = max(0, min(undo_cursor, len(entries) - 1))
                first = undo_cursor // list_rows * list_rows
                frame.append(f"  Change {undo_cursor + 1} of {len(entries)}")
                for idx, e in enumerate(entries[first:first + list_rows], start=first):
                    names = ", ".join(e.get("item_names") or [r.get("name", r.get("id", "")) for r in e.get("records", [])])
                    short_names = (names[:42] + "...") if len(names) > 45 else names
                    ts_short = e.get("timestamp", "")[:19].replace("T", " ")
                    mark = "[x]" if e["op_id"] in undo_selected else "[ ]"
                    row_str = f"{mark} [{e['action'].upper():<7}] {short_names:<46} ({ts_short})"
                    row = f"  {'>' if idx == undo_cursor else ' '} {row_str}"
                    frame.append(_inset_focus_row(row, cols, use_color) if idx == undo_cursor else row)
            if entries:
                action_lines = [f"  Marked for restore: {len(undo_selected)}"]

        # ==================== SCREEN 5: VISUAL GUIDE (2 CARDS SIDE-BY-SIDE OR CLAMPED UP/DOWN!) ====================
        elif screen == "help":
            card = HELP_CARDS[help_card_idx]
            frame.append("  " + _c(f" Topic {help_card_idx + 1} of {len(HELP_CARDS)} · {card['title']} ", STYLE_TAB_ACTIVE, use_color))
            frame.append("  " + _command_hint("Up / Down", "Change topic", use_color, primary=True)
                         + _command_hint("F2", "Copy text", use_color))
            frame.append("")
            frame.append("  " + card["subtitle"])
            frame.append("")
            guide_lines = []
            for key_label, explanation in card["rows"]:
                guide_lines.append(f"  {_c(key_label, STYLE_CYAN, use_color)}")
                guide_lines.extend(f"    {line}" for line in textwrap.wrap(explanation, width=max(20, cols - 6)))
            guide_page = max(1, rows - 14)
            help_scroll = min(help_scroll, max(0, len(guide_lines) - guide_page))
            frame.extend(guide_lines[help_scroll:help_scroll + guide_page])
            action_lines = []
            if len(guide_lines) > guide_page:
                action_lines.append(f"  Page Up / Page Down: Read more ({help_scroll + 1}–{min(help_scroll + guide_page, len(guide_lines))} of {len(guide_lines)})")

        # Keep status and actions at the bottom, separate from the scrolling body.
        frame.extend(action_lines)
        frame.append(_hairline(cols, use_color))
        saved = status_msg.startswith(("Report saved to: ", "Theme saved: "))
        frame.append(_footer_surface(status_msg, cols, use_color, success=saved))
        frame.append(_navigation_footer(cols, use_color))
        copy_help = "F2: Copy text   Ctrl+Shift+A: Select text   Ctrl+Shift+C: Copy"
        if len(copy_help) > cols - 5:
            copy_help = "F2 Copy text  Ctrl+Shift+A Select  Ctrl+Shift+C Copy"
        frame.append(_footer_surface(copy_help, cols, use_color))

        _flush_frame(frame, footer_rows=4 + len(action_lines), dock_footer=True)

        key = _read_key()
        if key == "q":
            return 0
        if key == "t":
            _change_theme()
            continue
        if key in ("F2", "SELECT_TEXT", "COPY_TEXT"):
            displayed = _LAST_FRAME[1] if _LAST_FRAME is not None else frame
            status_msg = _copy_screen(displayed, use_color, copy_now=key == "COPY_TEXT")
            continue
        if (key == "UNDO" or key == "u") and screen != "undo":
            _navigate_to("undo")
            continue

        # LIVE FONT ZOOM ([+] / [-]) & WINDOW MAXIMIZE ([z]) ON ANY SCREEN!
        if (zoom_status := _zoom_key(key)) is not None:
            status_msg = zoom_status
            continue
        if key == "z":
            status_msg = toggle_window_maximize()
            continue

        if key in ("TAB", "SHIFT_TAB", "c") and screen in ("plugins", "skills") and split_view and wide_ok:
            active_col = 1 - active_col
            agent = _PROVIDER_PAIRS[pair_idx][active_col]
            status_msg = f"Focused {'LEFT' if active_col == 0 else 'RIGHT'} panel: {AGENT_LABELS[agent]}"
            continue
        if screen == "costs" and key in ("TAB", "SHIFT_TAB"):
            offset = 1 if key == "TAB" else -1
            cost_focus = _COST_ACTIONS[(_COST_ACTIONS.index(cost_focus) + offset) % len(_COST_ACTIONS)]
            continue
        if key in ("?", "F1"):
            if screen == "help":
                _go_back()
            else:
                _navigate_to("help")
            continue

        if key in ("TAB", "RIGHT"):
            cur_i = _SCREEN_ORDER.index(screen)
            _navigate_to(_SCREEN_ORDER[(cur_i + 1) % len(_SCREEN_ORDER)])
            continue
        if key in ("SHIFT_TAB", "LEFT"):
            cur_i = _SCREEN_ORDER.index(screen)
            _navigate_to(_SCREEN_ORDER[(cur_i - 1) % len(_SCREEN_ORDER)])
            continue

        if key in ("0", "m"):
            _navigate_to("home")
            continue
        if key in ("ESC", "BACKSPACE"):
            _go_back()
            continue

        if key in ("1", "2", "3", "4", "5") and screen != "home":
            target_map = {"1": "plugins", "2": "skills", "3": "costs", "4": "undo", "5": "help"}
            _navigate_to(target_map[key])
            continue

        if key == "/":
            chosen_cmd = run_slash_command_palette(use_color)
            if chosen_cmd is None:
                status_msg = "Command cancelled — right back where you were."
                continue
            cmd = chosen_cmd.lstrip("/").lower()
            if cmd in ("menu", "home", "main"):
                _navigate_to("home")
            elif cmd == "back":
                _go_back()
            elif cmd in ("theme", "themes"):
                _change_theme()
            elif cmd in ("list", "list plugins", "check plugins", "plugins"):
                _navigate_to("plugins")
            elif cmd in ("list skills", "check skills", "skills"):
                _navigate_to("skills")
            elif cmd.startswith("filter"):
                arg = cmd.replace("filter", "").strip()
                split_view = False
                single_filter_idx = 0
                for idx_f, fk in enumerate(provider_filters):
                    if arg and (arg in fk or arg in AGENT_LABELS.get(fk, "").lower()):
                        single_filter_idx = idx_f
                        break
                if screen not in ("plugins", "skills"):
                    _navigate_to("plugins")
                fl = "ALL 6 APPS" if single_filter_idx == 0 else AGENT_LABELS[provider_filters[single_filter_idx]]
                status_msg = f"Single-list filter set to: {fl} (Press [v] anytime for Side-by-Side 2-App view)"
            elif cmd == "ladder":
                if _refresh_all(window_spec, True, rescan_items=False):
                    cost_scroll = 0
                    _navigate_to("costs", "Use Up and Down to compare periods.")
            elif cmd.startswith(("show", "analytics")):
                arg = cmd.replace("show", "").replace("analytics", "").strip() or "24h"
                try:
                    if _refresh_all(arg, show_ladder, rescan_items=False):
                        cost_scroll = 0
                        _navigate_to("costs", f"Showing the last {describe_period(window_spec)}.")
                except ValueError as exc:
                    status_msg = str(exc)
            elif cmd in ("save", "save report", "export", "export report"):
                _export_current_report()
            elif cmd == "undo":
                entries = list_undo(state_dir=sandbox)
                if not entries:
                    _navigate_to("undo", "Nothing to undo yet — all items are untouched.")
                else:
                    res = undo_operation(state_dir=sandbox)
                    _refresh_all(window_spec, show_ladder, rescan_items=True)
                    status = f"Restored: {res['undone_op_id']}" if res["ok"] else res["message"]
                    _navigate_to("undo", status)
            elif cmd in ("help", "man", "?"):
                _navigate_to("help")
            elif cmd in ("q", "quit", "exit"):
                return 0
            continue

        # ==================== CLAMPED SCREEN-SPECIFIC CONTROLS (NEVER LOOPS INFINITELY!) ====================
        if screen == "home":
            if key == "UP":
                home_cursor = max(0, home_cursor - 1)
            elif key == "DOWN":
                home_cursor = min(len(home_cards) - 1, home_cursor + 1)
            elif key == "HOME_KEY":
                home_cursor = 0
            elif key == "END_KEY":
                home_cursor = len(home_cards) - 1
            elif key in ("1", "2", "3", "4", "5", "6", "7"):
                home_cursor = int(key) - 1
                key = "ENTER"
            if key == "ENTER":
                dest = home_cards[home_cursor][2]
                if dest == "save_now":
                    _export_current_report()
                elif dest == "theme":
                    _change_theme()
                else:
                    _navigate_to(dest)

        elif screen in ("plugins", "skills"):
            target_kind = "plugin" if screen == "plugins" else "skill"
            all_kind = [i for i in items if i.kind == target_kind]
            if split_view and wide_ok:
                la, ra = _PROVIDER_PAIRS[pair_idx]
                cur_list = [i for i in all_kind if i.agent == (la if active_col == 0 else ra)]
            else:
                cf = provider_filters[single_filter_idx]
                cur_list = [i for i in all_kind if (cf == "all" or i.agent == cf)]

            if key == "v":
                split_view = not split_view
                status_msg = "Switched to 2-Provider Side-by-Side View!" if split_view else "Switched to Single Full-Width List!"
            elif key == "f":
                if split_view and wide_ok:
                    pair_idx = (pair_idx + 1) % len(_PROVIDER_PAIRS)
                    cursors_by_col = [0, 0]
                    la, ra = _PROVIDER_PAIRS[pair_idx]
                    status_msg = f"Showing Side-by-Side: {AGENT_LABELS[la]}  ||  {AGENT_LABELS[ra]}"
                else:
                    single_filter_idx = (single_filter_idx + 1) % len(provider_filters)
                    cursor = 0
            elif key == "UP" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = max(0, cursors_by_col[active_col] - 1)
                else:
                    cursor = max(0, cursor - 1)
            elif key == "DOWN" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = min(len(cur_list) - 1, cursors_by_col[active_col] + 1)
                else:
                    cursor = min(len(cur_list) - 1, cursor + 1)
            elif key == "PGUP" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = max(0, cursors_by_col[active_col] - list_rows)
                else:
                    cursor = max(0, cursor - list_rows)
            elif key == "PGDN" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = min(len(cur_list) - 1, cursors_by_col[active_col] + list_rows)
                else:
                    cursor = min(len(cur_list) - 1, cursor + list_rows)
            elif key == "HOME_KEY" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = 0
                else:
                    cursor = 0
            elif key == "END_KEY" and cur_list:
                if split_view and wide_ok:
                    cursors_by_col[active_col] = len(cur_list) - 1
                else:
                    cursor = len(cur_list) - 1
            elif key in ("SPACE", "ENTER") and cur_list:
                c_i = cursors_by_col[active_col] if (split_view and wide_ok) else cursor
                it = cur_list[max(0, min(c_i, len(cur_list) - 1))]
                if key == "ENTER":
                    status_msg = f"{it.name} · {it.agent_label} · {it.description or it.status}"
                elif not it.removable:
                    status_msg = f"{it.name} cannot be marked for removal. Tab switches provider."
                elif it.id in selected:
                    selected.remove(it.id)
                else:
                    selected.add(it.id)
            elif key in ("a", "MARK_ALL"):
                visible_ids = {it.id for it in cur_list if it.removable}
                selected.update(visible_ids)
                status_msg = (f"Marked {len(visible_ids)} items in this column." if visible_ids else
                              "This column has no items you can remove. Tab switches provider.")
            elif key == "n":
                selected.difference_update(item.id for item in all_kind)
                status_msg = "Cleared all marks on this screen."
            elif key == "k" and cur_list:
                if not selected:
                    status_msg = "First press [Space] to check [x] the essential items you want to KEEP!"
                else:
                    to_disable = [i for i in cur_list if i.id not in selected and i.status == "enabled"
                                  and i.removable and i.item_type != "native_plugin"]
                    if not to_disable:
                        status_msg = "No unmarked local items can be disabled in this panel."
                    elif not _confirm_change("Disable unmarked items", to_disable, use_color):
                        status_msg = "Cancelled. No items changed."
                    else:
                        result = apply_action(to_disable, "disable", state_dir=sandbox, user_home=user_home)
                        _refresh_all(window_spec, show_ladder, rescan_items=True)
                        changed = sum(record["ok"] for record in result["results"])
                        status_msg = f"Turned off {changed} of {len(to_disable)} extras. (Undo in Tab 4)"
                        if not result["ok"]:
                            reason = next(record["message"] for record in result["results"] if not record["ok"])
                            status_msg = f"{status_msg} {reason}"
                        selected.clear()
            elif key in ("b", "d", "p", "r") and cur_list:
                act_map = {"b": "backup", "d": "disable", "p": "pause", "r": "remove"}
                c_i = cursors_by_col[active_col] if (split_view and wide_ok) else cursor
                chosen = [i for i in all_kind if i.id in selected] or [cur_list[max(0, min(c_i, len(cur_list) - 1))]]
                if key == "r" and not _confirm_change("Remove selected items", chosen, use_color):
                    status_msg = "Cancelled. No items changed."
                    continue
                res = apply_action(chosen, act_map[key], state_dir=sandbox, user_home=user_home)
                selected.clear()
                if act_map[key] == "backup":
                    status_msg = f"Backed up {res.get('count', 0)} item(s) to Markdown on Desktop!"
                else:
                    _refresh_all(window_spec, show_ladder, rescan_items=True)
                    changed = sum(record["ok"] for record in res["results"])
                    status_msg = f"{act_map[key].capitalize()}: {changed} of {len(chosen)} item(s) changed."
                    if res.get("op_id"):
                        status_msg += " Local changes are in Undo."
                    if any(record.get("native_provider") for record in res["results"]):
                        status_msg += " Provider uninstall verified."
                    if not res["ok"]:
                        reason = next(record["message"] for record in res["results"] if not record["ok"])
                        status_msg = f"{status_msg} {reason}"

        elif screen == "costs":
            if key == "ENTER":
                key = cost_focus
            elif key == "s":
                key = "e"
            if key in _COST_ACTIONS:
                cost_focus = key
            if key == "UP":
                cost_scroll = max(0, cost_scroll - 1)
            elif key == "DOWN":
                cost_scroll = min(max_cost_scroll, cost_scroll + 1)
            elif key == "PGUP":
                cost_scroll = max(0, cost_scroll - cost_page_rows)
            elif key == "PGDN":
                cost_scroll = min(max_cost_scroll, cost_scroll + cost_page_rows)
            elif key in ("p", "b", "w"):
                target = _choose_cost_period(window_spec, use_color) if key == "p" else _adjacent_cost_period(window_spec, key)
                if target is None:
                    status_msg = {
                        "p": "Kept the current report period.",
                        "b": "You are at the shortest preset period.",
                        "w": "You are at the longest preset period.",
                    }[key]
                elif target != window_spec and _refresh_all(target, show_ladder, rescan_items=False):
                    cost_scroll = 0
                    status_msg = f"Showing the last {describe_period(window_spec)}."
            elif key == "l":
                if _refresh_all(window_spec, not show_ladder, rescan_items=False):
                    cost_scroll = 0
                    status_msg = "Use Up and Down to compare periods." if show_ladder else "Showing usage by app."
            elif key == "e":
                _export_current_report()

        elif screen == "undo":
            entries = list_undo(state_dir=sandbox)
            if key == "UP" and entries:
                undo_cursor = max(0, undo_cursor - 1)
            elif key == "DOWN" and entries:
                undo_cursor = min(len(entries) - 1, undo_cursor + 1)
            elif key == "SPACE" and entries:
                op = entries[min(undo_cursor, len(entries) - 1)]["op_id"]
                undo_selected.symmetric_difference_update({op})
            elif key in ("a", "MARK_ALL"):
                undo_selected.update(entry["op_id"] for entry in entries)
            elif key == "n":
                undo_selected.clear()
            elif key in ("u", "UNDO", "ENTER"):
                if not entries:
                    status_msg = "Nothing to undo right now — zero rescan!"
                else:
                    chosen = [e["op_id"] for e in entries if e["op_id"] in undo_selected]
                    chosen = chosen or [entries[min(undo_cursor, len(entries) - 1)]["op_id"]]
                    restored_count = 0
                    blocked = 0
                    for operation in chosen:
                        res = undo_operation(op_id=operation, state_dir=sandbox)
                        restored_count += len(res.get("restored", []))
                        if res["ok"]:
                            undo_selected.discard(operation)
                        else:
                            blocked += 1
                    if restored_count:
                        _refresh_all(window_spec, show_ladder, rescan_items=True)
                    status_msg = f"Restored {restored_count} item(s)."
                    if blocked:
                        status_msg += f" {blocked} change(s) are still available to retry."

        elif screen == "help":
            if key in ("PGUP", "PGDN"):
                help_scroll = max(0, help_scroll + (guide_page if key == "PGDN" else -guide_page))
            elif key == "HOME_KEY":
                help_card_idx = 0
                help_scroll = 0
            elif key == "END_KEY":
                help_card_idx = len(HELP_CARDS) - 1
                help_scroll = 0
            elif key == "UP":
                help_card_idx = max(0, help_card_idx - 1)
                help_scroll = 0
            elif key in ("DOWN", "SPACE", "ENTER"):
                help_card_idx = min(len(HELP_CARDS) - 1, help_card_idx + 1)
                help_scroll = 0
