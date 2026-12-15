"""G15.24: the capture journal is cut into compressed segments, the index is compressed, the store stays inside its
budget, and nothing captured is lost (the chain verifies across segments)."""
import gzip

from fieldkit.capture import store as st


def _fill(tmp_path, monkeypatch, n=300, seg=20_000):
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(tmp_path / "capture"))
    monkeypatch.setenv("FIELDKIT_CAPTURE_SEGMENT_BYTES", str(seg))
    s = st.Store()
    for i in range(n):
        s.append("event", {"id": f"ev-{i}", "agent": "claude", "payload": {"n": i, "pad": "y" * 200}})
    return s


def test_journal_rotates_and_nothing_is_lost(tmp_path, monkeypatch):
    s = _fill(tmp_path, monkeypatch)
    assert len(s.segments()) >= 2
    state, problems = s.replay()
    assert not problems and state["seq"] == 300 and len(state["events"]) == 300


def test_active_journal_and_index_never_pass_the_budget(tmp_path, monkeypatch):
    s = _fill(tmp_path, monkeypatch, n=600)
    assert s.journal.stat().st_size <= 20_000 + 2000        # one entry may overshoot before the cut
    assert s.journal.stat().st_size + s.cache.stat().st_size <= st.budget()["hot_bytes"]


def test_index_is_compressed_and_extends_after_rotation(tmp_path, monkeypatch):
    s = _fill(tmp_path, monkeypatch)
    assert s.cache.read_bytes()[:2] == b"\x1f\x8b"
    s2 = st.Store()
    s2.append("event", {"id": "ev-new", "agent": "claude", "payload": {}})
    assert s2.state()["seq"] == 301 and s2.replay()[1] == []


def test_crash_between_seal_and_truncate_is_healed(tmp_path, monkeypatch):
    s = _fill(tmp_path, monkeypatch, n=50, seg=10**9)
    with s.tx() as state:
        raw = s.journal.read_bytes()
        s.rotate(state, force=True)
        s.journal.write_bytes(raw)                          # as if the truncate never happened
    s.append("event", {"id": "ev-x", "agent": "claude", "payload": {}})
    state, problems = s.replay()
    assert not problems and state["seq"] == 51


def test_segment_is_plain_gzip(tmp_path, monkeypatch):
    s = _fill(tmp_path, monkeypatch)
    assert gzip.decompress(s.segments()[0].read_bytes()).startswith(b'{"seq":1,')
