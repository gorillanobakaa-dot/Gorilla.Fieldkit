"""fk learned: counts what a fake repository added in the days asked, from git alone."""
import json
import os
import subprocess
from datetime import datetime, timedelta

import pytest

from fieldkit.method import learned

RULE = "rules:\n  - id: ci.first\n    dont: x\n"
RULE2 = RULE + "  - id: gate.second\n    dont: y\n"


def _git(root, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.org")
    if when:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = when
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    old = (datetime.now() - timedelta(days=10)).isoformat()
    _write(tmp_path, "fieldkit/method/dont.yaml", RULE)
    _write(tmp_path, "tests/test_old.py", "def test_old():\n    pass\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "old", when=old)
    _write(tmp_path, "fieldkit/method/dont.yaml", RULE2)
    _write(tmp_path, "projects/demo/cookbook.yaml",
           "procedures:\n  - id: p\n    steps:\n      - {id: D1, does: x, next: null}\n")
    _write(tmp_path, "tests/test_new.py", "def test_new_one():\n    pass\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "new")
    return tmp_path


def test_counts_only_what_the_days_asked_added(tmp_path):
    root = _repo(tmp_path)
    assert (root / "fieldkit/method/dont.yaml").read_text().count("- id:") == 2  # the case is there
    res = learned.learned(days=2, root=root)["kinds"]
    assert res["rules"]["total"] == 1 and res["rules"]["by_harness"] == {"gate": 1}
    assert res["steps"]["total"] == 1 and res["steps"]["by_harness"] == {"demo": 1}
    assert [x["name"] for x in res["tests"]["newest"]] == ["test_new_one"]
    wide = learned.learned(days=30, root=root)["kinds"]
    assert wide["rules"]["total"] == 2 and wide["tests"]["total"] == 2


def test_a_signature_file_is_read_under_its_own_name_not_under_the_first_list(tmp_path):
    """2026-12-26: `fk learned --days 2` said 0 signatures on a day that added three: the files open with `success: []`."""
    root = _repo(tmp_path)
    _write(root, "fieldkit/build/signatures/ci.yaml", "success: []\nsignatures:\n- id: ci-one\n  pattern: x\n- id: ci-two\n  pattern: y\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "two signatures")
    assert learned.learned(days=2, root=root)["kinds"]["signatures"]["total"] == 2


TESTS = learned.KINDS["tests"][1]


def test_a_moved_test_is_not_new():
    text = "\x012026-12-26\n+++ b/tests/b.py\n+def test_x():\n+def test_y():\n\x012026-12-25\n--- a/tests/a.py\n-def test_x():\n"
    assert [n for _d, _p, n in learned.parse(text, TESTS)] == ["test_y"]
    one_commit = "\x012026-12-26\n--- a/tests/a.py\n+++ b/tests/b.py\n-def test_x():\n+def test_x():\n"
    assert learned.parse(one_commit, TESTS) == []


def test_a_test_added_then_removed_is_not_new():
    text = "\x012026-12-26\n+++ b/tests/a.py\n-def test_a():\n\x012026-12-25\n+++ b/tests/a.py\n+def test_a():\n"
    assert learned.parse(text, TESTS) == []


def _step(root, procs, msg, when=None):
    body = "procedures:\n" + "".join(f"  - id: {p}\n    steps:\n      - {{id: {s}, does: {d}}}\n" for p, s, d in procs)
    _write(root, "projects/demo/cookbook.yaml", body)
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", msg, when=when)


def test_steps_are_net_per_procedure(tmp_path):
    _git(tmp_path, "init", "-q")
    old = (datetime.now() - timedelta(days=10)).isoformat()
    _step(tmp_path, [("a", "M1", "x"), ("c", "OLD", "x")], "old", when=old)
    _step(tmp_path, [("a", "M1", "x"), ("c", "OLD", "reworded"), ("b", "G1", "x")], "add")
    _step(tmp_path, [("a", "M1", "x"), ("c", "OLD", "reworded"), ("b", "G1", "reworded"), ("d", "M1", "x")], "edit")
    assert (tmp_path / "projects/demo/cookbook.yaml").read_text().count("M1") == 2  # the case is there
    got = [x["name"] for x in learned.learned(days=2, root=tmp_path)["kinds"]["steps"]["newest"]]
    assert sorted(got) == ["b/G1", "d/M1"]


def _with_domains(root):
    _write(root, "fieldkit/desk/domains.yaml",
           "domains:\n  devices:\n    ids: [peers]\n    paths: [/fieldkit/peers/]\n")
    _write(root, "fieldkit/method/preflight.yaml", "- id: g1\n  fn: fieldkit.peers.link:gate\n")


def test_a_test_and_a_gate_land_in_a_named_harness(tmp_path):
    root = _repo(tmp_path)
    _with_domains(root)
    _write(root, "tests/test_new.py", "from fieldkit.peers import link\n\ndef test_new_one():\n    pass\n")
    names = learned.Names(root)
    assert names.not_checked == []
    assert learned.harness_of("tests", "tests/test_new.py", "test_new_one", names) == "devices"
    assert learned.harness_of("gates", "fieldkit/method/preflight.yaml", "g1", names) == "devices"


def test_an_unreadable_domain_map_is_said(tmp_path):
    root = _repo(tmp_path)
    res = learned.learned(days=2, root=root)
    assert res["not_checked"] and "domains.yaml" in learned.lines(res)[1]
    _write(root, "fieldkit/desk/domains.yaml", "domains: [unclosed")
    assert learned.Names(root).not_checked


def test_the_form_of_git_does_not_depend_on_the_person(tmp_path):
    root = _repo(tmp_path)
    _with_domains(root)
    _write(root, "tests/test_new.py", "from fieldkit.peers import link\n\ndef test_new_one():\n    pass\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "the new test imports a peers module")
    _git(root, "config", "diff.noprefix", "true")
    _git(root, "config", "diff.mnemonicPrefix", "true")
    kinds = learned.learned(days=2, root=root)["kinds"]
    assert kinds["steps"]["by_harness"] == {"demo": 1}
    assert [x["name"] for x in kinds["tests"]["newest"]] == ["test_new_one"]  # the path comes from the a/ b/ diff header
    assert kinds["tests"]["by_harness"] == {"devices": 1}


def test_a_step_id_in_two_projects_counts_once_each(tmp_path):
    _git(tmp_path, "init", "-q")
    old = (datetime.now() - timedelta(days=10)).isoformat()
    body = "procedures:\n  - id: a\n    steps:\n      - {id: M1, does: x}\n"
    _write(tmp_path, "projects/one/cookbook.yaml", body)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "old", when=old)
    _write(tmp_path, "projects/two/cookbook.yaml", body)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "same id, other project")
    res = learned.learned(days=2, root=tmp_path)["kinds"]["steps"]
    assert res["total"] == 1 and res["by_harness"] == {"two": 1}


def test_json_refusal_is_json(capsys, monkeypatch):
    from fieldkit.method import lessons

    def boom(days=7):
        raise RuntimeError("boom")
    monkeypatch.setattr(learned, "learned", boom)
    assert lessons.main(["learned", "--json"]) == 3
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "boom" and out["next"]


def test_lines_end_with_a_next(tmp_path):
    out = learned.lines(learned.learned(days=2, root=_repo(tmp_path)))
    assert out[0].startswith("LEARNED in the last 2 days") and out[-1].startswith("NEXT:")


def test_a_failed_git_is_said(tmp_path):
    with pytest.raises(RuntimeError):
        learned.learned(days=2, root=tmp_path / "nowhere")
