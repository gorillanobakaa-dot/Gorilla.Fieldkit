"""G13.13: a plan table never holds the same row id twice (hand-numbered clashes hid work)."""
from fieldkit import planrows

TWICE = "| Step | What | State |\n|---|---|---|\n| G9.19 | a | OPEN |\n| G9.20 | b | OPEN |\n| G9.19 | c | DONE |\n"


def test_duplicates_found():
    assert planrows.duplicates(TWICE) == ["G9.19"]


def test_unique_rows_pass():
    assert planrows.duplicates(TWICE.replace("| G9.19 | c", "| G9.21 | c")) == []


def test_check_plans_refuses(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TWICE, encoding="utf-8")
    rc, lines = planrows.check_plans(tmp_path)
    assert rc == 3 and "G9.19" in lines[0]


def test_check_plans_clean(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / planrows.DEFAULT).write_text(TWICE.replace("| G9.19 | c", "| G9.21 | c"), encoding="utf-8")
    assert planrows.check_plans(tmp_path)[0] == 0


def test_real_plans_have_no_duplicate_ids():
    rc, lines = planrows.check_plans()
    assert rc == 0, lines


def _row(root, folder, ident, state):
    (root / folder).mkdir(parents=True, exist_ok=True)
    (root / folder / f"{ident}.md").write_text(planrows.render({"state": state, "plan": "x", "text": "t"}), encoding="utf-8")


def test_one_number_in_both_folders_is_refused_by_the_check_and_the_push_gate(tmp_path):
    """G19.187: two branches each took G19.184; main held it finished, the branch held it open, nothing said so."""
    _row(tmp_path, planrows.FOLDER, "G9.1", "OPEN")
    _row(tmp_path, planrows.DONE_FOLDER, "G9.2", "DONE (PR #3)")
    assert planrows.twice(tmp_path) == [] and planrows.check_plans(tmp_path)[0] == 0
    _row(tmp_path, planrows.FOLDER, "G9.2", "OPEN")
    assert planrows.twice(tmp_path) == ["G9.2"]
    rc, lines = planrows.check_plans(tmp_path)
    assert rc == 3 and "G9.2 lie in both" in lines[0] and "next free number" in lines[0]
    found = planrows.place_gate(tmp_path, run=lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})())
    assert found and "G9.2" in found and "git mv" in found


def test_a_row_id_another_open_pull_request_adds_is_refused_with_the_next_free_id(tmp_path):
    """G19.219: two open branches each added G19.205; only the second merge showed it."""
    _row(tmp_path, planrows.FOLDER, "G19.204", "OPEN")
    prs = {"G19.205": [41], "G19.206": [41]}
    assert planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=42).count("#41") == 1
    msg = planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=42)
    assert "G19.205" in msg and "G19.207" in msg
    assert planrows.clash_gate(tmp_path, ["docs/plan/done/G19.205.md"], prs, own=41) is None
    assert planrows.clash_gate(tmp_path, ["docs/plan/rows/G19.300.md"], prs) is None


def test_a_branch_is_never_refused_by_its_own_open_pull_request(tmp_path):
    """G19.221, 2026-12-27 02:15: ten minutes after the gate merged it refused the second push of pull request 3463, because
    the row that pull request adds was 'also added by open pull request #3463'. Only the helper had a test, not the gate."""
    import json
    import types
    _row(tmp_path, planrows.FOLDER, "G19.206", "OPEN")
    prs = json.dumps([{"number": 3463, "headRefName": "fix/mine", "files": [{"path": "docs/plan/rows/G19.206.md", "additions": 9}]},
                      {"number": 50, "headRefName": "fix/other", "files": [{"path": "docs/plan/rows/G19.300.md", "additions": 1}]}])

    def on(branch):
        def run(cmd, **kw):
            if "rev-parse" in cmd:                                              # their file differs from this branch's own
                said = "theirs\n" if any(a.startswith("FETCH_HEAD:") for a in cmd) else "mine\n"
            else:
                said = prs if cmd[0] == "gh" else f"{branch}\n" if "--show-current" in cmd else "docs/plan/rows/G19.206.md\n"
            return types.SimpleNamespace(returncode=0, stdout=said)
        return run
    assert planrows.place_gate(tmp_path, run=on("fix/mine")) is None                 # the gate itself, as the push calls it
    assert "also added by open pull request #3463" in planrows.place_gate(tmp_path, run=on("fix/somebody-else"))
    assert planrows.open_pr_rows(".", on("x"), but="fix/mine") == {"G19.300": [50]}
    assert planrows.open_pr_rows(".", on("x")) == {"G19.206": [3463], "G19.300": [50]}


