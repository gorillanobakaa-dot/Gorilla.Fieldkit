from fieldkit.method import notice


def test_a_planted_disagreement_is_found():
    rows = {"X.1": "OWNER: waits for the yes (inbox 5, inbox 6)", "X.2": "OWNER: (inbox 7)", "X.3": "OPEN", "X.4": "PARKED (inbox 5)"}
    found = notice.pairs(rows, approved=lambda n: n in (5, 6))
    assert [f["row"] for f in found] == ["X.1"]            # X.2 has an unapproved item, X.3 is not waiting, X.4 is parked
    assert found[0]["items"] == [5, 6] and found[0]["id"] == notice.ID


def test_rows_are_read_from_row_files(tmp_path):
    d = tmp_path / "docs" / "plan" / "rows"
    d.mkdir(parents=True)
    (d / "A.1.md").write_text("---\nstate: OWNER (inbox 3)\n---\n# A.1\n", encoding="utf-8")
    assert notice.rows_of(tmp_path) == {"A.1": "OWNER (inbox 3)"}


def test_g19_558_a_merged_pull_request_with_a_row_still_waiting_is_found():
    rows = {"X.1": "PARTLY (pull request 7 waits for the merge)", "X.2": "PARTLY (PR 8 waits for the merge)",
            "X.3": "PARTLY (PR 7 merged, step 2 open)"}
    found = notice.merged_waiting(rows, merged={7})
    assert [f["row"] for f in found] == ["X.1"] and found[0]["prs"] == [7] and found[0]["id"] == notice.ID_MERGED


def test_g19_558_a_closed_job_the_anchor_lists_is_found():
    found = notice.job_closed_open({"T-1", "T-2"}, closed={"T-2", "T-3"})
    assert [f["job"] for f in found] == ["T-2"] and found[0]["id"] == notice.ID_JOB


def test_g19_558_each_finding_opens_one_mistake_record_by_itself(tmp_path):
    from fieldkit.method import mistakes
    p = tmp_path / "mistakes.yaml"
    p.write_text("entries: []\n", encoding="utf-8")
    found = notice.job_closed_open({"T-2"}, closed={"T-2"})
    assert notice.record(found, p) == [notice.ID_JOB]
    assert notice.record(found, p) == []                    # the second pass opens nothing new
    got = mistakes.load(p)["entries"]
    assert [e["id"] for e in got] == [notice.ID_JOB] and "T-2" in got[0]["what_happened"]
