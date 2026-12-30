"""Windows: `git` on PATH is Git for Windows' starter (cmd\\git.exe), which starts the real git.exe: two programs for
each call. Measured 2026-12-30 on the owner's laptop: the keeper's plan shipment started 311 programs in its push step,
every git call twice. proc starts the real program itself; the command keeps the name `git`."""
from fieldkit import proc


def _layout(tmp_path, arch="mingw64"):
    (tmp_path / "cmd").mkdir()
    (tmp_path / "cmd" / "git.exe").write_bytes(b"")
    real = tmp_path / arch / "bin" / "git.exe"
    real.parent.mkdir(parents=True)
    real.write_bytes(b"")
    return str(tmp_path / "cmd" / "git.exe"), str(real)


def test_the_real_git_beside_the_starter_is_found(tmp_path):
    starter, real = _layout(tmp_path)
    assert proc.real_git(lambda name: starter) == real


def test_another_layout_or_no_git_leaves_the_name_alone(tmp_path):
    starter, real = _layout(tmp_path, arch="other")
    assert proc.real_git(lambda name: starter) is None, "no real program beside the starter"
    assert proc.real_git(lambda name: real) is None, "git on PATH is not the starter"
    assert proc.real_git(lambda name: None) is None


def test_a_git_child_is_started_as_one_program_and_keeps_its_name(monkeypatch):
    monkeypatch.setattr(proc, "_REAL_GIT", ["X:/real/git.exe"])
    assert proc._one_git({"cwd": "."}, (["git", "status"],)) == {"cwd": ".", "executable": "X:/real/git.exe"}
    assert proc._one_git({}, (["GIT.EXE", "status"],))["executable"] == "X:/real/git.exe"


def test_what_is_not_a_plain_git_command_is_left_alone(monkeypatch):
    monkeypatch.setattr(proc, "_REAL_GIT", ["X:/real/git.exe"])
    for kw, args in (({}, (["gh", "pr", "list"],)), ({}, ("git status",)), ({"shell": True}, (["git", "status"],)),
                     ({"executable": "mine"}, (["git", "status"],)), ({}, (["C:/x/git.exe", "status"],)), ({}, ())):
        assert proc._one_git(kw, args) == kw, (kw, args)


def test_the_real_git_is_looked_for_once_and_none_found_changes_nothing(monkeypatch):
    asked = []
    monkeypatch.setattr(proc, "_REAL_GIT", [])
    monkeypatch.setattr(proc, "real_git", lambda: asked.append(1))
    assert proc._one_git({}, (["git", "a"],)) == {} and proc._one_git({}, (["git", "b"],)) == {}
    assert asked == [1]


def test_every_windows_start_passes_the_one_git_step(monkeypatch):
    monkeypatch.setattr(proc.sys, "platform", "win32")
    monkeypatch.setattr(proc, "_REAL_GIT", ["X:/real/git.exe"])
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    assert proc._prepare({"capture_output": True}, (["git", "status"],))["executable"] == "X:/real/git.exe"
    back = proc._prepare({"creationflags": proc.BACKGROUND}, (["git", "gc"],))
    assert back["executable"] == "X:/real/git.exe", "a background git too"
