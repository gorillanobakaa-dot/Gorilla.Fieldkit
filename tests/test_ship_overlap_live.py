"""G17.90: `ship overlap` sees work that is not pushed yet (other work folders) and `ship push` runs it by itself."""
import os
import subprocess
import time

from fieldkit.method import ship, train


def g(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                   capture_output=True, text=True)


class NoGH:
    def prs(self):
        return []

    def files(self, n):
        return []


def make(tmp_path):
    """origin + main checkout (branch mine) + one linked work folder (branch theirs)."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    main = tmp_path / "main"
    subprocess.run(["git", "clone", "-q", str(origin), str(main)], check=True, capture_output=True)
    (main / "a.txt").write_text("a\n")
    (main / "b.txt").write_text("b\n")
    g(main, "add", "-A")
    g(main, "commit", "-qm", "init")
    g(main, "branch", "-M", "main")
    g(main, "push", "-q", "-u", "origin", "main")
    g(main, "checkout", "-qb", "mine")
    other = tmp_path / "other"
    g(main, "worktree", "add", "-q", "-b", "theirs", str(other), "main")
    return main, other


def run(main):
    return train.overlap(str(main), NoGH(), "main", files=["a.txt"], prs=[], stations=[])


def test_uncommitted_edit_is_reported(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")
    hits = run(main)
    assert len(hits) == 1 and hits[0]["files"] == ["a.txt"]
    assert "work folder" in hits[0]["who"] and "theirs" in hits[0]["who"]


def test_committed_unpushed_change_is_reported(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")
    g(other, "commit", "-qam", "x")
    assert [h["files"] for h in run(main)] == [["a.txt"]]


def test_older_commit_of_a_folder_without_a_branch_is_reported(tmp_path):
    main, other = make(tmp_path)
    g(other, "checkout", "-q", "--detach")
    for name in ("a.txt", "b.txt"):
        (other / name).write_text("changed\n")
        g(other, "commit", "-qam", name)
    hits = run(main)
    assert [h["files"] for h in hits] == [["a.txt"]] and "(branch detached)" in hits[0]["who"]


def test_other_files_are_not_reported(tmp_path):
    main, other = make(tmp_path)
    (other / "b.txt").write_text("changed\n")
    assert run(main) == []


def test_this_folder_is_never_reported(tmp_path):
    main, other = make(tmp_path)
    (main / "a.txt").write_text("mine\n")
    assert run(main) == []


def test_broken_folder_is_skipped(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")
    dot = other / ".git"
    dot.unlink()
    dot.write_text("gitdir: " + str(tmp_path / "nowhere") + "\n")
    assert run(main) == []


def test_folder_with_open_pr_is_not_reported_twice(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")

    class G(NoGH):
        def files(self, n):
            return ["a.txt"]
    hits = train.overlap(str(main), G(), "main", files=["a.txt"],
                         prs=[{"number": 7, "headRefName": "theirs"}], stations=[])
    assert [h["who"] for h in hits] == ["PR #7 (theirs)"]


def test_edit_after_the_push_is_reported_when_the_pr_lacks_the_file(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed after the push\n")

    class G(NoGH):
        def files(self, n):
            return ["b.txt"]
    hits = train.overlap(str(main), G(), "main", files=["a.txt", "b.txt"],
                         prs=[{"number": 7, "headRefName": "theirs"}], stations=[])
    assert [h["files"] for h in hits] == [["b.txt"], ["a.txt"]]
    assert hits[0]["who"] == "PR #7 (theirs)" and "work folder" in hits[1]["who"]


def test_new_and_deleted_files_are_reported(tmp_path):
    main, other = make(tmp_path)
    (other / "new.txt").write_text("n\n")
    (other / "a.txt").unlink()
    hits = train.overlap(str(main), NoGH(), "main", files=["a.txt", "new.txt"], prs=[], stations=[])
    assert [h["files"] for h in hits] == [["a.txt", "new.txt"]]


def test_a_clean_folder_costs_no_git_status(tmp_path, monkeypatch):
    main, other = make(tmp_path)
    real, asked = train._run, []
    monkeypatch.setattr(train, "_run", lambda path, *a: asked.append(a) or real(path, *a))
    assert run(main) == [] and not [a for a in asked if "status" in a or "diff" in a]
    g(main, "config", "core.autocrlf", "false")          # the same bytes on every system: the commit holds LF
    (other / "a.txt").write_bytes(b"lf\n")
    g(other, "commit", "-qam", "lf")
    g(other, "push", "-q", "origin", "HEAD:main")
    (other / "a.txt").write_bytes(b"lf\r\n")            # line ends alone are no edit
    assert run(main) == [] and not [a for a in asked if "status" in a]


def test_the_check_still_works_when_the_shortcuts_are_refused(tmp_path, monkeypatch):
    main, other = make(tmp_path)
    monkeypatch.setattr(train, "ARGS_MAX", 0)
    (other / "b.txt").write_text("changed\n")
    assert run(main) == []
    (other / "a.txt").write_text("changed\n")
    g(other, "commit", "-qam", "x")
    assert [h["files"] for h in run(main)] == [["a.txt"]]


def test_the_other_index_is_not_touched(tmp_path):
    main, other = make(tmp_path)
    index = main / ".git" / "worktrees" / "other" / "index"
    text = (other / "a.txt").read_bytes()
    os.utime(other / "a.txt", (1, 1))        # a plain `git status` would rewrite the index for new file times
    before = index.read_bytes()
    (other / "a.txt").write_bytes(text + b"x")   # really edited: git status is asked
    os.utime(other / "b.txt", (1, 1))
    hits = train.overlap(str(main), NoGH(), "main", files=["a.txt", "b.txt"], prs=[], stations=[])
    assert [h["files"] for h in hits] == [["a.txt"]]
    assert index.read_bytes() == before


def test_every_recent_folder_is_read(tmp_path):
    main, other = make(tmp_path)
    for i in range(13):
        g(main, "worktree", "add", "-q", "-b", f"w{i}", str(tmp_path / f"w{i}"), "main")
    (other / "a.txt").write_text("changed\n")          # the oldest index of 14
    assert len(run(main)) == 1 and train._NOT_READ["n"] == 0


def test_old_folders_are_not_read(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")
    hits = train.folder_overlap(str(main), "main", {"a.txt"}, now=time.time() + 25 * 3600)
    assert hits == [] and train._NOT_READ["n"] == 1
    assert len(train.folder_overlap(str(main), "main", {"a.txt"}, now=time.time() + 23 * 3600)) == 1


def test_push_prints_overlap_and_still_succeeds():
    said = []
    rep = {"ok": True, "branch": "mine", "pushed": True}
    hit = [{"who": "work folder X (branch theirs)", "files": ["a.txt"]}]
    out = ship.overlap_note(".", "main", rep, check=lambda: hit, say=said.append)
    assert out["ok"] is True and out["overlap_lines"] == ["OVERLAP work folder X (branch theirs): a.txt"]
    assert said and "\toverlap\t" in said[0]
    assert ship._overlap_out(out) == out["overlap_lines"]


def test_check_failure_is_one_line_and_push_stands():
    def boom():
        raise RuntimeError("no net")
    out = ship.overlap_note(".", "main", {"ok": True, "branch": "m"}, check=boom, say=lambda line: None)
    assert out["ok"] is True and out["overlap_lines"][0].startswith("OVERLAP check not run: ")


def test_push_says_how_many_folders_were_not_read():
    def check():
        train._NOT_READ["n"] = 5
        return []
    out = ship.overlap_note(".", "main", {"ok": True, "branch": "m"}, check=check, say=lambda line: None)
    assert out["overlap_lines"] == ["overlap: 5 older work folders (git index unchanged for 24 h) were not read"]


LINES = ["OVERLAP work folder X (branch theirs): a.txt", "overlap: 5 older work folders were not read"]


def printed(monkeypatch, capsys, name, *flags):
    rep = {"ok": True, "auto": bool(flags), "branch": "mine", "said": "pushed 1 commit to origin/mine",
           "next": "wait for CI", "overlap_lines": LINES}
    monkeypatch.setattr(ship, name, lambda *a, **kw: rep)
    monkeypatch.setattr(ship, "_doctor_later", lambda repo: None)
    code = ship.main(["push", *flags, "--repo", ".", "--base", "main"])
    return code, capsys.readouterr().out.splitlines()


def test_plain_push_command_prints_overlap_before_next(monkeypatch, capsys):
    code, out = printed(monkeypatch, capsys, "push")
    assert code == 0 and out[-3:] == [*LINES, "NEXT: wait for CI"]


def test_auto_push_command_prints_overlap_before_next(monkeypatch, capsys):
    code, out = printed(monkeypatch, capsys, "auto", "--auto")
    assert code == 0 and out[-3:] == [*LINES, "NEXT: wait for CI"]
