"""Pre-filled reports for everyone (G15.47): `fieldkit sitrep gather --type aar|brief|order|state|sitrep`.

    fk aar | fk brief | fk order | fk sitrep      (also fk debrief = aar, fk report = sitrep)

A script writes the facts (merges into main, main state, jobs, sessions, items waiting) in the fixed sentences of
fieldkit/sitrep/templates/*.yaml, in en de ro es it pt fr. Only the parts no script can know (why, what was missed,
what comes next) stay as writer slots, each marked [WRITE]. The draft is checked before it is shown, so the facts part
works alone, with no model and no network (VISION test 6). No model is started here.
"""
import os
import re
import subprocess

from .. import proc as fkproc
import time
from pathlib import Path


from . import LANGS, WRITE, check, heading, types
from fieldkit.core.settings import load_yaml

TEMPLATES = Path(__file__).resolve().parent.parent / "sitrep" / "templates"
TYPES = ("sitrep", "brief", "order", "state", "aar")
_SEP = "\x1f"


def _yaml(name):
    return load_yaml((TEMPLATES / name).read_text(encoding="utf-8")) or {}


def spec(t):
    if t not in TYPES:
        raise ValueError(f"unknown report type '{t}': one of {', '.join(TYPES)}")
    return _yaml(f"{t}.yaml")


def phrases(t, lang):
    """-> {key: sentence} for a type in a language; a missing key stays English."""
    allp = {**_yaml("common.yaml").get("phrases", {})}
    out = dict(allp.get("en", {}))
    mine = spec(t).get("phrases", {}) if t != "sitrep" else {}
    out.update(mine.get("en", {}))
    if lang != "en":
        out.update(allp.get(lang, {}))
        out.update(mine.get(lang, {}))
    return out


def missing(t):
    """-> [lang:key] sentences a language lacks for a type (the test names each one)."""
    en = phrases(t, "en")
    gap = []
    for lang in LANGS[1:]:
        have = {**_yaml("common.yaml")["phrases"].get(lang, {}), **spec(t).get("phrases", {}).get(lang, {})}
        gap += [f"{t}:{lang}:{k}" for k in en if k not in have]
    return gap


# ---- facts: the facts of the window, no model, no network required -----------------------------------------------
def _git(args, cwd=None):
    """-> what git printed, or None when it could not answer: never the same as "nothing"."""
    try:
        r = fkproc.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=20)  # waiter: a local read
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def merges(hours, cwd=None):
    """-> [{time, title, sha}] first-parent merges into main in the window, newest first (git only).
    None when git could not be read."""
    ref = next((r for r in ("origin/main", "main", "HEAD") if _git(["rev-parse", "--verify", "-q", r], cwd)), "HEAD")
    out = _git(["log", ref, "--first-parent", f"--since={int(hours * 3600)} seconds ago",
                f"--format=%h{_SEP}%cI{_SEP}%s{_SEP}%b\x1e"], cwd)
    if out is None:
        return None
    rows = []
    for rec in out.split("\x1e"):
        parts = rec.strip("\n").split(_SEP)
        if len(parts) < 4:
            continue
        sha, iso, subj, body = parts[0].strip(), parts[1], parts[2], parts[3]
        title = subj
        if subj.startswith("Merge pull request"):
            title = next((l.strip() for l in body.splitlines() if l.strip()), subj)
        rows.append({"time": iso[:16].replace("T", " "), "title": title, "sha": sha})
    return rows


def _clean(title, n=80):
    from ..sitrep import gather
    t = gather.short(title, n) or str(title or "")
    return t.rstrip(" .!?") or str(title or "")


def _sha(m, cwd):
    """The newest merge, or the commit this folder stands on."""
    return m[0]["sha"] if m else (_git(["rev-parse", "--short", "HEAD"], cwd) or "").strip() or "?"


USED = ("tasks", "prs", "sessions", "inbox", "defects")      # the sources `facts` below draws on: the others are not read


