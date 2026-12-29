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


def dont_repo(repo):
    """The real don't list, committed on main of the test clone."""
    rel = "fieldkit/method/dont.yaml"
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / rel, repo / rel)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "the don't list")
    return repo / rel


def dont_rule(rid, before):
    """One more rule on the don't list, put just above the rule `before`: where two repairs of one area both write."""
    def edit(w):
        p = w / "fieldkit/method/dont.yaml"
        t = p.read_text("utf-8")
        at = t.index(f"  - id: {before}\n")
        new = f'  - id: {rid}\n    dont: "Repeat {rid}."\n    cost: "a test"\n    do: "The other way."\n'
        p.write_bytes((t[:at] + new + t[at:]).encode("utf-8"))
    return edit


def test_two_repairs_that_each_add_a_dont_rule_at_the_same_place_merge(repo):
    """2026-12-23 14:48: the train left PR 2707 out, "a real conflict in fieldkit/method/dont.yaml"; every repair adds a
    rule to that one file, most of them in the same block."""
    f = dont_repo(repo)
    ids = [r["id"] for r in yaml.safe_load(f.read_text("utf-8"))["rules"]]
    spot = ids[len(ids) // 2]
    branch(repo, "a", dont_rule("zz.first-repair", spot))
    branch(repo, "b", dont_rule("zz.second-repair", spot))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT at that place
    text = f.read_text("utf-8")
    after = [r["id"] for r in yaml.safe_load(text)["rules"]]
    assert "<<<<<<<" not in text and sorted(after) == sorted(ids + ["zz.first-repair", "zz.second-repair"])
    at = after.index(spot)
    assert set(after[at - 2:at]) == {"zz.first-repair", "zz.second-repair"}    # both where their authors put them
    assert [i for i in after if not i.startswith("zz.")] == ids                # no rule of main moved
    assert git(repo, "status", "--porcelain").stdout == ""


def test_one_dont_rule_changed_two_ways_still_conflicts(repo):
    f = dont_repo(repo)
    first = yaml.safe_load(f.read_text("utf-8"))["rules"][0]["id"]

    def change(words):
        def edit(w):
            p = w / "fieldkit/method/dont.yaml"
            t = p.read_text("utf-8")
            at = t.index("\n", t.index(f"  - id: {first}\n")) + 1
            p.write_bytes((t[:at] + f'    note: "{words}"\n' + t[at:]).encode("utf-8"))
        return edit
    branch(repo, "a", change("one reading"))
    branch(repo, "b", change("another reading"))
    git(repo, "merge", "-q", "--no-edit", "a")
    assert git(repo, "merge", "--no-edit", "b", check=False).returncode != 0
    assert "<<<<<<<" in f.read_text("utf-8")


def test_the_real_dont_list_is_cut_into_every_rule_it_has():
    text = (ROOT / "fieldkit/method/dont.yaml").read_text("utf-8")
    assert md.kind_of("fieldkit/method/dont.yaml") == "dont" and md._parses(text, "dont")
    pre, cut, epi = md.blocks(text, md.STARTS["dont"])
    assert pre + "".join(t for _, t in cut) + epi == text and len(cut) == len(yaml.safe_load(text)["rules"])


def test_a_merged_dont_list_with_one_rule_id_twice_is_refused():
    rule = '  - id: {0}\n    dont: "{1}"\n    cost: "c"\n    do: "d"\n'
    once = "rules:\n" + rule.format("a.one", "First.") + rule.format("a.two", "Second.")
    twice = "rules:\n" + rule.format("a.one", "First.") + rule.format("a.one", "Second text.")   # same id, other words
    assert md._parses(once, "dont") and not md._parses(twice, "dont")


def test_a_pattern_row_names_the_rule_of_every_lesson_file():
    assert md.kind_of("fieldkit/build/signatures/ci-gates.yaml") == "signatures"
    assert md.kind_of("fieldkit\\build\\signatures\\captured.yaml") == "signatures"
    assert md.kind_of("fieldkit/desk/tools.yaml") == "cards" and md.kind_of("fieldkit/build/other.yaml") is None
    for f in sorted((ROOT / "fieldkit/build/signatures").glob("*.yaml")):      # every real file is cut into all its lessons
        text = f.read_text("utf-8")
        assert md._parses(text, "signatures"), f.name


MAP, PLAN = "tests/testmap.yaml", "tests/mergedriver_mutations.yaml"


def rows_repo(repo):
    """The real test map and one real mutation file, committed on main of the test clone."""
    for rel in (MAP, PLAN):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, repo / rel)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "rows")
    return repo / MAP, repo / PLAN


