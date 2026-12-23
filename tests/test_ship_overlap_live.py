"""G17.90: `ship overlap` sees work that is not pushed yet (other work folders) and `ship push` runs it by itself."""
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


def test_old_folders_are_not_read(tmp_path):
    main, other = make(tmp_path)
    (other / "a.txt").write_text("changed\n")
    hits = train.folder_overlap(str(main), "main", {"a.txt"}, now=time.time() + 3 * 24 * 3600)
    assert hits == [] and train._NOT_READ["n"] == 1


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
