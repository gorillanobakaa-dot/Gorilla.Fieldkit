"""G15.3: every memory note the owner kept is traced into the source (rules/memory_trace.yaml); this lists the
entries whose enforcer is gone (file missing, token missing, entry with no target)."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def problems(root: Path = ROOT, trace: dict | None = None) -> list[str]:
    root = Path(root)
    if trace is None:
        trace = yaml.safe_load((root / "rules" / "memory_trace.yaml").read_text(encoding="utf-8")) or {}
    out = []
    for slug, e in trace.items():
        if "where" not in e or "token" not in e:
            out.append(f"{slug}: names no file and token")
            continue
        f = root / e["where"]
        if not f.is_file():
            out.append(f"{slug}: {e['where']} is gone")
        elif e["token"].lower() not in f.read_text(encoding="utf-8", errors="replace").lower():
            out.append(f"{slug}: token {e['token']!r} not in {e['where']}")
    return out