def add_rows(map_row, plan_row):
    def edit(w):
        for rel, text in ((MAP, map_row), (PLAN, plan_row)):
            p = w / rel
            p.write_bytes((p.read_text("utf-8") + text).encode("utf-8"))
    return edit


def test_two_changes_that_each_add_a_test_row_merge(repo):
    """Measured 2026-12-22: 152 commits in 7 days touched the test map and the mutation files, 27 of 109 files by two
    or more; each collision stopped a pull request until its session came back (PR 2392, PR 2368)."""
    fmap, fplan = rows_repo(repo)
    n_map, n_plan = len(yaml.safe_load(fmap.read_text("utf-8"))), len(yaml.safe_load(fplan.read_text("utf-8")))
    branch(repo, "a", add_rows('# why a\n- {glob: "zz/a/*.py", tests: [tests/test_a.py], also: true}\n',
                               "- file: fieldkit/zz_a.py\n  swap: ['a = 1', 'a = 2']\n  why: the first change\n"))
    branch(repo, "b", add_rows('- glob: "zz/b/*.py"\n  tests:\n    - tests/test_b.py\n',
                               "- {file: fieldkit/zz_b.py, swap: ['b = 1', 'b = 2'], why: the second change}\n"))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT at the end of both
    rows, plan = yaml.safe_load(fmap.read_text("utf-8")), yaml.safe_load(fplan.read_text("utf-8"))
    assert "<<<<<<<" not in fmap.read_text("utf-8") + fplan.read_text("utf-8")
    assert [x["glob"] for x in rows[-2:]] == ["zz/a/*.py", "zz/b/*.py"] and len(rows) == n_map + 2
    assert [x["file"] for x in plan[-2:]] == ["fieldkit/zz_a.py", "fieldkit/zz_b.py"] and len(plan) == n_plan + 2
    assert "# why a\n- {glob: \"zz/a/*.py\"" in fmap.read_text("utf-8"), "a row keeps the comment above it"
    assert git(repo, "status", "--porcelain").stdout == ""


def test_one_test_row_changed_two_ways_still_conflicts(repo):
    fmap, _ = rows_repo(repo)
    row = next(ln for ln in fmap.read_text("utf-8").splitlines() if ln.startswith("- {glob:") and ln.rstrip().endswith("]}"))

    def change(test):
        def edit(w):
            p = w / MAP
            p.write_bytes(p.read_text("utf-8").replace(row, row.rstrip()[:-2] + f", tests/{test}]}}").encode("utf-8"))
        return edit
    branch(repo, "a", change("test_one.py"))
    branch(repo, "b", change("test_other.py"))
    git(repo, "merge", "-q", "--no-edit", "a")
    assert git(repo, "merge", "--no-edit", "b", check=False).returncode != 0
    assert "<<<<<<<" in fmap.read_text("utf-8")


def test_a_row_set_keeps_removes_and_fails_closed():
    rx = md.SETS["mutations"]
    one, two, new_a, new_b = ("- file: a.py\n  swap: ['1', '2']\n", "- file: b.py\n  swap: ['3', '4']\n",
                              "- file: a.py\n  swap: ['5', '6']\n", "- file: c.py\n  swap: ['7', '8']\n")
    base = "# head\n" + one + two
    assert md.merge_set(base, base + new_a, base + new_b, rx) == base + new_a + new_b    # same file, two NEW rows: both
    assert md.merge_set(base, "# head\n" + two, base + new_b, rx) == "# head\n" + two + new_b    # a removed row stays removed
    changed = one.replace("'2'", "'9'")             # one side changes the row, the other adds one about the same file
    for ours, theirs in ((base + new_a, "# head\n" + changed + two), ("# head\n" + changed + two, base + new_a)):
        assert md.merge_set(base, ours, theirs, rx) == "# head\n" + changed + two + new_a
    with pytest.raises(md.Conflict):                # the row about a.py changed on both sides: nobody guesses
        md.merge_set(base, "# head\n" + new_a + two, "# head\n" + one.replace("'2'", "'9'") + two, rx)
    with pytest.raises(md.Conflict):                # the same row twice on one side: nothing to tell them apart
        md.merge_set(base, base + new_b + new_b, base, rx)


