"""doctor notices when the installed `fk` runs other code than the main checkout (core/editable.py)."""
import subprocess

from fieldkit import cli
from fieldkit.core import editable


def _repo(path, text):
    path.mkdir()
    (path / "f.txt").write_text(text, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t", "commit", "-qm", text]):
        subprocess.run(["git", "-C", str(path), *args], check=True)
    return path


def test_another_folder_with_other_code_is_stale_and_names_the_repair(tmp_path):
    main, old = _repo(tmp_path / "main", "new"), _repo(tmp_path / "old", "old")
    row = editable.stale(root=main, found=old)
    assert row["ok"] is False and row["install"].endswith(f'-m pip install --no-deps -e "{main}"')
    r = cli._with_command_check({"rows": [], "ok": True, "next": "n"}, check=lambda: row, sandbox=lambda: None)
    assert r["ok"] is False and r["next"] == row["install"]


def test_the_main_checkout_itself_and_a_level_copy_are_fine(tmp_path):
    main = _repo(tmp_path / "main", "new")
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", str(main), str(copy)], check=True)
    assert editable.stale(root=main, found=main) is None
    assert editable.stale(root=main, found=copy) is None
    assert editable.stale(root=tmp_path, found=copy) is None                    # no git: nothing to compare with


def test_a_linked_worktree_is_judged_by_its_main_checkout(tmp_path):
    main = _repo(tmp_path / "main", "new")
    tree = tmp_path / "tree"
    subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "--detach", str(tree)], check=True)
    assert editable.main_checkout(tree).samefile(main)


def test_repair_reinstalls_the_main_checkout_or_gives_the_command(tmp_path, capsys):
    seen = []

    def done(code):
        return lambda argv, **kw: seen.append(argv) or subprocess.CompletedProcess(argv, code, "", "")

    assert editable.repair({"install": "CMD"}, main=tmp_path, run=done(0)) == 0
    assert seen[0][1:] == ["-m", "pip", "install", "--no-deps", "-q", "-e", str(tmp_path)]
    assert editable.repair({"install": "CMD"}, main=tmp_path, run=done(1)) == 1
    assert "CMD" in capsys.readouterr().out


# -- G10.2: a sandboxed agent (Antigravity on Windows) and the editable install -------------------------------
DENIED_5 = "[WinError 5] Access is denied: 'D:\\tools\\Fieldkit'"


def _ran(code, out="", err="", seen=None):
    def run(argv, **kw):
        if seen is not None:
            seen.append(argv)
        return subprocess.CompletedProcess(argv, code, out, err)
    return run


def test_install_mode_tells_editable_from_wheel_by_pep_610(tmp_path):
    url = tmp_path.as_uri()
    kind, src = editable.install_mode(read=lambda: '{"url": "%s", "dir_info": {"editable": true}}' % url)
    assert kind == "editable" and src.samefile(tmp_path)
    assert editable.install_mode(read=lambda: '{"url": "%s", "dir_info": {}}' % url)[0] == "wheel"
    assert editable.install_mode(read=lambda: None) == ("wheel", None)            # from an index: no direct_url.json
    assert editable.install_mode(dist="no-such-dist-g10-2") == (None, None)


def test_doctor_names_the_sandbox_as_the_cause_and_offers_the_wheel(tmp_path):
    row = editable.sandboxed(mode=("editable", tmp_path), probe=lambda s: DENIED_5, imp=lambda: None)
    assert row["ok"] is False and row["name"] == "fk-sandbox" and row["mode"] == "wheel"
    assert "sandbox" in row["detail"] and "WinError 5" in row["detail"] and "no permission is widened" in row["detail"]
    assert "--force-reinstall" in row["install"] and " -e " not in row["install"]
    assert row["install"].endswith(f'"{tmp_path}"')
    # the fresh-Python import is the second witness (the agent's own view)
    assert editable.sandboxed(mode=("editable", tmp_path), probe=lambda s: None, imp=lambda: DENIED_5)["ok"] is False


