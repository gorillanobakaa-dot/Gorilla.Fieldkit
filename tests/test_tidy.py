from types import SimpleNamespace
import json

import pytest

from fieldkit.tidy import actions, cli, inventory, ports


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
        if args[:2] == ["gh", "repo"]:
            return "example/repo"
        if args[:2] == ["gh", "run"]:
            return json.dumps(run)
        if args[:2] == ["gh", "api"]:
            return json.dumps(parents)
        if args[:2] == ["git", "diff"]:
            return "permissions.py\0"
        assert args[:2] == ["git", "rev-parse"]
        return str(tmp_path)

    monkeypatch.setattr(ports, "call", evidence)
    with pytest.raises(inventory.Unverified):
        ports.record(tmp_path, 17, release, "build", "permissions")
    parents.reverse()
    ports.record(tmp_path, 17, release, "build", "permissions")
    receipt = json.loads((tmp_path / f"fieldkit/tidy/ports/{tip}-{release}.json").read_text())
    assert receipt["merge"] == merge and receipt["files"] == ["permissions.py"]
    run["jobs"][1]["conclusion"] = "cancelled"
    with pytest.raises(inventory.Unverified):
        ports.record(tmp_path, 17, release, "build", "permissions")