def test_every_real_test_map_and_mutation_file_is_a_row_set_that_loads():
    """2026-12-22: tests/cmdtree_mutations.yaml reached main with a quote YAML cannot read; nothing loaded every file."""
    assert md.kind_of(MAP) == "testmap" and md.kind_of("tests/mutations-size-recycle.yaml") == "mutations"
    assert md.kind_of(PLAN) == "mutations" and md.kind_of("tests/test_x.py") is None
    files = [ROOT / MAP, *sorted((ROOT / "tests").glob("*mutations*.yaml"))]
    assert len(files) > 300
    said = md.rowset_gate(ROOT, [f.relative_to(ROOT).as_posix() for f in files])      # the push gate asks the same
    assert not said, said


def test_a_row_file_written_with_quoted_keys_is_cut_into_its_rows_and_merges():
    """2026-12-23, PR 2711: rows written `- "file":` load as YAML and were cut into 0 rows. Its own CI ran no test that
    reads the file; joined with 34 others the batch was red twice."""
    rx = md.SETS["mutations"]
    one, two = '- "file": a.py\n  "swap": ["1", "2"]\n', "- 'file': 'b.py'\n  swap: ['3', '4']\n"
    base = "# head\n" + one + two
    assert len(md._cut(base, rx)[1]) == 2 and md._parses(base, "mutations")
    new_a, new_b = '- "file": c.py\n  "swap": ["5", "6"]\n', '- {"file": "d.py", "swap": ["7", "8"]}\n'
    assert md.merge_set(base, base + new_a, base + new_b, rx) == base + new_a + new_b
    with pytest.raises(md.Conflict):                # the quoted row about a.py changed on both sides: still nobody guesses
        md.merge_set(base, "# head\n" + one.replace('"2"', '"8"') + two, "# head\n" + one.replace('"2"', '"9"') + two, rx)
    tmap = '- {"glob": "zz/*.py", "tests": [tests/test_a.py]}\n- \'glob\': "yy/*.py"\n  tests: []\n'
    assert len(md._cut(tmap, md.SETS["testmap"])[1]) == 2 and md._parses(tmap, "testmap")


def test_the_push_gate_names_the_changed_row_file_that_is_not_cut_into_its_rows(tmp_path):
    (tmp_path / "tests").mkdir()
    good = "- file: a.py\n  swap: ['1', '2']\n"
    (tmp_path / "tests" / "good_mutations.yaml").write_text(good, encoding="utf-8")
    (tmp_path / "tests" / "bad_mutations.yaml").write_text("- swap: ['1', '2']\n  file: a.py\n" + good, encoding="utf-8")
    (tmp_path / "tests" / "torn_mutations.yaml").write_text(good + "- file: 'b.py\n", encoding="utf-8")
    assert not md.rowset_gate(tmp_path, ["tests/good_mutations.yaml", "tests/gone_mutations.yaml", "README.md"])
    said = md.rowset_gate(tmp_path, ["tests/good_mutations.yaml", "tests/bad_mutations.yaml", "tests/torn_mutations.yaml"])
    assert "tests/bad_mutations.yaml" in said and "tests/torn_mutations.yaml" in said and "good_mutations" not in said
    from fieldkit.method import shippreflight
    gate = next(g for g in shippreflight.load() if g["id"] == "row-sets")
    assert shippreflight.wakes(gate, ["tests/x_mutations.yaml"]) and shippreflight.wakes(gate, ["tests/testmap.yaml"])
    assert not shippreflight.wakes(gate, ["fieldkit/cli.py"])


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


