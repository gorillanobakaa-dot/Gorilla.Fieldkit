"""G9.9: a Recycle Bin viewer for Windows. See what is in the bin (name, folder, date deleted, size), preview a picture
or a text file, open an item with any program, copy items out without restoring, restore only the chosen ones.

It only reads, copies and restores: nothing here deletes or empties anything. The bin is read from the `$Recycle.Bin`
`$I` (metadata) and `$R` (data) pairs of each drive; restoring goes through the Shell's own "undelete" verb so Windows
removes the `$I` itself.

    fieldkit recyclebin list [--json]
    fieldkit recyclebin preview ID            text: printed; picture: shown in the viewer window / default viewer
    fieldkit recyclebin open ID [--with PROGRAM]
    fieldkit recyclebin copy ID... --to DIR   (never overwrites; a number is added to the name)
    fieldkit recyclebin restore ID...
    fieldkit recyclebin gui [--select PATH]   the window (the right-click "View with Fieldkit" starts it)
    fieldkit recyclebin install-explorer | uninstall-explorer   the right-click entry, current user only
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import string
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit import proc as fkproc

BIN_CLSID = "{645FF040-5081-101B-9F08-00AA002F954E}"
VERB = "Fieldkit.RecycleBinViewer"
TITLE = "View with Fieldkit"
KEYS = (rf"Software\Classes\CLSID\{BIN_CLSID}\shell\{VERB}",
        rf"Software\Classes\*\shell\{VERB}",
        rf"Software\Classes\Directory\shell\{VERB}")
# Ordinary files and folders must not get the entry: only items whose path is inside a bin.
APPLIES_TO = 'System.ItemPathDisplay:~<"$Recycle.Bin"'
TEXT_EXT = {".txt", ".md", ".json", ".log", ".csv", ".xml", ".yaml", ".yml", ".py", ".ps1", ".js", ".ts", ".html",
            ".htm", ".css", ".ini", ".cfg", ".toml", ".jsonl", ".srt", ".vtt", ".rs", ".go", ".c", ".h", ".sh", ".bat"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico"}
_EPOCH = datetime.datetime(1601, 1, 1)


def parse_i(data: bytes) -> dict | None:
    """One `$I` file: version 1 (Vista-10, fixed 520-byte path) or 2 (Windows 10 and later, length-prefixed path)."""
    if len(data) < 24:
        return None
    version, size, ft = struct.unpack_from("<qqq", data, 0)
    if version == 1:
        raw = data[24:24 + 520]
    elif version == 2 and len(data) >= 28:
        (chars,) = struct.unpack_from("<i", data, 24)
        if chars <= 0 or chars > 32768:
            return None
        raw = data[28:28 + chars * 2]
    else:
        return None
    path = raw.decode("utf-16-le", errors="replace").split("\x00", 1)[0]
    if not path:
        return None
    try:
        deleted = (_EPOCH + datetime.timedelta(microseconds=ft // 10)).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, ValueError):
        deleted = ""
    return {"original": path, "size": size, "deleted": deleted}


def _split(path: str) -> tuple[str, str]:
    cut = max(path.rfind("\\"), path.rfind("/"))
    return (path[:cut], path[cut + 1:]) if cut >= 0 else ("", path)


def items() -> list[dict]:
    """Everything in the bins this user may read. Not Windows: nothing."""
    if sys.platform != "win32":
        return []
    out = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\$Recycle.Bin")
        try:
            owners = [p for p in root.iterdir() if p.is_dir()]
        except OSError:
            continue
        for owner in owners:
            try:
                names = [p for p in owner.iterdir() if p.name.upper().startswith("$I")]
            except OSError:
                continue
            for meta in names:
                try:
                    info = parse_i(meta.read_bytes())
                except OSError:
                    continue
                data = meta.with_name("$R" + meta.name[2:])
                if not info or not (data.exists() or _is_dir(data)):
                    # a file's $R keeps its extension; look for the sibling by stem
                    cand = [p for p in owner.glob("$R" + meta.name[2:].split(".")[0] + "*")]
                    if not info or not cand:
                        continue
                    data = cand[0]
                folder, name = _split(info["original"])
                out.append({"id": f"{letter}:{meta.name}", "name": name, "folder": folder, "deleted": info["deleted"],
                            "size": info["size"], "kind": kind(name), "data": str(data), "meta": str(meta),
                            "dir": data.is_dir()})
    out.sort(key=lambda r: r["deleted"], reverse=True)
    return out


def _is_dir(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False


def kind(name: str) -> str:
    ext = os.path.splitext(name)[1].lower()
    return "image" if ext in IMAGE_EXT else "text" if ext in TEXT_EXT else "other"


def pick(ids: list[str], pool: list[dict] | None = None) -> list[dict]:
    pool = items() if pool is None else pool
    by = {r["id"].lower(): r for r in pool}
    missing = [i for i in ids if i.lower() not in by]
    if missing:
        raise KeyError("not in the bin: " + ", ".join(missing))
    return [by[i.lower()] for i in ids]


def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return str(n)


def free_name(folder: Path, name: str) -> Path:
    """A name that does not exist yet in folder: "a.txt", "a (2).txt", ... Copies never overwrite."""
    target = folder / name
    stem, ext = os.path.splitext(name)
    n = 2
    while target.exists():
        target = folder / f"{stem} ({n}){ext}"
        n += 1
    return target


def copy_out(rows: list[dict], dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    done = []
    for r in rows:
        target = free_name(dest, r["name"])
        if r["dir"]:
            shutil.copytree(r["data"], target)
        else:
            shutil.copy2(r["data"], target)
        done.append(target)
    return done


def read_text(row: dict, limit: int = 20000) -> str:
    if row["dir"]:
        return "(a folder)"
    with open(row["data"], "rb") as fh:
        raw = fh.read(limit)
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def view_dir() -> Path:
    return Path(tempfile.gettempdir()) / "fieldkit-recyclebin-view"


def open_item(row: dict, program: str | None = None) -> Path:
    """Copy the item (with its real name) to a scratch folder and open the copy; the bin is never touched."""
    target = copy_out([row], view_dir() / row["id"].replace(":", "_").replace("$", ""))[0]
    if program:
        fkproc.Popen([program, str(target)])
    else:
        os.startfile(str(target))  # type: ignore[attr-defined]
    return target


def restore(rows: list[dict]) -> str:
    """Restore only these items through the Shell's own undelete verb, in one hidden PowerShell."""
    want = json.dumps([r["data"] for r in rows]).replace("'", "''")
    ps = ("$want = '" + want + "' | ConvertFrom-Json; $n = 0; "
          "$bin = (New-Object -ComObject Shell.Application).NameSpace(10); "
          "foreach ($it in $bin.Items()) { if ($want -contains $it.Path) { "
          "foreach ($v in $it.Verbs()) { if ($v.Name.Replace('&','') -match 'Restore|Undelete') { $v.DoIt(); $n++; break } } } }; "
          "Write-Output $n")
    try:
        res = fkproc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                         timeout=120, moving=True)
    except subprocess.TimeoutExpired:
        return "an unknown number (Windows stopped answering; look at the list again)"
    return (res.stdout or "").strip() or "0"


