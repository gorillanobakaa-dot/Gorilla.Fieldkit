"""Order 8: single-folder Get-ChildItem rewrite and `fieldkit size find --max-depth N`."""
from __future__ import annotations

import shlex

from fieldkit.autopilot import toolrouter
from fieldkit.desk import size


def test_single_folder_gci_rewrites_to_copyable_max_depth_command():
    cmd = "Get-ChildItem -File | Select-Object -First 20 Name, Length"
    res = toolrouter.route(cmd)
    assert res and res["route"] == "recursive-file-search"
    rewritten = toolrouter.search_rewrite(cmd, res)
    assert rewritten is not None
    assert "size find --paths . --max-depth 1 --files" in rewritten

    # Order 14b: single folder with -Force and quoted path
    cmd2 = r"Get-ChildItem -Force 'C:\$Recycle.Bin'"
    res2 = toolrouter.route(cmd2)
    assert res2 and res2["route"] == "recursive-file-search"
    rewritten2 = toolrouter.search_rewrite(cmd2, res2)
    assert rewritten2 is not None
    assert r"size find --paths C:\$Recycle.Bin --max-depth 1" in rewritten2


def test_recursive_gci_stays_refused_without_shallow_rewrite():
    cmd = r"Get-ChildItem C:\Work\demo -Recurse"
    res = toolrouter.route(cmd)
    assert res and res["route"] == "recursive-file-search"
    assert toolrouter.search_rewrite(cmd, res) is None


def test_size_find_max_depth_1_lists_only_immediate_folder(tmp_path, capsys):
    (tmp_path / "top.txt").write_text("hi", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "deep.txt").write_text("hidden", encoding="utf-8")

    cmd = f'Get-ChildItem "{tmp_path}" -File'
    res = toolrouter.route(cmd)
    rewritten = toolrouter.search_rewrite(cmd, res)
    assert rewritten is not None
    # Strip the leading `python -m fieldkit size ` to pass argv to size.main
    tokens = shlex.split(rewritten, posix=False)
    idx = tokens.index("find")
    argv = [t.strip("\"'") for t in tokens[idx:]]

    rc = size.main(argv)
    assert rc == 0
    out = capsys.readouterr().out
    assert "top.txt" in out
    assert "deep.txt" not in out
