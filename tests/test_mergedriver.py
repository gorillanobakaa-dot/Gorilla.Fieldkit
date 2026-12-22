# Version: 1.0.0 · updated 26-10-26-17-30
"""2026-10-26: every PR that added a tool card conflicted in platform_index.json and at the end of tools.yaml, and
each hand resolution cost a ~25-minute pre-commit suite (test-parity #122 twice). Two branches adding cards must
merge with no conflict and give the index the generator gives; two edits of ONE card must still conflict."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fieldkit.core import platform_gate as gate
from fieldkit.method import mergedriver as md

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "fieldkit/desk/tools.yaml"
INDEX = ROOT / "fieldkit/desk/platform_index.json"
GROUPS = ROOT / "docs/groups.yaml"


def git(w, *a, check=True):
    r = subprocess.run(["git", "-C", str(w), *a], capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(a)}: {r.stdout}{r.stderr}")
    return r


def card(cid, cmd, platforms="[windows, linux]"):
    return (f"- id: {cid}\n  title: A test card {cid}\n  harness: method\n  entry: [python, -m, fieldkit, {cmd}]\n"
            f"  platforms: {platforms}\n  test: null\n")


def index_of(w):
    return md.dump_index(gate.build_index(yaml.safe_load((w / "fieldkit/desk/tools.yaml").read_text("utf-8"))["tools"]))


def regen(w):
    (w / "fieldkit/desk/platform_index.json").write_bytes(index_of(w).encode("utf-8"))


@pytest.fixture
def repo(tmp_path):
    """The real tools.yaml, index and groups.yaml in a fresh clone, the driver installed the way a clone gets it."""
    w = tmp_path / "r"
    for src in (TOOLS, INDEX, GROUPS, ROOT / ".gitattributes", ROOT / md.SCRIPT):
        dst = w / src.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    git(tmp_path, "init", "-q", "-b", "main", str(w))
    git(w, "config", "user.email", "t@t")
    git(w, "config", "user.name", "t")
    git(w, "config", "core.autocrlf", "false")
    regen(w)                         # the shipped index IS the generator's output; start from it either way
    git(w, "add", "-A")
    git(w, "commit", "-qm", "base")
    assert md.install(w, py=sys.executable)["ok"]
    return w


def branch(w, name, edit, base="main"):
    git(w, "checkout", "-q", "-b", name, base)
    edit(w)
    git(w, "add", "-A")
    git(w, "commit", "-qm", name)
    git(w, "checkout", "-q", base)


def append(text):
    def edit(w):
        p = w / "fieldkit/desk/tools.yaml"
        p.write_bytes((p.read_text("utf-8") + "\n" + text).encode("utf-8"))
        regen(w)
    return edit


def test_two_branches_adding_cards_merge_with_no_conflict_and_the_index_the_generator_gives(repo):
    branch(repo, "a", append(card("zz-alpha", "alpha run")))
    branch(repo, "b", append("# -- a section of its own ------\n" + card("zz-beta", "beta run", "[linux]")))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT in both files
    tools = (repo / "fieldkit/desk/tools.yaml").read_text("utf-8")
    assert "<<<<<<<" not in tools and tools.index("id: zz-alpha") < tools.index("id: zz-beta")
    ids = [t["id"] for t in yaml.safe_load(tools)["tools"]]
    assert ids.count("zz-alpha") == ids.count("zz-beta") == 1 and len(ids) == len(set(ids))
    shipped = (repo / "fieldkit/desk/platform_index.json").read_text("utf-8")
    assert shipped == index_of(repo)                                   # the drift guard of tests/test_platform_gate.py
    assert json.loads(shipped)["beta run"]["platforms"] == ["linux"]
    assert git(repo, "status", "--porcelain").stdout == ""


def test_the_same_card_changed_two_ways_still_conflicts(repo):
    def retitle(t):
        def edit(w):
            p = w / "fieldkit/desk/tools.yaml"
            p.write_bytes(p.read_text("utf-8").replace("id: office\n  title: Read,", f"id: office\n  title: {t} Read,",
                                                       1).encode("utf-8"))
        return edit
    branch(repo, "a", retitle("One"))
    branch(repo, "b", retitle("Two"))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode != 0 and "CONFLICT" in r.stdout
    assert "<<<<<<< ours" in (repo / "fieldkit/desk/tools.yaml").read_text("utf-8")


def test_two_new_doc_groups_at_the_top_merge(repo):
    def group(name):
        def edit(w):
            p = w / "docs/groups.yaml"
            p.write_bytes(p.read_text("utf-8").replace(
                "groups:\n", f"groups:\n  - name: {name}\n    title: t\n    sources: [{name}/*.py]\n", 1).encode("utf-8"))
        return edit
    branch(repo, "a", group("zalpha"))
    branch(repo, "b", group("zbeta"))
    git(repo, "merge", "-q", "--no-edit", "a")
    assert git(repo, "merge", "--no-edit", "b", check=False).returncode == 0
    names = [g["name"] for g in yaml.safe_load((repo / "docs/groups.yaml").read_text("utf-8"))["groups"]]
    assert {"zalpha", "zbeta"} <= set(names) and len(names) == len(set(names))


def test_a_branch_from_before_the_driver_merges_main_through_the_clones_copy(repo):
    # a branch cut before this change: no script, no .gitattributes lines; the clone's info/attributes and its copy of
    # the script carry the first merge of main
    def old(w):
        (w / md.SCRIPT).unlink()
        (w / ".gitattributes").write_text("* text=auto eol=lf\n", encoding="utf-8", newline="\n")
        append(card("zz-old", "old run"))(w)
    branch(repo, "old", old)
    branch(repo, "new", append(card("zz-new", "new run")))
    git(repo, "checkout", "-q", "old")
    r = git(repo, "merge", "--no-edit", "new", check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / "fieldkit/desk/platform_index.json").read_text("utf-8") == index_of(repo)


def test_install_is_idempotent_and_check_names_what_is_missing(repo, tmp_path):
    assert md.install(repo, py=sys.executable)["changed"] is False
    assert md.check(repo)["ok"]
    bare = tmp_path / "bare"
    git(tmp_path, "init", "-q", str(bare))
    shutil.copyfile(ROOT / ".gitattributes", bare / ".gitattributes")   # attributes named, driver not configured
    r = md.check(bare)
    assert not r["ok"] and "fieldkit merge-driver install" in r["why"]


def test_index_rows_both_sides_changed_merge_as_sets_and_removal_against_a_change_conflicts():
    base = {"x": {"platforms": ["linux", "windows"], "why": "", "ids": ["x"]}}
    ours = {"x": {"platforms": ["linux"], "why": "", "ids": ["x"]}}             # ours dropped windows
    theirs = {"x": {"platforms": ["darwin", "linux", "windows"], "why": "", "ids": ["x", "x2"]}}
    assert md.merge_index(base, ours, theirs) == {"x": {"platforms": ["darwin", "linux"], "why": "", "ids": ["x", "x2"]}}
    with pytest.raises(md.Conflict):
        md.merge_index(base, {}, theirs)
    assert md.merge_index(base, {}, base) == {}


def lesson(sid, words):
    return (f"\n- id: {sid}\n  pattern: \"{words}\"\n  whole_log: true\n  gate: tests/test_mergedriver.py\n"
            f"  source: \"a test\"\n  cause: {words}.\n  fix: \"read the log\"\n")


def lessons_repo(repo):
    """The real lesson file of the CI gates, committed on main of the test clone."""
    rel = "fieldkit/build/signatures/ci-gates.yaml"
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / rel, repo / rel)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "lessons")
    return repo / rel


def add_lesson(text):
    def edit(w):
        p = w / "fieldkit/build/signatures/ci-gates.yaml"
        p.write_bytes((p.read_text("utf-8") + text).encode("utf-8"))
    return edit


def test_two_fixes_of_a_red_main_each_add_a_lesson_at_the_end_and_merge(repo):
    """2026-12-22, PR 2461: every fix of a red main appends to the same lesson file; the second one always conflicted."""
    f = lessons_repo(repo)
    before = len(yaml.safe_load(f.read_text("utf-8"))["signatures"])
    branch(repo, "a", add_lesson(lesson("zz-first-red", "the first red")))
    branch(repo, "b", add_lesson(lesson("zz-second-red", "the second red")))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT at the end of the file
    text = f.read_text("utf-8")
    ids = [s["id"] for s in yaml.safe_load(text)["signatures"]]
    assert "<<<<<<<" not in text and len(ids) == before + 2 == len(set(ids))
    assert ids[-2:] == ["zz-first-red", "zz-second-red"]
    assert git(repo, "status", "--porcelain").stdout == ""


def test_one_lesson_changed_two_ways_still_conflicts(repo):
    f = lessons_repo(repo)
    first = yaml.safe_load(f.read_text("utf-8"))["signatures"][0]["id"]

    def change(words):
        def edit(w):
            p = w / "fieldkit/build/signatures/ci-gates.yaml"
            t = p.read_text("utf-8")
            at = t.index("\n", t.index(f"- id: {first}")) + 1
            p.write_bytes((t[:at] + f"  note: {words}\n" + t[at:]).encode("utf-8"))
        return edit
    branch(repo, "a", change("one reading"))
    branch(repo, "b", change("another reading"))
    git(repo, "merge", "-q", "--no-edit", "a")
    assert git(repo, "merge", "--no-edit", "b", check=False).returncode != 0
    assert "<<<<<<<" in f.read_text("utf-8")


def test_a_pattern_row_names_the_rule_of_every_lesson_file():
    assert md.kind_of("fieldkit/build/signatures/ci-gates.yaml") == "signatures"
    assert md.kind_of("fieldkit\\build\\signatures\\captured.yaml") == "signatures"
    assert md.kind_of("fieldkit/desk/tools.yaml") == "cards" and md.kind_of("fieldkit/build/other.yaml") is None
    for f in sorted((ROOT / "fieldkit/build/signatures").glob("*.yaml")):      # every real file is cut into all its lessons
        text = f.read_text("utf-8")
        assert md._parses(text, "signatures"), f.name


def test_gitattributes_sends_every_driver_file():
    assert md.attributes_ok(ROOT) == []


def test_a_merge_sweeps_the_stale_temp_copies_a_dead_run_left(tmp_path):
    """G11.45: twenty 680 KB .merge_file_* copies sat in a checkout root; every exit path now sweeps stale ones."""
    import os
    import time
    from fieldkit.method import mergedriver as md
    old = tmp_path / ".merge_file_OLD111"
    new = tmp_path / ".merge_file_NEW222"
    o, a, b = (tmp_path / n for n in (".merge_file_o", ".merge_file_a", ".merge_file_b"))
    for f in (old, new, o, a, b):
        f.write_text("x: 1\n", encoding="utf-8")
    long_ago = time.time() - 2 * md.STALE_S
    for f in (old, o, a, b):
        os.utime(f, (long_ago, long_ago))
    assert md.merge(str(o), str(a), str(b), "not/a/driver/file.txt") in (0, 1)
    assert not old.exists(), "the stale copy is swept"
    assert new.exists() and o.exists() and a.exists() and b.exists(), "a young copy and this run's own three stay"
    assert (tmp_path / ".gitignore").exists() is False
    assert ".merge_file_*" in (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")


# --- the Rust map: five waves edit it at once (2026-12-22) ------------------------------------------------------------

def _row(rid, status, extra=""):
    return f"    - id: {rid}\n      status: {status}\n{extra}"


def _map(*rows, second=""):
    return "schema: 1\ncommands:\n  cost:\n    wave: 1\n    entries:\n" + "".join(rows) + \
        "  rotate:\n    wave: 4\n    entries:\n" + _row("rotate:a", "gap") + second


def _merged(tmp_path, base, ours, theirs):
    files = []
    for name, text in (("o", base), ("a", ours), ("b", theirs)):
        p = tmp_path / name
        p.write_bytes(text.encode())
        files.append(str(p))
    rc = md.merge(*files, "rust/gorilla-audit/parity.yaml")
    return rc, (tmp_path / "a").read_text("utf-8")


def test_a_judged_row_wins_over_the_same_row_still_open(tmp_path):
    """Both sides added the row (one as gap from the generator, one judged): the conflict PR 2281 had."""
    x, done = _row("cost:x", "rust"), _row("cost:n", "keep-python", "      why: a bridge\n")
    for ours, theirs in ((_row("cost:n", "gap"), done), (done, _row("cost:n", "gap"))):
        rc, text = _merged(tmp_path, _map(x), _map(x, ours), _map(x, theirs))
        assert rc == 0 and yaml.safe_load(text)["commands"]["cost"]["entries"][1]["status"] == "keep-python"


def test_neighbour_rows_judged_on_two_branches_merge(tmp_path):
    a, b = _row("cost:a", "gap"), _row("cost:b", "gap")
    rc, text = _merged(tmp_path, _map(a, b), _map(_row("cost:a", "rust"), b), _map(a, _row("cost:b", "rust")))
    assert rc == 0 and [e["status"] for e in yaml.safe_load(text)["commands"]["cost"]["entries"]] == ["rust", "rust"]


def test_two_judgements_or_a_row_put_back_to_gap_still_conflict(tmp_path):
    gap, rust = _row("cost:a", "gap"), _row("cost:a", "rust")
    keep, other = _row("cost:a", "keep-python"), _row("cost:a", "rust", "      proven_by: t\n")
    for base, ours, theirs in ((gap, rust, keep), (rust, gap, other)):
        rc, text = _merged(tmp_path, _map(base), _map(ours), _map(theirs))
        assert rc == 1 and "<<<<<<<" in text


def test_the_real_rust_map_is_cut_into_every_row_it_has():
    text = (ROOT / "rust/gorilla-audit/parity.yaml").read_text("utf-8")
    assert md._parses(text, "parity")


def test_the_installer_works_when_it_is_run_as_a_file_at_a_terminal(tmp_path, monkeypatch):
    """hooks/pre-commit runs the file, not the package: `from . import undo` crashed there and the hook hid the error."""
    import importlib.util
    import sys
    git(tmp_path, "init", "-q")
    spec = importlib.util.spec_from_file_location("mergedriver_alone", ROOT / md.SCRIPT)
    alone = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(alone)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    assert alone.install(str(tmp_path))["changed"]
    assert alone._git(tmp_path, "config", "--get", f"merge.{md.DRIVER}.driver").stdout.strip()
