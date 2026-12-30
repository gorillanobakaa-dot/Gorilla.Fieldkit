"""G19.295: a closed pull request main lacks gets one repair row and one `lost-handled` line, once."""
from fieldkit.lifecycle import keeper
from fieldkit.method import batch

NOW = 2_000_000.0


class P:
    repo = "."


def test_g19_295_a_lost_pull_request_starts_one_job_and_is_journaled(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    journal = []
    monkeypatch.setattr(batch, "_status_gh", lambda repo: object())
    monkeypatch.setattr(batch, "_lost_or_why", lambda gh, repo: {"lost": [{"pr": 3470, "head": "a" * 40, "ahead": 2}], "not_checked": []})
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): list(journal))
    monkeypatch.setattr(batch, "journal", lambda repo, kind, **kw: journal.append({"kind": kind, **kw}))
    st = {}
    out = keeper.rule_lost_prs(P(), {}, st, {"now": NOW})
    row = tmp_path / "state" / "gaps" / "rows" / "G19.295-lost-pr-3470.md"
    assert row.is_file() and len(out) == 1
    assert journal == [{"kind": "lost-handled", "pr": 3470, "head": "a" * 40}]
    assert keeper.rule_lost_prs(P(), {}, st, {"now": NOW + 1}) == []                      # once a day
    assert keeper.rule_lost_prs(P(), {}, {}, {"now": NOW + 99999}) == [] and len(journal) == 1   # journaled: never twice
