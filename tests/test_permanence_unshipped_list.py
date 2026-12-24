"""G18.3: Zero has the list of the work folders whose work is not on GitHub (job, branch, what), and nothing is deleted."""
import json

from fieldkit.lifecycle import permanence


FOUND = [
    {"kind": "UNPUSHED", "root": r"C:\fk-scratch\wt-job-T-20261222-223643-ace805", "branch": "fix/x", "detail": "2 commit(s) ahead of origin/x"},
    {"kind": "UNCOMMITTED", "root": "/work/wt-session", "branch": "", "detail": "3 file(s): a, b, c"},
    {"kind": "WAITING", "root": "/work/wt-wait", "branch": "fix/w", "detail": "open PR"},
]


def test_the_list_names_job_branch_and_what_is_not_on_github():
    rows = permanence.unshipped_list(FOUND)
    assert [r["kind"] for r in rows] == ["UNPUSHED", "UNCOMMITTED"]                  # WAITING is not unshipped
    assert rows[0]["job"] == "T-20261222-223643-ace805" and rows[0]["branch"] == "fix/x"
    assert rows[1]["job"] == "" and rows[1]["branch"] == "(detached)" and "3 file" in rows[1]["detail"]


def test_it_is_written_for_zero_and_nothing_is_deleted(tmp_path):
    victim = tmp_path / "keep.txt"
    victim.write_text("work", encoding="utf-8")
    out = permanence.write_unshipped(FOUND, tmp_path / "coord" / "unshipped-folders.json")
    d = json.loads(out.read_text(encoding="utf-8"))
    assert len(d["folders"]) == 2 and d["at"] and victim.read_text(encoding="utf-8") == "work"


def test_a_folder_is_removed_only_on_proof(tmp_path):
    root = str(tmp_path)
    mk = lambda k: [{"kind": k, "root": root, "branch": "x", "detail": "d"}]
    assert permanence.may_remove(root, found=[], live=lambda r: [])[0] is True
    assert permanence.may_remove(root, found=mk("UNPUSHED"), live=lambda r: [])[0] is False
    assert permanence.may_remove(root, found=mk("UNCOMMITTED"), live=lambda r: [])[0] is False
    ok, why = permanence.may_remove(root, found=[], live=lambda r: [42])
    assert not ok and "42" in why
    assert permanence.may_remove(str(tmp_path / "gone"), found=[])[0] is False

def test_folders_git_no_longer_lists_and_records_with_no_folder_are_named(tmp_path):
    repo, scratch = tmp_path / "repo", tmp_path / "scratch"
    for d in (repo, scratch / "wt-live", scratch / "wt-orphan"):
        d.mkdir(parents=True)
    porcelain = (f"worktree {repo}\nHEAD a\n\nworktree {scratch / 'wt-live'}\nHEAD b\n\n"
                 f"worktree {scratch / 'wt-gone'}\nHEAD c\nprunable gitdir file points to non-existent location\n")
    rows = permanence.leftovers(str(repo), porcelain=porcelain)
    kinds = {(r["kind"], r["folder"].rsplit("wt-", 1)[-1]) for r in rows}
    assert kinds == {("RECORD", "gone"), ("ORPHAN", "orphan")}
    assert (scratch / "wt-orphan").is_dir()                                            # named, never deleted
    out = permanence.write_unshipped([], tmp_path / "u.json", extra=rows)
    assert len(json.loads(out.read_text(encoding="utf-8"))["leftovers"]) == 2
