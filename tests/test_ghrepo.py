"""`gh` learns its repository by starting git twice, four programs a call on Windows. fieldkit.proc tells it instead, read
from the git files (G19.132, 2026-12-30: 10 of 16 gh calls of one shipment asked)."""
import pytest

from fieldkit import ghrepo, proc

PLAIN = '[core]\n\tbare = false\n[remote "origin"]\n\turl = https://github.com/someone/Some.Tool.git\n\tfetch = +refs/heads/*:x\n'


def _repo(tmp_path, text=PLAIN):
    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / ".git" / "config").write_text(text, encoding="utf-8")
    return tmp_path


def test_the_repository_is_read_from_the_folder_and_from_below_it(tmp_path):
    top = _repo(tmp_path)
    (top / "a" / "b").mkdir(parents=True)
    assert ghrepo.of_folder(top) == ghrepo.of_folder(top / "a" / "b") == "someone/Some.Tool"


def test_a_work_folder_has_its_main_checkouts_repository(tmp_path):
    main = tmp_path / "main"
    main.mkdir()
    own = _repo(main) / ".git" / "worktrees" / "w"
    own.mkdir(parents=True)
    (own / "commondir").write_text("../..\n", encoding="utf-8")
    work = tmp_path / "w"
    work.mkdir()
    (work / ".git").write_text(f"gitdir: {own}\n", encoding="utf-8")
    assert ghrepo.of_folder(work) == "someone/Some.Tool"


@pytest.mark.parametrize("text", [
    PLAIN + '[remote "upstream"]\n\turl = https://github.com/other/Some.Tool.git\n',
    PLAIN + "\tgh-resolved = base\n",
    PLAIN + "[include]\n\tpath = more\n",
    PLAIN + '[url "https://x/"]\n\tinsteadOf = https://github.com/\n',
    PLAIN.replace("github.com", "example.org"),
    PLAIN.replace("https://", "ssh://"),
    "[core]\n\tbare = false\n",
])
def test_a_folder_that_leaves_a_doubt_is_left_to_gh(tmp_path, text):
    assert ghrepo.of_folder(_repo(tmp_path, text)) == ""


def test_only_a_command_that_needs_nothing_else_of_the_folder_is_told():
    for line in ("pr view 5 --json state", "pr list --limit 3", "run list", "api repos/{owner}/{repo}", "pr merge 5 --merge"):
        assert ghrepo.asks(["gh", *line.split()]), line
    for line in ("pr view --json state", "pr create --fill", "pr checkout 5", "pr merge 5 --delete-branch", "pr view 5 -R a/b",
                 "pr view 5 --repo=a/b", "release create v1", "auth status", "repo view", "pr"):
        assert not ghrepo.asks(["gh", *line.split()]), line


def test_a_repository_somebody_chose_is_never_replaced(tmp_path):
    cwd, argv = str(_repo(tmp_path)), ["gh", "pr", "list"]
    assert ghrepo.told({"cwd": cwd, "env": {"A": "1"}}, argv)["env"] == {"A": "1", "GH_REPO": "someone/Some.Tool"}
    for name in ("GH_REPO", "GH_HOST", "GIT_DIR"):
        kw = {"cwd": cwd, "env": {name: "mine"}}
        assert ghrepo.told(kw, argv) == kw, name


def test_every_gh_start_passes_the_step_and_no_other_program_does(tmp_path):
    kw = {"cwd": str(_repo(tmp_path)), "env": {"TZ": "UTC"}, "capture_output": True}
    assert proc._prepare(dict(kw), (["gh", "pr", "list"],))["env"]["GH_REPO"] == "someone/Some.Tool"
    assert "GH_REPO" not in proc._prepare(dict(kw), (["git", "status"],))["env"]


def test_a_windowless_python_whose_output_is_read_shares_our_console(monkeypatch, tmp_path):
    for name in ("python.exe", "pythonw.exe"):
        (tmp_path / name).write_bytes(b"")
    quiet, shown = str(tmp_path / "pythonw.exe"), str(tmp_path / "python.exe")
    monkeypatch.setattr(proc.sys, "platform", "win32")
    monkeypatch.setattr(proc.nowindow, "console_python", lambda p: shown if p == quiet else p)
    monkeypatch.setattr(proc, "_shared_console", lambda: True)
    assert proc._prepare({"capture_output": True}, ([quiet, "-m", "x"],))["executable"] == shown
    assert "executable" not in proc._prepare({}, ([quiet, "-m", "x"],)), "nobody reads it: left as it is"
    assert "executable" not in proc._prepare({"creationflags": proc.BACKGROUND, "capture_output": True}, ([quiet],))
    monkeypatch.setattr(proc, "_shared_console", lambda: False)
    assert "executable" not in proc._prepare({"capture_output": True}, ([quiet, "-m", "x"],)), "no console to share"
