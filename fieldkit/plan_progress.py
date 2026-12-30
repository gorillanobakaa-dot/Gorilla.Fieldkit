# Version: 1.0.0 · updated 26-12-10
"""fieldkit plan progress (fk progress): is the plan shrinking or growing? A burndown read from git history, no model.

    fieldkit plan progress [--plan FILE] [--since DATE|48h] [--every day|hour|commit] [--by stage] [--write] [--json]

2026-12-10: the action plan began on 2026-12-08 with 57 rows and had 188 two days later. Nobody could see that rows
were added faster than they were finished.

A row counts when its table's last column is headed State or Status and its first cell is an id (G11.5, P59). It is
done when that cell starts with DONE, dropped when it starts with DROPPED, else open. "Added" means an id the first
version of the file did not have. History is main as it was (origin/main, first parent), as of the last fetch.

--write puts the report in state/coordination/PROGRESS.md, and also in the folder named by "plan": {"progress_dir": ...}
in fieldkit.local.json (a Desktop folder, say). The one line is saved in state/plan-progress.json; `fieldkit zero`,
Zero's relief, the room hook and the keeper show it.
"""
import argparse
import calendar
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from fieldkit import planclose, planrows
from fieldkit import proc as fkproc
from .core import heldfile

from .core.settings import state_root

from fieldkit.core.rulesroot import rules_root

ROOT = rules_root(Path(__file__).resolve().parents[1])    # G19.506: from a wheel the plan is in the checkout, not in site-packages
PLAN = "docs/P53-ACTION-PLAN.md"
EXTRA = ("docs/HARNESS-PLAN.md",)                  # the master plan: counted with the action plan (P59)
OPEN_PAGE = planclose.OPEN_PAGE                 # names each closed plan: from then on the tables are history (G19.167)
ROW_ID = re.compile(r"^[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?$")
SEPARATOR = re.compile(r"^\|[\s:|-]+\|?\s*$")
STALE_S = 3600
CHUNK = 100   # versions read from git at a time
DAY = 86400


class ProgressError(Exception):
    pass


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows(text):
    """-> {id: status cell} from every table whose last header cell is State or Status."""
    lines, out, inside = text.splitlines(), {}, False
    for k, line in enumerate(lines):
        if not line.startswith("|"):
            inside = False
            continue
        if k + 1 < len(lines) and SEPARATOR.match(lines[k + 1]):
            inside = _cells(line)[-1].lower() in ("state", "status")
            continue
        if not inside or SEPARATOR.match(line):
            continue
        c = _cells(line)
        ident = c[0].strip("*` ")
        if len(c) > 1 and ROW_ID.match(ident):
            out[ident] = c[-1]
    return out


kind = planrows.kind


def stage(ident):
    return re.match(r"[A-Z]+", ident).group(0)


def counts(now_rows, original):
    now_rows = {i: s for i, s in now_rows.items() if kind(s) != "parked"}      # set aside by the owner: on no list
    done = {i for i, s in now_rows.items() if kind(s) == "done"}
    dropped = {i for i, s in now_rows.items() if kind(s) == "dropped"}
    added = set(now_rows) - set(original)
    return {"total": len(now_rows), "done": len(done), "dropped": len(dropped),
            "open": len(now_rows) - len(done) - len(dropped), "added": len(added),
            "removed": len(set(original) - set(now_rows)), "done_original": len(done - added),
            "done_added": len(done & added)}


