"""Read keyboard, viewport, and Ctrl+wheel input from the PSUA Windows console."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as win


class _Coord(ct.Structure):
    _fields_ = [("x", ct.c_short), ("y", ct.c_short)]


class _Key(ct.Structure):
    _fields_ = [
        ("down", win.BOOL), ("repeat", win.WORD), ("vk", win.WORD),
        ("scan", win.WORD), ("char", win.WCHAR), ("modifiers", win.DWORD),
    ]


class _Mouse(ct.Structure):
    _fields_ = [
        ("position", _Coord), ("buttons", win.DWORD),
        ("modifiers", win.DWORD), ("flags", win.DWORD),
    ]


class _RecordData(ct.Union):
    _fields_ = [("key", _Key), ("mouse", _Mouse), ("size", _Coord)]


class _Record(ct.Structure):
    _fields_ = [("type", win.WORD), ("data", _RecordData)]


_KEY_EVENT = 0x01
_MOUSE_EVENT = 0x02
_WINDOW_BUFFER_SIZE_EVENT = 0x04
_CTRL_PRESSED = 0x0C
_SHIFT_PRESSED = 0x10
_MOUSE_WHEELED = 0x04
_SPECIAL_KEYS = {
    0x08: "BACKSPACE", 0x0D: "ENTER", 0x1B: "ESC", 0x20: "SPACE",
    0x21: "PGUP", 0x22: "PGDN", 0x23: "END_KEY", 0x24: "HOME_KEY",
    0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN", 0x70: "F1", 0x71: "F2",
}


def _mouse_key(mouse) -> str:
    if mouse.flags == _MOUSE_WHEELED and mouse.modifiers & _CTRL_PRESSED:
        delta = ct.c_short(mouse.buttons >> 16).value
        return {1: "ZOOM_IN", -1: "ZOOM_OUT"}.get((delta > 0) - (delta < 0), "")
    return ""


def _ctrl_key(key) -> str:
    """The name of a Ctrl+key chord, or "" when the chord means nothing here."""
    shift = bool(key.modifiers & _SHIFT_PRESSED)
    if key.vk == 0x41:
        return "SELECT_TEXT" if shift else "MARK_ALL"
    if key.vk == 0x43 and shift:
        return "COPY_TEXT"
    if key.vk == 0x5A:
        return "UNDO"
    if key.vk in (0x6B, 0xBB) or key.char in ("+", "="):
        return "ZOOM_IN"
    if key.vk in (0x6D, 0xBD) or key.char in ("-", "_"):
        return "ZOOM_OUT"
    return ""


def decode(record: _Record, preserve_case: bool = False) -> str:
    if record.type == _WINDOW_BUFFER_SIZE_EVENT:
        return "RESIZE"
    if record.type == _MOUSE_EVENT:
        return _mouse_key(record.data.mouse)
    if record.type != _KEY_EVENT or not record.data.key.down:
        return ""
    key = record.data.key
    if key.modifiers & _CTRL_PRESSED and _ctrl_key(key):
        return _ctrl_key(key)
    if key.vk == 0x09:
        return "SHIFT_TAB" if key.modifiers & _SHIFT_PRESSED else "TAB"
    if key.vk in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[key.vk]
    return _printable(key.char, preserve_case)


def _printable(char: str, preserve_case: bool) -> str:
    if char == "\x03":
        raise KeyboardInterrupt
    if not char.isprintable():
        return ""
    return char if preserve_case else char.lower()


class ConsoleInput:
    def __init__(self) -> None:
        self.api = ct.WinDLL("kernel32", use_last_error=True)
        self.api.GetStdHandle.argtypes = [win.DWORD]
        self.api.GetStdHandle.restype = win.HANDLE
        self.api.GetConsoleMode.argtypes = [win.HANDLE, ct.POINTER(win.DWORD)]
        self.api.SetConsoleMode.argtypes = [win.HANDLE, win.DWORD]
        self.api.ReadConsoleInputW.argtypes = [win.HANDLE, ct.POINTER(_Record), win.DWORD, ct.POINTER(win.DWORD)]
        self.handle = self.api.GetStdHandle(-10)
        mode = win.DWORD()
        if not self.api.GetConsoleMode(self.handle, ct.byref(mode)):
            raise ct.WinError(ct.get_last_error())
        self.original_mode = mode.value
        # Read Ctrl+C as a key record so Ctrl+Shift+C can copy. Plain Ctrl+C still exits.
        mode.value = (mode.value | 0x08 | 0x10 | 0x80) & ~(0x01 | 0x40 | 0x0200)
        if not self.api.SetConsoleMode(self.handle, mode):
            raise ct.WinError(ct.get_last_error())

    def restore(self) -> None:
        self.api.SetConsoleMode(self.handle, self.original_mode)

    def read(self, preserve_case: bool) -> str:
        event = _Record()
        count = win.DWORD()
        while True:
            if not self.api.ReadConsoleInputW(self.handle, ct.byref(event), 1, ct.byref(count)):
                raise ct.WinError(ct.get_last_error())
            key = decode(event, preserve_case) if count.value else ""
            if key:
                return key

