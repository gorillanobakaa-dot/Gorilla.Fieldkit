"""G17.98: a change whose subject names a plan row says in that row what is now true (2026-12-23: PR 2570 merged and
left G17.84 PARTLY; the keeper gave the row a job for work already on main)."""
import subprocess

from fieldkit import planrows


def git(root, *a):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=str(root),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def repo(tmp_path, with_rule=True):
    git(tmp_path, "init", "-q", "-b", "main")
    rows = tmp_path / planrows.FOLDER
    rows.mkdir(parents=True)
    (rows / "README.md").write_text("rows\n", encoding="utf-8")
    (rows / "G1.1.md").write_text("---\nstate: OPEN\n---\ndo the thing\n", encoding="utf-8")
    if with_rule:
        (rows / "G17.98.md").write_text("---\nstate: DONE\n---\nthe rule\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "main")
    git(tmp_path, "switch", "-qc", "fix/x")
    (tmp_path / "code.py").write_text("x = 1\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "G1.1: the thing is done")
    return tmp_path


def test_a_row_typed_in_a_work_folder_is_written_there_and_not_into_the_folder_of_the_running_code(tmp_path, monkeypatch):
    """2026-12-23 17:19: `fieldkit plan row G17.104 --state ...` in a job's work folder changed the installed copy."""
    from fieldkit import plan
    work = tmp_path / "work-folder"
    work.mkdir()
    repo(work)
    monkeypatch.chdir(work / "docs")                               # anywhere inside the work folder
    assert plan.main(["row", "G1.1", "--state", "DONE: the thing"]) == 0
    assert "state: DONE: the thing" in (work / planrows.DONE / "G1.1.md").read_text(encoding="utf-8")
    assert not (planrows.ROOT / planrows.OPEN / "G1.1.md").exists() and not (planrows.ROOT / planrows.DONE / "G1.1.md").exists()   # the running code's folder is untouched
    outside = tmp_path / "no-checkout"
    outside.mkdir()
    assert planrows.standing_in(outside) is None and planrows.standing_in(work / "docs") == work.resolve()


def test_the_subject_ids_are_read():
    assert planrows.named_rows("G17.96: two tests") == ["G17.96"]
    assert planrows.named_rows("G17.94, G17.95: keeper saves") == ["G17.94", "G17.95"]
    assert planrows.named_rows("G15.38 slice 5: four more") == ["G15.38"]
    assert planrows.named_rows("plan row G17.80: verified") == [] and planrows.named_rows("Fix G1.1 later: no") == []
    assert planrows.named_rows("Merge pull request #7 from o/fix/g17-96") == []


def test_a_named_row_whose_file_is_untouched_is_found_once():
    bad = planrows.named_unchanged(["G1.1: a", "G1.1: b", "G9.9: no such row", "G2.2: changed"],
                                   {f"{planrows.FOLDER}/G2.2.md"}, lambda row: row != "G9.9")
    assert bad == [("G1.1", "G1.1: a")]


def test_a_branch_that_names_a_row_and_leaves_it_is_told_what_to_type(tmp_path):
    repo(tmp_path)
    rc, lines = planrows.check("main", tmp_path)
    assert rc == 3 and "names row G1.1" in lines[0] and "fieldkit plan row G1.1 --state" in lines[-1]
    planrows.put("G1.1", state="DONE: the thing, this change", root=tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "row")
    assert planrows.check("main", tmp_path)[0] == 0


def test_a_branch_that_began_before_the_rule_is_never_turned_red(tmp_path):
    repo(tmp_path, with_rule=False)
    assert planrows.check("main", tmp_path)[0] == 0


def test_a_gap_row_id_keeps_its_suffix_so_the_row_file_it_changes_counts():
    assert planrows.named_rows("G11.45-skill-trash-9a96cb: fk gaps skips dot-folders") == ["G11.45-skill-trash-9a96cb"]
    assert planrows.named_rows("G17.84, G17.93: y") == ["G17.84", "G17.93"]
    assert planrows.named_unchanged(["G11.45-skill-trash-9a96cb: x"],
                                    {"docs/plan/rows/G11.45-skill-trash-9a96cb.md"}, lambda r: True) == []
