from fieldkit.method import ship


def test_g19_321_a_connection_refused_push_is_queued_and_tried_again():
    assert not ship.refused_not_network("fatal: unable to connect to github.com: Connection refused")
    assert not ship.refused_not_network("ssh: connect to host github.com port 22: Connection refused")
    # a real refusal stays a refusal, never retried
    assert ship.refused_not_network("! [rejected] x -> x (non-fast-forward)")
    assert ship.refused_not_network("error: failed to push some refs to 'origin'")
    assert ship.refused_not_network("remote: Permission denied")


def test_g19_321_w191_w195_a_tag_the_network_failed_is_tried_once_and_queued(tmp_path, monkeypatch):
    import subprocess
    import time
    from fieldkit.core import sync
    from fieldkit.method import mustinclude, shipjournal

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    repo = str(tmp_path)
    calls = []

    class Res:
        returncode = 1
        stdout = ""
        stderr = "fatal: unable to access 'https://github.com/': Could not resolve host: github.com"

    monkeypatch.setattr(ship, "_rev", lambda *a, **k: "abc")
    monkeypatch.setattr(sync, "_slug", lambda r: "owner/repo")
    monkeypatch.setattr(mustinclude, "check", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(ship, "_mandate_log", lambda *a, **k: None)
    monkeypatch.setattr(shipjournal, "guarded", lambda p, kind, tag, check, do: calls.append(tag) or ("sent", Res()))
    r = ship.push_tag(repo, "v7", mandate=lambda *a, **k: ("allow", "why", None),
                      guard=lambda r, t: {"ok": True, "rows": []}, gate=lambda s, t, h: {"ok": True})
    assert r["state"] == "network" and r["retry"]                # one try, then queued (no fixed count, no sleep)
    assert calls == ["v7"]
    assert [x["ref"] for x in ship.due_retries(repo, now=time.time() + 3600)] == ["v7"]
