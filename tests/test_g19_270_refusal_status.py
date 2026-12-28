import subprocess

from fieldkit.method import batch


def test_g19_270_a_refused_merge_queue_stays_in_the_status(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.setattr(keeper, "write_gap_row", lambda name, state, text: True)   # no real state folder
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    repo = str(tmp_path)
    for _ in range(5):                                      # told once at the third; the status says it every time
        batch.told_zero_once(repo, "preflight", ["gate X refused"], tell=lambda t: True)
    lines = batch.open_refusals(repo)
    assert len(lines) == 1 and "5 times since" in lines[0] and "gate X refused" in lines[0]
    d = {"last": [], "refusals": lines}
    assert lines[0] in batch.status_lines(d)
    batch.refusals_over(repo, merged=True)                  # a merge ends the streak: the line goes
    assert batch.open_refusals(repo) == []


def test_g19_270_a_told_refusal_writes_one_repair_row(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    rows = []
    monkeypatch.setattr(keeper, "write_gap_row", lambda name, state, text: rows.append(name) or True)
    for _ in range(batch.REPEAT):
        batch.told_zero_once(str(tmp_path), "preflight", ["gate X refused"], tell=lambda t: True)
    assert len(rows) == 1 and rows[0].startswith("G19.270-queue-refused-preflight")


def test_g19_270_a_dropped_pull_request_gets_a_repair_row_named_in_its_note(tmp_path, monkeypatch):
    from fieldkit.lifecycle import keeper
    rows, notes = [], []
    monkeypatch.setattr(keeper, "write_gap_row", lambda name, state, text: rows.append(name) or True)
    gh = type("G", (), {"comment": lambda self, pr, t: notes.append(t)})()
    monkeypatch.setattr(batch, "journal", lambda *a, **k: None)
    monkeypatch.setattr(batch, "gates_sig", lambda r: "")
    monkeypatch.setattr(batch.mp, "state_dir", lambda r: tmp_path)
    batch.drop_member(str(tmp_path), gh, {"dropped": []}, {"pr": 7, "branch": "b", "head": "h"}, 3, {"how": "x"}, ["l"])
    assert rows == ["G19.270-dropped-pr-7"] and "G19.270-dropped-pr-7" in notes[0]
