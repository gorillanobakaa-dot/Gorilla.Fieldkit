"""Copy explicitly selected text to the platform clipboard."""

import shutil
import subprocess
import sys

from fieldkit import proc as fkproc


def copy_text(text: str) -> bool:
    if not text:
        return False
    if sys.platform == "win32":
        return _copy_windows(text)
    for command in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
        if shutil.which(command[0]):
            try:
                result = fkproc.run(
                    command, input=text.encode("utf-8"), stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, check=False,
                )
                if result.returncode == 0:
                    return True
            except OSError:
                continue
    return False


def _copy_windows(text: str) -> bool:
    import ctypes as ct
    from ctypes import wintypes as win

    kernel = ct.WinDLL("kernel32")
    user = ct.WinDLL("user32")
    kernel.GetConsoleWindow.restype = win.HWND
    kernel.GlobalAlloc.argtypes = [win.UINT, ct.c_size_t]
    kernel.GlobalAlloc.restype = win.HGLOBAL
    kernel.GlobalLock.argtypes = [win.HGLOBAL]
    kernel.GlobalLock.restype = ct.c_void_p
    kernel.GlobalUnlock.argtypes = [win.HGLOBAL]
    kernel.GlobalFree.argtypes = [win.HGLOBAL]
    user.OpenClipboard.argtypes = [win.HWND]
    user.SetClipboardData.argtypes = [win.UINT, win.HANDLE]
    user.SetClipboardData.restype = win.HANDLE
    owner = kernel.GetConsoleWindow()
    if not owner or not user.OpenClipboard(owner):
        return False
    memory = None
    try:
        encoded = (text.replace("\n", "\r\n") + "\0").encode("utf-16-le")
        memory = kernel.GlobalAlloc(2, len(encoded))
        if not memory:
            return False
        pointer = kernel.GlobalLock(memory)
        if not pointer:
            return False
        ct.memmove(pointer, encoded, len(encoded))
        kernel.GlobalUnlock(memory)
        if not user.EmptyClipboard() or not user.SetClipboardData(13, memory):
            return False
        memory = None  # Windows owns the buffer after SetClipboardData.
        return True
    finally:
        if memory:
            kernel.GlobalFree(memory)
        user.CloseClipboard()
