"""G15.3: every memory note the owner kept is traced into the source (rules/memory_trace.yaml); this lists the
entries whose enforcer is gone (file missing, needle missing, principle missing, entry with no target)."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def problems(root: Path = ROOT) -> list[str]:
    root = Path(root)
    trace = yaml.safe_load((root / "rules" / "memory_trace.yaml").read_text(encoding="utf-8")) or {}
    principles = (root / "rules" / "principles.yaml").read_text(encoding="utf-8")
    out = []
    for slug, e in trace.items():
        if "principle" in e:
            if f"id: {e['principle']}\n" not in principles:
                out.append(f"{slug}: principle {e['principle']} is gone from rules/principles.yaml")
        elif "file" in e:
            f = root / e["file"]
            if not f.is_file():
                out.append(f"{slug}: {e['file']} is gone")
            elif e.get("needle", "").lower() not in f.read_text(encoding="utf-8", errors="replace").lower():
                out.append(f"{slug}: {e['file']} no longer holds '{e.get('needle')}'")
        elif not e.get("gap"):
            out.append(f"{slug}: names no enforcer and no gap reason")
    return out
