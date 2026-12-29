"""G19.555: a blocked job that names a GitHub run gets its kept logs from the keeper, with no note to anyone."""
import types

from fieldkit.lifecycle import keeper, runlogs, slotfill


def _world(monkeypatch, tmp_path):
    monkeypatch.setattr(keeper, "state_dir", lambda: tmp_path)
    return tmp_path


def test_the_run_a_blocked_reason_names_is_read_from_its_words():
    assert runlogs.named("need run 52024273181 shard 13 log") == "52024273181"
    assert runlogs.named("waits for pull request 4088") == "" and runlogs.named("run 12 failed") == ""


def test_the_keeper_downloads_the_kept_logs_once_and_says_no_folder_when_github_gives_none(monkeypatch, tmp_path):
    _world(monkeypatch, tmp_path)
    calls = []

    def gh(cmd, **kw):
        calls.append(cmd)
        folder = cmd[cmd.index("-D") + 1]
        (tmp_path / "runlogs" / "52024273181" / "shard").mkdir(parents=True, exist_ok=True)
        open(folder + "/shard/fieldkit-pytest-13.log", "w").write("FAILED x")
    got = runlogs.fetch("52024273181", "o/r", gh)
    assert got.endswith("runlogs/52024273181") and calls[0][:4] == ["gh", "run", "download", "52024273181"]
    assert runlogs.KEPT in calls[0], "only the kept test logs, not every artifact of the run"
    assert runlogs.fetch("52024273181", "o/r", gh) == got and len(calls) == 1, "what is on disk is not fetched again"
    assert runlogs.fetch("52099999999", "o/r", lambda cmd, **kw: None) == "", "nothing came: no folder is named"

    def down(cmd, **kw):
        raise OSError("gh missing")
    assert runlogs.fetch("52088888888", "o/r", down) == ""


def test_a_blocked_row_that_names_a_run_is_free_again_and_its_order_names_the_folder(monkeypatch, tmp_path):
    _world(monkeypatch, tmp_path)
    logs = tmp_path / "runlogs" / "52024273181"
    logs.mkdir(parents=True)
    asked = []
    p = types.SimpleNamespace(run_log=lambda run: asked.append(run) or str(logs))
    mine = {"blocked_why": "need run 52024273181 shard 13 log", "blocked_job": "T-1", "blocked_n": 2, "blocked_at": 100, "at": 50}
    why = slotfill._look_again(p, {"row": "G19.218"}, mine, now=200)
    assert "kept logs" in why and str(logs) in why, "the row starts again in this round, a day is not waited"
    assert slotfill._look_again(p, {"row": "G19.218"}, mine, now=300) and asked == ["52024273181"], "one download for one answer"
    assert "52024273181" in runlogs.line("G19.218") and str(logs) in runlogs.line("G19.218")
    assert runlogs.line("G19.999") == ""
    order = slotfill.brief_text({"row": "G19.218", "repo": "Fieldkit", "what": "a hang is named", "state": "PARTLY"})
    assert "The test log this row asked for" in order and str(logs) in order


def test_no_log_or_no_run_named_leaves_the_row_waiting_as_before(monkeypatch, tmp_path):
    _world(monkeypatch, tmp_path)
    none = types.SimpleNamespace(run_log=lambda run: "")
    mine = {"blocked_why": "need run 52024273181 shard 13 log", "blocked_job": "T-1", "blocked_n": 2, "blocked_at": 100, "at": 50}
    assert slotfill._look_again(none, {"row": "G1.1"}, mine, now=200) == ""
    other = {"blocked_why": "owner item 772", "blocked_job": "T-2", "blocked_n": 2, "blocked_at": 100, "at": 50}
    assert slotfill._look_again(types.SimpleNamespace(run_log=lambda run: 1 / 0), {"row": "G1.2"}, other, now=200) == ""