def _row_line(r: dict) -> str:
    return f"{r['id']}\t{r['name']}\t{r['folder']}\t{r['deleted']}\t{human(r['size'])}"


# ---- window --------------------------------------------------------------------------------------------------------

def gui(select: str | None = None) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    rows = items()
    root = tk.Tk()
    root.title("Recycle Bin: View with Fieldkit (reads, copies and restores; never deletes)")
    root.geometry("1100x620")
    cols = ("name", "folder", "deleted", "size")
    tree = ttk.Treeview(root, columns=cols, show="headings", selectmode="extended")
    for c, w in zip(cols, (260, 380, 140, 80)):
        tree.heading(c, text=c.capitalize())
        tree.column(c, width=w, anchor="w")
    tree.pack(side="left", fill="both", expand=True)
    side = tk.Frame(root, width=360)
    side.pack(side="right", fill="both")
    text = tk.Text(side, width=48, wrap="word")
    text.pack(fill="both", expand=True)
    state = {"photo": None}

    def fill():
        tree.delete(*tree.get_children())
        for r in rows:
            tree.insert("", "end", iid=r["id"], values=(r["name"], r["folder"], r["deleted"], human(r["size"])))

    def chosen():
        return [r for r in rows if r["id"] in tree.selection()]

    def show(_e=None):
        sel = chosen()
        text.delete("1.0", "end")
        state["photo"] = None
        if len(sel) != 1:
            text.insert("end", f"{len(sel)} chosen")
            return
        r = sel[0]
        if r["kind"] == "text":
            text.insert("end", read_text(r))
        elif r["kind"] == "image":
            ext = os.path.splitext(r["name"])[1].lower()
            if ext in (".png", ".gif"):
                try:
                    state["photo"] = tk.PhotoImage(file=r["data"])
                    f = max(1, state["photo"].width() // 340, state["photo"].height() // 500)
                    state["photo"] = state["photo"].subsample(f)
                    text.image_create("end", image=state["photo"])
                    return
                except tk.TclError:
                    pass
            text.insert("end", "Picture. Press Open to see it in the Windows image viewer or Paint.")
        else:
            text.insert("end", f"{r['name']}\nNo preview for this kind of file: use Open or Copy.")

    def do_open(program=None):
        for r in chosen():
            open_item(r, program)

    def do_open_with():
        program = simpledialog.askstring("Open with", "Program (for example mspaint or notepad):", parent=root)
        if program:
            do_open(program.strip())

    def do_copy():
        sel = chosen()
        if not sel:
            return
        dest = filedialog.askdirectory(title="Copy to (the bin keeps its items)",
                                       initialdir=str(Path.home() / "Desktop"))
        if dest:
            done = copy_out(sel, Path(dest))
            messagebox.showinfo("Copied", f"{len(done)} copied to {dest}. Nothing was restored or removed.")

    def do_restore():
        sel = chosen()
        if sel and messagebox.askyesno("Restore", f"Restore only the {len(sel)} chosen item(s) to where they were?"):
            restore(sel)
            rows[:] = items()
            fill()

    tree.bind("<<TreeviewSelect>>", show)
    bar = tk.Frame(side)
    bar.pack(fill="x")
    for label, cmd in (("Open", do_open), ("Open with...", do_open_with), ("Copy to...", do_copy),
                       ("Restore chosen", do_restore)):
        tk.Button(bar, text=label, command=cmd).pack(side="left", padx=2, pady=2)
    fill()
    if select:
        want = select.lower()
        for r in rows:
            if want in (r["data"].lower(), r["meta"].lower()):
                tree.selection_set(r["id"])
                tree.see(r["id"])
    root.mainloop()
    return 0


# ---- the right-click entry -------------------------------------------------------------------------------------------

def viewer_command() -> str:
    exe = Path(sys.executable).absolute()
    windowless = exe.with_name("pythonw.exe")
    exe = windowless if windowless.exists() else exe  # no console window per click
    if any(c in str(exe) for c in '"%\r\n'):
        raise ValueError("The Python executable path cannot be used in this Explorer verb.")
    return f'"{exe}" -I -m fieldkit recyclebin gui --select "%1"'


def install_explorer() -> str:
    import winreg

    command = viewer_command()
    for key_name in KEYS:
        is_item = key_name.split("\\")[2] != "CLSID"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, TITLE)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, "shell32.dll,31")
            if is_item:
                winreg.SetValueEx(key, "AppliesTo", 0, winreg.REG_SZ, APPLIES_TO)
                winreg.SetValueEx(key, "MultiSelectModel", 0, winreg.REG_SZ, "Single")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ,
                              command if is_item else command.replace(' --select "%1"', ""))
            if winreg.QueryValueEx(key, "")[0] is None:
                raise OSError("Explorer registration could not be verified.")
    return "Registered View with Fieldkit on the Recycle Bin and its items."


