"""Nothing private leaves in a comment, a title or a request's text (143 public comments carried the owner's computer
name until 2026-12-24: the push scan reads files only)."""
import json
import platform
import subprocess

import pytest

from fieldkit import proc
from fieldkit.core import privacy, publictext

PC = "KITCHEN-PC7"
GONE = "[private-term removed]"
HOME = "C:" + "\\" + "Users" + "\\" + "mary"          # built here: the file itself passes the scan


def test_a_comment_loses_the_name_and_keeps_its_meaning():
    argv = ["gh", "pr", "comment", "7", "-R", "o/r", "--body", f"ready by {PC} in {HOME} now"]
    out, said = publictext.clean(argv, terms=[PC])
    assert out[:-1] == argv[:-1] and said is None
    assert out[-1] == f"ready by {GONE} in ~ now"


def test_only_the_text_is_changed_never_an_address_or_a_branch():
    argv = ["gh", "pr", "create", "--head", PC, "-R", f"{PC}/r", f"--title=on {PC}", "--body", "clean"]
    out, _ = publictext.clean(argv, terms=[PC])
    assert out == [*argv[:7], f"--title=on {GONE}", "--body", "clean"]


def test_a_body_file_is_cleaned_without_touching_the_file(tmp_path):
    f = tmp_path / "body.md"
    f.write_text(f"built on {PC}\n", encoding="utf-8")
    out, said = publictext.clean(["gh", "pr", "create", "--body-file", str(f)], terms=[PC])
    assert out[-1] == "-" and said == f"built on {GONE}\n"
    assert PC in f.read_text(encoding="utf-8")
    f.write_text("nothing here\n", encoding="utf-8")
    argv = ["gh", "pr", "create", "-F", str(f)]
    assert publictext.clean(argv, terms=[PC]) == (argv, None)


def test_an_api_body_is_cleaned_value_by_value():
    raw = json.dumps({"body": f"line one\n{PC} did it", "labels": ["x"]})
    _, said = publictext.clean(["gh", "api", "-X", "POST", "p", "--input", "-"], raw, terms=[PC])
    assert json.loads(said) == {"body": f"line one\n{GONE} did it", "labels": ["x"]}
    out, _ = publictext.clean(["gh", "api", "p", "-f", f"description=on {PC}"], terms=[PC])
    assert out[-1] == f"description=on {GONE}"


def test_a_call_without_text_loads_nothing(monkeypatch):
    monkeypatch.setattr(privacy, "private_terms", lambda local=None: 1 / 0)
    publictext.clean(["gh", "api", "repos/o/r"])
    publictext.clean(["gh", "pr", "view", "7", "-t", "x"])


@pytest.mark.parametrize("call", ["run", "check_output", "check_call"])
def test_every_door_of_proc_cleans_the_text(call, monkeypatch, tmp_path):
    f = tmp_path / "notes.md"
    f.write_text(f"made on {PC}", encoding="utf-8")
    seen = {}

    def child(argv, **kw):
        seen.update(argv=argv, said=kw.get("input"))
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(privacy, "private_terms", lambda local=None: [PC])
    monkeypatch.setattr(proc.subprocess, "run", child)
    getattr(proc, call)(["gh", "release", "create", "v1", "--title", f"from {PC}", "--notes-file", str(f)], text=True)
    assert seen["said"] == f"made on {GONE}"
    assert seen["argv"] == ["gh", "release", "create", "v1", "--title", f"from {GONE}", "--notes-file", "-"]


def test_a_started_program_cleans_it_too_or_says_no(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(privacy, "private_terms", lambda local=None: [PC])
    monkeypatch.setattr(proc.subprocess, "Popen", lambda argv, **kw: started.append(argv))
    proc.Popen(["gh", "pr", "comment", "7", "--body", f"from {PC}"])
    assert started == [["gh", "pr", "comment", "7", "--body", f"from {GONE}"]]
    f = tmp_path / "b.md"
    f.write_text(PC, encoding="utf-8")
    with pytest.raises(ValueError):
        proc.Popen(["gh", "pr", "comment", "7", "--body-file", str(f)])
    assert len(started) == 1


def test_the_computers_own_name_is_private_without_a_list(monkeypatch):
    monkeypatch.setenv("COMPUTERNAME", PC)
    monkeypatch.setattr(platform, "node", lambda: "study-pc9.home.lan")
    assert privacy.computer_names() == [PC, "study-pc9"]
    assert {PC, "study-pc9"} <= set(privacy.private_terms())
    monkeypatch.setenv("COMPUTERNAME", "")
    monkeypatch.setattr(platform, "node", lambda: "debian")
    assert privacy.computer_names() == []                                # a plain word names nobody


def test_a_commit_message_is_as_public_as_a_file(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "one")
    base = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", f"built on {PC}")
    found = privacy.push_history(tmp_path, f"{base}..HEAD", [PC])
    assert [k.split(":", 1)[1] for k in found] == ["commit message"]


def test_a_page_file_of_gh_api_keeps_its_path_and_its_text_is_cleaned(tmp_path):
    """2026-12-24: `-F body=@C:/Users/NAME/AppData/.../page.md` became `@~/AppData/...` and the page of a new release
    was refused: "The system cannot find the path specified"."""
    page = tmp_path / "page.md"
    page.write_text("a clean page", encoding="utf-8")
    cmd = ["gh", "api", "repos/o/r/releases/1", "-X", "PATCH", "-F", f"body=@{page}"]
    assert publictext.clean(cmd, terms=[tmp_path.name]) == (cmd, None)
    page.write_text(f"made on {PC}", encoding="utf-8")
    argv, said = publictext.clean(cmd, terms=[PC])
    assert argv[-1] == "body=@-" and said == f"made on {GONE}"
    raw = ["gh", "api", "repos/o/r/releases/1", "-f", f"body=@{PC}"]            # -f sends the words themselves
    assert publictext.clean(raw, terms=[PC])[0][-1] == f"body=@{GONE}"
