import subprocess

from fieldkit.method import batch


def test_g19_270_a_refused_merge_queue_stays_in_the_status(tmp_path):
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
