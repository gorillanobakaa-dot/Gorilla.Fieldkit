# Version: 1.0.0 · updated 26-12-21
"""Read the sources, decide each stage's state, write the page. No model; the network only when `gh` is asked for.

A roadmap definition (roadmap.yaml in a project, or one entry of state/roadmaps.yaml `jobs:`):

    name: My project
    language: es            # en, es, it, pt or ro; leave it out for the reader's choice, else English
    out: ROADMAP.md
    stages:                 # plain words; `state` wins, else the first rule that matches
      - {id: A, title: "Login page", words: "people can sign in", done_when: {commit: "login"}}
      - {id: B, title: "Reports", doing_when: {pr_open: "report"}}
      - {id: C, title: "Ship it", state: todo}
    sources:                # all optional; a missing automatic source is one plain line
      git: true             # local log, always works offline
      github: auto          # or {keys: [G17.29]}: PR list, only with a remote and `gh`
      plan_rows: auto       # Fieldkit plan rows (docs/plan/rows), or {ids: [G17.29]}
      parity: {file: rust/x/parity.yaml, ref: origin/main, done_status: rust, kept_status: keep-python, waves: {1: "costs"}}
      jobs: [T-2026...]     # job ids: state/jobs/ID/state.json
      running: true         # the jobs that run on this computer right now, and the ones waiting for a place

Rules in done_when / doing_when (any one matching is enough): pr_merged KEY, pr_open KEY, commit KEY, row ID, file PATH.
A source named in the file (not "auto") that cannot be read puts ONE line at the top of the page:
"NOT REFRESHED since TIME: WHY". The page is never left looking fresh when it is not.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

WORDS = Path(__file__).with_name("words.yaml")
STAMP = re.compile(r"<!-- fk-roadmap ok=(\S+) -->")
STALE_MARK = "<!-- fk-roadmap stale -->"
GIT_LIMIT = 200                          # commits read: a 1,000-commit repo is never walked whole
EVERY_MIN = 15
AUTO = ("auto", True)


class SourceError(Exception):
    """A source the file asked for cannot be read: the page says so on its first line."""


def _yaml():
    import yaml
    return yaml


def words(lang):
    d = _yaml().safe_load(WORDS.read_text(encoding="utf-8"))
    return dict(d["en"], **d.get(lang, {}))


def language(cfg=None, env=None):
    from fieldkit.core import uilang
    return uilang.pick((cfg or {}).get("language"), env)


def _run(args, cwd, timeout=20):
    from fieldkit import proc as fkproc
    r = fkproc.run(args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout)
    if r.returncode:
        raise SourceError((r.stderr or r.stdout or f"exit {r.returncode}").strip().splitlines()[-1][:160])
    return r.stdout


# ---- sources: each returns (facts, "") or (None, why-key); a source asked for by name raises SourceError --------

def src_git(cfg, repo):
    if not (Path(repo) / ".git").exists():
        return None, "no_git"
    out = _run(["git", "log", f"-n{GIT_LIMIT}", "--format=%h\t%s\t%ct"], repo, 10)
    commits = [dict(zip(("sha", "subject", "time"), l.split("\t", 2))) for l in out.splitlines() if l.count("\t") >= 2]
    return {"commits": commits}, ""


def _prs_by_api(repo):
    """The same list through Fieldkit's cached read-only GitHub reader, for a computer where `gh` is not logged in."""
    url = _run(["git", "remote", "get-url", "origin"], repo, 10).strip()
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", url)
    if not m:
        raise SourceError("origin is not a GitHub address")
    from fieldkit.github import ghcore
    got = []
    for page in (1, 2):
        d, why = ghcore.reader().json("api", f"repos/{m.group(1)}/{m.group(2)}/pulls?state=all&per_page=100&page={page}")
        if d is None:
            raise SourceError(why[:140])
        got += d
        if len(d) < 100:
            break
    return [{"number": p["number"], "title": p["title"], "headRefName": p["head"]["ref"], "url": p["html_url"],
             "state": "MERGED" if p.get("merged_at") else p["state"].upper()} for p in got]


