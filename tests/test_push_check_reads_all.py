"""The privacy check of a push reads many files with few git programs, and still reads all of them (2026-12-24: one git
per file, 15 s for a push that joins main). Invented data only."""
import subprocess

import pytest

from fieldkit.core import privacy

SECRET = "zebra-" + "quartz-77"                        # split: the scanner reads this file too


@pytest.fixture
def repo(tmp_path):
    def g(*a, **k):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                               "core.autocrlf=false", *a], check=True, capture_output=True, text=True, **k).stdout.strip()
    g("init", "-q")
    (tmp_path / "README.md").write_text("clean\n", encoding="utf-8")
    g("add", "-A")
    g("commit", "-qm", "base")

    def commit(files, message="work"):
        for name, text in files.items():
            p = tmp_path / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.unlink() if text is None else p.write_bytes(text.encode("utf-8"))
        g("add", "-A")
        g("commit", "-qm", message)
        return g("rev-parse", "--short=9", "HEAD")
    commit.git, commit.path, commit.base = g, tmp_path, g("rev-parse", "HEAD")
    return commit


def found(repo):
    return privacy.push_check(repo.path, f"{repo.base}..HEAD", terms=[SECRET])["report"]


def test_every_file_is_read_whatever_stands_around_it(repo):
    repo({"a.txt": "clean\n", "empty.txt": "", "b.txt": f"x {SECRET}\n", "no-newline": "clean", "f/c.txt": f"\n\n{SECRET}",
          "nou\u0103.txt": SECRET, "last.txt": "clean\n"})
    assert {"b.txt", "f/c.txt", "nou\u0103.txt"} == {k for k in found(repo) if ":" not in k}


def test_the_number_of_programs_does_not_grow_with_the_files(repo, monkeypatch):
    from fieldkit import proc
    ran, real = [], proc.run
    monkeypatch.setattr(proc, "run", lambda *a, **k: ran.append(a) or real(*a, **k))
    counts = []
    for n in (2, 30):
        repo({f"d{n}/{i}.txt": f"{n} {i}\n" for i in range(n)})
        ran.clear()
        assert found(repo) == {}
        counts.append(len(ran))
    assert counts[0] == counts[1] <= 9


def test_big_files_are_read_a_part_at_a_time_and_none_is_skipped(repo, monkeypatch):
    monkeypatch.setattr(privacy, "READ_AT_ONCE", 50)
    repo({f"{i}.txt": f"{'x' * 30} {SECRET}\n" for i in range(5)} | {"big.txt": "y" * 200 + " " + SECRET})
    assert len([k for k in found(repo) if ":" not in k]) == 6
    assert list(privacy._read_groups([("a", 30), ("b", 30), ("c", 10), ("d", 200)])) == [["a"], ["b", "c"], ["d"]]


@pytest.mark.parametrize("cut", [0, 40, -1])
def test_an_answer_that_ends_early_is_not_read_as_clean(repo, monkeypatch, cut):
    repo({"a.txt": "clean\n", "b.txt": "clean too\n"})
    real = privacy._git_bytes
    monkeypatch.setattr(privacy, "_git_bytes", lambda r, *a, data=None: (
        real(r, *a, data=data)[:cut - 2 if cut < 0 else cut] if a[:2] == ("cat-file", "--batch") else real(r, *a, data=data)))
    assert "b.txt" in found(repo)


def test_git_that_fails_is_a_finding(repo, monkeypatch):
    c = repo({"a.txt": "clean\n"})
    real = privacy._git_bytes
    monkeypatch.setattr(privacy, "_git_bytes", lambda r, *a, data=None: None if "show" in a else real(r, *a, data=data))
    assert {f"{c}:changes", f"{c}:commit message"} <= set(found(repo))


def test_a_line_added_and_removed_again_is_found_in_its_own_commit(repo):
    one = repo({"a.txt": f"{SECRET}\n", "nou\u0103.txt": f"{SECRET}\n"})
    repo({"a.txt": "clean\n", "nou\u0103.txt": "clean\n"})
    said = repo({"b.txt": "clean\n"}, message=f"about {SECRET}\n\ncommit {'0' * 40}")
    assert set(found(repo)) == {f"{one}:a.txt", f"{one}:nou\u0103.txt", f"{said}:commit message"}


@pytest.mark.parametrize("before", ["++ /dev/null", "a\x0cb", "diff --git a/x b/x", "commit " + "0" * 40, "@@ -1 +1 @@"])
def test_no_line_of_a_file_hides_the_lines_after_it(repo, before):
    one = repo({"a.txt": f"{before}\n{SECRET}\n"})
    repo({"a.txt": "clean\n"})
    assert set(found(repo)) == {f"{one}:a.txt"}


def test_a_new_history_is_read_from_its_first_commit(repo):
    repo({"a.txt": f"{SECRET}\n"})
    repo({"a.txt": None})
    empty = repo.git("hash-object", "-t", "tree", "--stdin", input="")
    r = privacy.push_check(repo.path, f"{empty}..HEAD", terms=[SECRET, "clean"])["report"]
    assert "README.md" in r and any(k.endswith(":a.txt") for k in r) and f"{repo.base[:9]}:README.md" not in r


@pytest.mark.parametrize("name, value", [("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"),
                                         ("color.ui", "always"), ("color.diff", "always"), ("log.showRoot", "false"),
                                         ("diff.srcPrefix", "x/"), ("diff.dstPrefix", "y/"), ("diff.submodule", "log")])
def test_no_git_setting_of_the_person_hides_a_line(repo, name, value):
    one = repo({"a.txt": f"{SECRET}\n"})
    repo({"a.txt": "clean\n"})
    repo.git("config", name, value)
    assert set(found(repo)) == {f"{one}:a.txt"}


def test_the_first_commit_is_read_when_git_is_set_to_hide_it(tmp_path, repo):
    repo.git("config", "log.showRoot", "false")
    said = privacy._git_bytes(repo.path, *privacy.SHOW, repo.base).decode()
    assert privacy._added_lines(said) .keys() == {repo.base}
    assert [x.strip() for x in privacy._added_lines(said)[repo.base]["README.md"]] == ["clean"]


@pytest.mark.parametrize("shown", ["diff --git a b\n--- a\n+++ b\n@@ -0,0 +1 @@\n+x",
                                   "\x1b[1mdiff --git a/f b/f\x1b[m\n\x1b[1m+++ b/f\x1b[m\n\x1b[32m+x\x1b[m"])
def test_a_form_nobody_knows_is_not_read_as_clean(shown):
    gone = "diff --git a/f b/f\n--- a/f\n+++ /dev/null\n@@ -1 +0,0 @@\n-x"
    assert privacy._added_lines(f"commit 1\n\n{shown}\ncommit 2\n\n{gone}\ncommit 3\n") == {"2": {}, "3": {}}
