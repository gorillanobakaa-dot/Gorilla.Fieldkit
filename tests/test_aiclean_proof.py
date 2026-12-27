"""The clean proof (owner order 2026-12-26 21:33): record what a preview names, clean, check that it is gone."""
import json
import os

from fieldkit.aiclean import cleaner, proof
import inspect


def _listing(tmp_path, places, kept=()):
    lines = ["CLEAN PREVIEW - clean slate - 20261227-020143", "%d places, 1.0 MB, would go to the Recycle Bin." % len(places), "",
             "=== kiro  1.0 MB"]
    lines += ["  [%s] %10s  %s%s" % (role, "12.3 KB", path, ("   - " + what) if what else "") for role, path, what in places]
    lines += ["", "=== in use now by a running tool (listed and measured, not moved)"]
    lines += ["  kiro  %10s  %s" % ("1.0 MB", k) for k in kept]
    lines += ["", "=== left alone on purpose"] + ["  kiro: in use now by the running tool: %s" % k for k in kept]
    path = tmp_path / "CLEAN-PREVIEW-20261227-020143.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return str(path)


def _make(tmp_path):
    folder, single, empty, kept = tmp_path / "sessions", tmp_path / "state.db", tmp_path / "old", tmp_path / "live"
    (folder / "a").mkdir(parents=True)
    (folder / "a" / "one.jsonl").write_text("x" * 10)
    (folder / "two.jsonl").write_text("y" * 5)
    single.write_text("z" * 7)
    kept.mkdir()
    (kept / "now.log").write_text("busy")
    listing = _listing(tmp_path, [("history", str(folder), "conversations"), ("P", str(single), ""),
                                  ("cache", str(empty), "already gone")], kept=[str(kept)])
    return listing, folder, single, kept


def test_the_line_this_reads_is_the_line_the_cleaner_writes():
    assert '"  [%s] %10s  %s%s" % (i["role"], D.human(i["bytes"]), i["path"]' in inspect.getsource(cleaner.execute)
    assert '"=== %s  %s" % (pid, D.human(' in inspect.getsource(cleaner.execute)


def test_record_holds_every_place_a_clean_would_move_and_none_it_keeps(tmp_path):
    listing, folder, single, kept = _make(tmp_path)
    out, rows = proof.record(listing)
    assert out == os.path.splitext(listing)[0] + ".record.json" and json.load(open(out, encoding="utf-8"))["rows"] == rows
    assert [(r["group"], r["kind"], r["files"], r["bytes"]) for r in rows] == [
        ("history", "folder", 2, 15), ("P", "file", 1, 7), ("cache", "gone", 0, 0)]
    assert {r["tool"] for r in rows} == {"kiro"} and str(kept) not in [r["path"] for r in rows]


def test_check_is_red_while_a_recorded_place_still_holds_something(tmp_path, capsys):
    listing, folder, single, _kept = _make(tmp_path)
    out, _rows = proof.record(listing)
    assert proof.check(out)[:2] == (2, 0)                  # the place that was gone at the record is not counted
    assert proof.cmd(["check", out]) == 3
    assert "2 still hold something" in capsys.readouterr().out
    single.unlink()
    (folder / "two.jsonl").unlink()
    there, gone, left = proof.check(out)
    assert (there, gone) == (2, 1) and [(r["path"], r["now_files"], r["now_bytes"]) for r in left] == [(str(folder), 1, 10)]
    assert proof.cmd(["check", out]) == 3
    assert [r["path"] for r in json.load(open(os.path.splitext(out)[0] + ".left.json", encoding="utf-8"))] == [str(folder)]


def test_check_is_green_when_every_place_is_gone_or_an_empty_folder(tmp_path, capsys):
    listing, folder, single, _kept = _make(tmp_path)
    out, _rows = proof.record(listing)
    single.unlink()
    (folder / "two.jsonl").unlink()
    (folder / "a" / "one.jsonl").unlink()                  # the folders stay, with nothing in them
    assert proof.cmd(["check", out]) == 0
    assert "2 gone or empty now; 0 still hold something" in capsys.readouterr().out
    assert not os.path.exists(os.path.splitext(out)[0] + ".left.json")


def test_with_no_file_the_newest_list_and_the_newest_record_are_taken(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("fieldkit.aiclean.mapper.out_root", lambda: str(tmp_path))
    assert proof.cmd(["record"]) == 3 and "no preview list found" in capsys.readouterr().err
    listing, _folder, _single, _kept = _make(tmp_path)
    older = tmp_path / "CLEAN-PREVIEW-20261226-000000.txt"
    older.write_text("=== cursor  1.0 MB\n", encoding="utf-8-sig")
    os.utime(older, (1, 1))
    assert proof.newest("CLEAN-PREVIEW-*.txt", str(tmp_path)) == listing
    assert proof.cmd(["record"]) == 0
    assert "RECORDED 3 place(s), 3 file(s)" in capsys.readouterr().out
    assert proof.newest("*.record.json", str(tmp_path)) == os.path.splitext(listing)[0] + ".record.json"
    assert proof.cmd(["check"]) == 3                       # nothing was cleaned yet
    assert proof.cmd(["what"]) == 2 and proof.cmd(["--help"]) == 0


def test_the_proof_only_reads(tmp_path):
    listing, folder, single, kept = _make(tmp_path)
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    out, _rows = proof.record(listing)
    proof.check(out)
    assert sorted(str(p) for p in tmp_path.rglob("*")) == sorted(before + [out])


def test_the_uninstall_list_is_read_too(tmp_path):
    gone = tmp_path / "Kiro"
    gone.mkdir()
    (gone / "kiro.exe").write_text("program")
    lines = ["REMOVE PREVIEW - kiro - 20261227-020143", "Step A: 1 uninstall commands. Step B: 1 places, 1.0 MB.", "",
             "=== kiro", "  [uninstall] Kiro\n              winget uninstall Kiro", "  [app] %10s  %s  (by name)" % ("7 B", gone),
             "  [registry] HKCU\\Software\\Kiro", ""]
    listing = tmp_path / "REMOVE-PREVIEW-20261227-020143.txt"
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    _out, rows = proof.record(str(listing))
    assert [(r["tool"], r["group"], r["path"], r["files"]) for r in rows] == [("kiro", "app", str(gone), 1)]
    assert '"  [%s] %10s  %s%s" % (i["role"], D.human(i["bytes"]), i["path"], "  (by name)" if i["byname"] else "")' in inspect.getsource(cleaner)


def test_an_unknown_verb_names_every_verb_and_changes_nothing(capsys):
    from fieldkit.aiclean import cli
    assert cli.main(["nosuch"]) == 2
    said = capsys.readouterr().err
    assert "Nothing was changed" in said
    for verb in ("map", "order", "proof", "compare") + tuple(cli.VERBS):
        assert " %s" % verb in said, verb
