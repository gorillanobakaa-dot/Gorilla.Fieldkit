from fieldkit.zero import witness


def test_the_witness_address_is_looked_up_once_for_beat_and_vote(monkeypatch):
    """G19.35: one macssh.find serves every call inside the keep window; a failed run drops it."""
    from fieldkit.mac import macssh
    from fieldkit.peers import household, link_ssh
    finds, runs = [], []
    monkeypatch.setattr(witness.pace, "ssh_devices", lambda: ["dev"])
    monkeypatch.setattr(macssh, "load", lambda: {})
    monkeypatch.setattr(macssh, "get", lambda cfg, name: "mac")
    monkeypatch.setattr(household, "resolve", lambda i: {"mac": "m"})
    monkeypatch.setattr(macssh, "find", lambda mac: (finds.append(1), ("10.0.0.9", "ok"))[1])
    rc = [0]
    monkeypatch.setattr(link_ssh, "_run", lambda m, a, c, d, t: (runs.append(a), (rc[0], "x"))[1])
    witness._found.clear()
    now = [0.0]
    clock = lambda: now[0]
    witness._ssh("a", clock=clock)
    witness._ssh("b", clock=clock)
    assert len(finds) == 1 and len(runs) == 2
    now[0] = witness.ADDRESS_KEEP_S + 1
    witness._ssh("c", clock=clock)
    assert len(finds) == 2                       # the kept address expired
    rc[0] = 1
    witness._ssh("d", clock=clock)               # a failed run: the address is dropped
    witness._ssh("e", clock=clock)
    assert len(finds) == 3
