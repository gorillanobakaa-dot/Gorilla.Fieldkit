"""P41: `fieldkit trashmenu see` reads the Recycle Bin's first menu. When the desktop shows no icon (L15, 2026-12-23:
the desktop FolderView had no items), it says how to show the icon, not to check the package."""
from fieldkit.desk import trashmenu


def test_no_icon_says_how_to_show_the_icon(capsys):
    assert trashmenu.see(run=lambda *_a, **_k: "NOICON\n") == 3
    out = capsys.readouterr().out
    assert "no-icon" in out and "Desktop icon settings" in out and "NEXT: fieldkit trashmenu see" in out
    assert "trashmenu status" not in out


def test_a_menu_without_the_entry_points_at_the_package(capsys):
    assert trashmenu.see(run=lambda *_a, **_k: "ITEM:Open\nITEM:Empty Recycle Bin\n") == 3
    assert "NEXT: fieldkit trashmenu status" in capsys.readouterr().out


def test_the_entry_in_the_first_menu_is_seen(capsys):
    assert trashmenu.see(run=lambda *_a, **_k: "ITEM:Open\nITEM:Gorilla Trash\n") == 0
    assert "seen" in capsys.readouterr().out
