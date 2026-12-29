"""W8: no release without every fix on the must-include list."""
import subprocess

from fieldkit.method import mustinclude, ship

LIST = """| Fix | PR / merge | How |
|---|---|---|
| Merged fix | 11 | pkg |
| Unmerged fix | 12 | pkg |
| Commit fix | {c} | pkg |
| Left out | 13 | NOT IN THIS RELEASE: waits for next batch |
| Prose only | pending (branch x) | pkg |
"""


def _repo(tmp_path):
    def g(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b.c", "-c", "user.name=t", *a],
                              capture_output=True, text=True, check=True).stdout.strip()
    g("init", "-q")
    (tmp_path / "f").write_text("1")
    g("add", "f")
    g("commit", "-qm", "one")
    return g("rev-parse", "HEAD"), g


def test_parse_reads_prs_commits_and_skips():
    rows = mustinclude.parse(LIST.format(c="8b881868"))
    assert [(r["prs"], r["commits"], bool(r["skip"])) for r in rows] == [
        (["11"], [], False), (["12"], [], False), ([], ["8b881868"], False), (["13"], [], True)]


def test_unmerged_pr_refuses_and_all_merged_passes(tmp_path):
    head, _ = _repo(tmp_path)
    lst = tmp_path / "list.md"
    lst.write_text(LIST.format(c=head[:10]), encoding="utf-8")
    merged = {"11": head, "12": None}
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=lst, pr_merge=lambda n: (merged.get(n), "not merged"))
    assert not r["ok"] and r["state"] == "must-include-missing"
    assert any("pull request 12" in x for x in r["failed"]) and len(r["failed"]) == 1
    assert any("left out on purpose" in x for x in r["skipped"])
    merged["12"] = head
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=lst, pr_merge=lambda n: (merged.get(n), ""))
    assert r["ok"], r


def test_commit_not_ancestor_refuses(tmp_path):
    head, g = _repo(tmp_path)
    g("checkout", "-qb", "side")
    (tmp_path / "f").write_text("2")
    g("commit", "-aqm", "two")
    side = g("rev-parse", "HEAD")
    g("checkout", "-q", "-")
    lst = tmp_path / "list.md"
    lst.write_text(f"| Fix | PR / merge | How |\n|---|---|---|\n| Side | {side[:10]} | x |\n", encoding="utf-8")
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=lst, pr_merge=lambda n: (None, ""))
    assert not r["ok"] and "not in this release" in r["failed"][0]


def test_a_commit_of_digits_only_is_checked_and_a_date_is_not():
    row = "| Fix | {} | x |\n"
    assert mustinclude.parse(row.format("1234567890"))[0]["commits"] == ["1234567890"]
    assert mustinclude.parse(row.format("12ab567"))[0]["commits"] == ["12ab567"]
    assert mustinclude.parse(row.format("merged 20261215")) == []
    assert mustinclude.parse(row.format("defaced")) == []
    assert mustinclude.parse(row.format("2281"))[0]["prs"] == ["2281"]


def test_missing_list_skips_the_gate(tmp_path):
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=tmp_path / "none.md")
    assert r["ok"] and r["state"] == "must-include-skipped"


def test_ship_release_paths_call_the_gate():
    import inspect
    from fieldkit.method import shiprelease
    for fn in (ship.push_tag, ship.gh_release, shiprelease.release):
        assert "mustinclude.check" in inspect.getsource(fn)


def test_a_merged_pr_is_asked_of_github_once_across_checks(tmp_path, monkeypatch):
    """G18.62: a release and a tag both run the check; a merged PR answers from memory the second time."""
    calls = []

    def fake_gh(slug, n):
        n = int(n)  # parse() hands over the PR number as text
        calls.append(n)
        return ("a" * 40, "") if n == 77 else (None, "not merged")

    monkeypatch.setattr(mustinclude, "_pr_merge_gh", fake_gh)
    monkeypatch.setattr(mustinclude, "_MERGED", {})
    monkeypatch.setattr(mustinclude, "_LOADED", [])
    monkeypatch.setattr(mustinclude, "_state_file", lambda: tmp_path / "merged.json")
    lst = tmp_path / "list.md"
    lst.write_text("| Fix | PR / merge | How |\n|---|---|---|\n| A | 77 | x |\n| B | 78 | x |\n", encoding="utf-8")
    mustinclude.check(tmp_path, "o/r", "HEAD", path=lst)
    mustinclude.check(tmp_path, "o/r", "HEAD", path=lst)
    assert calls.count(77) == 1  # merged: asked once
    assert calls.count(78) == 2  # not merged: asked again each time


