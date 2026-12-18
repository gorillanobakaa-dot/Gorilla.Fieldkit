"""P41: the sparse MSIX manifest and the IExplorerCommand cdylib agree (no Windows needed)."""
import re
import xml.dom.minidom
from pathlib import Path

from fieldkit.desk import trashmenu

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_is_wellformed_and_names_every_type():
    doc = xml.dom.minidom.parseString(trashmenu.manifest(("Directory", "Directory\\Background", "*")))
    types = [n.getAttribute("Type") for n in doc.getElementsByTagName("desktop5:ItemType")]
    assert types == ["Directory", "Directory\\Background", "*"]
    assert doc.getElementsByTagName("desktop5:Verb")[0].getAttribute("Clsid") == trashmenu.CLSID
    assert doc.getElementsByTagName("com:Class")[0].getAttribute("Path") == trashmenu.DLL_NAME


def test_clsid_matches_the_rust_source():
    src = (ROOT / "rust/gorilla-trash-menu/src/lib.rs").read_text(encoding="utf-8")
    m = re.search(r"GUID::from_u128\(0x([0-9a-f_]+)\)", src)
    assert m and m.group(1).replace("_", "").upper() == trashmenu.CLSID.replace("-", "")


def test_png_is_valid():
    assert trashmenu._png().startswith(b"\x89PNG\r\n\x1a\n")


def test_not_this_platform(monkeypatch, capsys):
    monkeypatch.setattr(trashmenu.sys, "platform", "linux")
    assert trashmenu.main(["status"]) == 0
    assert "not-this-platform" in capsys.readouterr().out


def test_default_types_are_schema_valid():
    # MakeAppx 10.0.26100 rejects Folder, Drive and CLSID item types: only these three parse.
    assert set(trashmenu.RECYCLE_TYPES) <= {"*", "Directory", "Directory\\Background"}
    doc = xml.dom.minidom.parseString(trashmenu.manifest())
    assert len(doc.getElementsByTagName("desktop5:ItemType")) == len(trashmenu.RECYCLE_TYPES)


def test_recycle_dir_lists_asks_and_never_touches_the_bin(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("x")
    calls = []
    assert trashmenu.recycle_dir(tmp_path, ask=lambda _: "n", run=calls.append) == 4 and not calls
    assert trashmenu.recycle_dir(tmp_path, ask=lambda _: "y", run=calls.append) in (0, 3) and len(calls) == 1
    assert trashmenu.recycle_dir("C:\\$Recycle.Bin", ask=lambda _: "y", run=calls.append) == 4
    assert len(calls) == 1


def test_recycle_dir_keeps_desktop_ini_and_thumbs_db(tmp_path, capsys):
    for n in ("a.txt", "Desktop.INI", "thumbs.db"):
        (tmp_path / n).write_text("x")
    scripts = []
    assert trashmenu.recycle_dir(tmp_path, ask=lambda _: "y", run=scripts.append) in (0, 3)
    out = capsys.readouterr().out
    assert "1 item(s)" in out and "Desktop.INI (kept: system file)" in out and "thumbs.db (kept: system file)" in out
    assert "desktop.ini" in scripts[0] and "thumbs.db" in scripts[0]


def test_recycle_dir_uses_gorilla_size_in_batches_and_keeps_system_files(tmp_path):
    for n in ("a.txt", "b.txt", "Desktop.ini"):
        (tmp_path / n).write_text("x")
    (tmp_path / "sub").mkdir()
    calls = []
    assert trashmenu.recycle_dir(tmp_path, ask=lambda _: "y", size=calls.append) == 3  # nothing really moved here
    assert len(calls) == 1 and calls[0][:2] == ["recycle", "--whole-folder"]
    assert sorted(Path(p).name for p in calls[0][2:]) == ["a.txt", "b.txt", "sub"]


def test_batches_stay_under_the_command_line_limit():
    paths = ["C:\\" + "x" * 200 + str(i) for i in range(500)]
    groups = list(trashmenu._batches(paths))
    assert len(groups) > 1 and sum(map(len, groups)) == 500
    assert all(sum(len(p) + 3 for p in g) <= 24000 for g in groups)


def test_folder_launcher_does_not_change_into_a_checkout(tmp_path):
    text = trashmenu.write_folder_launcher(tmp_path).read_text(encoding="ascii")
    assert "cd /d" not in text and "-m fieldkit trashmenu recycle-dir --path %1" in text


def test_unregister_removes_the_package_register_added_and_register_is_journaled(monkeypatch, tmp_path, capsys):
    import sys
    from fieldkit.method import undo
    scripts = []
    monkeypatch.setattr(trashmenu, "_ps", lambda s, check=True: scripts.append(s) or "not registered")
    monkeypatch.setattr(trashmenu, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(trashmenu, "bindir", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("FIELDKIT_UNDO_DIR", str(tmp_path / "u"))
    assert trashmenu.main(["register"]) == 0
    assert any("Add-AppxPackage" in s for s in scripts)
    row = undo.listing()[0]
    assert row["inverse"][-2:] == ["fieldkit.desk.trashmenu", "unregister"]
    scripts.clear()
    assert trashmenu.main(["unregister"]) == 0
    assert scripts and "Remove-AppxPackage" in scripts[0] and not any("Add-AppxPackage" in s for s in scripts)

def test_parse_see_verdicts():
    assert trashmenu.parse_see("NOICON") == ("no-icon", [])
    assert trashmenu.parse_see("") == ("no-menu", [])
    v, items = trashmenu.parse_see("ITEM:Open\nITEM:Empty with Gorilla Trash...\nITEM:Show more options")
    assert v == "seen" and items[1].startswith("Empty with Gorilla")
    assert trashmenu.parse_see("ITEM:Open\nITEM:Empty Recycle Bin")[0] == "missing"

def test_see_exit_codes_and_never_clicks_an_item(capsys):
    scripts = []
    def run(script, check=False):
        scripts.append(script)
        return "ITEM:Empty with Gorilla Trash..."
    assert trashmenu.see(run) == 0
    assert trashmenu.see(lambda s, check=False: "ITEM:Open") == 3
    assert "Invoke" not in scripts[0] and "{ESC}" in scripts[0]
