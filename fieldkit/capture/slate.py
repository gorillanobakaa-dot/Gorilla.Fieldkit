"""The clean slate the owner can see: every folder where agents dump scripts, with counts and absolute paths.

    fieldkit capture slate              one screen: agent, scripts, files, size, newest, wipe?, full path (nothing paged)
    fieldkit capture slate N            what is inside folder N: its biggest items with full paths
    fieldkit capture slate --wipe       preview what would go to the Recycle Bin
    fieldkit capture slate --wipe --apply   do it (a person at a real terminal types WIPE; an agent is refused)

Nothing is written to disk except the Recycle Bin move, and the wipe log whose path is printed. Folders marked
"look only" are shown and counted but never wiped (installed plugins, shared OS temp, live runtime state).
Skipped on a wipe, with the reason printed: items touched in the last hour (a session may be using them),
git checkouts with uncommitted changes. Everything else goes to the Recycle Bin, so it can be restored.
"""
from fieldkit import asking
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


from .. import proc as fkproc
from . import cleanslate
from ..aiclean import catalog
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).resolve().parent
SCRIPT_EXT = {".py", ".ps1", ".psm1", ".sh", ".js", ".mjs", ".cjs", ".ts", ".cmd", ".bat", ".vbs"}
RECENT_SECONDS = 3600
TOP_ITEMS = 25


def row_path(row):
    """The folder pattern of a row: from the AI catalog (`catalog: PROVIDER/NAME`) or its own, with the reason in `own:`."""
    if bool(row.get("catalog")) == bool(row.get("own")):
        raise ValueError(f"slate_roots.yaml: {row.get('agent')!r} needs either `catalog: PROVIDER/NAME` or `own: WHY`")
    if "own" in row:
        return row["path"]
    template = catalog.place(row["catalog"], "w" if os.name == "nt" else "l")
    if not template.startswith("{HOME}/"):
        raise ValueError(f"AI catalog: {row['catalog']!r} is {template!r}; the slate reads places below {{HOME}} only")
    return "~/" + template[len("{HOME}/"):]


def roots():
    """-> [{agent, path, wipe, why}] for this platform, missing folders left out, globs expanded."""
    import glob
    data = load_yaml((HERE / "slate_roots.yaml").read_text(encoding="utf-8"))
    out, seen = [], set()
    for row in data["roots"]:
        if row.get("only") and row["only"] != ("windows" if os.name == "nt" else "linux"):
            continue
        for hit in sorted(glob.glob(str(cleanslate._expand(row_path(row))))):
            if os.path.isdir(hit) and hit.lower() not in seen:
                seen.add(hit.lower())
                out.append({"agent": row["agent"], "path": hit, "wipe": bool(row.get("wipe")), "why": row.get("why", "")})
    return out


def measure(path, skip=()):
    """Walk once, never following a link; folders in skip are counted under their own row. -> files, scripts, bytes, newest."""
    files = scripts = size = 0
    newest = 0.0
    stack = [path]
    skip = {os.path.normcase(x) for x in skip}
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for e in entries:
                    try:
                        if e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if os.path.normcase(e.path) not in skip:
                                stack.append(e.path)
                            continue
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    files += 1
                    size += st.st_size
                    newest = max(newest, st.st_mtime)
                    scripts += os.path.splitext(e.name)[1].lower() in SCRIPT_EXT
        except OSError:
            continue
    return {"files": files, "scripts": scripts, "bytes": size, "newest": newest}


def children(path):
    try:
        with os.scandir(path) as entries:
            return sorted(Path(e.path) for e in entries)
    except OSError:
        return []


def survey():
    """Every folder counted at the same time (12 threads); a folder inside another is counted only once."""
    from concurrent.futures import ThreadPoolExecutor
    found = roots()
    inside = {r["path"]: [o["path"] for o in found if o is not r and o["path"].lower().startswith(r["path"].lower() + os.sep)]
              for r in found}
    with ThreadPoolExecutor(12) as pool:
        counts = list(pool.map(lambda r: measure(r["path"], inside[r["path"]]), found))
    return [{**r, **m, "items": len(children(r["path"]))} for r, m in zip(found, counts)]


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def age(ts):
    if not ts:
        return "-"
    h = max(0.0, (time.time() - ts) / 3600)
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} d"


