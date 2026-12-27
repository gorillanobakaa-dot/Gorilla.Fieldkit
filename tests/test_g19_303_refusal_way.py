"""G19.303: each refusal text names its next command or path."""
from fieldkit.economy import core
from tests.test_mandate_upkeep import clone, git  # noqa: F401  (the same one-repository fixture)


def test_g19_303_each_refusal_text_names_its_next_command_or_path(clone, tmp_path, monkeypatch):
    from fieldkit.autopilot import toolrouter as tr
    from fieldkit.mandate import upkeep

    other = tmp_path / "other-checkout"
    git(clone, "checkout", "-q", "-b", "feat/mine")
    git(clone, "worktree", "add", "-q", "-b", "feat/theirs", str(other))
    hit = tr.push_refusal(f'fieldkit ship push --auto --repo "{other.as_posix()}"', str(clone), names=set())
    assert hit["route"] == "ship-push-wrong-checkout" and clone.name in hit["use"]       # the job's own folder

    def broken(paths=None):
        raise ValueError("unreadable")
    monkeypatch.setattr(upkeep, "covered_repos", broken)
    hit = tr.push_refusal("git push origin feat/x", str(clone))
    assert hit["route"] == tr.SHIP_PUSH["route"] and "fieldkit mandate doctor" in hit["use"]   # still refuses

    got = core.enforce_launch("claude", subagents=99, policy={"agents": {"claude": {"subagents": 1}}},
                              log_path=tmp_path / "r.jsonl")
    assert got["status"] == "REFUSED" and "agents.claude.subagents" in got["next"]
