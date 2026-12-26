"""Terminal interface with in-place redraw, clamped scrolling, and provider comparison."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import textwrap
from functools import partial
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


def _font_types():
    """The ctypes pieces the console font calls need (Windows only)."""
    import ctypes
    from ctypes import wintypes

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

    return ctypes, wintypes, COORD, CONSOLE_FONT_INFOEX


def _font_api(ctypes, wintypes, info_type):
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
        function.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(info_type)]
    return api


def _font_face_took(api, ctypes, handle, cfi, face) -> bool:
    return bool(api.SetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi))
                and api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi))
                and cfi.FaceName.casefold() == face.casefold() and cfi.FontFamily & 0x04)


def _try_font_faces(api, ctypes, handle, cfi, coord_type, info_type, clamped: int) -> None:
    """Try Consolas, then Lucida Console; put the original font back when neither takes."""
    global _CURRENT_FONT_PX
    original = info_type.from_buffer_copy(cfi)
    for face in ("Consolas", "Lucida Console"):
        cfi.nFont = 0
        cfi.dwFontSize = coord_type(0, clamped)
        cfi.FontFamily = 0x36  # Modern, fixed-pitch TrueType.
        cfi.FontWeight = 400
        cfi.FaceName = face
        if _font_face_took(api, ctypes, handle, cfi, face):
            _CURRENT_FONT_PX = cfi.dwFontSize.Y
            return
    api.SetCurrentConsoleFontEx(handle, False, ctypes.byref(original))


def _resize_font_windows(clamped: int) -> None:
    global _CURRENT_FONT_PX, _WINDOWS_CELL
    ctypes, wintypes, coord_type, info_type = _font_types()
    api = _font_api(ctypes, wintypes, info_type)
    cfi = info_type()
    cfi.cbSize = ctypes.sizeof(cfi)
    handle = api.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return
    try:
        if api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi)):
            _CURRENT_FONT_PX = cfi.dwFontSize.Y or _CURRENT_FONT_PX
            _try_font_faces(api, ctypes, handle, cfi, coord_type, info_type, clamped)
            if api.GetCurrentConsoleFontEx(handle, False, ctypes.byref(cfi)):
                _WINDOWS_CELL = (cfi.dwFontSize.X, cfi.dwFontSize.Y)
    finally:
        api.CloseHandle(handle)


def set_console_font_size(height_px: int) -> int:
    """Set crisp TrueType Consolas font height on Windows conhost (14px..36px) for live [+] / [-] zoom."""
    global _CURRENT_FONT_PX
    clamped = max(14, min(38, height_px))
    if sys.platform == "win32":
        try:
            _resize_font_windows(clamped)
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


def _dock_footer(lines: list[str], footer_rows: int, dock_footer: bool, max_rows: int) -> list[str]:
    """Keep the last `footer_rows` lines at the bottom of the screen when the body is long or docking is asked for."""
    if footer_rows and (dock_footer or len(lines) > max_rows):
        footer_rows = min(footer_rows, max_rows)
        body_rows = max_rows - footer_rows
        body = lines[:-footer_rows][:body_rows]
        return body + [""] * (body_rows - len(body)) + lines[-footer_rows:]
    return lines


def _frame_updates(visible: list[str], old_size: Any, old_lines: list[str], size: Any, surface: str,
                   repaint: bool, limit: int) -> list[str]:
    """The cursor-move + line strings for every row that changed since the last frame."""
    updates = []
    for i in range(limit):
        line = visible[i] if i < len(visible) else ""
        if repaint or old_size != size or i >= len(old_lines) or line != old_lines[i]:
            if surface:
                line = line.replace("\033[0m", surface)
            updates.append(f"\033[{i + 1};1H{surface}{line}{surface}\033[K")
    return updates


def _flush_frame(lines: list[str], footer_rows: int = 0, *, dock_footer: bool = False) -> None:
    """Write changed frames in place, leaving room for the navigation footer."""
    global _LAST_FRAME, _LAST_SURFACE
    if not sys.stdout.isatty():
        sys.stdout.write("\n".join(lines) + "\n")
        sys.stdout.flush()
        return
    size = _viewport_size((130, 34))
    max_rows = max(1, size.lines - 1)
    lines = _dock_footer(lines, footer_rows, dock_footer, max_rows)
    width = max(1, size.columns - 1)
    visible = [_fit_line(line, width) for line in lines[:max_rows]]
    old_size, old_lines = _LAST_FRAME or (None, [])
    surface = f"\033[{style('body', _ACTIVE_THEME)}m" if _PAINT_SURFACE else ""
    repaint = surface != _LAST_SURFACE or (bool(surface) and old_size != size)
    limit = size.lines if repaint else min(max_rows, max(len(visible), len(old_lines)))
    updates = _frame_updates(visible, old_size, old_lines, size, surface, repaint, limit)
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


_WIN_EXTENDED = {
    "H": "UP", "P": "DOWN", "K": "LEFT", "M": "RIGHT", "I": "PGUP", "Q": "PGDN",
    "G": "HOME_KEY", "O": "END_KEY", "\x0f": "SHIFT_TAB", ";": "F1", "<": "F2",
}
_POSIX_SEQUENCES = {
    "[A": "UP", "[B": "DOWN", "[D": "LEFT", "[C": "RIGHT", "[Z": "SHIFT_TAB", "[5": "PGUP", "[6": "PGDN",
    "[H": "HOME_KEY", "[F": "END_KEY", "OP": "F1", "OQ": "F2",
}
_PLAIN_KEYS = {
    "\x01": "MARK_ALL", "\x1a": "UNDO", "\r": "ENTER", "\t": "TAB", "\x08": "BACKSPACE", "\x7f": "BACKSPACE",
    "\x1b": "ESC", " ": "SPACE",
}


def _plain_key(ch: str, preserve_case: bool) -> str:
    """A single character as a key name; Ctrl+C raises like any console program."""
    if ch == "\x03":
        raise KeyboardInterrupt
    if ch in _PLAIN_KEYS:
        return _PLAIN_KEYS[ch]
    return ch if preserve_case else ch.lower()


def _read_key_windows(preserve_case: bool) -> str:
    if _WINDOWS_INPUT is not None:
        return _WINDOWS_INPUT.read(preserve_case)
    import msvcrt

    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):
        return _WIN_EXTENDED.get(msvcrt.getwch(), "")
    return _plain_key(ch, preserve_case)


def _posix_escape(select: Any) -> str:
    """The key behind an ESC byte: a bare Esc, or an arrow/function-key sequence."""
    if not select.select([sys.stdin], [], [], 0.03)[0]:
        return "ESC"
    seq = sys.stdin.read(2)
    if seq in ("[5", "[6") and select.select([sys.stdin], [], [], 0.02)[0]:
        sys.stdin.read(1)
    return _POSIX_SEQUENCES.get(seq, "ESC")


def _read_key_posix(preserve_case: bool) -> str:
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            return _posix_escape(select)
        if ch == "\n":
            return "ENTER"
        return _plain_key(ch, preserve_case)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _read_key(preserve_case: bool = False) -> str:
    """Read a single keypress cross-platform, including +, -, PgUp/PgDn, Home/End, Tab, Shift+Tab, Esc."""
    if sys.platform == "win32":
        return _read_key_windows(preserve_case)
    return _read_key_posix(preserve_case)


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


def _move_index(key: str, index: int, count: int) -> int | None:
    """The new list position for Up / Down / Home / End (kept inside the list), else None."""
    if key in ("UP", "DOWN"):
        return max(0, min(count - 1, index + (1 if key == "DOWN" else -1)))
    if key == "HOME_KEY":
        return 0
    if key == "END_KEY":
        return count - 1
    return None


def _copy_row(index: int, rows: list[str], cursor: int | None, size: Any, use_color: bool) -> str:
    selected_row = cursor is None or index == cursor
    row = f"  {'>' if selected_row else ' '} {index + 1:>3}  {rows[index]}"
    return _focused_row(row, size.columns - 1, use_color) if selected_row else row


def _copy_frame(rows: list[str], cursor: int | None, use_color: bool) -> list[str]:
    size = _viewport_size((120, 30))
    page_size = max(1, size.lines - 7)
    first = cursor // page_size * page_size if cursor is not None else 0
    selected_label = f"Line {cursor + 1} of {len(rows)}" if cursor is not None else f"All {len(rows)} lines"
    frame = [
        _c("  Copy text", STYLE_BANNER, use_color),
        f"  Selected: {selected_label}",
        "",
    ]
    frame.extend(_copy_row(index, rows, cursor, size, use_color) for index in range(first, min(first + page_size, len(rows))))
    return frame + ["  Up / Down: choose one line    A: select all",
                    "  Enter or Ctrl+Shift+C: copy    Esc: go back"]


def _copy_key(key: str, cursor: int | None, rows: list[str]) -> tuple[str, int | None]:
    """(verdict, cursor) after one key: verdict is 'cancel', 'copy' or '' (keep choosing)."""
    if key in ("ESC", "BACKSPACE"):
        return "cancel", cursor
    if key in ("a", "MARK_ALL", "SELECT_TEXT"):
        return "", None
    if key in ("UP", "DOWN"):
        start = 0 if cursor is None else cursor
        moved = max(0, min(len(rows) - 1, start + (1 if key == "DOWN" else -1)))
        return "", (0 if cursor is None else moved)
    if key in ("ENTER", "COPY_TEXT"):
        return "copy", cursor
    _zoom_key(key)
    return "", cursor


def _copy_screen(lines: list[str], use_color: bool, *, copy_now: bool = False) -> str:
    """Select displayed text independently of plugin marks."""
    rows = _screen_text(lines)
    if not any(rows):
        return "No text to copy on this screen."
    cursor: int | None = None
    while not copy_now:
        _flush_frame(_copy_frame(rows, cursor, use_color), footer_rows=2)
        verdict, cursor = _copy_key(_read_key(), cursor, rows)
        if verdict == "cancel":
            return "Copy cancelled."
        if verdict == "copy":
            break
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


def _period_frame(ordered: list[int], options: dict[int, str], index: int, active_seconds: int, use_color: bool) -> list[str]:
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
    return frame


def _choose_cost_period(current: str, use_color: bool) -> str | None:
    active_seconds = parse_window(current).seconds
    options = {parse_window(spec).seconds: spec for spec in _QUICK_WINDOWS}
    options[active_seconds] = current
    ordered = sorted(options)
    index = ordered.index(active_seconds)
    while True:
        _flush_frame(_period_frame(ordered, options, index, active_seconds, use_color))
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return None
        if key == "ENTER":
            return options[ordered[index]]
        moved = _move_index(key, index, len(ordered))
        if moved is None:
            _zoom_key(key)
        else:
            index = moved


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


def _theme_frame(keys: tuple, index: int, current: str, use_color: bool) -> list[str]:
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
    return lines + ["", status]


def _choose_theme(current: str, use_color: bool) -> str | None:
    keys = tuple(THEMES)
    index = keys.index(current)
    while True:
        _flush_frame(_theme_frame(keys, index, current, use_color), footer_rows=2)
        key = _read_key()
        if key in ("ESC", "BACKSPACE"):
            return None
        if key == "ENTER":
            return keys[index]
        moved = _move_index(key, index, len(keys))
        if moved is None:
            _zoom_key(key)
        else:
            index = moved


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


def _dir_options(home: Path, saved: Path | None) -> list[tuple[str, Path | None]]:
    desk = resolve_desktop_dir(home)
    docs = home / "Documents"
    options: list[tuple[str, Path | None]] = [
        (f"Save to Desktop    ({desk})", desk),
        (f"Save to Documents  ({docs})", docs),
    ]
    if saved and saved not in (desk, docs):
        options.insert(0, (f"Save to Last Used  ({saved})", saved))
    options.append(("Type a custom folder path...", None))
    options.append(("Cancel and Go Back", Path("__CANCEL__")))
    return options


def _dir_frame(options: list[tuple[str, Path | None]], idx: int, use_color: bool) -> list[str]:
    cols = _viewport_size((120, 30)).columns
    lines = [
        _c("  Where would you like to save the report?", STYLE_BANNER, use_color),
        "",
        "  Up / Down chooses a folder. Enter saves. Esc goes back.",
        "",
    ]
    for i, (label, _p) in enumerate(options):
        lines.append(_focused_row(f"  > {label}", cols - 1, use_color) if i == idx else f"       {label}")
        lines.append("")
    lines.append(f"  Ctrl + / Ctrl -  Resize text  ({_CURRENT_FONT_PX} px)")
    return lines


def _dir_choose(chosen: Path | None, use_color: bool) -> Path | None:
    """The folder behind the picked line: cancel, a typed path, or a ready folder (remembered for next time)."""
    if chosen == Path("__CANCEL__"):
        return None
    if chosen is None:
        custom = _prompt_text_with_esc("TYPE CUSTOM REPORT FOLDER PATH", use_color)
        if not custom:
            return None
        chosen = Path(custom)
    save_preferred_report_dir(chosen)
    return chosen


def ask_report_dir_interactive(user_home: Path | None = None, use_color: bool | None = None) -> Path | None:
    """Choose a report destination while preserving the current console font."""
    if use_color is None:
        use_color = enable_ansi_and_utf8()
    options = _dir_options(resolve_user_home(user_home), load_preferred_report_dir())
    idx = 0
    while True:
        _flush_frame(_dir_frame(options, idx, use_color), footer_rows=1)
        k = _read_key()
        if _zoom_key(k) is not None:
            continue
        if k in ("ESC", "BACKSPACE", "0", "m"):
            return None
        if k in ("UP", "DOWN"):
            idx = _move_index(k, idx, len(options))
        elif k == "ENTER":
            return _dir_choose(options[idx][1], use_color)


def filter_slash_suggestions(buf: str) -> list[tuple[str, str]]:
    q = buf.strip().lstrip("/").lower()
    if not q:
        return SLASH_COMMANDS[:8]
    prefix_hits = [c for c in SLASH_COMMANDS if c[0].lstrip("/").startswith(q)]
    sub_hits = [c for c in SLASH_COMMANDS if c not in prefix_hits and (q in c[0].lower() or q in c[1].lower())]
    return (prefix_hits + sub_hits)[:8]


def _palette_frame(buf: str, matches: list[tuple[str, str]], sug_idx: int, use_color: bool) -> list[str]:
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
        return lines
    for i, (cmd_name, cmd_desc) in enumerate(matches):
        if i == sug_idx:
            lines.append(_focused_row(f"  > {cmd_name:<20}  {cmd_desc}", _viewport_size((120, 30)).columns - 1, use_color))
        else:
            lines.append(f"       {_c(f'{cmd_name:<20}', STYLE_GREEN, use_color)}  {cmd_desc}")
    return lines


def _palette_enter(buf: str, sug_idx: int, matches: list[tuple[str, str]]) -> str | None:
    typed = buf.strip().lower()
    if matches and (not typed or any(m[0].lstrip("/").startswith(typed) for m in matches)):
        if typed.startswith("analytics ") and not any(m[0].lstrip("/") == typed for m in matches):
            return typed
        return matches[sug_idx][0].lstrip("/")
    return typed or None


def _palette_pick(k: str, buf: str, sug_idx: int, matches: list[tuple[str, str]]) -> tuple[str, int]:
    """Up / Down move through the suggestions; Tab completes (a second Tab takes the next one)."""
    if k == "UP":
        return buf, max(0, sug_idx - 1)
    if k == "DOWN":
        return buf, min(len(matches) - 1, sug_idx + 1)
    completed = matches[sug_idx][0].lstrip("/")
    if buf.strip().lower() == completed.lower() and sug_idx + 1 < len(matches):
        sug_idx += 1
        completed = matches[sug_idx][0].lstrip("/")
    return completed, sug_idx


def _palette_edit(k: str, buf: str, sug_idx: int) -> tuple[str, int]:
    if k == "BACKSPACE":
        return buf[:-1], 0
    if k == "SPACE":
        return buf + " ", 0
    if len(k) == 1 and k.isprintable() and k != "/":
        return buf + k, 0
    return buf, sug_idx


def _palette_step(k: str, buf: str, sug_idx: int, matches: list[tuple[str, str]]) -> tuple[bool, str | None, str, int]:
    """(finished, result, buf, sug_idx) after one key."""
    if k == "ESC" or (k == "BACKSPACE" and not buf):
        return True, None, buf, sug_idx
    if k == "ENTER":
        return True, _palette_enter(buf, sug_idx, matches), buf, sug_idx
    if matches and k in ("UP", "DOWN", "TAB"):
        buf, sug_idx = _palette_pick(k, buf, sug_idx, matches)
    else:
        buf, sug_idx = _palette_edit(k, buf, sug_idx)
    return False, None, buf, sug_idx


def run_slash_command_palette(use_color: bool) -> str | None:
    """Zero-flicker `/` command bar with live dropdown suggestions, TAB autocomplete & clamped Up/Down."""
    buf = ""
    sug_idx = 0
    while True:
        matches = filter_slash_suggestions(buf)
        sug_idx = max(0, min(sug_idx, len(matches) - 1)) if matches else 0
        _flush_frame(_palette_frame(buf, matches, sug_idx, use_color))
        done, result, buf, sug_idx = _palette_step(_read_key(preserve_case=False), buf, sug_idx, matches)
        if done:
            return result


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


def _pad_rows(out: list[str], max_rows: int, col_w: int) -> list[str]:
    while len(out) < max_rows + 2:
        out.append(" " * col_w)
    return out


def _pane_status(it: DiscoveredItem) -> str:
    if it.item_type == "native_plugin":
        return "NATIVE"
    if not it.removable and it.status != "builtin":
        return "MANAGED"
    return "ON" if it.status == "enabled" else it.status.upper()


def _item_colour(it: DiscoveredItem) -> str:
    if it.status == "enabled":
        return STYLE_GREEN
    return STYLE_MAGENTA if it.status == "builtin" else STYLE_MUTED


def _item_mark(it: DiscoveredItem, selected: set[str]) -> str:
    if it.id in selected:
        return "[x]"
    return "[ ]" if it.removable else "[–]"


def _pane_header(lbl: str, pane_items: list[DiscoveredItem], is_active_pane: bool, selected: set[str], col_w: int, use_color: bool) -> str:
    on_cnt = sum(1 for i in pane_items if i.status == "enabled")
    mo_usd = sum(i.est_usd_per_month for i in pane_items if i.status == "enabled")
    marked_count = sum(i.id in selected for i in pane_items)
    hdr_txt = f" {lbl} ({on_cnt}/{len(pane_items)} ON | ~${mo_usd:.2f}/mo | {marked_count} marked)"
    if is_active_pane:
        return _c(_pad_col(">> ACTIVE PANEL: " + hdr_txt, col_w), STYLE_TAB_ACTIVE, use_color)
    return _c(_pad_col("   " + hdr_txt, col_w), STYLE_COMMAND, use_color)


def _pane_row(it: DiscoveredItem, focused: bool, selected: set[str], name_w: int, col_w: int, use_color: bool) -> str:
    mark = _item_mark(it, selected)
    st = _pane_status(it)
    short_n = it.name[:name_w]
    if focused:
        row = _focused_row(f" >> {mark} [{st:<7}] {short_n:<{name_w}} {_format_dollar_short(it, False)}", col_w, use_color)
    else:
        badge = _c(f"[{st:<7}]", _item_colour(it), use_color)
        row = f"     {mark} {badge} {short_n:<{name_w}} {_format_dollar_short(it, use_color)}"
    return _pad_col(row, col_w)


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
    out = [_pane_header(lbl, pane_items, is_active_pane, selected, col_w, use_color)]
    if not pane_items:
        out.append(_pad_col(_c("   No items loaded for this app.", STYLE_MUTED, use_color), col_w))
        return _pad_rows(out, max_rows, col_w)
    cur = max(0, min(pane_cursor, len(pane_items) - 1))
    page_num = (cur // max_rows) + 1
    tot_pages = max(1, (len(pane_items) + max_rows - 1) // max_rows)
    start = (page_num - 1) * max_rows
    end = min(len(pane_items), start + max_rows)
    pos_tag = "TOP" if cur == 0 else ("END" if cur == len(pane_items) - 1 else f"#{cur + 1}")
    out.append(_pad_col(_c(f"   Item {cur + 1}/{len(pane_items)} [{pos_tag}] (Page {page_num}/{tot_pages})", STYLE_MUTED, use_color), col_w))
    name_w = max(14, col_w - 30)
    for idx in range(start, end):
        out.append(_pane_row(pane_items[idx], is_active_pane and idx == cur, selected, name_w, col_w, use_color))
    return _pad_rows(out, max_rows, col_w)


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


_HOME_CARDS = [
    ("1. Plugins", "Manage installed plugins", "plugins"),
    ("2. Skills", "Manage installed skills", "skills"),
    ("3. Dollar Costs", "Review estimates by app and period", "costs"),
    ("4. Export Report", "Choose a file format and destination", "save_now"),
    ("5. Undo / Restore", "Restore supported local changes", "undo"),
    ("6. Guide", "Learn the controls by task", "help"),
    ("7. Theme", "Choose colors for the whole app", "theme"),
]
_DRAW = {"home": "_draw_home", "plugins": "_draw_listing", "skills": "_draw_listing",
         "costs": "_draw_costs", "undo": "_draw_undo", "help": "_draw_help"}
_KEYS = {"home": "_home_key", "plugins": "_list_key", "skills": "_list_key",
         "costs": "_costs_key", "undo": "_undo_key", "help": "_help_key"}
_DIGIT_SCREENS = {"1": "plugins", "2": "skills", "3": "costs", "4": "undo", "5": "help"}
_CMD_TARGETS = {
    "menu": "home", "home": "home", "main": "home",
    "list": "plugins", "list plugins": "plugins", "check plugins": "plugins", "plugins": "plugins",
    "list skills": "skills", "check skills": "skills", "skills": "skills",
    "help": "help", "man": "help", "?": "help",
}
_CMD_EXACT = {
    "back": "go_back", "theme": "change_theme", "themes": "change_theme", "ladder": "_cmd_ladder",
    "save": "export_report", "save report": "export_report", "export": "export_report",
    "export report": "export_report", "undo": "_cmd_undo", "q": "_quit", "quit": "_quit", "exit": "_quit",
}
_PERIOD_KEPT = {
    "p": "Kept the current report period.",
    "b": "You are at the shortest preset period.",
    "w": "You are at the longest preset period.",
}
_ACT_MAP = {"b": "backup", "d": "disable", "p": "pause", "r": "remove"}


def _list_move(key: str, pos: int, count: int, page: int) -> int:
    """The new cursor for Up / Down / Page Up / Page Down / Home / End in a list of `count` rows."""
    if key == "UP":
        return max(0, pos - 1)
    if key == "DOWN":
        return min(count - 1, pos + 1)
    if key == "PGUP":
        return max(0, pos - page)
    if key == "PGDN":
        return min(count - 1, pos + page)
    return 0 if key == "HOME_KEY" else count - 1


def _scroll_to(key: str, pos: int, top: int, page: int) -> int:
    """The new scroll offset for Up / Down / Page Up / Page Down, kept between 0 and `top`."""
    if key == "UP":
        return max(0, pos - 1)
    if key == "DOWN":
        return min(top, pos + 1)
    if key == "PGUP":
        return max(0, pos - page)
    return min(top, pos + page)


def _guide_lines(card: dict, cols: int, use_color: bool) -> list[str]:
    guide_lines: list[str] = []
    for key_label, explanation in card["rows"]:
        guide_lines.append(f"  {_c(key_label, STYLE_CYAN, use_color)}")
        guide_lines.extend(f"    {line}" for line in textwrap.wrap(explanation, width=max(20, cols - 6)))
    return guide_lines


def _first_failure(res: dict) -> str:
    return next(record["message"] for record in res["results"] if not record["ok"])


def _can_change(item: DiscoveredItem) -> bool:
    return item.status == "enabled" and item.removable and item.item_type != "native_plugin"


class _Tui:
    """The full-screen interface: all state in one place, one method per screen and per group of keys."""

    def __init__(self, sandbox: Path | None, user_home: Path | None, use_color: bool) -> None:
        self.sandbox, self.user_home, self.use_color = sandbox, user_home, use_color
        self.screen = "home"
        self.history: list[str] = []
        self.home_cursor = 0
        self.cursor = 0
        self.pair_idx = 0
        self.active_col = 0  # 0 = Left Provider Column, 1 = Right Provider Column
        self.cursors_by_col = [0, 0]
        self.split_view = True
        self.single_filter_idx = 0
        self.cost_scroll = 0
        self.cost_focus = "e"
        self.undo_cursor = 0
        self.help_card_idx = 0
        self.help_scroll = 0
        self.window_spec = "24h"
        self.show_ladder = False
        self.selected: set[str] = set()
        self.undo_selected: set[str] = set()
        self.status_msg = _default_tip_for_screen("home")
        self.items: list[DiscoveredItem] = []
        self.analytics_data: dict[str, Any] = {}
        self.provider_filters = ["all", *ALL_AGENTS]
        self.quit = False
        self.cols, self.rows, self.wide_ok, self.col_w, self.list_rows = 132, 34, True, 46, 12
        self.max_cost_scroll, self.cost_page_rows, self.guide_page = 0, 1, 1
        self.action_lines: list[str] = []

    # ---- moving between screens and refreshing data ----

    def navigate_to(self, target: str, custom_status: str | None = None) -> None:
        if target != self.screen:
            self.history.append(self.screen)
            self.screen = target
            self.cursor = 0
            self.cursors_by_col[0] = 0
            self.cursors_by_col[1] = 0
            self.cost_scroll = 0
            self.cost_focus = "e"
        self.status_msg = custom_status if custom_status else _default_tip_for_screen(target)

    def go_back(self) -> None:
        if self.history:
            self.screen = self.history.pop()
            self.status_msg = f"Back at {self.screen.capitalize()}. " + _default_tip_for_screen(self.screen)
        elif self.screen != "home":
            self.screen = "home"
            self.status_msg = _default_tip_for_screen("home")
        else:
            self.status_msg = "At 0. Main Menu. Press [Tab] for Tabs, [+]/[-] for Text Size, or [q] to exit."

    def refresh_all(self, win_spec: str, ladder: bool, rescan_items: bool = True) -> bool:
        progress = partial(render_abortable_progress, use_color=self.use_color)
        try:
            if rescan_items or not self.items:
                self.items = discover_all(sandbox=self.sandbox, user_home=self.user_home, progress=progress)
            self.analytics_data = compute_analytics(
                self.items, window_spec=win_spec, sandbox=self.sandbox, user_home=self.user_home,
                include_ladder=ladder, progress=progress,
            )
            self.window_spec = self.analytics_data.get("primary_window", win_spec)
            self.show_ladder = ladder
            return True
        except ScanAborted:
            self.status_msg = f"{GORILLA} Scan aborted cleanly by [Esc] — ready for your next choice!"
            return False

    def change_theme(self) -> None:
        global _ACTIVE_THEME
        selection = _choose_theme(_ACTIVE_THEME, self.use_color)
        if selection is None:
            return
        try:
            save_theme(_theme_path(self.sandbox, self.user_home), selection)
        except OSError:
            self.status_msg = "Could not save the theme. Your current theme is still active."
            return
        _ACTIVE_THEME = selection
        self.status_msg = f"Theme saved: {THEMES[selection]['name']}."

    def export_report(self) -> None:
        if not self.analytics_data:
            self.status_msg = "There is no report to save yet. Choose a period to read usage."
            return
        selected_format = _choose_report_format(self.window_spec, self.use_color)
        out_dir = None if selected_format is None else ask_report_dir_interactive(user_home=self.user_home, use_color=self.use_color)
        if out_dir is None:
            self.status_msg = "Export cancelled."
            return
        try:
            file_format, summary = selected_format
            report = summarize_report(self.analytics_data) if summary else self.analytics_data
            self.status_msg = f"Report saved to: {save_report(report, out_dir, fmt=file_format)}"
        except OSError as exc:
            self.status_msg = f"Could not save the report. {exc.strerror or exc}"

    def _split(self) -> bool:
        return bool(self.split_view and self.wide_ok)

    def _quit(self) -> None:
        self.quit = True

    # ---- drawing ----

    def render(self) -> list[str]:
        self.cols, self.rows = _viewport_size((132, 34))
        self.wide_ok = self.cols >= 104
        self.col_w = max(46, (self.cols - 9) // 2)
        self.list_rows = max(1, min(12, self.rows - 19))
        frame = _build_top_lines(self.screen, self.cols, self.use_color)
        self.action_lines = []
        getattr(self, _DRAW[self.screen])(frame)
        # Keep status and actions at the bottom, separate from the scrolling body.
        frame.extend(self.action_lines)
        frame.append(_hairline(self.cols, self.use_color))
        saved = self.status_msg.startswith(("Report saved to: ", "Theme saved: "))
        frame.append(_footer_surface(self.status_msg, self.cols, self.use_color, success=saved))
        frame.append(_navigation_footer(self.cols, self.use_color))
        copy_help = "F2: Copy text   Ctrl+Shift+A: Select text   Ctrl+Shift+C: Copy"
        if len(copy_help) > self.cols - 5:
            copy_help = "F2 Copy text  Ctrl+Shift+A Select  Ctrl+Shift+C Copy"
        frame.append(_footer_surface(copy_help, self.cols, self.use_color))
        return frame

    def _draw_home(self, frame: list[str]) -> None:
        uc = self.use_color
        frame.append("  Main menu  " + _command_hint("Enter", "Open", uc, primary=True) + "  Up / Down: Move")
        for idx, (title, subtitle, _target) in enumerate(_HOME_CARDS):
            focused = idx == self.home_cursor
            row = f"  {'>' if focused else ' '} {title:<20} {subtitle}"
            frame.append(_inset_focus_row(row, self.cols, uc) if focused else row)
        if self.rows >= 22:
            frame.append("")
        frame.append(_c(f"  Usage records by app  ·  Last {describe_period(self.window_spec)}", "body_bold", uc))
        frame.extend(_home_usage_rows(self.analytics_data.get("providers", {}), uc))

    def _all_kind(self) -> list[DiscoveredItem]:
        kind = "plugin" if self.screen == "plugins" else "skill"
        return [i for i in self.items if i.kind == kind]

    def _draw_listing(self, frame: list[str]) -> None:
        uc = self.use_color
        all_kind = self._all_kind()
        frame.extend([
            "  " + _command_hint("Enter", "Details", uc, primary=True)
            + _command_hint("Space", "Mark one", uc) + _command_hint("R", "Remove", uc),
            "  " + _command_hint("A / Ctrl+A", "Mark all in column", uc)
            + _command_hint("N", "Clear", uc) + _command_hint("U", "Undo", uc),
        ])
        active = self._draw_split(frame, all_kind) if self._split() else self._draw_single(frame, all_kind)
        count = sum(i.id in self.selected for i in all_kind)
        available = sum(i.removable for i in active)
        self.action_lines = [f"  Marked: {count}  |  {available} can be changed in this column"]

    def _pair_badges(self) -> list[str]:
        badges = []
        for pi, (la, ra) in enumerate(_PROVIDER_PAIRS):
            plbl = f"{AGENT_LABELS[la]} + {AGENT_LABELS[ra]}"
            badges.append(_c(f" [{plbl}] ", STYLE_TAB_ACTIVE, self.use_color) if pi == self.pair_idx else plbl)
        return badges

    def _draw_focus(self, frame: list[str], foc_list: list[DiscoveredItem]) -> None:
        if not foc_list:
            return
        cur_it = foc_list[self.cursors_by_col[self.active_col]]
        lock_n = "" if cur_it.removable else " [Manage in provider]"
        text = f"  Focused ({cur_it.agent_label} → {cur_it.name}): {(cur_it.description or 'Bundle') + lock_n}"
        frame.append(_c(text, STYLE_CYAN, self.use_color))

    def _draw_split(self, frame: list[str], all_kind: list[DiscoveredItem]) -> list[DiscoveredItem]:
        uc = self.use_color
        left_ag, right_ag = _PROVIDER_PAIRS[self.pair_idx]
        left_items = [i for i in all_kind if i.agent == left_ag]
        right_items = [i for i in all_kind if i.agent == right_ag]
        cb = self.cursors_by_col
        cb[0] = max(0, min(cb[0], max(0, len(left_items) - 1)))
        cb[1] = max(0, min(cb[1], max(0, len(right_items) - 1)))
        frame.append("  [Tab / Shift+Tab] Change provider   [f] Next pair   [v] Single list")
        frame.append("  " + "   ".join(self._pair_badges()))
        left_lines = _render_provider_pane_lines(left_ag, left_items, self.active_col == 0, cb[0], self.selected, self.col_w, self.list_rows, uc)
        right_lines = _render_provider_pane_lines(right_ag, right_items, self.active_col == 1, cb[1], self.selected, self.col_w, self.list_rows, uc)
        for l_ln, r_ln in zip(left_lines, right_lines):
            frame.append(f"  {l_ln}{_c('  │  ', STYLE_DIVIDER, uc)}{r_ln}")
        foc_list = left_items if self.active_col == 0 else right_items
        self._draw_focus(frame, foc_list)
        return foc_list

    def _draw_single(self, frame: list[str], all_kind: list[DiscoveredItem]) -> list[DiscoveredItem]:
        uc = self.use_color
        cur_filter = self.provider_filters[self.single_filter_idx]
        active = [i for i in all_kind if (cur_filter == "all" or i.agent == cur_filter)]
        self.cursor = max(0, min(self.cursor, max(0, len(active) - 1)))
        flbl = "ALL 6 APPS" if cur_filter == "all" else AGENT_LABELS[cur_filter]
        frame.append(f"  SINGLE LIST ({_c('[f] Filter: ' + flbl, STYLE_AMBER, uc)} | {_c('[v] Side-by-Side 2-App View', STYLE_GREEN, uc)})")
        if active:
            self._draw_single_rows(frame, active)
        else:
            frame.append(f"    No {self.screen} for {flbl}. Press [f] for next app or [v] for Side-by-Side view.")
        return active

    def _draw_single_rows(self, frame: list[str], active: list[DiscoveredItem]) -> None:
        cursor, list_rows = self.cursor, self.list_rows
        page_num = (cursor // list_rows) + 1
        tot_p = max(1, (len(active) + list_rows - 1) // list_rows)
        start = (page_num - 1) * list_rows
        end = min(len(active), start + list_rows)
        pos_tag = "TOP OF LIST" if cursor == 0 else ("END OF LIST" if cursor == len(active) - 1 else f"Item {cursor + 1}")
        frame.append(_c(f"  {pos_tag} ({cursor + 1} of {len(active)} — Page {page_num}/{tot_p})", STYLE_MUTED, self.use_color))
        frame.extend(self._single_row(idx, active[idx]) for idx in range(start, end))

    def _single_row(self, idx: int, it: DiscoveredItem) -> str:
        mark = _item_mark(it, self.selected)
        status = "NATIVE" if it.item_type == "native_plugin" else (
            "MANAGED" if not it.removable and it.status != "builtin" else it.status.upper()
        )
        detail = f"{it.name:<30} | {it.agent_label:<16} | "
        if idx == self.cursor:
            row = f"  >> {mark} [{status:<8}] {detail}{_format_dollar_short(it, False)}"
            return _inset_focus_row(row, self.cols, self.use_color)
        badge = _c(f"[{status:<8}]", _item_colour(it), self.use_color)
        return f"    {mark} {badge} {detail}{_format_dollar_short(it, self.use_color)}"

    def _costs_head(self, frame: list[str], primary: dict, priced: int, total: int) -> None:
        uc = self.use_color
        compare = "Usage by app" if self.show_ladder else "Compare periods"
        export = _cost_action_label("e", "EXPORT REPORT", self.cost_focus, uc)
        guide = "Tab / Shift+Tab: Move   Enter: Open" if self.cols >= 64 else "Tab: Move   Enter: Open"
        period = _c(f"Last {describe_period(self.window_spec)}", "body_bold", uc)
        choose = _cost_action_label("p", "Choose period", self.cost_focus, uc)
        steps = " ".join(
            _cost_action_label(key, label, self.cost_focus, uc)
            for key, label in (("b", "Shorter"), ("w", "Longer"), ("l", compare))
        )
        frame.extend([f"  {export}  {guide}", f"  Report period   {period}   {choose}", f"  {steps}"])
        if self.rows >= 24:
            frame.append("")
        frame.extend([
            "  Actual amount paid   Unavailable (billing data needed)",
            f"  Estimated API value  {format_api_estimate(primary.get('measured_cost_usd', 0), priced)}",
            f"  Records with an estimate  {priced:,} of {total:,}",
            "  Estimate uses published rates for recorded tokens.",
        ])

    def _draw_costs(self, frame: list[str]) -> None:
        win_rows = self.analytics_data.get("windows", [])
        primary = win_rows[0] if win_rows else {}
        self._costs_head(frame, primary, primary.get("priced_calls", 0), primary.get("measured_calls", 0))
        if self.show_ladder:
            self._costs_ladder(frame, win_rows, primary)
        else:
            self._costs_apps(frame, primary)

    def _costs_ladder(self, frame: list[str], win_rows: list[dict], primary: dict) -> None:
        comparisons = sorted(win_rows, key=lambda row: row["seconds"])
        compact = self.rows < 23
        self.cost_page_rows = max(1, self.rows - len(frame) - (7 if compact else 8))
        self.max_cost_scroll = max(0, len(comparisons) - self.cost_page_rows)
        self.cost_scroll = min(self.cost_scroll, self.max_cost_scroll)
        end = min(self.cost_scroll + self.cost_page_rows, len(comparisons))
        if compact:
            frame.append("  Periods overlap. * Report period. ↑/↓ Scroll")
        else:
            frame.append("  Periods overlap. * marks the report period.")
            frame.append(f"  Up / Down to scroll  ({self.cost_scroll + 1}–{end} of {len(comparisons)})")
        frame.append(f"  {'Period':<17} {'Priced / records':>17}  {'API estimate':>13}")
        for row in comparisons[self.cost_scroll:end]:
            coverage = f"{row['priced_calls']:,} / {row['measured_calls']:,}"
            amount = format_api_estimate(row["measured_cost_usd"], row["priced_calls"])
            frame.append(f"  {'*' if row is primary else ' '}{describe_period(row['window']):<16} {coverage:>17}  {amount:>13}")

    def _costs_apps(self, frame: list[str], primary: dict) -> None:
        self.cost_page_rows = max(1, self.rows - len(frame) - 7)
        self.max_cost_scroll = max(0, len(ALL_AGENTS) - self.cost_page_rows)
        self.cost_scroll = min(self.cost_scroll, self.max_cost_scroll)
        end = min(self.cost_scroll + self.cost_page_rows, len(ALL_AGENTS))
        if self.max_cost_scroll:
            frame.append(f"  Up / Down to scroll  ({self.cost_scroll + 1}–{end} of {len(ALL_AGENTS)})")
        frame.append(f"  {'AI app':<21} {'Priced / records':>17}  {'API estimate':>13}")
        for agent in ALL_AGENTS[self.cost_scroll:end]:
            row = primary.get("by_agent", {}).get(agent, {})
            count = row.get("calls", 0)
            usable = row.get("priced_calls", 0)
            coverage = f"{usable:,} / {count:,}"
            amount = format_api_estimate(row.get("cost_usd", 0), usable)
            frame.append(f"  {AGENT_LABELS[agent]:<21} {coverage:>17}  {amount:>13}")

    def _draw_undo(self, frame: list[str]) -> None:
        entries = list_undo(state_dir=self.sandbox)
        frame.append("  Restore earlier changes")
        if entries:
            self._draw_undo_rows(frame, entries)
            self.action_lines = [f"  Marked for restore: {len(self.undo_selected)}"]
        else:
            frame.append("    No changes to restore here. Provider uninstalls do not appear in this list.")

    def _undo_row(self, idx: int, e: dict) -> str:
        names = ", ".join(e.get("item_names") or [r.get("name", r.get("id", "")) for r in e.get("records", [])])
        short_names = (names[:42] + "...") if len(names) > 45 else names
        ts_short = e.get("timestamp", "")[:19].replace("T", " ")
        mark = "[x]" if e["op_id"] in self.undo_selected else "[ ]"
        row_str = f"{mark} [{e['action'].upper():<7}] {short_names:<46} ({ts_short})"
        row = f"  {'>' if idx == self.undo_cursor else ' '} {row_str}"
        return _inset_focus_row(row, self.cols, self.use_color) if idx == self.undo_cursor else row

    def _draw_undo_rows(self, frame: list[str], entries: list[dict]) -> None:
        uc = self.use_color
        frame.extend([
            "  " + _command_hint("Enter", "Restore marked or focused", uc, primary=True),
            "  " + _command_hint("Space", "Mark one", uc) + _command_hint("A", "Mark all", uc) + _command_hint("N", "Clear", uc),
        ])
        self.undo_cursor = max(0, min(self.undo_cursor, len(entries) - 1))
        first = self.undo_cursor // self.list_rows * self.list_rows
        frame.append(f"  Change {self.undo_cursor + 1} of {len(entries)}")
        frame.extend(self._undo_row(idx, e) for idx, e in enumerate(entries[first:first + self.list_rows], start=first))

    def _draw_help(self, frame: list[str]) -> None:
        uc = self.use_color
        card = HELP_CARDS[self.help_card_idx]
        frame.append("  " + _c(f" Topic {self.help_card_idx + 1} of {len(HELP_CARDS)} · {card['title']} ", STYLE_TAB_ACTIVE, uc))
        frame.append("  " + _command_hint("Up / Down", "Change topic", uc, primary=True) + _command_hint("F2", "Copy text", uc))
        frame.extend(["", "  " + card["subtitle"], ""])
        guide_lines = _guide_lines(card, self.cols, uc)
        self.guide_page = max(1, self.rows - 14)
        self.help_scroll = min(self.help_scroll, max(0, len(guide_lines) - self.guide_page))
        frame.extend(guide_lines[self.help_scroll:self.help_scroll + self.guide_page])
        if len(guide_lines) > self.guide_page:
            shown = min(self.help_scroll + self.guide_page, len(guide_lines))
            self.action_lines.append(f"  Page Up / Page Down: Read more ({self.help_scroll + 1}–{shown} of {len(guide_lines)})")

    # ---- keys that work on every screen ----

    def global_key(self, key: str, frame: list[str]) -> bool:
        if key == "q":
            self.quit = True
            return True
        if key == "t":
            self.change_theme()
            return True
        if key in ("F2", "SELECT_TEXT", "COPY_TEXT"):
            displayed = _LAST_FRAME[1] if _LAST_FRAME is not None else frame
            self.status_msg = _copy_screen(displayed, self.use_color, copy_now=key == "COPY_TEXT")
            return True
        if (key == "UNDO" or key == "u") and self.screen != "undo":
            self.navigate_to("undo")
            return True
        return self._view_key(key) or self._nav_key(key) or self._palette_key(key)

    def _swap_panel(self) -> None:
        self.active_col = 1 - self.active_col
        agent = _PROVIDER_PAIRS[self.pair_idx][self.active_col]
        self.status_msg = f"Focused {'LEFT' if self.active_col == 0 else 'RIGHT'} panel: {AGENT_LABELS[agent]}"

    def _view_key(self, key: str) -> bool:
        """Zoom, maximize, and switching the focused column."""
        zoom_status = _zoom_key(key)
        if zoom_status is not None:
            self.status_msg = zoom_status
            return True
        if key == "z":
            self.status_msg = toggle_window_maximize()
            return True
        if key in ("TAB", "SHIFT_TAB", "c") and self.screen in ("plugins", "skills") and self._split():
            self._swap_panel()
            return True
        if self.screen == "costs" and key in ("TAB", "SHIFT_TAB"):
            offset = 1 if key == "TAB" else -1
            self.cost_focus = _COST_ACTIONS[(_COST_ACTIONS.index(self.cost_focus) + offset) % len(_COST_ACTIONS)]
            return True
        return False

    def _step_screen(self, step: int) -> None:
        cur_i = _SCREEN_ORDER.index(self.screen)
        self.navigate_to(_SCREEN_ORDER[(cur_i + step) % len(_SCREEN_ORDER)])

    def _nav_key(self, key: str) -> bool:
        """Help, Tab / arrows between sections, Main Menu, Back, and the digit shortcuts."""
        if key in ("?", "F1"):
            if self.screen == "help":
                self.go_back()
            else:
                self.navigate_to("help")
        elif key in ("TAB", "RIGHT"):
            self._step_screen(1)
        elif key in ("SHIFT_TAB", "LEFT"):
            self._step_screen(-1)
        elif key in ("0", "m"):
            self.navigate_to("home")
        elif key in ("ESC", "BACKSPACE"):
            self.go_back()
        elif key in _DIGIT_SCREENS and self.screen != "home":
            self.navigate_to(_DIGIT_SCREENS[key])
        else:
            return False
        return True

    def _palette_key(self, key: str) -> bool:
        if key != "/":
            return False
        chosen_cmd = run_slash_command_palette(self.use_color)
        if chosen_cmd is None:
            self.status_msg = "Command cancelled — right back where you were."
        else:
            self._run_command(chosen_cmd.lstrip("/").lower())
        return True

    def _run_command(self, cmd: str) -> None:
        if cmd in _CMD_TARGETS:
            self.navigate_to(_CMD_TARGETS[cmd])
        elif cmd in _CMD_EXACT:
            getattr(self, _CMD_EXACT[cmd])()
        elif cmd.startswith("filter"):
            self._cmd_filter(cmd)
        elif cmd.startswith(("show", "analytics")):
            self._cmd_show(cmd)

    def _cmd_filter(self, cmd: str) -> None:
        arg = cmd.replace("filter", "").strip()
        self.split_view = False
        self.single_filter_idx = 0
        for idx_f, fk in enumerate(self.provider_filters):
            if arg and (arg in fk or arg in AGENT_LABELS.get(fk, "").lower()):
                self.single_filter_idx = idx_f
                break
        if self.screen not in ("plugins", "skills"):
            self.navigate_to("plugins")
        fl = "ALL 6 APPS" if self.single_filter_idx == 0 else AGENT_LABELS[self.provider_filters[self.single_filter_idx]]
        self.status_msg = f"Single-list filter set to: {fl} (Press [v] anytime for Side-by-Side 2-App view)"

    def _cmd_ladder(self) -> None:
        if self.refresh_all(self.window_spec, True, rescan_items=False):
            self.cost_scroll = 0
            self.navigate_to("costs", "Use Up and Down to compare periods.")

    def _cmd_show(self, cmd: str) -> None:
        arg = cmd.replace("show", "").replace("analytics", "").strip() or "24h"
        try:
            if self.refresh_all(arg, self.show_ladder, rescan_items=False):
                self.cost_scroll = 0
                self.navigate_to("costs", f"Showing the last {describe_period(self.window_spec)}.")
        except ValueError as exc:
            self.status_msg = str(exc)

    def _cmd_undo(self) -> None:
        if not list_undo(state_dir=self.sandbox):
            self.navigate_to("undo", "Nothing to undo yet — all items are untouched.")
            return
        res = undo_operation(state_dir=self.sandbox)
        self.refresh_all(self.window_spec, self.show_ladder, rescan_items=True)
        self.navigate_to("undo", f"Restored: {res['undone_op_id']}" if res["ok"] else res["message"])

    # ---- keys of one screen ----

    def screen_key(self, key: str) -> None:
        getattr(self, _KEYS[self.screen])(key)

    def _home_key(self, key: str) -> None:
        moved = _move_index(key, self.home_cursor, len(_HOME_CARDS))
        if moved is not None:
            self.home_cursor = moved
        elif key in ("1", "2", "3", "4", "5", "6", "7"):
            self.home_cursor = int(key) - 1
            key = "ENTER"
        if key == "ENTER":
            dest = _HOME_CARDS[self.home_cursor][2]
            if dest == "save_now":
                self.export_report()
            elif dest == "theme":
                self.change_theme()
            else:
                self.navigate_to(dest)

    def _current_list(self) -> list[DiscoveredItem]:
        all_kind = self._all_kind()
        if self._split():
            la, ra = _PROVIDER_PAIRS[self.pair_idx]
            agent = la if self.active_col == 0 else ra
            return [i for i in all_kind if i.agent == agent]
        cf = self.provider_filters[self.single_filter_idx]
        return [i for i in all_kind if (cf == "all" or i.agent == cf)]

    def _pos(self) -> int:
        return self.cursors_by_col[self.active_col] if self._split() else self.cursor

    def _set_pos(self, value: int) -> None:
        if self._split():
            self.cursors_by_col[self.active_col] = value
        else:
            self.cursor = value

    def _list_key(self, key: str) -> None:
        cur_list = self._current_list()
        if key in ("v", "f", "a", "MARK_ALL", "n"):
            self._list_plain_key(key, cur_list)
        elif cur_list:
            self._list_item_key(key, cur_list)

    def _list_plain_key(self, key: str, cur_list: list[DiscoveredItem]) -> None:
        if key == "v":
            self.split_view = not self.split_view
            self.status_msg = "Switched to 2-Provider Side-by-Side View!" if self.split_view else "Switched to Single Full-Width List!"
        elif key == "f":
            self._next_provider()
        elif key == "n":
            self.selected.difference_update(item.id for item in self._all_kind())
            self.status_msg = "Cleared all marks on this screen."
        else:
            visible_ids = {it.id for it in cur_list if it.removable}
            self.selected.update(visible_ids)
            self.status_msg = (f"Marked {len(visible_ids)} items in this column." if visible_ids else
                               "This column has no items you can remove. Tab switches provider.")

    def _next_provider(self) -> None:
        if self._split():
            self.pair_idx = (self.pair_idx + 1) % len(_PROVIDER_PAIRS)
            self.cursors_by_col = [0, 0]
            la, ra = _PROVIDER_PAIRS[self.pair_idx]
            self.status_msg = f"Showing Side-by-Side: {AGENT_LABELS[la]}  ||  {AGENT_LABELS[ra]}"
        else:
            self.single_filter_idx = (self.single_filter_idx + 1) % len(self.provider_filters)
            self.cursor = 0

    def _list_item_key(self, key: str, cur_list: list[DiscoveredItem]) -> None:
        if key in ("UP", "DOWN", "PGUP", "PGDN", "HOME_KEY", "END_KEY"):
            self._set_pos(_list_move(key, self._pos(), len(cur_list), self.list_rows))
        elif key in ("SPACE", "ENTER"):
            self._mark_or_show(key, cur_list)
        elif key == "k":
            self._keep_marked(cur_list)
        elif key in _ACT_MAP:
            self._act_on(key, cur_list)

    def _focused_item(self, cur_list: list[DiscoveredItem]) -> DiscoveredItem:
        return cur_list[max(0, min(self._pos(), len(cur_list) - 1))]

    def _mark_or_show(self, key: str, cur_list: list[DiscoveredItem]) -> None:
        it = self._focused_item(cur_list)
        if key == "ENTER":
            self.status_msg = f"{it.name} · {it.agent_label} · {it.description or it.status}"
        elif not it.removable:
            self.status_msg = f"{it.name} cannot be marked for removal. Tab switches provider."
        elif it.id in self.selected:
            self.selected.remove(it.id)
        else:
            self.selected.add(it.id)

    def _keep_marked(self, cur_list: list[DiscoveredItem]) -> None:
        if not self.selected:
            self.status_msg = "First press [Space] to check [x] the essential items you want to KEEP!"
            return
        to_disable = [i for i in cur_list if i.id not in self.selected and _can_change(i)]
        if not to_disable:
            self.status_msg = "No unmarked local items can be disabled in this panel."
        elif not _confirm_change("Disable unmarked items", to_disable, self.use_color):
            self.status_msg = "Cancelled. No items changed."
        else:
            self._disable_extras(to_disable)

    def _disable_extras(self, to_disable: list[DiscoveredItem]) -> None:
        result = apply_action(to_disable, "disable", state_dir=self.sandbox, user_home=self.user_home)
        self.refresh_all(self.window_spec, self.show_ladder, rescan_items=True)
        changed = sum(record["ok"] for record in result["results"])
        self.status_msg = f"Turned off {changed} of {len(to_disable)} extras. (Undo in Tab 4)"
        if not result["ok"]:
            self.status_msg = f"{self.status_msg} {_first_failure(result)}"
        self.selected.clear()

    def _act_on(self, key: str, cur_list: list[DiscoveredItem]) -> None:
        action = _ACT_MAP[key]
        chosen = [i for i in self._all_kind() if i.id in self.selected] or [self._focused_item(cur_list)]
        if key == "r" and not _confirm_change("Remove selected items", chosen, self.use_color):
            self.status_msg = "Cancelled. No items changed."
            return
        res = apply_action(chosen, action, state_dir=self.sandbox, user_home=self.user_home)
        self.selected.clear()
        if action == "backup":
            self.status_msg = f"Backed up {res.get('count', 0)} item(s) to Markdown on Desktop!"
        else:
            self._after_change(action, res, chosen)

    def _after_change(self, action: str, res: dict, chosen: list[DiscoveredItem]) -> None:
        self.refresh_all(self.window_spec, self.show_ladder, rescan_items=True)
        changed = sum(record["ok"] for record in res["results"])
        self.status_msg = f"{action.capitalize()}: {changed} of {len(chosen)} item(s) changed."
        if res.get("op_id"):
            self.status_msg += " Local changes are in Undo."
        if any(record.get("native_provider") for record in res["results"]):
            self.status_msg += " Provider uninstall verified."
        if not res["ok"]:
            self.status_msg = f"{self.status_msg} {_first_failure(res)}"

    def _costs_key(self, key: str) -> None:
        if key == "ENTER":
            key = self.cost_focus
        elif key == "s":
            key = "e"
        if key in _COST_ACTIONS:
            self.cost_focus = key
        if key in ("UP", "DOWN", "PGUP", "PGDN"):
            self.cost_scroll = _scroll_to(key, self.cost_scroll, self.max_cost_scroll, self.cost_page_rows)
        elif key in ("p", "b", "w"):
            self._cost_period(key)
        elif key == "l":
            self._cost_ladder()
        elif key == "e":
            self.export_report()

    def _cost_period(self, key: str) -> None:
        target = _choose_cost_period(self.window_spec, self.use_color) if key == "p" else _adjacent_cost_period(self.window_spec, key)
        if target is None:
            self.status_msg = _PERIOD_KEPT[key]
        elif target != self.window_spec and self.refresh_all(target, self.show_ladder, rescan_items=False):
            self.cost_scroll = 0
            self.status_msg = f"Showing the last {describe_period(self.window_spec)}."

    def _cost_ladder(self) -> None:
        if self.refresh_all(self.window_spec, not self.show_ladder, rescan_items=False):
            self.cost_scroll = 0
            self.status_msg = "Use Up and Down to compare periods." if self.show_ladder else "Showing usage by app."

    def _undo_key(self, key: str) -> None:
        entries = list_undo(state_dir=self.sandbox)
        if key in ("a", "MARK_ALL"):
            self.undo_selected.update(entry["op_id"] for entry in entries)
        elif key == "n":
            self.undo_selected.clear()
        elif key in ("u", "UNDO", "ENTER"):
            self._restore(entries)
        elif entries:
            self._undo_move(key, entries)

    def _undo_move(self, key: str, entries: list[dict]) -> None:
        if key == "UP":
            self.undo_cursor = max(0, self.undo_cursor - 1)
        elif key == "DOWN":
            self.undo_cursor = min(len(entries) - 1, self.undo_cursor + 1)
        elif key == "SPACE":
            self.undo_selected.symmetric_difference_update({entries[min(self.undo_cursor, len(entries) - 1)]["op_id"]})

    def _restore(self, entries: list[dict]) -> None:
        if not entries:
            self.status_msg = "Nothing to undo right now — zero rescan!"
            return
        chosen = [e["op_id"] for e in entries if e["op_id"] in self.undo_selected]
        chosen = chosen or [entries[min(self.undo_cursor, len(entries) - 1)]["op_id"]]
        restored_count = 0
        blocked = 0
        for operation in chosen:
            res = undo_operation(op_id=operation, state_dir=self.sandbox)
            restored_count += len(res.get("restored", []))
            if res["ok"]:
                self.undo_selected.discard(operation)
            else:
                blocked += 1
        if restored_count:
            self.refresh_all(self.window_spec, self.show_ladder, rescan_items=True)
        self.status_msg = f"Restored {restored_count} item(s)."
        if blocked:
            self.status_msg += f" {blocked} change(s) are still available to retry."

    def _help_key(self, key: str) -> None:
        if key in ("PGUP", "PGDN"):
            self.help_scroll = max(0, self.help_scroll + (self.guide_page if key == "PGDN" else -self.guide_page))
            return
        moved = _move_index("DOWN" if key in ("SPACE", "ENTER") else key, self.help_card_idx, len(HELP_CARDS))
        if moved is not None:
            self.help_card_idx = moved
            self.help_scroll = 0

    def run(self) -> int:
        self.refresh_all(self.window_spec, self.show_ladder, rescan_items=True)
        while True:
            frame = self.render()
            _flush_frame(frame, footer_rows=4 + len(self.action_lines), dock_footer=True)
            key = _read_key()
            if not self.global_key(key, frame):
                self.screen_key(key)
            elif self.quit:
                return 0


def _run_tui_loop(sandbox: Path | None, user_home: Path | None, use_color: bool) -> int:
    return _Tui(sandbox, user_home, use_color).run()