def _git(root, args, run, data=None):
    try:
        r = run(["git", "-C", str(root), *args], capture_output=True, input=data, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise ProgressError(f"git did not run: {type(e).__name__}") from e
    if r.returncode != 0:
        raise ProgressError(f"git {args[0]} failed: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def tip_of(root, run=fkproc.run):
    for ref in ("origin/main", "HEAD"):
        try:
            return ref, _git(root, ["rev-parse", "--verify", "-q", ref], run).decode().strip()
        except ProgressError:
            continue
    raise ProgressError("no git history here")


def _replay(root, commits, plans, run):
    """Yield (epoch, sha, {plan file: its text}, {row id: row}) after each commit. The versions are read CHUNK commits at
    a time and let go: every plan text of every commit at once took 300 MB, on a laptop with 4 GB (2026-12-24)."""
    texts, files = {}, {}
    for i in range(0, len(commits), CHUNK):
        part = commits[i:i + CHUNK]
        kept = _versions(root, sorted({b for _, _, ch in part for b in ch.values() if b}), run)
        for at, sha, changed in part:
            for path, blob in changed.items():
                if path in plans:
                    texts[path] = kept.get(blob)
                else:
                    files[path] = _row(kept.get(blob))       # by path: a row moved to docs/plan/done is one delete, one add
            yield at, sha, texts, {p.rsplit("/", 1)[1][:-3]: r for p, r in sorted(files.items(), key=_open_last) if r}


def _open_last(item):
    """The open folder last: a row file in docs/plan/rows wins over one of the same id in docs/plan/done (G19.166)."""
    return item[0].startswith(planrows.FOLDER + "/"), item[0]


def _row(text):
    """The row without its prose (only the state is counted), or None when it is gone or does not parse."""
    try:
        return {**planrows.parse(text), "text": ""} if text is not None else None
    except (planrows.RowError, KeyError, TypeError):
        return None


def _versions(root, blobs, run):
    """-> {blob: its text}, from one git process."""
    if not blobs:
        return {}
    data = _git(root, ["cat-file", "--batch"], run, "".join(b + "\n" for b in blobs).encode())
    kept, pos = {}, 0
    for blob in blobs:
        end = data.index(b"\n", pos)
        head, pos = data[pos:end].split(), end + 1
        if head[-1] != b"missing":
            kept[blob] = data[pos:pos + int(head[-1])].decode("utf-8", "replace")
            pos += int(head[-1]) + 1
    return kept


def _commits(root, key, extra, folder, run):
    """-> [(epoch, sha, {path of a plan or row file: its new blob, or None})], oldest first."""
    ref, _ = tip_of(root, run)
    if _git(root, ["rev-parse", "--is-shallow-repository"], run).decode().strip() == "true":
        raise ProgressError("this clone is shallow: the start of the plan is not here (git fetch --unshallow)")
    log = _git(root, ["log", "--first-parent", "--reverse", "--raw", "--no-abbrev", "--no-renames", "--format=@%ct %H",
                      ref, "--", key, *extra, *(folder or ()), *([OPEN_PAGE] if folder else ())], run).decode("utf-8", "replace").split("\n")
    commits = _told(log, lambda path: path in (key, *extra, OPEN_PAGE) or (folder and path.startswith(tuple(d + "/" for d in folder))
                                                                and path.endswith(".md")))
    if not commits:
        raise ProgressError(f"{key} has no history on {ref}")
    return commits


def _told(log, ours):
    """The lines of `git log --raw` as commits, with the files that are `ours`."""
    commits = []
    for line in log:
        if line.startswith("@"):
            at, sha = line[1:].split()
            commits.append((int(at), sha, {}))
        elif line.startswith(":") and commits:
            meta, path = line.split("\t", 1)
            if ours(path):
                commits[-1][2][path] = None if meta.split()[4] == "D" else meta.split()[3]
    return commits


def _joined(commits, wanted):
    """The same history told in fewer steps: each commit of `wanted` (indexes) carries what the ones before it changed."""
    out, changed = [], {}
    for i, (at, sha, new) in enumerate(commits[:max(wanted) + 1]):
        changed.update(new)
        if i in wanted:
            out.append((at, sha, changed))
            changed = {}
    return out


def history(root, plan=PLAN, run=fkproc.run, since=None):
    """-> [(epoch, sha, {id: status})], oldest first: the plan file at every change on main. With `since` (an epoch) only
    the three moments the one line needs: the start, the plan as it was then, and now. Every version was read each hour,
    931 of them on 2026-12-24 and more with every commit; old laptops paid for it, longer each week."""
    key = str(plan).replace("\\", "/")
    folder = (planrows.FOLDER, planrows.DONE_FOLDER, planclose.CLOSED) if key in planrows.PLANS else None     # open, finished
    # and closed rows: a closed plan's rows keep the totals after a close; a row file of the open plan wins (_open_last)
    extra = list(EXTRA) if key == PLAN else []        # the action plan is read together with the master plan
    commits = _commits(root, key, extra, folder, run)
    samples = _samples(root, commits, key, extra, folder, run)
    first = next(samples, None)
    if first is None:
        raise ProgressError(f"{plan} has no table with ids and a State or Status column")
    if since is None:
        return [first, *samples]
    start = [sha for _, sha, _ in commits].index(first[1])
    then = max([i for i, c in enumerate(commits) if c[0] <= since and i > start], default=start)
    return list(_samples(root, _joined(commits, {start, then, len(commits) - 1}), key, extra, folder, run))


def _samples(root, commits, key, extra, folder, run):
    """Yield (epoch, sha, {id: status}) after each commit, from the action plan's own first table on."""
    plans, started = (key, *extra, OPEN_PAGE), False
    for at, sha, now_, live in _replay(root, commits, plans, run):
        if planclose.tables_closed(now_.get(OPEN_PAGE)):    # a closed plan holds the old tables: rows only (G19.167)
            yield at, sha, {i: r["state"] for i, r in live.items()}
            continue
        found, mine = _tables(now_, key, extra, live)
        started = started or bool(mine)
        if folder and key == PLAN:                    # a row file that names no plan file is a row of the plan too
            found.update({i: r["state"] for i, r in live.items() if i not in found})
        if started:
            yield at, sha, found


def _tables(now_, key, extra, live):
    """-> (every table row with the row files laid over it, the rows of the key plan's own tables)."""
    found = {}
    for f in extra:
        t = now_.get(f)
        if t is not None:                             # a row file wins over the table, whatever plan it names
            found.update(rows(planrows.overlay(t, f, live)))
    text = now_.get(key)
    mine = rows(planrows.overlay(text, key, live)) if text is not None else {}
    found.update(mine)
    return found, mine


def parse_since(text, now):
    """"48h", "3d", "2026-12-09" or "2026-12-09T12:00" (UTC) -> epoch."""
    m = re.fullmatch(r"(\d+)\s*([hd])", text.strip())
    if m:
        return now - int(m.group(1)) * (3600 if m.group(2) == "h" else DAY)
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return calendar.timegm(time.strptime(text.strip().rstrip("Z"), fmt))
        except ValueError:
            continue
    raise ProgressError(f"--since {text!r}: use 48h, 7d or 2026-12-09")


def _utc(at, fmt="%Y-%m-%d %H:%M"):
    return time.strftime(fmt, time.gmtime(at))


def _at(samples, when):
    """The last sample at or before `when`, else the first."""
    return next((s for s in reversed(samples) if s[0] <= when), samples[0])


def window(samples, since, now):
    """What happened from `since` to now: rows added, rows finished, and the change in open rows per day."""
    base, last, original = _at(samples, since), samples[-1], samples[0][2]
    before, after = counts(base[2], original), counts(last[2], original)
    seconds = max(now - max(since, samples[0][0]), 3600)
    return {"hours": round(seconds / 3600), "added": len(set(last[2]) - set(base[2])),
            "done": len({i for i, s in last[2].items() if kind(s) == "done"}
                        - {i for i, s in base[2].items() if kind(s) == "done"}),
            "open_change": after["open"] - before["open"],
            "per_day": round((after["open"] - before["open"]) / (seconds / DAY), 1)}


def trend_words(per_day):
    if per_day > 0:
        return f"GROWING {per_day:g}/day"
    return f"shrinking {-per_day:g}/day" if per_day < 0 else "not moving"


def percent(done, whole):
    return round(100 * done / whole) if whole else 0

def percent_lines(r):
    """-> the plain facts a person asks for ("how far are we"): overall, the first plan, the added rows."""
    c, original = r["now"], r["started_rows"]
    live = c["total"] - c["dropped"]
    return {"all": percent(c["done"], live), "first": percent(c["done_original"], original),
            "added": percent(c["done_added"], c["added"]), "done": c["done"], "live": live, "left": c["open"],
            "per_day": r["window"]["per_day"], "started": r["started"], "started_rows": original}

def one_line(c, original, w):
    return (f"PROGRESS: started {original} rows, done {c['done']}, added {c['added']}, left {c['open']}; "
            f"{trend_words(w['per_day'])} (last {w['hours']} h: +{w['added']} added, {w['done']} done) - fk progress")


def table(samples, every, since=None):
    """One row per commit, hour or day (the last state in it)."""
    original, kept = samples[0][2], {}
    fmt = {"day": "%Y-%m-%d", "hour": "%Y-%m-%d %H:00", "commit": "%Y-%m-%d %H:%M"}[every]
    for at, sha, found in samples:
        if since is None or at >= since:
            key = (_utc(at, fmt), sha) if every == "commit" else (_utc(at, fmt), "")
            kept[key] = dict(counts(found, original), at=key[0], commit=sha[:8])
    return list(kept.values())


def by_stage(found):
    out = {}
    for ident, status in found.items():
        if kind(status) == "parked":
            continue
        row = out.setdefault(stage(ident), {"stage": stage(ident), "open": 0, "done": 0, "dropped": 0})
        row[kind(status)] += 1
    return [out[k] for k in sorted(out)]


def _one_list(root, last):
    """P77: today's sample is the ONE master plan: aliases are not counted twice, and the rows that live only on this
    computer (local/plan/rows, never in git) are counted with the rest, so every reader prints the same "left"."""
    from . import masterplan
    at, sha, found = last
    try:
        drop = set(masterplan.alias_ids(root))
        found = {i: s for i, s in found.items() if i not in drop}
        found.update(masterplan.private_states(root))
    except OSError:
        pass
    return at, sha, found


def report(root=None, plan=PLAN, since=None, every="day", now=None, run=fkproc.run):
    """every=None: the numbers without the table. Only the table needs each old version of the plan: 79 MB for the one
    line of a status report, inside the keeper (2026-12-30)."""
    root = Path(root or ROOT)
    now = time.time() if now is None else now
    start = parse_since(since, now) if since else None
    samples = history(root, plan, run, None if every else now - DAY if start is None else start)
    samples[-1] = _one_list(root, samples[-1])
    original = len(samples[0][2])
    c = counts(samples[-1][2], samples[0][2])
    w = window(samples, now - DAY if start is None else start, now)
    return {"plan": plan, "started": _utc(samples[0][0]), "started_rows": original,
            "started_done": counts(samples[0][2], samples[0][2])["done"], "now": c, "window": w,
            "stages": by_stage(samples[-1][2]), "table": table(samples, every, start) if every else [],
            "commit": samples[-1][1][:8], "line": one_line(c, original, w)}


def _w(key, lang, **b):
    """One sentence of the screen in the chosen language (progress_words.yaml, G17.50); English in a pipe or a job."""
    from .core import uilang
    return uilang.say(Path(__file__).with_name("progress_words.yaml"), key, lang or uilang.screen(), **b)


def _line(r, lang):
    c, w = r["now"], r["window"]
    n = w["per_day"]
    trend = _w("growing" if n > 0 else "shrinking" if n < 0 else "still", lang, n=f"{abs(n):g}")
    return _w("line", lang, original=r["started_rows"], done=c["done"], added=c["added"], left=c["open"], trend=trend,
              hours=w["hours"], new=w["added"], fin=w["done"]) + " - fk progress"


def render(r, by=None, lang=None):
    c = r["now"]
    out = [_line(r, lang), "",
           _w("plan", lang, plan=r["plan"], commit=r["commit"]),
           _w("start", lang, at=r["started"], rows=r["started_rows"], done=r["started_done"]),
           _w("now", lang, total=c["total"], done=c["done"], left=c["open"], dropped=c["dropped"]),
           _w("first", lang, done=c["done_original"], rows=r["started_rows"]),
           _w("added", lang, done=c["done_added"], rows=c["added"])]
    if c["removed"]:
        out.append(_w("removed", lang, n=c["removed"]))
    out.append("")
    if by == "stage":
        out.append(_w("stage_head", lang))
        out += [f"{s['stage']:<5}  {s['open']:>4}  {s['done']:>4}" for s in r["stages"]]
    else:
        width = max([4] + [len(t["at"]) for t in r["table"]])
        out.append(f"{_w('when', lang):<{width}}  " + _w("heads", lang))
        out += [f"{t['at']:<{width}}  {t['total']:>4}  {t['done']:>4}  {t['open']:>4}  {t['added']:>5}" for t in r["table"]]
        if not r["table"]:
            out.append(_w("unchanged", lang))
    return out


def next_line(r, lang="en"):
    """The NEXT line; English for the saved copy and --json, the person's language when printed at a terminal."""
    open_ = [s for s in r["stages"] if s["open"]]
    if not open_:
        return _w("next_none", lang)
    if r["window"]["per_day"] > 0:
        top = max(open_, key=lambda s: s["open"])
        return _w("next_finish", lang, stage=top["stage"], n=top["open"])
    return _w("next_stage", lang)


def write(r, root=None):
    """-> the files written: state/coordination/PROGRESS.md and, when this computer names one, the plan folder."""
    root = Path(root or ROOT)
    text = "# Plan progress\n\n```\n" + "\n".join(render(r, None, "en") + [""] + render(r, "stage", "en")[-len(r["stages"]) - 1:]
                                              + ["", next_line(r)]) + "\n```\n"
    targets = [state_root(root) / "state" / "coordination" / "PROGRESS.md"]
    folder = _progress_dir(root)
    if folder:
        targets.append(folder / "PROGRESS.md")
    done = []
    for p in targets:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            heldfile.write_text(p, text)
            done.append(str(p))
        except OSError as e:
            print(f"not written: {p} ({e.strerror})", file=sys.stderr)
    return done


def _progress_dir(root):
    try:
        data = json.loads((state_root(root) / "fieldkit.local.json").read_text(encoding="utf-8-sig"))
        folder = (data.get("plan") or {}).get("progress_dir")
        p = Path(folder).expanduser() if folder else None
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return p if p and p.is_dir() else None            # a folder that is not there is never made up


def state_file(root=None):
    from . import plan
    return plan.state_file(root).with_name("plan-progress.json")


def saved(root=None):
    try:
        return json.loads(state_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(r, tip, root=None, now=None):
    f = state_file(root)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"line": r["line"], "tip": tip, "at": time.time() if now is None else now}),
                     encoding="utf-8")
    except OSError:
        pass