def in_explorer() -> bool:
    """Is the right-click entry there? (Windows only.)"""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        for name in KEYS:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, name + r"\command"))
    except OSError:
        return False
    return True


def uninstall_explorer() -> str:
    import winreg

    gone = 0
    for key_name in KEYS:
        for name in (key_name + r"\command", key_name):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
                gone += 1
            except FileNotFoundError:
                pass
    return f"Removed View with Fieldkit from the Recycle Bin menus ({gone} registry keys)."


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fieldkit recyclebin")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="list what is in the Recycle Bin")
    p.add_argument("--json", action="store_true")
    for name in ("preview", "open"):
        p = sub.add_parser(name,
            help={"preview": "show one item without restoring it", "open": "open a copy of one item"}[name])
        p.add_argument("id")
        if name == "open":
            p.add_argument("--with", dest="program")
    p = sub.add_parser("copy", help="copy items out without overwriting")
    p.add_argument("ids", nargs="+")
    p.add_argument("--to", required=True)
    p = sub.add_parser("restore", help="put items back where they were")
    p.add_argument("ids", nargs="+")
    p = sub.add_parser("gui", help="open the Recycle Bin window")
    p.add_argument("--select")
    sub.add_parser("install-explorer", help="add the right-click entry for this user")
    sub.add_parser("uninstall-explorer", help="remove the right-click entry")
    a = ap.parse_args(argv)
    if sys.platform != "win32":
        print("not-this-platform: the Recycle Bin viewer exists only on Windows")
        return 0
    try:
        if a.cmd == "list":
            rows = items()
            print(json.dumps(rows, indent=1) if a.json else "\n".join(_row_line(r) for r in rows) or "(empty)")
        elif a.cmd == "preview":
            r = pick([a.id])[0]
            if r["kind"] == "text":
                print(read_text(r))
            elif r["kind"] == "image":
                print(open_item(r))
            else:
                print(f"{r['name']}: no preview for this kind of file; use open or copy")
        elif a.cmd == "open":
            print(open_item(pick([a.id])[0], a.program))
        elif a.cmd == "copy":
            print("\n".join(str(t) for t in copy_out(pick(a.ids), Path(a.to))))
        elif a.cmd == "restore":
            print(f"restored {restore(pick(a.ids))} of {len(a.ids)}")
        elif a.cmd == "gui":
            return gui(a.select if a.select and a.select != "%1" else None)
        elif a.cmd == "install-explorer":
            print(install_explorer())
        else:
            print(uninstall_explorer())
    except (KeyError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
