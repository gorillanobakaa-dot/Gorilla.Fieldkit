"""The kept copy of a repository's pull requests: one question per round for what changed (lifecycle/prmirror.py)."""
import pytest

from fieldkit.lifecycle import jobtruth, prmirror


def _row(n, state="OPEN", at="2026-12-28T10:00:00Z", branch=None):
    return {"url": f"https://github.com/o/r/pull/{n}", "state": state, "number": n, "headRefOid": f"h{n}",
            "headRefName": branch or f"b{n}", "updatedAt": at}


class Gh:
    def __init__(self, whole, changed=()):
        self.whole, self.changed, self.asked = list(whole), list(changed), []

    def __call__(self, *words):
        self.asked.append(words)
        return self.changed if "--search" in words else self.whole


def test_the_first_look_reads_the_whole_list_and_the_next_asks_only_what_changed(tmp_path):
    # 2026-12-28: 37 questions a round (19 pr view, 18 pr list --head) for what one question of 0.7 s answers
    p = tmp_path / "m.json"
    gh = Gh([_row(1), _row(2, "CLOSED")])
    rows, whole = prmirror.refresh(gh, "o/r", p)
    assert whole and len(rows) == 2 and "--search" not in gh.asked[0]
    gh.changed = [_row(2, "MERGED", "2026-12-28T11:00:00Z"), _row(3, at="2026-12-28T11:30:00Z")]
    rows, whole = prmirror.refresh(gh, "o/r", p)
    assert len(gh.asked) == 2 and "updated:>=2026-12-28T10:00:00Z sort:updated-desc" in gh.asked[1]
    assert whole and {r["number"]: r["state"] for r in rows} == {1: "OPEN", 2: "MERGED", 3: "OPEN"}
    prmirror.refresh(gh, "o/r", p)
    assert "updated:>=2026-12-28T11:30:00Z sort:updated-desc" in gh.asked[2]      # from the newest change seen


def test_a_full_page_of_changes_may_be_cut_so_the_whole_list_is_read(tmp_path, monkeypatch):
    p = tmp_path / "m.json"
    gh = Gh([_row(1)])
    prmirror.refresh(gh, "o/r", p)
    monkeypatch.setattr(prmirror, "PAGE", 2)
    gh.changed, gh.whole = [_row(2), _row(3)], [_row(1), _row(2), _row(3), _row(4)]
    rows, whole = prmirror.refresh(gh, "o/r", p)
    assert whole and len(rows) == 4 and "--search" not in gh.asked[-1]


def test_a_copy_that_dropped_its_oldest_rows_is_not_whole_and_reads_the_list_again(tmp_path, monkeypatch):
    p = tmp_path / "m.json"
    monkeypatch.setattr(prmirror, "KEEP", 2)
    gh = Gh([_row(1, at="2026-12-01T00:00:00Z"), _row(2), _row(3)])
    rows, whole = prmirror.refresh(gh, "o/r", p)
    assert not whole and sorted(r["number"] for r in rows) == [2, 3]
    assert prmirror.WHOLE not in prmirror.known(rows, "o/r", whole)
    prmirror.refresh(gh, "o/r", p)
    assert "--search" not in gh.asked[-1]                  # not whole: nothing is taken for granted


def test_github_not_answering_leaves_the_copy_as_it_was(tmp_path):
    p = tmp_path / "m.json"
    prmirror.refresh(Gh([_row(1)]), "o/r", p)
    before = p.read_text(encoding="utf-8")

    def down(*words):
        raise OSError("gh is down")
    with pytest.raises(OSError):
        prmirror.refresh(down, "o/r", p)
    assert p.read_text(encoding="utf-8") == before


def test_a_whole_copy_answers_none_for_a_branch_and_another_repository_is_still_asked(monkeypatch):
    alone = []
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: alone.append(argv) or [])
    known = prmirror.known([_row(1)], "o/r", True)
    assert jobtruth._of_branch(known, "o/r", "b1")[0]["number"] == 1 and alone == []
    assert jobtruth._of_branch(known, "o/r", "gone") == [] and alone == []
    assert jobtruth._of_branch(known, "o/other", "b1") == [] and len(alone) == 1
    assert jobtruth._of_branch(prmirror.known([_row(1)], "o/r", False), "o/r", "gone") == [] and len(alone) == 2


def test_ship_status_reads_the_whole_kept_copy_and_asks_github_nothing(tmp_path):
    # G19.511 step 5: shiprefs.pr_index (18 s on 4,000 PRs) answers from the keeper's copy
    row = {**_row(1, "MERGED", branch="x"), "baseRefName": "main", "isCrossRepository": False}
    prmirror.refresh(Gh([row]), "o/r", tmp_path / "m.json")
    assert prmirror.stored_index("o/r", tmp_path / "m.json") == {"x": [row]}
    assert prmirror.stored_index("other/r", tmp_path / "m.json") is None
    prmirror.refresh(Gh([_row(2)]), "o/r", tmp_path / "old.json")   # rows without the base field cannot answer
    assert prmirror.stored_index("o/r", tmp_path / "old.json") is None


def test_pr_index_prefers_the_kept_copy(monkeypatch):
    from fieldkit.method import shiprefs
    monkeypatch.setattr(prmirror, "stored_index", lambda slug, p=None: {"b": [{"number": 1}]})
    assert shiprefs.pr_index(lambda a: pytest.fail("asked GitHub"), "o/r") == {"b": [{"number": 1}]}