def render(rows, elapsed):
    lines = [f"SCRIPTS LEFT BY AGENTS on {os.environ.get('COMPUTERNAME') or os.uname().nodename} (counted in {elapsed:.0f} s)",
             f"{'#':>2} {'AGENT':<18}{'SCRIPTS':>8}{'FILES':>9}{'SIZE':>9}{'NEWEST':>7}  {'WIPE':<5} PATH"]
    for i, r in enumerate(rows, 1):
        lines.append(f"{i:>2} {r['agent']:<18}{r['scripts']:>8,}{r['files']:>9,}{human(r['bytes']):>9}{age(r['newest']):>7}  "
                     f"{'yes' if r['wipe'] else 'look':<5} {r['path']}")
    w = [r for r in rows if r["wipe"]]
    lines.append(f"TOTAL wipeable: {sum(r['scripts'] for r in w):,} scripts, {sum(r['files'] for r in w):,} files, "
                 f"{human(sum(r['bytes'] for r in w))}.  Look-only: {sum(r['scripts'] for r in rows if not r['wipe']):,} scripts "
                 f"(plugins, shared temp, runtime: never wiped).")
    lines.append("NEXT: fk slate N = what is inside folder N | fk slate-wipe = preview the wipe | fk slate-wipe --apply = do it")
    return lines


def detail(row):
    items = []
    for c in children(row["path"]):
        m = measure(str(c)) if c.is_dir() else {"files": 1, "scripts": int(c.suffix.lower() in SCRIPT_EXT),
                                                 "bytes": c.stat().st_size, "newest": c.stat().st_mtime}
        items.append({"path": str(c), **m})
    items.sort(key=lambda i: -i["scripts"] or -i["bytes"])
    lines = [f"{row['agent']}  {row['path']}  ({len(items)} items, {row['scripts']:,} scripts, {human(row['bytes'])}; "
             f"{'wiped by fk slate-wipe' if row['wipe'] else 'LOOK ONLY: ' + row['why']})",
             f"{'SCRIPTS':>8}{'FILES':>9}{'SIZE':>9}{'AGE':>7}  PATH"]
    for i in items[:TOP_ITEMS]:
        lines.append(f"{i['scripts']:>8,}{i['files']:>9,}{human(i['bytes']):>9}{age(i['newest']):>7}  {i['path']}")
    if len(items) > TOP_ITEMS:
        lines.append(f"  ... {len(items) - TOP_ITEMS} more items; all of them: python -m fieldkit capture slate {{N}} --json")
    return lines, items