def facts(hours, f=None, cwd=None):
    """-> the facts every template draws on. `f` is gather.collect output (injected by tests)."""
    from ..sitrep import gather
    f = f if f is not None else gather.some(USED, hours=hours)
    ok = lambda k: f.get(k) if isinstance(f.get(k), (list, dict)) and "error" not in (f.get(k) or {}) else None  # noqa: E731
    jobs = []
    t = ok("tasks") or {}
    for status in ("done", "failed", "died", "blocked", "running"):
        for x in t.get(status, []):
            jobs.append({"status": status, "title": _clean(x.get("title")), "on": x.get("on") or "here",
                         "pr": x.get("pr") or "", "id": x.get("id", "")})
    known = merges(hours, cwd)
    m = known or []
    inbox = [{"title": _clean(re.sub(r"^\s*(decide|de decis)\s*:\s*", "", str(i.get("title")), flags=re.I))}
             for i in (ok("inbox") or [])]
    prs = [{"title": _clean(p.get("title"))} for p in (ok("prs") or [])]
    sess = [{"title": _clean(s.get("title"), 40), "age": s.get("age_min", 0)} for s in (ok("sessions") or [])]
    from ..sitrep import hidden
    running = [hidden.job_row(x) for x in t.get("running", [])]
    d = ok("defects")
    return {"running": running, "h": hours, "merges_unread": known is None, "merges": [{**x, "title": _clean(x["title"])} for x in m], "jobs": jobs, "inbox": inbox,
            "prs": prs, "sessions": sess, "defects": int(d.get("open", 0)) if isinstance(d, dict) else 0,
            "sha": _sha(known, cwd),
            "cwd": str(Path(cwd or os.getcwd()).resolve())}


# ---- since: from the last report of that type ------------------------------------------------------------------
def _stamp(t):
    from ..core import settings
    return Path(settings.state_root()) / "state" / "reports" / f"last-{t}.txt"