def test_open_pr_rows_reads_added_row_files_and_none_when_gh_fails():
    import json
    import types
    out = json.dumps([{"number": 7, "files": [{"path": "docs/plan/rows/G1.2.md", "additions": 3},
                                               {"path": "fieldkit/x.py", "additions": 1}]}])
    ok = lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=out)
    bad = lambda *a, **k: types.SimpleNamespace(returncode=1, stdout="")
    assert planrows.open_pr_rows(".", ok) == {"G1.2": [7]}
    assert planrows.open_pr_rows(".", bad) is None


def test_the_201st_open_pull_request_is_read_and_a_full_list_is_not_trusted():
    """G19.222: the list asked for 200; a row added by the 201st pull request was never seen."""
    import json
    import types

    def gh(total):
        def run(cmd, **kw):
            n = int(cmd[cmd.index("--limit") + 1])
            prs = [{"number": i, "headRefName": f"b{i}", "files": [{"path": f"docs/plan/rows/G9.{i}.md", "additions": 1}]}
                   for i in range(1, total + 1)][:n]
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(prs))
        return run
    assert planrows.open_pr_rows(".", gh(201))["G9.201"] == [201]
    assert planrows.open_pr_rows(".", gh(planrows.PR_LIMIT + 1)) is None    # cut list: NOT CHECKED


def test_a_request_with_this_branchs_own_content_is_not_a_second_writer(tmp_path):
    prs = {"G19.205": [41], "G19.206": [41]}
    rows = ["docs/plan/rows/G19.205.md", "docs/plan/rows/G19.206.md"]
    assert planrows.clash_gate(tmp_path, rows, prs, same=lambda rel, n: rel.endswith("205.md"))
    assert "G19.205" not in planrows.clash_gate(tmp_path, rows, prs, same=lambda rel, n: rel.endswith("205.md"))
    assert planrows.clash_gate(tmp_path, rows, prs, same=lambda rel, n: True) is None
    assert "G19.205" in planrows.clash_gate(tmp_path, rows, prs, same=lambda rel, n: False)


def test_same_writer_compares_content_with_the_branchs_own_commits(tmp_path):
    def fake(cmd, **kw):
        class R: returncode = 0; stdout = ""
        r = R()
        a = cmd[3:]
        if a[0] == "log":
            r.stdout = "c1\nc2\n"
        elif a[0] == "rev-parse":
            r.stdout = "blobB\n" if a[1] in ("FETCH_HEAD:x.md", "c2:x.md") else "blobA\n"
        return r
    assert planrows.same_writer(tmp_path, "x.md", 7, run=fake) is True
    def other(cmd, **kw):
        r = fake(cmd)
        if cmd[3] == "rev-parse" and cmd[4] == "FETCH_HEAD:x.md":
            r.stdout = "blobZ\n"
        return r
    assert planrows.same_writer(tmp_path, "x.md", 7, run=other) is False


def test_g19_463_a_batch_pull_request_is_not_a_second_user_of_a_row_id():
    """G19.463: a batch holds its members' commits, so every member clashed with its own batch."""
    import json
    import types
    row = {"path": "docs/plan/rows/G19.500.md", "additions": 5}
    out = json.dumps([{"number": 9, "headRefName": "night/batch-20261227-2010", "files": [row]},
                      {"number": 8, "headRefName": "fix/member", "files": [row]}])
    run = lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=out)
    assert planrows.open_pr_rows(".", run) == {"G19.500": [8]}      # the batch (9) is left out, a real second user stays
