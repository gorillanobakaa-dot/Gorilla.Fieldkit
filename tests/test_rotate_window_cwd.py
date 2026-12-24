"""G19.25: the window wait looks in the working folder first."""

def test_the_window_wait_looks_in_the_working_folder_not_every_project(tmp_path):
    """G19.25: each 0.5 s poll globbed every project folder; now the cwd's folder, the full walk every 20th poll."""
    from fieldkit.tokens import rotate_window as rw
    root, cwd = tmp_path / "projects", "C:/work/my repo"
    (root / "C--work-my-repo").mkdir(parents=True)
    (root / "other").mkdir()
    polls = []
    assert rw.first_record_of(root, "n1", cwd, polls) is None
    (root / "other" / "n1.jsonl").write_text("x", encoding="utf-8")        # a folder named otherwise: found on the walk
    assert rw.first_record_of(root, "n1", cwd, polls) is None              # poll 2: only the cwd folder
    polls.extend([1] * (rw.WALK_EVERY - 2))
    assert rw.first_record_of(root, "n1", cwd, polls) == root / "other" / "n1.jsonl"
    (root / "C--work-my-repo" / "n2.jsonl").write_text("x", encoding="utf-8")
    assert rw.first_record_of(root, "n2", cwd, [1]) == root / "C--work-my-repo" / "n2.jsonl"

