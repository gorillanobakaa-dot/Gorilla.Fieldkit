"""2026-12-31: the plan check and the road map page read 4,000 files and started four programs again and again for a plan
that had not changed. Both keep their answer in a keeper round until a file, or main, changes. Real git, no stand-in.
Proof: tests/chores_keep_mutations.yaml."""
import os
import subprocess
import time

import pytest

from fieldkit import masterplan, proc
from fieldkit.lifecycle import filekept, mainkept, slotfill
from fieldkit.method import orderrows
from fieldkit.roadmap import core

OLD = time.time_ns() - 3600 * 10 ** 9
ORDER = "## Owner addition\nOne tool for sessions.\n"
LIST = "".join(f"- [ ] thing {i}\n" for i in range(8))


def git(cwd, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


def write(f, text, at=OLD):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(text.encode())
    os.utime(f, ns=(at, at))


def main_says(repo, **rows):
    for name, state in rows.items():
        write(repo / "docs/plan/rows" / f"{name}.md", f"---\nstate: {state}\nplan: x\n---\ntext\n")
    git(repo, "add", "docs"), git(repo, "commit", "-qm", "rows")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(filekept, "path", lambda: tmp_path / "keeper" / "file-answers.json")
    monkeypatch.setattr(filekept, "SETTLED_NS", -10 ** 18)          # a fresh checkout: every file was written just now
    monkeypatch.setattr(mainkept, "path", lambda: tmp_path / "keeper" / "main-answers.json")
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    return r


def in_round(fn):
    with slotfill.one_round():
        return fn()


def counted(monkeypatch, where, name):
    calls, real = [], getattr(where, name)
    monkeypatch.setattr(where, name, lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    return calls


def test_the_second_lists_are_read_again_only_when_a_file_changed(repo, monkeypatch):
    calls = counted(monkeypatch, masterplan, "second_lists")
    write(repo / "notes.md", LIST)
    look = lambda: in_round(lambda: masterplan._kept_lists(repo, None))  # noqa: E731
    first = look()
    assert first == [("notes.md", "a checklist of 8 open items")] and look() == first and len(calls) == 1
    write(repo / "more.md", LIST)
    assert len(look()) == 2, "a new list was not seen"
    write(repo / "notes.md", "nothing to do", OLD + 10 ** 9)
    assert [f for f, _ in look()] == ["more.md"], "a changed file got the old answer"
    calls.clear()
    masterplan._kept_lists(repo, None), masterplan._kept_lists(repo, None)
    assert len(calls) == 2, "a person who asks gets a fresh answer"


def test_the_briefs_are_read_again_when_a_brief_or_the_plan_rows_change(repo, monkeypatch):
    calls, known = counted(monkeypatch, orderrows, "_in_briefs"), {"G1.1"}
    monkeypatch.setattr(orderrows, "known_rows", lambda root=None: set(known))
    write(repo / "state/briefs/a.md", ORDER.replace("sessions", "row G2.2"))
    look = lambda: in_round(lambda: orderrows.in_briefs(repo))  # noqa: E731
    first = look()
    assert first == [("state/briefs/a.md", ["Owner addition"])] and look() == first and len(calls) == 1
    known.add("G2.2")
    assert look() == [], "the new plan row was not seen"
    write(repo / "state/briefs/b.md", ORDER)
    assert [f for f, _ in look()] == ["state/briefs/b.md"], "a new brief was not seen"


def test_the_road_map_starts_nothing_until_main_moves(repo, monkeypatch):
    main_says(repo, **{"G1.1": "OPEN", "G1.2": "DONE: x"})
    ref = "origin/main"

    def look():
        rows, where = core.rows_at(repo)
        return rows["G1.1"], where, core._closed_today(repo, ref, rows)
    first = in_round(look)
    assert first[:2] == ("OPEN", ref) and first[2] == 1
    started, real, popen = [], proc.run, proc.Popen
    monkeypatch.setattr(proc, "run", lambda *a, **k: (started.append(a[0]), real(*a, **k))[1])
    monkeypatch.setattr(proc, "Popen", lambda *a, **k: (started.append(a[0]), popen(*a, **k))[1])
    assert in_round(look) == first and started == [], "the same commit was read again"
    main_says(repo, **{"G1.1": "DONE: y"})
    assert in_round(look) == ("DONE: y", ref, 2), "main moved and the page kept the old plan"


def test_another_ref_never_gets_the_answer_of_main(repo):
    main_says(repo, **{"G1.1": "OPEN"})
    in_round(lambda: core.rows_at(repo))
    write(repo / "docs/plan/rows/G1.1.md", "---\nstate: DONE: here\nplan: x\n---\ntext\n")
    git(repo, "commit", "-qam", "on a branch")
    assert in_round(lambda: core.rows_at(repo, "HEAD"))[0]["G1.1"] == "DONE: here"
    assert in_round(lambda: core.rows_at(repo))[0]["G1.1"] == "OPEN"
