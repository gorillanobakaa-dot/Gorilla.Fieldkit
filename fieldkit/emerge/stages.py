"""Small python stages recipes share: checksums, a byte comparison, the telemetry scan. Each returns {ok, detail}."""
from pathlib import Path

from .recipe import files_of, sha256_file


def sha256sums(ctx, files, out):
    """SHA256SUMS over the files the globs match (name relative to its folder), written to `out`."""
    rows = [(sha256_file(f), Path(f).name) for _b, f in files_of(files)]
    if not rows:
        return {"ok": False, "detail": f"no file matches {files}"}
    if not ctx.dry_run:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes("".join(f"{h}  {n}\n" for h, n in rows).encode("utf-8"))
    return {"ok": True, "detail": f"{len(rows)} file(s) in {out}"}


def same_bytes(ctx, a, b):
    """Two builds of one input must be the same bytes (the reproducibility check)."""
    pa, pb = Path(a), Path(b)
    if not pa.is_file() or not pb.is_file():
        return {"ok": False, "detail": f"missing: {[str(p) for p in (pa, pb) if not p.is_file()]}"}
    ha, hb = sha256_file(pa), sha256_file(pb)
    if ha == hb:
        return {"ok": True, "detail": f"same bytes: sha256 {ha[:16]} ({pa.stat().st_size} bytes)"}
    return {"ok": False, "detail": f"NOT reproducible: {pa.name} {ha[:16]} vs {hb[:16]} "
                                   f"({pa.stat().st_size} vs {pb.stat().st_size} bytes)"}


def telemetry_scan(ctx, path):
    """fieldkit telemetry scan on the git-tracked files of the source tree: zero findings or the stage fails.
    Untracked and ignored folders on the disk are not read (G19.544). A folder with no .git is read whole."""
    from ..core import telemetry
    from .cleanfolder import tracked
    only = None
    if (Path(path) / ".git").exists():
        only = tracked(path)
        if only is None:
            return {"ok": False, "detail": f"git could not list the tracked files of {path}: nothing was scanned"}
    r = telemetry.scan(path, only=only)
    bad = r["findings"]
    return {"ok": not bad, "detail": f"{len(bad)} finding(s) in {r['files']} file(s)"
                                     + "".join(f"; {f['file']}:{f['line']} {f['match']}" for f in bad[:5])}


def draft_release(ctx, slug, tag, title, notes, files):
    """The DRAFT release of `tag` with its title, page and the files the globs match. It is never published here:
    only the release door publishes. An existing draft is kept; files already in it are not uploaded again."""
    from ..method.releasecandidate import GitHub, Refused, create_draft
    found = [f for _b, f in files_of(files)]
    if not found:
        return {"ok": False, "detail": f"no file matches {files}"}
    if ctx.dry_run:
        return {"ok": True, "detail": f"would put {len(found)} file(s) in the draft {tag}"}
    gh = GitHub(slug)
    try:
        row = gh.release(tag)
        if row is None:
            page = Path(notes).read_bytes().decode("utf-8").replace("\r\n", "\n").strip()
            create_draft(gh, tag, title, page)
            row = gh.release(tag)
        if row is None or not row["draft"]:
            return {"ok": False, "detail": f"{tag} is not a draft: nothing was uploaded"}
        have = {a["name"] for a in gh.api(f"releases/{row['id']}")["assets"]}
        for f in found:
            if Path(f).name not in have:
                gh.gh("release", "upload", tag, str(f), "-R", slug)
    except Refused as e:
        return {"ok": False, "detail": str(e)}
    return {"ok": True, "detail": f"draft {tag} holds {len(found)} file(s)"}
