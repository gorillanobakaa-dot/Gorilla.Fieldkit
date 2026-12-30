from fieldkit.lifecycle import needs


def test_artifact_need_is_parsed_and_fetched(tmp_path):
    assert needs.wanted("need: artifact proofs-picked of run 55\nneed: run 3") == [("artifact", "proofs-picked of run 55"), ("run", "3")]
    calls = []

    def run(a):
        calls.append(a)
        return 0, ""
    got = needs.fetch_artifact(tmp_path, "proofs-picked of run 55", run)
    assert calls[0][:5] == ["run", "download", "55", "-n", "proofs-picked"] and got["run"] == "55"
    assert needs.fetch_artifact(tmp_path, "x of run 1", lambda a: (1, "no")) is None


def test_only_the_folders_of_running_jobs_are_opened(tmp_path, monkeypatch):
    """2026-12-30: 3,770 folders of finished jobs were opened in every round for six old question files."""
    from types import SimpleNamespace
    from fieldkit.core import settings
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(settings, "state_root", lambda root=None: tmp_path)
    led = {f"T-{n}": {"status": "done"} for n in range(50)} | {"T-now": {"status": "started"}, "T-key": {"status": "waiting-auth"}}
    for job in led:
        (tmp_path / "state" / "jobs" / job).mkdir(parents=True)
        (tmp_path / "state" / "jobs" / job / "needs.txt").write_text("need: run 7\n", encoding="utf-8")
    opened, real = [], needs.answer_folder
    monkeypatch.setattr(needs, "answer_folder", lambda folder, ask: opened.append(folder.name) or real(folder, ask))
    github = SimpleNamespace(slug="o/r", _json=lambda *a: {"conclusion": "success"})
    port, st = SimpleNamespace(gh=lambda: github, ledger=lambda: led), {}
    keeper.rule_job_needs(port, {}, st, {})
    assert opened == ["T-key", "T-now"]
    assert "success" in (tmp_path / "state" / "jobs" / "T-now" / "needs-answers.txt").read_text(encoding="utf-8")
    led["T-now"]["status"] = "done"                      # it asked once more and ended before the next round
    opened.clear()
    keeper.rule_job_needs(port, {}, st, {})
    assert opened == ["T-key", "T-now"], "the last question of a job is still answered"
    opened.clear()
    keeper.rule_job_needs(port, {}, st, {})
    assert opened == ["T-key"]