def src_github(cfg, repo):
    try:
        if "origin" not in _run(["git", "remote"], repo, 10).split():
            return None, "no_gh"
    except (SourceError, OSError, subprocess.TimeoutExpired):
        return None, "no_gh"
    try:
        prs = json.loads(_run(["gh", "pr", "list", "--state", "all", "--limit", "200", "--json",
                               "number,title,state,headRefName,url"], repo, 25) or "[]")
    except (SourceError, OSError, subprocess.TimeoutExpired, ValueError):
        try:
            prs = _prs_by_api(repo)
        except Exception:
            return None, "no_gh"
    keys = [k.lower() for k in (cfg or {}).get("keys") or []]
    if keys:
        prs = [p for p in prs if any(k in (p["title"] + " " + p["headRefName"]).lower() for k in keys)]
    return {"prs": sorted(prs, key=lambda p: -p["number"])}, ""


def src_plan_rows(cfg, repo):
    try:
        from fieldkit import planrows
        rows = planrows.load(repo, private=False)
    except Exception:
        rows = {}
    ids = (cfg or {}).get("ids") or []
    if ids:
        rows = {k: v for k, v in rows.items() if k in ids}
    if not rows:
        return None, "no_rows"
    return {"rows": {k: v["state"] for k, v in rows.items()}}, ""


def src_parity(cfg, repo):
    f, ref = cfg.get("file"), cfg.get("ref")
    try:
        text = _run(["git", "show", f"{ref}:{f}"], repo, 15) if ref else (Path(repo) / f).read_text(encoding="utf-8")
        d = _yaml().safe_load(text) or {}
    except (SourceError, OSError, subprocess.TimeoutExpired) as e:
        raise SourceError(f"{f}: {e}")
    per, done, kept, stay = {}, cfg.get("done_status", "done"), cfg.get("kept_status"), 0
    for c in (d.get("commands") or {}).values():
        for e in c.get("entries", []):
            if kept and e.get("status") == kept:         # decided to stay, with its reason: not work that is left
                stay += 1
                continue
            row = per.setdefault(e.get("wave", c.get("wave")), [0, 0])
            row[1] += 1
            row[0] += e.get("status") == done
    return {"parity": per, "parity_kept": stay}, ""


def src_jobs(cfg, repo):
    from fieldkit.core import settings
    base = settings.state_root() / "state" / "jobs"
    got = {}
    for j in cfg or []:
        try:
            got[j] = str(json.loads((base / j / "state.json").read_text(encoding="utf-8")).get("status") or "?")
        except (OSError, ValueError) as e:
            raise SourceError(f"{j}: {e}")
    return {"jobs": got}, ""


def src_running(cfg, repo):
    """What works right now: the live jobs of the ledger (their own process is there, never the word `started` alone)
    and the ones waiting for a place. Reads only."""
    from fieldkit.lifecycle import tasks, waiting
    now, book = time.time(), tasks.ledger()
    live = [t for t in book.values() if t.get("status") == "started" and tasks.is_live(t, now, None)]
    live = [{"what": _job_title(t), "since": str(t.get("at") or "")[:16]} for t in sorted(live, key=lambda t: str(t.get("at")))]
    return {"running": live, "waiting": [{"what": _job_title(t)} for t in waiting.items()]}, ""


def _job_title(t):
    return re.sub(r"^\[[\w-]+\]\s*", "", str(t.get("title") or t.get("brief_name") or t.get("id") or "?"))[:110]


SOURCES = (("git", src_git), ("github", src_github), ("plan_rows", src_plan_rows), ("parity", src_parity),
           ("jobs", src_jobs), ("running", src_running))


def gather(cfg, repo):
    """-> (facts, notes, warns). notes: plain 'not used' lines; warns: sources named in the file that failed."""
    src = cfg.get("sources") or {"git": True, "github": "auto", "plan_rows": "auto"}
    facts, notes, warns = {}, [], []
    for name, fn in SOURCES:
        c = src.get(name)
        if not c:
            continue
        named = c not in AUTO and name != "git"
        try:
            got, why = fn(c if isinstance(c, (dict, list)) else None, repo)
        except (SourceError, OSError, subprocess.TimeoutExpired, ValueError) as e:
            (warns if named or name == "git" else notes).append((name, str(e)[:160]))
            continue
        if got is None:
            notes.append((name, why))
        else:
            facts.update(got)
    return facts, notes, warns


