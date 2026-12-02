from types import SimpleNamespace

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