def _merged(tmp_path, base, ours, theirs, path="rust/gorilla-audit/parity.yaml"):
    files = []
    for name, text in (("o", base), ("a", ours), ("b", theirs)):
        p = tmp_path / name
        p.write_bytes(text.encode())
        files.append(str(p))
    rc = md.merge(*files, path)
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


def _plan(state, notes="Why: it is slow.\n", plan="Make it fast"):
    return f"---\nstate: {state}\nplan: {plan}\n---\n{notes}"


def _plan_merged(tmp_path, *three):
    return _merged(tmp_path, *three, "docs/plan/rows/G1.1.md")


def test_two_jobs_that_write_the_state_of_one_plan_row_merge(tmp_path):
    """2026-12-24: five of the six pull requests a batch would leave out conflicted in a plan row only."""
    base, part, done = _plan("OPEN"), _plan("PARTLY: the reader is fast; left: the writer"), _plan("DONE: PR 7, both")
    for ours, theirs, state in ((part, done, "DONE: PR 7, both"), (done, part, "DONE: PR 7, both"),
                                (done, _plan("DONE: another proof"), "DONE: PR 7, both"),
                                (part, _plan("PARTLY: tests"), "PARTLY: the reader is fast; left: the writer; also: tests")):
        assert _plan_merged(tmp_path, base, ours, theirs) == (0, _plan(state))


def test_a_joined_state_does_not_grow_by_its_own_words(tmp_path):
    rc, text = _plan_merged(tmp_path, _plan("PARTLY: a"), _plan("PARTLY: a; also: b"), _plan("PARTLY: a; also: c"))
    assert rc == 0 and text == _plan("PARTLY: a; also: b; also: c")


def test_notes_added_at_the_end_by_both_sides_are_all_kept(tmp_path):
    n = "Why: it is slow.\n"
    rc, text = _plan_merged(tmp_path, _plan("OPEN", n), _plan("PARTLY: a", n + "\nMeasured: 3 s\n"), _plan("DONE: b", n + "\nMeasured: 1 s\n"))
    assert rc == 0 and text == _plan("DONE: b", n + "\nMeasured: 3 s\n\nMeasured: 1 s\n")


def test_two_verdicts_over_the_empty_one_are_both_kept(tmp_path):
    """2026-12-24: 11 of 45 pull requests stayed out of a batch: main and the job had both judged the same row."""
    n = "Why: it is slow.\n\n"
    rc, text = _plan_merged(tmp_path, _plan("OPEN", n + "Verdict: not judged yet\n"), _plan("DONE: b", n + "Verdict: repaired in b\n"),
                            _plan("PARTLY", n + "Verdict: repaired, 3 s before\n"))
    assert rc == 0 and text == _plan("DONE: b", n + "Verdict: repaired in b\n\nVerdict: repaired, 3 s before\n")


def test_a_plan_row_nobody_may_guess_stays_a_conflict(tmp_path):
    op, done = _plan("OPEN"), _plan("DONE: x")
    for three in ((op, done, _plan("DROPPED: not wanted")), (done, _plan("PARTLY: came back"), _plan("DONE: y")),
                  (op, done, _plan("PARKED: owner")), (op, _plan("DONE: x", plan="A"), _plan("DONE: y", plan="B")),
                  (op, _plan("DONE: x", "New words.\n"), _plan("DONE: y", "Other words.\n")), ("", done, _plan("DONE: y"))):
        rc, text = _plan_merged(tmp_path, *three)
        assert rc == 1 and "<<<<<<<" in text, three


# -- the plan table and the short names --
def _merge(tmp_path, path, base, ours, theirs):
    files = [tmp_path / n for n in "oab"]
    for f, t in zip(files, (base, ours, theirs)):
        f.write_bytes(t.encode("utf-8"))
    return md.merge(*files, path), files[1].read_bytes().decode("utf-8")


TABLE = "# Plan\n\n| ID | What |\n|---|---|\n| G1.1 | one |\n| G1.2 | two |\n\ntext\n"


