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


def test_a_desktop_that_could_not_be_read_is_never_called_empty(capsys):
    """Owner, 2026-12-24: "Of course there is a recycle bin on the desktop"; the check had said there was none."""
    assert trashmenu.see(run=lambda *_a, **_k: "NOTREAD\n") == 3
    out = capsys.readouterr().out
    assert "no-icon" not in out and "shows no" not in out and "right-click the Recycle Bin" in out


def test_no_icon_is_said_only_after_the_desktop_itself_answered():
    ps = trashmenu.SEE_PS
    assert "if (-not $icon) { Read-FkBin; exit 0 }" in ps
    assert ps.count("'NOICON'") == 1 and "-match 'bin=False') { 'NOICON' }" in ps and "645FF040" in ps
