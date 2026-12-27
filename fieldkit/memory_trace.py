"""G15.3: every memory note the owner kept is traced into the source (rules/memory_trace.yaml); this lists the
entries whose enforcer is gone (file missing, token missing, entry with no target)."""
from pathlib import Path
from fieldkit.core.rulesroot import rules_root
from fieldkit.core.settings import load_yaml


# from a wheel the code is in site-packages, where rules/ and docs/ are not: the checkout the copy was built from
# (2026-12-27: `fieldkit rules hooks --held` crashed there, FileNotFoundError rules/song.yaml)
ROOT = rules_root(Path(__file__).resolve().parents[1])


def problems(root: Path = ROOT, trace: dict | None = None) -> list[str]:
    root = Path(root)
    if trace is None:
        trace = load_yaml((root / "rules" / "memory_trace.yaml").read_text(encoding="utf-8")) or {}
    out = []
    for slug, e in trace.items():
        if "where" not in e or "token" not in e:
            out.append(f"{slug}: names no file and token")
            continue
        f = _row_file(root, e["where"])
        if not f.is_file():
            out.append(f"{slug}: {e['where']} is gone")
        elif e["token"].lower() not in f.read_text(encoding="utf-8", errors="replace").lower():
            out.append(f"{slug}: token {e['token']!r} not in {e['where']}")
    return out


def _row_file(root, where):
    """A plan row moves to docs/plan/done when it is finished, and into a closed plan when the plan closes (G19.166,
    G19.167): the lesson it holds is still there. Any other path is taken as written."""
    f = root / where
    if f.is_file() or not str(where).startswith("docs/plan/rows/"):
        return f
    from . import planclose, planrows
    stem = Path(where).stem
    moved = planrows.path_of(stem, root)
    kept = None if moved.is_file() else planclose.find(stem, root)
    return root / planclose.CLOSED / kept[0] / "rows" / f"{stem}.md" if kept else moved


def untraced(memory_dir: Path, root: Path = ROOT, trace: dict | None = None) -> list[str]:
    """P76: the memory notes in `memory_dir` (any agent's memory folder of *.md notes with a `name:` line) that have no
    entry in rules/memory_trace.yaml: a lesson kept only in memory never reaches a fresh install. -> sorted slugs."""
    import re
    if trace is None:
        trace = load_yaml((Path(root) / "rules" / "memory_trace.yaml").read_text(encoding="utf-8")) or {}
    out = set()
    for f in Path(memory_dir).glob("*.md"):
        if f.name.upper() == "MEMORY.MD":
            continue
        m = re.search(r"^name:\s*(\S+)", f.read_text(encoding="utf-8", errors="replace"), re.M)
        slug = m.group(1) if m else f.stem
        if slug not in trace and f.stem not in trace:
            out.add(slug)
    return sorted(out)
