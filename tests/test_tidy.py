from types import SimpleNamespace
import json

import pytest

from fieldkit.tidy import actions, cli, inventory


def row(item, kind, state=""):
    return dict(item=item, tip="1"*40, proof="evidence", files=[], state=state, **{"class":kind})


def test_plan_preserves_historical_patches_failed_ports_and_open_prs(tmp_path):
    rows = [row("refs/heads/checkpoint", "EMPTY"),
            row("refs/heads/old", "SAME-PATCH", "HISTORICAL-PATCH: retained"),
            row("refs/heads/port", "PORT-FAILED"), row("refs/heads/active","MERGED")]
    data = dict(repo=str(tmp_path), open=[], origin_main="2"*40, worktrees=[],
                pulls=[{"headRefName":"active"}], proof={"rows":rows, "release":"3"*40})
    planned, issues = actions.plan(data)
    assert [(r["op"],r["name"]) for r in planned] == [("brief","port"),("recycle-branch","checkpoint")]
    assert any("retain old" in s for s in issues)
    assert any("open PR for active" in s for s in issues)


def test_dirty_or_locked_detached_tree_is_preserved(tmp_path):
    path = str(tmp_path / "tree")
    data = dict(repo=str(tmp_path), open=[], origin_main="base", worktrees=[
        {"worktree":str(tmp_path)}, {"worktree":path, "dirty":["?? pending"]}],
        proof={"rows":[row("worktree "+path,"MERGED")], "release":"sha"})
    assert not actions.plan(data)[0]
    data["worktrees"][1].update(dirty=[],locked="owned")
    assert not actions.plan(data)[0]


def test_run_dry_run_never_executes_or_writes(monkeypatch,tmp_path):
    data = dict(open=["pending"], actions=[{"op":"ship"}])
    monkeypatch.setattr(cli,"inspect",lambda *a:data)
    monkeypatch.setattr(actions,"execute",lambda *a: (_ for _ in ()).throw(AssertionError("executed")))
    assert cli.one(tmp_path,SimpleNamespace(command="run",dry_run=True)) is data
    assert list(tmp_path.iterdir()) == []


def test_unreachable_peer_and_unknown_local_evidence_remain_open(monkeypatch,tmp_path):
    monkeypatch.setattr(cli.link,"household",lambda:{"me":"here","devices":[{"name":"here"},{"name":"away"}]})
    monkeypatch.setattr(inventory,"snapshot",lambda p:{"open":["NOT VERIFIED: no published release"],"slug":"o/r"})
    def unavailable(*args, **kwargs):
        raise inventory.Unverified("offline")
    monkeypatch.setattr(inventory,"call",unavailable)
    report = cli.inspect(tmp_path,SimpleNamespace(command="status"))
    assert cli.headline(report["open"]) == "TIDY 2 open"
    assert "NOT VERIFIED" in report["peers"]["away"]


def test_missing_inventory_prevents_every_mutation(tmp_path):
    data = {"open":["NOT VERIFIED: remote inaccessible"]}
    assert "parked" in actions.apply(tmp_path,data,[{"op":"recycle-tree"}])[0]
    assert not (tmp_path / "state").exists()


def test_port_receipt_only_for_the_tested_merge(tmp_path, monkeypatch):
    release, tip, merge = ("a" * 40, "b" * 40, "c" * 40)
    run = dict(status="completed", conclusion="failure", headSha=merge, url="run/17",
               jobs=[dict(name="build", conclusion="success", url="jobs/1"),
                     dict(name="permissions", conclusion="failure", url="jobs/2")])
    parents = [tip, release]

    def evidence(repo, args):
        if args[:2] == ["gh", "run"]:
            return json.dumps(run)
        if args[:2] == ["gh", "api"]:
            return json.dumps(parents)
        if args[:2] == ["git", "diff"]:
            return "permissions.py\0"
        assert args[:2] == ["git", "rev-parse"]
        return str(tmp_path)

    monkeypatch.setattr(inventory, "call", evidence)
    with pytest.raises(inventory.Unverified):
        inventory.record_port(tmp_path, "example/repo", 17, release, "build", "permissions")
    parents.reverse()
    with pytest.raises(inventory.Unverified, match="repository name"):
        inventory.record_port(tmp_path, None, 17, release, "build", "permissions")
    inventory.record_port(tmp_path, "example/repo", 17, release, "build", "permissions")
    receipt = json.loads((tmp_path / f"fieldkit/tidy/ports/{tip}-{release}.json").read_text())
    assert receipt["merge"] == merge and receipt["files"] == ["permissions.py"]
    run["jobs"][1]["conclusion"] = "cancelled"
    with pytest.raises(inventory.Unverified):
        inventory.record_port(tmp_path, "example/repo", 17, release, "build", "permissions")


def test_the_report_is_short_however_long_the_proof_is():
    """2026-12-08: 247 items printed over 17,000 lines: whole git outputs, and the same NEXT after every open item."""
    rows = [{"item": f"worktree {i}", "class": "REAL-WORK" if i % 2 else "MERGED", "proof": "line\n" * 440, "state": ""}
            for i in range(20)]
    data = {"repo": "r", "verdict": "TIDY 2 open", "open": ["REAL-WORK worktree 1", "NOT VERIFIED: x"], "proof": {"rows": rows}}
    out = cli.report_lines(data)
    assert len(out) == 1 + 1 + 2 + 20 + 1 and not any("\n" in x for x in out)
    assert sum("NEXT:" in x for x in out) == 1
    assert out[1] == "items: MERGED 10, REAL-WORK 10"
    assert [x for x in out if x.startswith("open: ")] == ["open: REAL-WORK worktree 1", "open: NOT VERIFIED: x"]


def test_counts_use_one_git_process_and_fall_back_on_old_git(monkeypatch):
    """G18.64: ahead/behind for every branch comes from ONE for-each-ref; an old git without
    %(ahead-behind) falls back to one rev-list per branch."""
    seen = []
    branches = {"refs/heads/a": "1" * 40, "refs/heads/b": "2" * 40}

    def new_git(repo, args, **kw):
        seen.append(args[1])
        return "refs/heads/a 0 3\nrefs/heads/b 2 1\nrefs/remotes/origin/main 0 0\n"

    monkeypatch.setattr(inventory, "call", new_git)
    assert inventory.counts("r", branches) == {"refs/heads/a": [0, 3], "refs/heads/b": [2, 1]}
    assert seen == ["for-each-ref"]

    seen.clear()

    def old_git(repo, args, **kw):
        seen.append(args[1])
        if args[1] == "for-each-ref":
            raise inventory.Unverified("git for-each-ref: exit 128")
        return "4 5\n"

    monkeypatch.setattr(inventory, "call", old_git)
    assert inventory.counts("r", branches) == {"refs/heads/a": [4, 5], "refs/heads/b": [4, 5]}
    assert seen == ["for-each-ref", "rev-list", "rev-list"]