def test_the_doctor_check_can_fail_and_stays_quiet_when_fine(tmp_path):
    assert editable.sandboxed(mode=("editable", tmp_path), probe=lambda s: None, imp=lambda: None) is None
    assert editable.sandboxed(mode=("wheel", tmp_path), probe=lambda s: DENIED_5, imp=lambda: DENIED_5) is None
    assert editable.sandboxed(mode=(None, None), probe=lambda s: DENIED_5, imp=lambda: DENIED_5) is None
    r = cli._with_command_check({"rows": [], "ok": True, "next": "n"}, check=lambda: None,
                                sandbox=lambda: editable.sandboxed(mode=("editable", tmp_path),
                                                                   probe=lambda s: DENIED_5, imp=lambda: None))
    assert r["ok"] is False and r["rows"][0]["name"] == "fk-sandbox" and r["next"] == r["rows"][0]["install"]
    fine = cli._with_command_check({"rows": [], "ok": True, "next": "n"}, check=lambda: None, sandbox=lambda: None)
    assert fine["ok"] is True and fine["rows"] == []


def test_denied_reads_the_folder_and_reports_only_a_permission_error(tmp_path, monkeypatch):
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "__init__.py").write_text("", encoding="utf-8")
    assert editable.denied(tmp_path) is None
    assert editable.denied(tmp_path / "missing") is None                            # missing: another check's business

    def no(path):
        raise PermissionError(13, "Access is denied", str(path))
    monkeypatch.setattr(editable.os, "scandir", no)
    assert "Access is denied" in editable.denied(tmp_path)


def test_import_denied_reads_the_fresh_pythons_error():
    tb = "Traceback (most recent call last):\n  ...\nPermissionError: " + DENIED_5
    assert editable.import_denied(run=_ran(1, err=tb)).startswith("PermissionError")
    assert editable.import_denied(run=_ran(1, err="ModuleNotFoundError: No module named 'fieldkit'")) is None
    assert editable.import_denied(run=_ran(0)) is None