def hours_since(t, since=None, now=None):
    """-> hours back. since: '2h', '1d', '30m' or an ISO time; default the last report of this type, else 24."""
    now = now or time.time()
    if since:
        m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([mhd])\s*", str(since))
        if m:
            return max(0.1, float(m.group(1)) * {"m": 1 / 60, "h": 1, "d": 24}[m.group(2)])
        try:
            return max(0.1, (now - time.mktime(time.strptime(str(since)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S"))) / 3600)
        except ValueError:
            try:
                return max(0.1, (now - time.mktime(time.strptime(str(since)[:10], "%Y-%m-%d"))) / 3600)
            except ValueError:
                raise ValueError(f"--since '{since}': use 2h, 1d, 30m or 2026-12-16 08:00")
    try:
        return max(0.1, (now - float(_stamp(t).read_text().strip())) / 3600)
    except (OSError, ValueError):
        return 24.0


def mark(t, now=None):
    p = _stamp(t)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(str(now or time.time()), encoding="utf-8")
    except OSError:
        pass


# ---- the draft ---------------------------------------------------------------------------------------------------
def _hnum(h):
    return format(round(h, 1), "g")


def _say_key(V, key):
    """Merges that could not be read are said as that, never as none."""
    if V["merges_unread"] and key in ("n_merged", "merged_none"):
        return "merged_unread"
    return key


def draft(t, lang="en", hours=24.0, f=None, cwd=None):
    """-> the markdown draft of type t: facts filled, writer slots marked [WRITE]. Never starts a model."""
    if lang not in LANGS:
        raise ValueError(f"unknown language '{lang}'; one of {', '.join(LANGS)}")
    if t == "sitrep":
        from ..sitrep import gather
        ff = f if f is not None else gather.collect(hours=int(max(1, round(hours))), github=False)
        return "<!-- report: sitrep -->\n" + gather.build_text(ff, lang)
    sp = spec(t)
    ph = phrases(t, lang)
    V = facts(hours, f, cwd)
    V.update({"h": _hnum(hours), "nm": len(V["merges"]), "nj": len(V["jobs"]), "ni": len(V["inbox"]),
              "n": 0, "no_merges": not V["merges"], "no_inbox": not V["inbox"], "no_jobs": not V["jobs"], "no_running": not V["running"]})
    scalars = {"h": V["h"], "sha": V["sha"], "nm": V["nm"], "nj": V["nj"], "ni": V["ni"]}
    counts = {"n_merged": V["nm"], "n_jobs": V["nj"], "n_inbox": V["ni"], "defects": V["defects"]}
    marks = lambda key, s: WRITE + " " + s if key.startswith("w_") else s  # noqa: E731
    byk = {s["key"]: s for s in types()[t]["sections"]}
    out = [f"<!-- report: {t} -->", f"# {heading(t, types()[t]['title'], lang)}", ""]
    for sec in sp["sections"]:
        meta = byk[sec["key"]]
        out += [f"## {heading(t, meta['heading'], lang)}", ""]
        if sec.get("rows"):
            out += _rows(t, V, ph, lang)
            out.append("")
            continue
        lines = []
        for ln in sec["lines"]:
            if ln.get("when") and not V.get(ln["when"]):
                continue
            key = _say_key(V, ln["say"])
            if ln.get("each"):
                for it in V[ln["each"]][:ln.get("max", 5)]:
                    k = key.format(**it) if "{" in key else key
                    kw = {**scalars, **it}
                    if key == "task_line":
                        kw["station"] = ph["station_here"] if it.get("on") in ("", "here") else it["on"]
                        kw["text"] = ph["job_" + it["status"]].format(**kw)
                    lines.append(ph[k].format(**kw))
                continue
            kw = {**scalars, "n": counts.get(key, 0), "sha": V["sha"]}
            lines.append(marks(key, ph[key].format(**kw)))
        lines = lines or [ph["nothing"]]
        kind = meta["kind"]
        for i, l in enumerate(lines, 1):
            out.append(l if kind == "line" else f"{i}. {l}" if kind == "numbered" else f"- {l}")
        out.append("")
    return "\n".join(out)


def _rows(t, V, ph, lang):
    """The state type's item table: every merge is done with its commit; a job is done only with a pull request."""
    head = ["| # | Item | Status | Claimed | Paths | Evidence |", "|---|---|---|---|---|---|"]
    rows = []
    cwd = V["cwd"]
    for m in V["merges"][:5]:
        rows.append((m["title"], "done", ph["claim_merge"], cwd, m["sha"]))
    for j in V["jobs"][:5]:
        ev = j["pr"] or j["id"] or "none"
        st = "done" if j["status"] == "done" and j["pr"] else "not verified" if j["status"] == "done" else "not done"
        rows.append((j["title"], st, ph["claim_job"], cwd, ev))
    if not rows:
        rows.append((ph[_say_key(V, "merged_none")].rstrip("."), "not done", ph["nothing"].rstrip("."), cwd, "none"))
    return head + [f"| {i} | {a} | {b} | {c} | {d} | {e} |" for i, (a, b, c, d, e) in enumerate(rows, 1)]


def writer_slots(text):
    """-> [line] the lines still holding a [WRITE] marker."""
    return [l.strip() for l in text.splitlines() if WRITE in l]


def finish(t, lang="en", since=None, f=None, cwd=None, now=None, stamp=True):
    """-> {"type", "text", "check", "slots", "hours"}: the checked draft. Marks the time of this report."""
    hours = hours_since(t, since, now)
    text = draft(t, lang, hours, f, cwd)
    from ..sitrep import gather, hidden
    r = check(text, t, jobs=gather.running_jobs(f) if f is not None else hidden.running_jobs())
    if stamp:
        mark(t, now)
    return {"type": t, "text": text, "check": r, "slots": writer_slots(text), "hours": hours}