def _git(path, *args):
    try:
        r = fkproc.run(["git", "-C", str(path), *args], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _enc(path):
    """How Claude Code names a session's folder under ~/.claude/projects: every non-alphanumeric becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def session_folders(hours=48):
    """Encoded working folders of Claude Code sessions with a transcript touched in the last `hours` (open or just closed)."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    cutoff = time.time() - hours * 3600
    out = []
    try:
        for d in home.iterdir():
            try:
                if d.is_dir() and any(f.stat().st_mtime >= cutoff for f in d.glob("*.jsonl")):
                    out.append(d.name)
            except OSError:
                continue
    except OSError:
        pass
    return out


def protect(path, sessions=None):
    """Why this item must not be wiped: a project of the owner's, not scratch. None = plain scratch."""
    item = Path(path)
    enc = _enc(item)
    for d in (session_folders() if sessions is None else sessions):
        if d == enc or d.startswith(enc + "-"):
            return "working folder of a recent session (a Claude Code transcript there is under 48 h old)"
    if item.is_dir():
        for base in (item, *[c for c in children(item) if c.is_dir()]):
            git = base / ".git"
            if git.is_file():
                return f"linked git worktree: {base}"
            if not git.is_dir():
                continue
            code, out = _git(base, "status", "--porcelain")
            if (code or out) and not (base != item and item.name.startswith("fk-all-")):
                return f"git checkout with uncommitted changes: {base}"
            if base == item:
                code, remotes = _git(base, "remote")
                if remotes:
                    return f"project clone with a remote ({remotes.split()[0]}): {base}"
                code, unpushed = _git(base, "log", "--branches", "--not", "--remotes", "-1", "--format=%H")
                if unpushed:
                    return f"git repo with commits that exist nowhere else: {base}"
    return None


def plan(rows, sessions=None):
    """-> (go, keep): items to recycle and items kept with the reason."""
    go, keep = [], []
    for r in rows:
        if not r["wipe"]:
            continue
        for c in children(r["path"]):
            m = measure(str(c)) if c.is_dir() else {"files": 1, "scripts": 0, "bytes": c.stat().st_size, "newest": c.stat().st_mtime}
            item = {"agent": r["agent"], "path": str(c), **m}
            if time.time() - m["newest"] < RECENT_SECONDS:
                keep.append({**item, "reason": "touched in the last hour: a session may be using it"})
            elif why := protect(c, sessions):
                keep.append({**item, "reason": why})
            else:
                go.append(item)
    return go, keep


def wipe(rows, apply, recycle=cleanslate.recycle, real=None, sessions=None):
    go, keep = plan(rows, sessions)
    out = {"go": go, "keep": keep, "recycled": [], "failed": [], "applied": False}
    if not apply:
        return out
    if not (cleanslate.real_terminal() if real is None else real):
        out["refused"] = "the wipe is the owner's: run it yourself at a PowerShell prompt (an agent is refused)"
        return out
    out["applied"] = True
    for item in go:
        res = recycle(item["path"])
        (out["recycled"] if res.get("ok") else out["failed"]).append({**item, "error": res.get("error", "")})
    log = Path.home() / ".fieldkit" / "slate-wipe.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "recycled": [i["path"] for i in out["recycled"]],
                            "failed": [i["path"] for i in out["failed"]]}) + "\n")
    out["log"] = str(log)
    return out


def render_wipe(out, apply):
    go, keep = out["go"], out["keep"]
    lines = [f"WIPE {'DONE' if out['applied'] else 'PREVIEW'}: {len(go)} items, {sum(i['scripts'] for i in go):,} scripts, "
             f"{human(sum(i['bytes'] for i in go))} -> Recycle Bin (restorable); kept {len(keep)}"]
    per = {}
    for i in go:
        per.setdefault(i["agent"], [0, 0])
        per[i["agent"]][0] += 1
        per[i["agent"]][1] += i["scripts"]
    lines += [f"  {a:<18}{n[0]:>6} items {n[1]:>8,} scripts" for a, n in per.items()]
    lines += [f"  KEPT {i['path']}\n       {i['reason']}" for i in keep[:15]]
    if len(keep) > 15:
        lines.append(f"  ... {len(keep) - 15} more kept")
    for i in out["failed"][:15]:
        lines.append(f"  FAILED {i['path']}: {i['error'][:120]}")
    if out.get("refused"):
        lines.append("REFUSED: " + out["refused"])
    if out.get("log"):
        lines.append(f"  log: {out['log']}")
    lines.append("NEXT: " + ("fk lesson-start (the slate is clean; the Recycle Bin still holds the files until you empty it)"
                             if out["applied"] else "fk slate-wipe --apply (type WIPE when asked)"))
    return lines


def cmd(a):
    start = time.monotonic()
    rows = survey()
    if a.wipe:
        if a.apply and cleanslate.real_terminal() and not a.json:
            asking.loading()
            preview = wipe(rows, False)
            if not asking.yes(f"Type WIPE to move {len(preview['go'])} items to the Recycle Bin: ",
                              render_wipe(preview, False)[:-1], words=("WIPE",), exact=True):
                print("not confirmed; nothing moved")
                return 1
        out = wipe(rows, a.apply)
        print(json.dumps(out, indent=1, ensure_ascii=False) if a.json else "\n".join(render_wipe(out, a.apply)))
        return 3 if out.get("refused") or out["failed"] else 0
    if a.number:
        if not 1 <= a.number <= len(rows):
            print(f"slate: no folder {a.number}; there are {len(rows)}", file=sys.stderr)
            return 2
        lines, items = detail(rows[a.number - 1])
        print(json.dumps(items, indent=1, ensure_ascii=False) if a.json else "\n".join(lines))
        return 0
    print(json.dumps(rows, indent=1, ensure_ascii=False) if a.json else "\n".join(render(rows, time.monotonic() - start)))
    return 0