def test_two_prs_editing_neighbouring_plan_rows_merge_by_row_id(tmp_path):
    ours = TABLE.replace("| one |", "| one DONE |").replace("| G1.2 | two |\n", "| G1.2 | two |\n| G1.3 | ours |\n")
    theirs = TABLE.replace("| two |", "| two DONE |").replace("| G1.2 | two DONE |\n", "| G1.2 | two DONE |\n| G1.4 | t |\n")
    rc, out = _merge(tmp_path, "docs/P53-ACTION-PLAN.md", TABLE, ours, theirs)
    assert rc == 0 and "<<<<" not in out
    for row in ("| G1.1 | one DONE |", "| G1.2 | two DONE |", "| G1.3 | ours |", "| G1.4 | t |"):
        assert out.count(row) == 1
    assert out.startswith("# Plan\n") and out.endswith("\ntext\n")


def test_one_row_edited_two_ways_is_still_a_conflict(tmp_path):
    rc, out = _merge(tmp_path, "docs/P53-ACTION-PLAN.md", TABLE, TABLE.replace("| one |", "| ours |"),
                     TABLE.replace("| one |", "| theirs |"))
    assert rc == 1 and "<<<<" in out


def test_two_new_short_names_in_the_same_place_both_stay(tmp_path):
    base = "# names\naliases:\n  push: {run: ship push}\n  rm: {run: size recycle}\n"
    ours = base.replace("  rm:", "  one: {run: one}\n  rm:")
    theirs = base.replace("  rm:", "  two: {run: two}\n  rm:")
    rc, out = _merge(tmp_path, "fieldkit/desk/aliases.yaml", base, ours, theirs)
    assert rc == 0 and "  one:" in out and "  two:" in out and "<<<<" not in out


def test_the_push_gate_for_row_files_asks_the_row_file_check():
    from fieldkit.method import shippreflight
    assert next(g for g in shippreflight.load() if g["id"] == "row-sets")["fn"] == "fieldkit.method.mergedriver:rowset_gate"


def test_two_lessons_that_each_add_a_memory_trace_line_merge(tmp_path):
    # PR 3308, 2026-12-25: both sides added at the end, the train left it out and nothing else waited
    def row(name, token="t"):
        return f'{name}: {{where: a.md, token: "{token}", how: rule}}\n'
    head = "# memories\n" + row("old") + 'long:\n  where: a.md\n  token: "x"\n'
    paths = [tmp_path / n for n in ("base", "ours", "theirs")]

    def run(base, ours, theirs):
        for p, t in zip(paths, (base, ours, theirs)):
            p.write_bytes(t.encode("utf-8"))
        return md.merge(*map(str, paths), "rules/memory_trace.yaml"), paths[1].read_text("utf-8")

    code, text = run(head, head + row("mine"), head + row("yours"))
    assert code == 0 and list(yaml.safe_load(text)) == ["old", "long", "mine", "yours"]
    assert run(head, head + row("same", "1"), head + row("same", "2"))[0] == 1


def test_the_real_memory_trace_is_cut_into_every_entry_it_has():
    assert md._parses((ROOT / "rules/memory_trace.yaml").read_text("utf-8"), "trace")


COOK = "projects/fieldkit/cookbook.yaml"


def cook_repo(repo):
    """The real Fieldkit cookbook, committed on main of the test clone."""
    (repo / COOK).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / COOK, repo / COOK)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "the cookbook")
    return repo / COOK


def cook_procedure(pid):
    """One more procedure at the end of the cookbook: where every repair writes."""
    def edit(w):
        p = w / COOK
        t = p.read_text("utf-8")
        new = (f'\n  - id: {pid}\n    title: "A test procedure {pid}"\n    steps:\n'
               f'      - {{id: Z1, does: "Do {pid}.", run: "fieldkit doctor", systems: [linux, windows], next: null}}\n')
        p.write_bytes((t.rstrip("\n") + "\n" + new).encode("utf-8"))
    return edit


