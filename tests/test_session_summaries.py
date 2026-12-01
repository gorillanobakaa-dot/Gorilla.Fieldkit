"""I-40: the IDE's titles come from the summary index on disk, with or without a transcript."""
from fieldkit import session_review


def field(number, data):
    out, n = bytearray([number << 3 | 2]), len(data)
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out) + bytes([n]) + data


def test_a_session_without_a_transcript_gets_the_ide_title_and_workspace(tmp_path):
    root = tmp_path / ".gemini" / "antigravity"
    (root / "conversations").mkdir(parents=True)
    (root / "conversations" / "abc.pb").write_bytes(b"x")
    value = field(1, b"Model Picker Release Plan") + field(9, field(1, b"file:///srv/work/project"))
    (root / "agyhub_summaries_proto.pb").write_bytes(field(1, field(1, b"abc") + field(2, value)))
    [session] = session_review.antigravity(tmp_path)
    assert (session.title, session.project, session.available) == ("Model Picker Release Plan", "/srv/work/project", False)


def test_a_damaged_index_yields_no_titles(tmp_path):
    (tmp_path / "x_summaries_proto.pb").write_bytes(b"\x0a\xff")
    assert session_review.summaries(tmp_path) == {}