# ---- stages ----------------------------------------------------------------------------------------------------

def _has(text, key):
    return str(key).lower() in text.lower()


def _match(rule, facts, repo):
    prs, commits, rows = facts.get("prs", []), facts.get("commits", []), facts.get("rows", {})
    for kind, key in (rule or {}).items():
        if kind == "pr_merged" and any(p["state"] == "MERGED" and _has(p["title"] + p["headRefName"], key) for p in prs):
            return True
        if kind == "pr_open" and any(p["state"] == "OPEN" and _has(p["title"] + p["headRefName"], key) for p in prs):
            return True
        if kind == "commit" and any(_has(c["subject"], key) for c in commits):
            return True
        if kind == "row" and str(rows.get(key, "")).upper().startswith("DONE"):
            return True
        if kind == "file" and (Path(repo) / str(key)).exists():
            return True
    return False


def stage_state(stage, facts, repo):
    s = str(stage.get("state") or "").lower()
    if s in ("done", "doing", "todo"):
        return s
    if _match(stage.get("done_when"), facts, repo):
        return "done"
    if _match(stage.get("doing_when"), facts, repo):
        return "doing"
    return "todo"


def model(cfg, repo):
    facts, notes, warns = gather(cfg, repo)
    stages = [dict(s, _state=stage_state(s, facts, repo)) for s in cfg.get("stages") or []]
    return {"cfg": cfg, "facts": facts, "notes": notes, "warns": warns, "stages": stages}


# ---- render ----------------------------------------------------------------------------------------------------

def _bar(done, total):
    n = int(20 * done / total) if total else 0
    return "[" + "#" * n + "." * (20 - n) + f"] {done}/{total}"


def render(m, lang, now=None, since=None, text=False):
    """The page as lines: Markdown, or plain text for the terminal (text=True)."""
    cfg, f, w = m["cfg"], m["facts"], words(lang)
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(now or time.time()))
    done = sum(s["_state"] == "done" for s in m["stages"])
    h1, h2 = ("", "") if text else ("# ", "## ")
    out = []
    if m["warns"]:
        why = "; ".join(w["missing"].format(src=n, why=x) for n, x in m["warns"])
        out += [w["stale"].format(since=since or w["never"], why=why) + ("" if text else " " + STALE_MARK), ""]
    out += [h1 + w["title"].format(name=cfg.get("name") or "project"), "", w["updated"].format(when=when), "",
            h2 + w["here"], ""]
    if m["stages"]:
        out += [f"{w['progress']}: {_bar(done, len(m['stages']))}", ""]
    if f.get("parity"):
        d, t = sum(v[0] for v in f["parity"].values()), sum(v[1] for v in f["parity"].values())
        out += [f"{w['parity']}: {_bar(d, t)}", ""]
        names = (cfg.get("sources") or {}).get("parity", {}).get("waves") or {}
        for k in sorted((k for k in f["parity"] if k is not None), key=str):
            v, nm = f["parity"][k], names.get(k, names.get(str(k), ""))
            out.append(f"  {k}  {nm}  {v[0]} / {v[1]}" if text else f"- {k}. {nm}: {v[0]} / {v[1]}")
        if f.get("parity_kept"):
            out.append(("  " if text else "- ") + w["parity_kept"].format(n=f["parity_kept"]))
        out.append("")
    if "running" in f:
        pre = "  " if text else "- "
        out += [h2 + w["running"].format(n=len(f["running"])), ""]
        out += [pre + w["running_since"].format(what=j["what"], since=j["since"]) for j in f["running"]] or [pre + w["none_yet"]]
        out += [pre + w["waits"].format(what=j["what"]) for j in f.get("waiting") or []] + [""]
    out += [h2 + w["stages"], ""]
    if not m["stages"]:
        out += [w["empty_hint"], ""]
    elif not text:
        out += [f"| {w['stage']} | {w['state']} |", "|---|---|"]
    for s in m["stages"]:
        label = f"{s.get('id', '')}. {s.get('title', '')}".strip(". ") + (f" ({s['words']})" if s.get("words") else "")
        out.append(f"  {w[s['_state']]:<12} {label}" if text else f"| {label} | {w[s['_state']]} |")
    out.append("")
    if f.get("prs"):
        out += [h2 + w["prs"], ""] + ([] if text else [f"| {w['pr']} | {w['state']} | {w['what']} |", "|---|---|---|"])
        for p in f["prs"][:25]:
            out.append(f"  #{p['number']} {p['state']:<7} {p['title'][:80]}" if text
                       else f"| [{p['number']}]({p['url']}) | {w.get('pr_' + p['state'].lower(), p['state'].lower())} | {p['title'][:90]} |")
        out.append("")
    if f.get("rows"):
        out += [h2 + w["rows"], ""] + [f"  {k}: {v}" if text else f"- {k}: {v}" for k, v in list(f["rows"].items())[:25]] + [""]
    if f.get("jobs"):
        out += [h2 + w["jobs"], ""] + [f"  {k}: {v}" if text else f"- {k}: {v}" for k, v in f["jobs"].items()] + [""]
    if f.get("commits") and not f.get("prs"):
        out += [h2 + w["commits"], ""] + [f"  {c['sha']} {c['subject'][:80]}" if text else f"- `{c['sha']}` {c['subject'][:90]}"
                                          for c in f["commits"][:10]] + [""]
    left = [s for s in m["stages"] if s["_state"] != "done"]
    out += [h2 + w["next"], ""]
    out += [f"{i}. {s.get('title', s.get('id', ''))}" for i, s in enumerate(left, 1)] or [w["nothing_left"]]
    out.append("")
    out += [f"({w['unused'].format(src=n, why=w.get(x, x))})" for n, x in m["notes"]]
    return out


