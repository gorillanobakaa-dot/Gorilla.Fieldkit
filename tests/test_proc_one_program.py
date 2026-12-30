"""Windows: `git` on PATH is Git for Windows' starter (cmd\\git.exe), which starts the real git.exe: two programs for
each call. Measured 2026-12-30 on the owner's laptop: the keeper's plan shipment started 311 programs in its push step,
every git call twice. proc starts the real program itself; the command keeps the name `git`."""
from fieldkit import proc


def _layout(tmp_path, arch="mingw64"):
    (tmp_path / "cmd").mkdir(parents=True)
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
    _, beside = _layout(tmp_path / "b")
    other = tmp_path / "b" / "mine" / "git.exe"
    assert proc.real_git(lambda name: str(other)) is None, f"not in cmd: somebody's own git, never swapped for {beside}"


def test_a_git_child_is_started_as_one_program_and_keeps_its_name(monkeypatch):
    monkeypatch.setattr(proc, "_REAL", {"git": "X:/real/git.exe", "gh": "X:/real/gh.exe"})
    assert proc._one_program({"cwd": "."}, (["git", "status"],)) == {"cwd": ".", "executable": "X:/real/git.exe"}
    assert proc._one_program({}, (["GIT.EXE", "status"],))["executable"] == "X:/real/git.exe"


def test_what_is_not_a_plain_git_command_is_left_alone(monkeypatch):
    monkeypatch.setattr(proc, "_REAL", {"git": "X:/real/git.exe", "gh": "X:/real/gh.exe", "python": "X:/real/python.exe"})
    for kw, args in (({}, (["python", "-m", "x"],)), ({}, ("git status",)), ({"shell": True}, (["git", "status"],)),
                     ({"executable": "mine"}, (["git", "status"],)), ({}, (["C:/x/git.exe", "status"],)), ({}, ())):
        assert proc._one_program(kw, args) == kw, (kw, args)


def test_the_real_program_is_looked_for_once_and_none_found_changes_nothing(monkeypatch):
    asked = []
    monkeypatch.setattr(proc, "_REAL", {})
    monkeypatch.setattr(proc, "ON_WINDOWS", True)
    monkeypatch.setattr(proc, "real_git", lambda: asked.append("git"))
    monkeypatch.setattr(proc, "real_gh", lambda: asked.append("gh"))
    for argv in (["git", "a"], ["git", "b"], ["gh", "a"], ["gh", "b"]):
        assert proc._one_program({}, (argv,)) == {}
    assert asked == ["git", "gh"]


def test_gh_behind_a_scoop_starter_is_started_itself(tmp_path, monkeypatch):
    real = tmp_path / "apps" / "gh.exe"
    real.parent.mkdir()
    real.write_bytes(b"")
    shim = tmp_path / "gh.shim"
    shim.write_text(f'path = "{real}"\n', encoding="utf-8")
    which = lambda name: str(tmp_path / "gh.exe")  # noqa: E731
    assert proc.real_gh(which) == str(real)
    monkeypatch.setattr(proc, "_REAL", {"gh": str(real)})
    assert proc._one_program({}, (["gh", "pr", "list"],)) == {"executable": str(real)}
    shim.write_text(f'path = "{real}"\nargs = --x\n', encoding="utf-8")
    assert proc.real_gh(which) is None, "a starter that adds arguments is kept"
    shim.write_text(f'path = "{tmp_path / "gone.exe"}"\n', encoding="utf-8")
    assert proc.real_gh(which) is None, "a program that is not there is never started"
    shim.unlink()
    assert proc.real_gh(which) is None and proc.real_gh(lambda name: None) is None


def test_every_windows_start_passes_the_one_git_step(monkeypatch):
    monkeypatch.setattr(proc.sys, "platform", "win32")
    monkeypatch.setattr(proc, "_REAL", {"git": "X:/real/git.exe", "gh": "X:/real/gh.exe"})
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    assert proc._prepare({"capture_output": True}, (["git", "status"],))["executable"] == "X:/real/git.exe"
    back = proc._prepare({"creationflags": proc.BACKGROUND}, (["git", "gc"],))
    assert back["executable"] == "X:/real/git.exe", "a background git too"


def test_a_pretended_windows_on_linux_looks_for_no_real_program(monkeypatch):
    monkeypatch.setattr(proc, "_REAL", {})
    monkeypatch.setattr(proc, "ON_WINDOWS", False)
    monkeypatch.setattr(proc, "real_git", lambda: "X:/real/git.exe")
    assert proc._real("git") is None