def test_a_wheel_is_level_by_its_stamped_commit(tmp_path):
    main = _repo(tmp_path / "main", "new")
    head = subprocess.run(["git", "-C", str(main), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert editable.stale(root=main, mode=("wheel", None), stamp={"commit": head}) is None
    row = editable.stale(root=main, mode=("wheel", None), stamp={"commit": "0" * 40})
    assert row["ok"] is False and row["mode"] == "wheel" and " -e " not in row["install"]
    assert "unknown commit" in editable.stale(root=main, mode=("wheel", None), stamp={})["detail"]


def test_wheel_installs_without_e_and_stamps_the_commit(tmp_path, capsys):
    main = _repo(tmp_path / "main", "new")
    stamp, seen = tmp_path / "stamp.json", []
    assert editable.wheel(main, run=_ran(0, out="abc123\n", seen=seen), stamp=stamp) == 0
    pip = seen[0]
    assert pip[1:4] == ["-m", "pip", "install"] and "-e" not in pip and pip[-1] == str(main)
    assert editable.read_stamp(stamp)["commit"] == "abc123"
    assert editable.wheel(main, run=_ran(1), stamp=tmp_path / "s2.json") == 1
    assert "install FAILED" in capsys.readouterr().out and not (tmp_path / "s2.json").exists()


def test_a_made_up_install_never_writes_this_computers_stamp(tmp_path, monkeypatch):
    """2026-12-27 05:59: tests/test_sync_update.py (sync.reinstall -> wheel, a made-up pip, no stamp named) wrote the
    real fieldkit-wheel.json with its own pytest folder as the source; the installed fk lost its checkout."""
    import sys
    from pathlib import Path
    main = _repo(tmp_path / "main", "new")
    real = Path(sys.prefix) / "fieldkit-wheel.json"
    assert editable.stamp_path() != real, "tests/conftest.py gives the tests a stamp of their own"
    own = tmp_path / "own.json"
    monkeypatch.setenv("FIELDKIT_WHEEL_STAMP", str(own))
    assert editable.stamp_path() == own
    assert editable.wheel(main, run=_ran(0, out="abc123\n")) == 0
    assert not own.exists(), "a run that installed nothing writes nothing down"
    assert editable.wheel(main, run=_ran(0, out="abc123\n"), stamp=own) == 0      # a test of the stamp names its file
    assert editable.read_stamp(own)["source"] == str(main)


def test_doctor_names_a_stamp_whose_folder_is_gone(tmp_path):
    main = _repo(tmp_path / "main", "new")
    gone = str(tmp_path / "pytest-1662" / "here")
    assert editable.stamp_gone({"source": gone}) == gone
    assert editable.stamp_gone({"source": str(main)}) is None and editable.stamp_gone({}) is None
    row = editable.stale(root=main, mode=("wheel", None), stamp={"source": gone, "commit": None})
    assert "a folder that is gone" in row["detail"] and gone in row["detail"]
    assert "a folder that is gone" not in editable.stale(root=main, mode=("wheel", None), stamp={"source": str(main)})["detail"]
    # asked by the wheel itself, with no checkout beside the code: until 2026-12-27 the doctor said nothing there
    site = tmp_path / "site-packages"
    site.mkdir()
    lost = editable.stale(root=site, mode=("wheel", None), stamp={"source": gone, "commit": None})
    assert lost["ok"] is False and gone in lost["detail"] and lost["mode"] == "wheel"
    assert "pip install" in lost["install"] and " -e " not in lost["install"]
    assert editable.stale(root=site, mode=("wheel", None), stamp={"source": str(main)}) is None
    assert editable.stale(root=site, mode=("editable", None), stamp={"source": gone}) is None


def test_where_antigravity_is_the_installers_put_in_a_wheel_never_editable(tmp_path):
    src = _repo(tmp_path / "src", "new")
    seen = []
    assert editable.install(src, agy=True, run=_ran(0, seen=seen), stamp=tmp_path / "s.json") == 0
    assert "install" in seen[0] and "-e" not in seen[0] and seen[0][-1] == str(src)
    seen.clear()
    assert editable.install(src, forced=True, agy=False, run=_ran(0, seen=seen), stamp=tmp_path / "s.json") == 0
    assert "-e" not in seen[0]
    seen.clear()
    assert editable.install(src, agy=False, run=_ran(0, seen=seen)) == 0
    assert "-e" in seen[0]
    assert editable.install(src, agy=False, run=_ran(1)) == 1


def test_antigravity_is_found_on_path_or_where_it_installs_itself(tmp_path):
    none = lambda name: None
    assert editable.antigravity_here(which=lambda n: "/usr/bin/agy", home=tmp_path, env={})
    assert not editable.antigravity_here(which=none, home=tmp_path, env={"LOCALAPPDATA": str(tmp_path)})
    exe = tmp_path / "agy" / "bin" / "agy.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert editable.antigravity_here(which=none, home=tmp_path, env={"LOCALAPPDATA": str(tmp_path)})
    unix = tmp_path / "home" / ".local" / "bin" / "agy"
    unix.parent.mkdir(parents=True)
    unix.write_bytes(b"")
    assert editable.antigravity_here(which=none, home=tmp_path / "home", env={})


def test_both_installers_use_that_one_door_for_fieldkit_itself():
    ps1 = (editable.ROOT / "install.ps1").read_text(encoding="utf-8")
    sh = (editable.ROOT / "install.sh").read_text(encoding="utf-8")
    assert "[switch]$Wheel" in ps1 and "$flags += '--wheel'" in ps1
    assert "--wheel) WHEEL=1" in sh and 'FLAG="--wheel"' in sh
    for text in (ps1, sh):
        assert "-m fieldkit.core.editable" in text
        assert "--no-deps -e" not in text


def test_an_update_never_turns_a_wheel_back_into_editable(tmp_path, monkeypatch):
    from fieldkit.core import installed, sync
    built, seen = [], []
    monkeypatch.setattr(editable, "install_mode", lambda: ("wheel", None))
    monkeypatch.setattr(editable, "wheel", lambda src, run=None: built.append(src) or 0)
    monkeypatch.setattr(sync, "_git", lambda *a: "pyproject.toml")
    monkeypatch.setattr(installed, "locate", lambda: tmp_path)
    ok, text = sync.reinstall(tmp_path, "a", "b", run=_ran(0, seen=seen))
    assert ok and "wheel" in text and built == [tmp_path] and not seen


def test_a_wheel_rebuilds_from_the_folder_in_its_stamp(tmp_path, monkeypatch):
    import json
    stamp, seen, src = tmp_path / "stamp.json", [], tmp_path / "SRC-FOLDER"
    src.mkdir()
    stamp.write_text(json.dumps({"source": str(src)}), encoding="utf-8")
    monkeypatch.setattr(editable, "main_checkout", lambda *a: None)
    assert editable.wheel(run=_ran(0, seen=seen), stamp=stamp) == 0
    assert seen[0][-1] == str(src)
    # 2026-12-27: a stamp that names a folder that is gone sends pip nowhere; the folder with the rules is taken
    from fieldkit.core import rulesroot
    gone = tmp_path / "pytest-1662" / "here"
    stamp.write_text(json.dumps({"source": str(gone)}), encoding="utf-8")
    seen.clear()
    assert editable.wheel(run=_ran(0, seen=seen), stamp=stamp) == 0
    assert seen[0][-1] == str(rulesroot.rules_root(stamp={})) != str(gone)


def test_repair_keeps_a_wheel_a_wheel(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(editable, "wheel", lambda main, run=None: called.append(main) or 0)
    assert editable.repair({"install": "CMD", "mode": "wheel"}, main=tmp_path, run=_ran(0)) == 0
    assert called == [tmp_path]


def test_a_wheel_is_rebuilt_from_the_tree_that_is_level_with_main_not_an_old_checkout(tmp_path):
    # 2026-12-20: the repair rebuilt the wheel from a main checkout 67 commits behind; `fk relapse` ran old code
    main, inst, other = tmp_path / "main", tmp_path / "inst", tmp_path / "other"
    for d in (main, inst, other):
        (d / ".git").mkdir(parents=True)
    heads = {(str(main), "HEAD"): "old", (str(main), "refs/remotes/origin/main"): "new", (str(inst), "HEAD"): "new",
             (str(other), "HEAD"): "older"}

    def git(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, heads.get((cmd[2], cmd[-1]), "") + "\n", "")
    assert editable.level_source(main, run=git, others=[other, inst]) == inst
    assert editable.level_source(main, run=git, others=[other]) == main          # nothing level: as before
    heads[(str(main), "HEAD")] = "new"
    assert editable.level_source(main, run=git, others=[inst]) == main          # a level checkout is the source


def test_when_no_tree_is_level_the_wheel_comes_from_the_one_fewest_commits_behind(tmp_path):
    # 2026-12-22: a `git fetch` moved origin/main one merge past the installed tree; "nothing level" then meant the
    # working folder, 40 merges old, and the copy `fk` runs started duplicate reviewer sessions
    main, inst, job, plain = (tmp_path / n for n in ("main", "inst", "job", "plain"))
    for d in (main, inst, job):
        (d / ".git").mkdir(parents=True)
    plain.mkdir()
    out = {(str(main), "HEAD"): "old", (str(main), "refs/remotes/origin/main"): "new",
           (str(inst), "HEAD"): "near", (str(job), "HEAD"): "work",
           (str(main), "HEAD..new"): "40", (str(main), "new..HEAD"): "0",
           (str(inst), "HEAD..new"): "1", (str(inst), "new..HEAD"): "0",
           (str(job), "HEAD..new"): "0", (str(job), "new..HEAD"): "3"}

    def git(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, out.get((cmd[2], cmd[-1]), "") + "\n", "")
    assert editable.level_source(main, run=git, others=[inst]) == inst          # 1 behind beats 40 behind
    assert editable.level_source(main, run=git, others=[job, plain]) == main    # own work or no git: never a source
    assert editable.level_source(main, run=git, others=[job, inst, plain]) == inst
    out[(str(inst), "HEAD..new")] = "40"
    assert editable.level_source(main, run=git, others=[inst]) == main          # a tie stays with the working folder
    out[(str(inst), "HEAD..new")] = "41"
    assert editable.level_source(main, run=git, others=[inst]) == main
    out[(str(main), "new..HEAD")] = "2"                                         # the working folder has its own work
    assert editable.level_source(main, run=git, others=[inst]) == inst


def test_doctor_starts_one_fresh_python_for_both_checks(tmp_path, monkeypatch):
    seen = []
    fake = _ran(0, out=str(tmp_path / "fieldkit" / "__init__.py") + "\n", seen=seen)
    monkeypatch.setattr(editable.fkproc, "run", fake)
    monkeypatch.setattr(editable, "_FRESH", {})
    monkeypatch.setattr(editable.fresh_import, "__defaults__", (fake,))
    monkeypatch.setattr(editable.imported_from, "__defaults__", (fake,))
    monkeypatch.setattr(editable.import_denied, "__defaults__", (fake,))
    assert editable.imported_from() == tmp_path
    assert editable.import_denied() is None
    assert len(seen) == 1                                                    # one Python, read twice


def test_a_failed_reinstall_is_tried_again_before_fk_is_left_broken(tmp_path, capsys):
    """2026-12-15: sync's wheel install failed half-way and left every session without fieldkit; a second try works."""
    main = _repo(tmp_path / "main", "new")
    calls = []

    def flaky(argv, **kw):
        calls.append(argv)
        code = 1 if len(calls) == 1 else 0
        return subprocess.CompletedProcess(argv, code, "abc123\n", "ERROR: [WinError 32] file in use")
    assert editable.wheel(main, run=flaky, stamp=tmp_path / "stamp.json") == 0
    assert sum(1 for a in calls if "pip" in a) == 2
    assert editable.wheel(main, run=_ran(1, err="ERROR: [WinError 32] file in use"), stamp=tmp_path / "s.json") == 1
    assert "WinError 32" in capsys.readouterr().out


def test_a_running_launcher_is_renamed_before_pip_and_put_back_when_pip_fails(tmp_path, capsys):
    """2026-12-15: sync rebuilt the wheel from inside fieldkit.exe; Windows will not overwrite a running .exe, so the
    install failed, and the reason shown was pip's '[notice] new release' line."""
    main, scripts = _repo(tmp_path / "main", "new"), tmp_path / "Scripts"
    scripts.mkdir()
    for n in editable.LAUNCHERS:
        (scripts / n).write_text("old " + n, encoding="utf-8")
    seen = []

    def pip_writes_fresh_launchers(argv, **kw):
        seen.append(argv)
        if "pip" in argv:
            assert (scripts / "fk.exe.held").read_text(encoding="utf-8") == "old fk.exe", "the running one is moved"
            assert (scripts / "fk.exe").read_text(encoding="utf-8") == "old fk.exe", \
                "fk still starts during the install (2026-12-19: fk was 'command not found' for minutes)"
            for n in editable.LAUNCHERS:
                (scripts / n).write_text("new " + n, encoding="utf-8")
        return type("R", (), {"returncode": 0, "stdout": "abc123\n", "stderr": ""})()
    assert editable.wheel(main, run=pip_writes_fresh_launchers, stamp=tmp_path / "s.json", scripts=scripts) == 0
    assert (scripts / "fk.exe").read_text(encoding="utf-8") == "new fk.exe"
    assert (scripts / "fk.exe.held").read_text(encoding="utf-8") == "old fk.exe"
    assert "--disable-pip-version-check" in seen[0]

    def pip_fails(argv, **kw):
        return type("R", (), {"returncode": 1, "stdout": "", "stderr":
                              "ERROR: Could not install packages due to an OSError: [WinError 32] fk.exe\n"
                              "[notice] A new release of pip is available: 25.0.1 -> 26.3.1\n"})()
    capsys.readouterr()
    assert editable.wheel(main, run=pip_fails, stamp=tmp_path / "s2.json", scripts=scripts) == 1
    out = capsys.readouterr().out
    assert "WinError 32" in out and "new release of pip" not in out, "the real reason, not pip's notice"
    assert (scripts / "fk.exe").read_text(encoding="utf-8") == "new fk.exe", "a failed install puts the launcher back"


def test_a_fake_pip_never_touches_the_real_launchers(tmp_path, monkeypatch):
    """2026-12-15: a sanity call of a wheel test with a fake pip renamed the live fk.exe away; fk was gone 3 minutes."""
    def must_not_run(scripts=None):
        raise AssertionError("the real launchers were touched by a fake pip run")
    monkeypatch.setattr(editable, "_park_launchers", must_not_run)
    main = _repo(tmp_path / "main", "new")
    assert editable.wheel(main, run=_ran(0, out="abc123\n"), stamp=tmp_path / "s.json") == 0


def test_a_wheel_built_with_no_folder_named_comes_from_the_level_tree_too(tmp_path, monkeypatch):
    # 2026-12-22: `fieldkit doctor --wheel` and the speech hook's update built from the main checkout, 148 merges
    # behind, over a newer running copy; only the repair asked which tree is level
    main, inst = tmp_path / "main", tmp_path / "inst"
    for d in (main, inst):
        (d / ".git").mkdir(parents=True)
    monkeypatch.setattr(editable, "main_checkout", lambda *a: main)
    monkeypatch.setattr(editable, "level_source", lambda m, run=None, others=None: inst if m == main else None)
    seen = []
    assert editable.wheel(run=_ran(0, seen=seen), stamp=tmp_path / "s.json") == 0
    pip = next(a for a in seen if "install" in a)
    assert pip[-1] == str(inst)