# ---- write, refresh --------------------------------------------------------------------------------------------

def last_ok(out_path):
    try:
        m = STAMP.search(Path(out_path).read_text(encoding="utf-8"))
    except OSError:
        return None
    return m.group(1) if m else None


def build_page(cfg, repo, out_path, now=None):
    """-> the page text. Never raises: a failure is ONE line on top of the last good page, never a quiet stale page."""
    lang, now = language(cfg), now or time.time()
    since = last_ok(out_path)
    try:
        m = model(cfg, repo)
        body = "\n".join(render(m, lang, now, since)) + "\n"
        stamp = since if m["warns"] else time.strftime("%Y-%m-%d_%H:%M", time.localtime(now))
        return body + (f"<!-- fk-roadmap ok={stamp} -->\n" if stamp else "")
    except Exception as e:
        try:
            old = Path(out_path).read_text(encoding="utf-8")
        except OSError:
            old = ""
        keep = [l for l in old.splitlines() if STALE_MARK not in l]
        while keep and not keep[0].strip():
            keep.pop(0)
        line = words(lang)["stale"].format(since=since or words(lang)["never"], why=f"{type(e).__name__}: {e}"[:160])
        return line + " " + STALE_MARK + "\n\n" + "\n".join(keep) + "\n"


def _in_place(p, data):
    """Write over a page a reader holds open. Windows lets nobody make such a file shorter (measured 2026-12-22 with
    BigText: replace and truncate are both refused), so a shorter page is filled up with empty lines."""
    with open(p, "r+b") as f:
        f.write(data.ljust(p.stat().st_size, b"\n"))


def write(cfg, repo, out_path, now=None):
    text = build_page(cfg, repo, out_path, now)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    try:
        os.replace(tmp, p)
    except PermissionError:          # Windows: somebody has the page open in a reader
        _in_place(p, text.encode("utf-8"))
        tmp.unlink()
    return text


def due(out_path, now=None, every_min=EVERY_MIN):
    try:
        return (now or time.time()) - Path(out_path).stat().st_mtime >= every_min * 60
    except OSError:
        return True
