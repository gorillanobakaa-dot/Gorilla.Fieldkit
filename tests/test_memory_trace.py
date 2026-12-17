"""G15.3: every memory slug is traced to a repo file that really holds its token."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TRACE = yaml.safe_load((ROOT / "rules" / "memory_trace.yaml").read_text(encoding="utf-8"))


def problems(trace, root=ROOT):
    out = []
    for slug, e in trace.items():
        p = root / e["where"]
        if not p.is_file():
            out.append(f"{slug}: {e['where']} missing")
        elif e["token"].lower() not in p.read_text(encoding="utf-8", errors="replace").lower():
            out.append(f"{slug}: token {e['token']!r} not in {e['where']}")
    return out


def test_every_memory_is_traced_into_source():
    assert len(TRACE) >= 81
    assert problems(TRACE) == []


def test_a_missing_token_is_caught(tmp_path):
    (tmp_path / "f.md").write_text("hello", encoding="utf-8")
    assert problems({"a": {"where": "f.md", "token": "nope"}}, tmp_path)
    assert problems({"a": {"where": "g.md", "token": "x"}}, tmp_path)
    assert not problems({"a": {"where": "f.md", "token": "HELLO"}}, tmp_path)