def test_two_repairs_that_each_add_a_procedure_at_the_end_of_the_cookbook_merge(repo):
    """2026-12-27: three merge batches in a row left pull requests out, "a real conflict in projects/fieldkit/
    cookbook.yaml"; each had only added its own procedure after the last one."""
    f = cook_repo(repo)
    ids = [p["id"] for p in yaml.safe_load(f.read_text("utf-8"))["procedures"]]
    branch(repo, "a", cook_procedure("zz-first-repair"))
    branch(repo, "b", cook_procedure("zz-second-repair"))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT at the end
    text = f.read_text("utf-8")
    after = [p["id"] for p in yaml.safe_load(text)["procedures"]]
    assert "<<<<<<<" not in text and after[:len(ids)] == ids           # no procedure of main moved
    assert sorted(after[len(ids):]) == ["zz-first-repair", "zz-second-repair"]
    assert git(repo, "status", "--porcelain").stdout == ""


def test_one_procedure_changed_two_ways_still_conflicts(repo):
    f = cook_repo(repo)
    first = yaml.safe_load(f.read_text("utf-8"))["procedures"][0]["id"]

    def change(words):
        def edit(w):
            p = w / COOK
            t = p.read_text("utf-8")
            at = t.index("\n", t.index(f"  - id: {first}\n")) + 1
            p.write_bytes((t[:at] + f"    note: {words}\n" + t[at:]).encode("utf-8"))
        return edit
    branch(repo, "a", change("one reading"))
    branch(repo, "b", change("another reading"))
    git(repo, "merge", "-q", "--no-edit", "a")
    assert git(repo, "merge", "--no-edit", "b", check=False).returncode != 0
    assert "<<<<<<<" in f.read_text("utf-8")


PRE = "fieldkit/method/preflight.yaml"


def pre_repo(repo):
    """The real push-check list, committed on main of the test clone."""
    (repo / PRE).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / PRE, repo / PRE)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "the push-check list")
    return repo / PRE


def pre_add(after, line):
    """One more line right after a line of the push-check list: where every job writes its own."""
    def edit(w):
        p = w / PRE
        t = p.read_text("utf-8")
        assert t.count(after) == 1
        p.write_bytes(t.replace(after, after + line).encode("utf-8"))
    return edit


def pre_merge(repo, one, two):
    branch(repo, "a", one)
    branch(repo, "b", two)
    git(repo, "merge", "-q", "--no-edit", "a")
    return git(repo, "merge", "--no-edit", "b", check=False)


def test_g19_457_two_jobs_that_each_add_a_reason_to_the_push_check_list_merge(repo):
    """2026-12-27 17:28: the merge train left out 3563, 3577 and 3626, "a real conflict in fieldkit/method/
    preflight.yaml"; each had only added its own line to the map of reasons, at the same place."""
    f = pre_repo(repo)
    before = yaml.safe_load(f.read_text("utf-8"))
    r = pre_merge(repo, pre_add("file_only_reasons:\n", '  test_zz_first.py: "the first reason"\n'),
                  pre_add("file_only_reasons:\n", '  test_zz_second.py: "the second reason"\n'))
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT on the first line
    text = f.read_text("utf-8")
    after = yaml.safe_load(text)
    new = {k: v for k, v in after["file_only_reasons"].items() if k not in before["file_only_reasons"]}
    assert new == {"test_zz_first.py": "the first reason", "test_zz_second.py": "the second reason"}
    after["file_only_reasons"] = before["file_only_reasons"]
    assert "<<<<<<<" not in text and after == before                   # nothing else of main moved
    assert git(repo, "status", "--porcelain").stdout == ""


def test_g19_457_two_jobs_that_each_add_a_gate_to_the_push_check_list_merge(repo):
    f = pre_repo(repo)
    ids = [g["id"] for g in yaml.safe_load(f.read_text("utf-8"))["gates"]]

    def gate(name):
        return f"- id: {name}\n  fn: fieldkit.method.ciwatch:main_red_gate\n  files: [zz/{name}]\n"
    r = pre_merge(repo, pre_add("gates:\n", gate("zz-first-gate")), pre_add("gates:\n", gate("zz-second-gate")))
    assert r.returncode == 0, r.stdout + r.stderr
    after = [g["id"] for g in yaml.safe_load(f.read_text("utf-8"))["gates"]]
    assert sorted(after[:2]) == ["zz-first-gate", "zz-second-gate"] and after[2:] == ids