def test_a_merged_pr_stays_known_in_a_new_process(tmp_path, monkeypatch):
    """G19.78: the merge commit is kept in a state file, so a later run (a new process) asks GitHub nothing."""
    calls = []
    monkeypatch.setattr(mustinclude, "_pr_merge_gh", lambda slug, n: (calls.append(n) or ("b" * 40, "")))
    monkeypatch.setattr(mustinclude, "_state_file", lambda: tmp_path / "merged.json")
    monkeypatch.setattr(mustinclude, "_MERGED", {})
    monkeypatch.setattr(mustinclude, "_LOADED", [])
    assert mustinclude._pr_merge("o/r", "5") == ("b" * 40, "")
    monkeypatch.setattr(mustinclude, "_MERGED", {})        # a new process: memory is empty, the file is not
    monkeypatch.setattr(mustinclude, "_LOADED", [])
    assert mustinclude._pr_merge("o/r", "5") == ("b" * 40, "") and calls == ["5"]


def test_a_pull_request_written_with_its_letters_is_read():
    row = "| Fix | {} | x |\n"
    for text in ("PR2134", "pr 2134", "PR #2134", "#2134"):
        assert mustinclude.parse(row.format(text))[0]["prs"] == ["2134"], text
    assert mustinclude.parse(row.format("XPR2134")) == []


def test_g19_542_dates_and_counts_are_no_pull_requests():
    from fieldkit.method import mustinclude as m
    assert m._refs("merged 2026-12-29 14:00, 3 files") == ([], [])
    assert m._refs("PR 1214, 1828 on 29 December 2026") == ([], ["1214", "1828"])
    assert m._refs("pull request #77") == ([], ["77"])
    assert m._refs("https://github.com/o/r/pull/9") == ([], ["9"])
    assert m._refs("11") == ([], ["11"])


def test_g19_542_commit_of_another_repository_is_said_not_refused(tmp_path):
    head, _ = _repo(tmp_path)
    lst = tmp_path / "list.md"
    other = "| Fix | PR / merge | How |\n|---|---|---|\n| Other | 9f8e7d6c5b | commit belongs to another repository |\n"
    lst.write_text(other, encoding="utf-8")
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=lst, pr_merge=lambda n: (None, ""))
    assert r["ok"], r
    assert any("other repository" in x for x in r["skipped"])
    # the same unknown commit on a row that does not name another repository still refuses
    lst.write_text(other.replace("commit belongs to another repository", "pkg"), encoding="utf-8")
    r = mustinclude.check(tmp_path, "o/r", "HEAD", path=lst, pr_merge=lambda n: (None, ""))
    assert not r["ok"] and "not in this release" in r["failed"][0]


def test_g19_542_a_work_folder_finds_the_list_in_the_main_folder(tmp_path):
    import subprocess
    main = tmp_path / "main"
    main.mkdir()
    run = lambda *a, c=main: subprocess.run(["git", *a], cwd=c, check=True, capture_output=True)  # noqa: E731
    run("init", "-q")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
    lst = main / mustinclude.DEFAULT
    lst.parent.mkdir(parents=True)
    lst.write_text("| fix | ref |\n|---|---|\n", encoding="utf-8")
    wt = tmp_path / "wt"
    run("worktree", "add", "-q", "-b", "w", str(wt))
    assert not (wt / mustinclude.DEFAULT).exists()
    assert mustinclude.checklist_path(wt).resolve() == lst.resolve()
