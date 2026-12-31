"""2026-12-31: five jobs the keeper does once a day cost 8 to 95 seconds each of a 2010 laptop, because they read or asked
far more than their answer uses. Each gives the same answer now from less. Proof: tests/rare_chores_mutations.yaml."""
import json
import os
import time

import pytest

from fieldkit.core import heldfile
from fieldkit.gaps import left
from fieldkit.lifecycle import onewalk, slotfill
from fieldkit.method import batch
from fieldkit.reports import fill
from fieldkit.sitrep import gather
from fieldkit.tokens import session_cost

NOW = time.time()


def put(root, name, text="4242", age=2 * 86400):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    os.utime(p, (NOW - age, NOW - age))
    return p


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(onewalk, "path", lambda: tmp_path / "keeper" / "one-walk.json")
    r = tmp_path / "state"
    put(r, "a/x.lock")
    put(r, "a/b/c/half.4242.tmp")
    put(r, "a/b/c/d/deep.4242.tmp")
    put(r, "a/b/c/d/deep.lock")
    put(r, "a/b/c/d/e/too-deep.lock")
    put(r, "a/switch.json", '{"on": true, "owner": "x:4242"}')
    put(r, "a/b/no-switch.json", '{"on": true, "owner": "x:4242"}')
    return r


def both(root, now=NOW):
    held = left.look([root], now, born=lambda pid: None)
    return [n for n, _ in held], heldfile.sweep_half_written([root], now, born=lambda pid: None)[0]


def test_two_looks_of_one_round_walk_the_folders_once(root, monkeypatch):
    walks, real = [], onewalk.walk
    monkeypatch.setattr(onewalk, "walk", lambda r: walks.append(r) or real(r))
    with slotfill.one_round():
        assert both(root) == (["a/b/c/d/deep.lock", "a/switch.json", "a/x.lock"], 1)
        assert len(walks) == 1
    assert (root / "a/b/c/d/deep.4242.tmp").exists() and not (root / "a/b/c/half.4242.tmp").exists()
    put(root, "a/new.lock")
    with slotfill.one_round():
        assert "a/new.lock" in both(root, NOW + onewalk.KEEP_S)[0] and len(walks) == 2     # an old list is walked again
    both(root)
    assert len(walks) == 4                                         # a person's own command always looks itself


def test_a_kept_list_is_younger_than_any_finding():
    assert onewalk.KEEP_S <= heldfile.HALF_OLD_S and onewalk.KEEP_S <= left.OLD_S


def test_a_kept_name_whose_file_is_gone_is_no_finding(root):
    with slotfill.one_round():
        assert "a/x.lock" in both(root)[0]
        (root / "a/x.lock").unlink()
        assert "a/x.lock" not in both(root)[0]


def test_a_draft_reads_only_the_sources_it_uses(monkeypatch):
    read = []
    for name in ("tasks", "prs", "sessions", "inbox", "defects", "tidy", "progress", "net", "builds", "ideas", "watchers", "merged"):
        def source(*a, _n=name, **k):
            read.append(_n)
            return {"open": 3} if _n == "defects" else {} if _n == "tasks" else []
        monkeypatch.setattr(gather, name, source)
    monkeypatch.setattr(fill, "merges", lambda hours, cwd=None: [])
    assert fill.facts(24)["defects"] == 3 and sorted(read) == ["defects", "inbox", "prs", "sessions", "tasks"]


def test_the_board_lines_of_a_job_are_found_without_reading_every_line():
    text = "T-1 no table\n| T-1 | first |\r\n| T-2 | other |\nx | T-1 T-1 | second\n| T-1 | third |"
    assert gather._rows_in(text, "T-1") == ["| T-1 | first |", "x | T-1 T-1 | second"]
    assert gather._rows_in(text, "T-9") == [] and gather._rows_in("", "T-1") == []


def test_only_answers_with_their_tokens_are_parsed(tmp_path, monkeypatch):
    def line(i, kind="assistant"):
        use = {"usage": {"input_tokens": i}} if kind == "assistant" else {}
        return json.dumps({"type": kind, "timestamp": "2026-12-31T10:00:00Z", "message": {"id": f"m{i}", "model": "claude-x", **use}})
    f = tmp_path / "p" / "s.jsonl"
    f.parent.mkdir()
    f.write_text("\n".join([line(1), *[line(9, "user")] * 50, line(2), ""]) + line(3)[:40], encoding="utf-8")
    parsed, real = [], json.loads
    monkeypatch.setattr(session_cost.json, "loads", lambda s, *a, **k: parsed.append(s) or real(s, *a, **k))
    reader, state = session_cost.ClaudeCode(tmp_path), {}
    assert len(reader.read(f, state)) == 2 and len(parsed) == 2
    with open(f, "a", encoding="utf-8") as fh:                     # the half line gets its end: read once, then never again
        fh.write(line(3)[40:] + "\n")
    assert len(reader.read(f, state)) == 1 and reader.read(f, state) == [] and len(parsed) == 3


def test_github_is_asked_once_for_the_members_of_all_closed_batches(monkeypatch):
    main, rows = "origin/main", []
    for b in range(3):                                             # three closed batches of two members each
        for i in range(2):
            up = f"b{b}-{i - 1} w{b}-{i}" if i else f"base w{b}-{i}"
            rows += [f"b{b}-{i}\0{up}\0Merge PR #{10 * b + i} (x) into the batch", f"w{b}-{i}\0base\0work"]
    rows.append("lone\0base\0work with no member")
    gits, asked, alone = [], [], []
    monkeypatch.setattr(batch.mp, "_git", lambda repo, *a, **k: gits.append(a) or "\n".join(rows))

    class GH:
        def prs_now(self, numbers):
            asked.append(sorted(numbers))
            return {n: {"state": "CLOSED" if n == 11 else "MERGED"} for n in numbers if n != 21}

        def pr(self, n):                                           # the one GitHub left out of its answer
            alone.append(n)
            return {"state": "OPEN"}
    assert batch._carried_elsewhere(GH(), ".", ["b0-1", "b1-1", "b2-1", "lone", "gone"], main) == {"b0-1", "b2-1"}
    assert len(gits) == 1 and asked == [[0, 1, 10, 11, 20, 21]] and alone == [21]
    assert batch._carried_elsewhere(GH(), ".", [], main) == set() and len(gits) == 1
