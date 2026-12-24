"""G16.8: who looks at Fieldkit - GitHub views, unique visitors, clones, stars and referring sites, kept weekly.

GitHub keeps traffic for only 14 days, so every pass copies the daily numbers into `state/traffic/days.json` (one entry
per day, newer reads overwrite older ones; nothing is ever dropped) and the KPI pass prints one line:

    TRAFFIC 7d: 120 views (40 visitors), 15 clones, 12 stars (+2), top site: news.ycombinator.com

No model, no new network path: the same `gh` reader every other verb uses. A read that fails (no push access, offline)
leaves the saved days as they were and the line says how old they are. Nothing here retries or blocks.

    fk kpi            the KPIs, with the line from the saved days
    fk kpi --traffic  read GitHub now, save, print the line
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from ..core import heldfile


def home():
    from fieldkit.core import settings
    return Path(os.environ.get("FIELDKIT_TRAFFIC_DIR") or (Path(settings.state_root()) / "state" / "traffic"))


def load():
    try:
        return json.loads((home() / "days.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def repo_name(cwd="."):
    """OWNER/NAME of origin, from the environment or the git remote; '' when unknown."""
    if os.environ.get("FIELDKIT_TRAFFIC_REPO"):
        return os.environ["FIELDKIT_TRAFFIC_REPO"]
    from fieldkit import proc as fkproc
    try:
        url = fkproc.run(["git", "remote", "get-url", "origin"], cwd=cwd, capture_output=True, text=True,
                             timeout=20).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""
    url = url.removesuffix(".git").replace(":", "/")
    parts = url.split("/")
    return "/".join(parts[-2:]) if len(parts) >= 2 else ""


def read(gh, repo):
    """-> (days, stars, referrers, error). days: {YYYY-MM-DD: {views, uniques, clones, clone_uniques}}."""
    days, err = {}, ""
    for kind, key, fields in (("views", "views", ("views", "uniques")), ("clones", "clones", ("clones", "uniques"))):
        data, why = gh.json("api", f"repos/{repo}/traffic/{kind}")
        if data is None:
            err = err or why or f"{kind}: no answer"
            continue
        for row in data.get(key, []):
            d = str(row.get("timestamp", ""))[:10]
            e = days.setdefault(d, {})
            if kind == "views":
                e["views"], e["uniques"] = row.get("count", 0), row.get("uniques", 0)
            else:
                e["clones"], e["clone_uniques"] = row.get("count", 0), row.get("uniques", 0)
    ref, why = gh.json("api", f"repos/{repo}/traffic/popular/referrers")
    refs = [{"site": r.get("referrer"), "views": r.get("count", 0), "uniques": r.get("uniques", 0)} for r in ref or []]
    meta, why2 = gh.json("api", f"repos/{repo}")
    stars = meta.get("stargazers_count") if isinstance(meta, dict) else None
    return days, stars, refs, err or (why if ref is None else "") or (why2 if meta is None else "")


def merge(saved, days, stars, refs, now, err=""):
    """Fold one read into the saved days. Days only ever grow; the star count is kept per day. `at` is the last WHOLE
    read: after a failed one (`err`) the old date stays, so the line says how old its numbers are."""
    out = {"days": dict(saved.get("days") or {}), "stars": dict(saved.get("stars") or {}), "referrers": refs or
           saved.get("referrers") or [], "at": saved.get("at") or 0 if err else now, "tried": now}
    for d, v in days.items():
        out["days"][d] = {**out["days"].get(d, {}), **v}
    if stars is not None:
        out["stars"][time.strftime("%Y-%m-%d", time.gmtime(now))] = stars
    return out


def week(saved, now, n=7):
    cut = time.strftime("%Y-%m-%d", time.gmtime(now - n * 86400))
    rows = [v for d, v in (saved.get("days") or {}).items() if d > cut]
    s = lambda k: sum(int(r.get(k, 0)) for r in rows)  # noqa: E731
    return {"views": s("views"), "visitors": s("uniques"), "clones": s("clones"), "n_days": len(rows)}


def line(saved, now=None):
    """The one KPI line; '' when nothing was ever read."""
    if not saved or not saved.get("days") and not saved.get("stars"):
        return ""
    now = now or time.time()
    w = week(saved, now)
    stars = saved.get("stars") or {}
    last = stars[max(stars)] if stars else None
    gain = ""
    if stars:
        old = [v for d, v in stars.items() if d <= time.strftime("%Y-%m-%d", time.gmtime(now - 7 * 86400))]
        if old:
            gain = f" ({last - old[-1]:+d})"
    top = (saved.get("referrers") or [{}])[0].get("site")
    return (f"TRAFFIC 7d: {w['views']} views ({w['visitors']} visitors), {w['clones']} clones"
            + (f", {last} stars{gain}" if last is not None else "") + (f", top site: {top}" if top else ""))


def compute(gh=None, repo=None, now=None):
    """Read GitHub, fold into the saved days, save. Returns (saved, error); a failed read keeps the old days."""
    now = time.time() if now is None else now
    if gh is None:
        from . import ghcore
        gh = ghcore.reader()
    repo = repo or repo_name()
    saved = load()
    if not repo:
        return saved, "no origin repository"
    days, stars, refs, err = read(gh, repo)
    out = merge(saved, days, stars, refs, now, err)
    d = home()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "days.json.tmp"
    tmp.write_text(json.dumps(out), encoding="utf-8", newline="\n")
    heldfile.replace_quiet(tmp, d / "days.json")
    return out, err


def saved_line(now=None):
    """For the sitrep: the saved line, no network; says its age when old."""
    s = load()
    ln = line(s, now)
    if not ln:
        return ""
    age = int(((now or time.time()) - s.get("at", 0)) // 86400)
    return ln + (f" (read {age} d ago)" if age >= 2 else "")


def copy_days():
    """The KPI pass of the keeper calls this: a copy once a day. A failure here never fails that pass."""
    try:
        if time.time() - max(load().get(k) or 0 for k in ("at", "tried")) >= 86400:
            compute()
    except Exception:  # noqa: BLE001 - see above
        pass


def main(argv=None):
    a = list(argv if argv is not None else sys.argv[1:])
    err = ""
    saved = load()
    if "--compute" in a or not saved:
        saved, err = compute()
    print(line(saved) or "TRAFFIC: nothing read yet" + (f" ({err})" if err else ""))
    if err:
        print(f"note: {err}")
    print("NEXT: fk kpi --traffic")
    return 0
