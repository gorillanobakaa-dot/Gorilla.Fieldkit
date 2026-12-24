"""A tool that could not read, compare or finish something says so; it never answers "all good" for it."""
import hashlib
import json
import lzma

from fieldkit.firefox import ftl_repair
from fieldkit.github import traffic
from fieldkit.method import installverify, mcp_remote, mustinclude, preflightaudit, xzcheck


def test_a_failed_read_keeps_the_date_of_the_last_whole_one():
    saved = {"days": {"2026-12-20": {"views": 9}}, "stars": {}, "at": 1000}
    days = {"2026-12-21": {"views": 1}}
    assert traffic.merge(saved, days, 5, [], 9000, "clones: no answer")["at"] == 1000
    assert traffic.merge(saved, days, 5, [], 9000)["at"] == 9000


def test_an_archive_that_is_cut_off_is_not_unpacked(monkeypatch):
    whole = lzma.compress(b"some words " * 9000, format=lzma.FORMAT_XZ)
    seen = xzcheck.blocks(whole)
    monkeypatch.setattr(xzcheck, "blocks", lambda data: seen)       # the list of blocks is read from the end of the file
    assert xzcheck.check_stream(whole, 128 << 20, "a.xz")["fits_cap"]
    got = xzcheck.check_stream(whole[:-40], 128 << 20, "a.xz")
    assert not got["ok"] and not got["fits_cap"] and any("cut off" in p for p in got["problems"])


def test_a_server_that_speaks_another_protocol_is_refused(monkeypatch):
    def answers(version):
        s = mcp_remote.RemoteMCPSession("https://example.org/mcp")
        monkeypatch.setattr(s, "rpc", lambda *a, **k: (200, {"result": {"protocolVersion": version}}, None))
        return s.initialize()
    assert answers("2025-03-26")["ok"] and answers("2024-11-05")["ok"]
    for other in ("1999-01-01", None):
        got = answers(other)
        assert not got["ok"] and "does not speak" in got["error"]


def test_a_row_that_names_no_commit_is_told_and_a_title_row_is_not(tmp_path):
    unread = []
    rows = mustinclude.parse("| Fix | PR / merge |\n|---|---|\n| One | 11 |\n| Two | pending |\n"
                             "| Three | pending | NOT IN THIS RELEASE: later |\n", unread)
    assert [r["fix"] for r in rows] == ["One"] and unread == ["Two"]


def test_a_second_desktop_entry_is_compared_when_the_release_has_none(tmp_path, monkeypatch):
    dirs = [tmp_path / "a", tmp_path / "b"]
    for d, text in zip(dirs, ("[Desktop Entry]\nExec=x\nIcon=x\n", "[Desktop Entry]\nExec=old\nIcon=x\n")):
        d.mkdir()
        (d / "x.desktop").write_text(text, encoding="utf-8")
    monkeypatch.setattr(installverify, "app_dirs", lambda e: dirs)
    monkeypatch.setattr(installverify, "tilde", lambda p, e: str(p))

    def entry(ref):
        rows, _eff, _f = installverify.check_desktop("x", ref, {"home": tmp_path}, lambda a: (0, "", ""))
        return next(r for r in rows if "desktop.entry" in json.dumps(r))
    assert not entry({})["ok"], "a second, different entry with nothing to compare it with read as fine"
    (dirs[1] / "x.desktop").write_bytes((dirs[0] / "x.desktop").read_bytes())
    assert entry({})["ok"]
    assert not entry({"desktop_sha": hashlib.sha256(b"another").hexdigest()})["ok"]


def test_a_ci_step_that_starts_with_fieldkit_is_read(tmp_path):
    (tmp_path / "w.yml").write_text("jobs:\n  a:\n    steps:\n      - run: fieldkit parity os --check\n      - run: |\n"
                                    "          echo the fieldkit tool\n          fk plan rows && python -m fieldkit ci plan\n",
                                    encoding="utf-8")
    assert sorted(preflightaudit.ci_commands(tmp_path, ["w.yml"])) == [
        "fieldkit parity os --check", "fk plan rows", "python -m fieldkit ci plan"]


def test_a_gate_with_findings_never_says_nothing_to_do(tmp_path, capsys):
    f = tmp_path / "browser" / "locales" / "en-US" / "x.ftl"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"m = { PLATFORM() ->\r\n    [Gorilla linux] Open Gorilla Gorilla\r\n   *[other] Close\r\n}\r\n")
    assert ftl_repair.main(["gate", str(tmp_path)]) == 3
    assert "nothing to do" not in capsys.readouterr().out