def refresh(root=None, now=None, run=fkproc.run):
    """The one line, recomputed when main moved or it is over an hour old; "" when it cannot be read. Never raises."""
    root = Path(root or ROOT)
    now = time.time() if now is None else now
    try:
        if not (root / PLAN).is_file():
            return ""
        tip, old = tip_of(root, run)[1], saved(root)
        if old.get("tip") == tip and now - float(old.get("at") or 0) < STALE_S:
            return old.get("line") or ""
        samples = history(root, PLAN, run, since=now - DAY)
        original = samples[0][2]
        samples[-1] = _one_list(root, samples[-1])
        line = one_line(counts(samples[-1][2], original), len(original), window(samples, now - DAY, now))
        save({"line": line}, tip, root, now)
        return line
    except Exception:  # noqa: BLE001 - the line never breaks the command that carries it
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit plan progress", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", default=PLAN, help=f"the plan file, relative to the checkout (default: {PLAN})")
    ap.add_argument("--since", help="only this time: 48h, 7d or 2026-12-09")
    ap.add_argument("--every", choices=["day", "hour", "commit"], default="day", help="one table row per ...")
    ap.add_argument("--by", choices=["stage"], help="rows left and done per stage letter")
    ap.add_argument("--write", action="store_true", help="also write state/coordination/PROGRESS.md and the plan folder")
    ap.add_argument("--repo", default=str(ROOT), help="the checkout (default: this one)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.repo)
    try:
        plan = Path(a.plan)
        if plan.is_absolute():
            plan = plan.resolve().relative_to(root.resolve())
        r = report(root, plan.as_posix(), a.since, a.every)
    except ValueError:
        print(f"PROGRESS: {a.plan} is not inside {root.name}\nNEXT: give a file of the checkout, or --repo")
        return 1
    except ProgressError as e:
        print(f"PROGRESS: {e}\nNEXT: check --plan and --repo, then fk progress")
        return 1
    if r["plan"] == PLAN and not a.since:
        save(r, tip_of(root)[1], root)
    r["written"] = write(r, root) if a.write else []
    r["next"] = next_line(r)
    if a.json:
        print(json.dumps(r, indent=1))
        return 0
    print("\n".join(render(r, a.by)))
    for f in r["written"]:
        print(_w("written", None, path=f))
    print(next_line(r, None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