def test_g19_457_one_reason_written_two_ways_still_conflicts(repo):
    f = pre_repo(repo)
    r = pre_merge(repo, pre_add("file_only_reasons:\n", '  test_zz_same.py: "one reading"\n'),
                  pre_add("file_only_reasons:\n", '  test_zz_same.py: "another reading"\n'))
    assert r.returncode != 0 and "<<<<<<<" in f.read_text("utf-8")


def test_g19_457_a_section_with_no_entry_rule_changed_two_ways_still_conflicts(repo):
    f = pre_repo(repo)
    r = pre_merge(repo, pre_add("  advisory_jobs: [durations]\n", "  zz_one: 1\n"),
                  pre_add("  advisory_jobs: [durations]\n", "  zz_two: 2\n"))
    assert r.returncode != 0 and "<<<<<<<" in f.read_text("utf-8")


def test_g19_457_the_real_push_check_list_is_cut_into_every_entry_it_has():
    real = (ROOT / PRE).read_text("utf-8")
    assert md._parses(real, "preflight")
    twice = real.replace("file_only_reasons:\n", 'file_only_reasons:\n  test_zero_fold.py: "said twice"\n')
    assert not md._parses(twice, "preflight")                          # YAML would keep one and drop the other


def test_g19_457_two_jobs_that_each_add_a_goal_or_an_undo_note_merge(tmp_path):
    for path, top, one, two in (("fieldkit/desk/goals.yaml", "goals", "  one:\n  - a\n", "  two:\n  - b\n"),
                                ("fieldkit/desk/undo_marks.yaml", "cannot_undo", "  one: a\n", "  two: b\n")):
        assert md.kind_of(path) is not None
        base = f"{top}:\n  emerge: x\n  zed: y\n".replace("emerge: x", "emerge:\n  - x" if top == "goals" else "emerge: x")
        ours = base.replace("  zed:", one + "  zed:")
        theirs = base.replace("  zed:", two + "  zed:")
        rc, out = _merge(tmp_path, path, base, ours, theirs)
        assert rc == 0 and "  one:" in out and "  two:" in out and "<<<<" not in out


def mistakes_repo(repo):
    """The real mistake records, committed on main of the test clone."""
    rel = "fieldkit/method/mistakes.yaml"
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / rel, repo / rel)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "the mistake records")
    return repo / rel


def mistake_record(mid):
    """One more mistake record at the END of the file: where every repair writes its own."""
    def edit(w):
        p = w / "fieldkit/method/mistakes.yaml"
        t = p.read_text("utf-8")
        t = t if t.endswith("\n") else t + "\n"
        new = f"  - id: {mid}\n    seen:\n    - 'a test'\n    what_happened: 'repeat {mid}'\n    status: open\n"
        p.write_bytes((t + new).encode("utf-8"))
    return edit


def test_two_repairs_that_each_add_a_mistake_record_at_the_end_merge(repo):
    """2026-12-29: bundles left pull requests out 16 times in one day for "a real conflict in
    fieldkit/method/mistakes.yaml": every repair adds its record at the end of that one file."""
    f = mistakes_repo(repo)
    ids = [r["id"] for r in yaml.safe_load(f.read_text("utf-8"))["entries"]]
    branch(repo, "a", mistake_record("zz.first-repair"))
    branch(repo, "b", mistake_record("zz.second-repair"))
    git(repo, "merge", "-q", "--no-edit", "a")
    r = git(repo, "merge", "--no-edit", "b", check=False)
    assert r.returncode == 0, r.stdout + r.stderr                      # without the driver: CONFLICT at the end
    text = f.read_text("utf-8")
    after = [r["id"] for r in yaml.safe_load(text)["entries"]]
    assert "<<<<<<<" not in text and sorted(after) == sorted(ids + ["zz.first-repair", "zz.second-repair"])
    assert [i for i in after if not i.startswith("zz.")] == ids        # no record of main moved
    assert git(repo, "status", "--porcelain").stdout == ""


def test_the_mistake_records_are_given_to_the_merge_tool():
    assert md.kind_of("fieldkit/method/mistakes.yaml") == "mistakes"
    lines = (ROOT / ".gitattributes").read_text("utf-8").splitlines()
    assert "fieldkit/method/mistakes.yaml merge=fieldkit-generated" in lines
