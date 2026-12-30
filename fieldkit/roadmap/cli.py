# Version: 1.0.0 · updated 26-12-21
"""fieldkit roadmap: where a job or a project stands, on one page, written by a program (G17.34).

    fieldkit roadmap [FOLDER]                     the page of the project in this folder (a screen; plain text in a pipe)
    fieldkit roadmap --write                      save it as ROADMAP.md (or the `out:` of roadmap.yaml)
    fieldkit roadmap init [FOLDER] [--force]      make roadmap.yaml from what exists: plan rows, a README checklist, or 3 empty stages
    fieldkit roadmap write --job NAME [--out FILE]  one job of state/roadmaps.yaml (the keeper refreshes each every 15 min)
    fieldkit roadmap tick [--force]               refresh every job that is due (what the keeper runs)
    fieldkit roadmap language [CODE]              choose the language again: en, es, it, pt or ro
    fieldkit roadmap list                         the jobs and their pages, how old each is, and hand-typed states the plan contradicts
    fieldkit roadmap rows [--write]               plan rows that call a pull request or job unfinished when it is over (never edits a row)
Every command takes --json. No model, no network except `gh` when the file asks for GitHub.
"""
import json
import re
import sys
import time
from pathlib import Path

from . import core

FILE = "roadmap.yaml"


def state_file():
    from fieldkit.core import settings
    return settings.state_root() / "state" / "roadmaps.yaml"


def load_jobs():
    p = state_file()
    if not p.exists():
        return {}
    return (core.load_yaml(p.read_text(encoding="utf-8")) or {}).get("jobs") or {}


def job_out(name, job):
    return Path(job.get("out") or f"{name}.ROADMAP.md")


def job_repo(job):
    from fieldkit.core import settings
    return Path(job.get("repo") or settings.state_root())


# ---- init ------------------------------------------------------------------------------------------------------

def _plain_line(k, row):
    """The row's plain line, never the bare number."""
    line = row.get("plan") or ""
    if not line or "/" in line or line.endswith(".md"):
        line = (row.get("text") or "").strip().split("\n")[0]
    return (line or k)[:80]


def _plan_stages(folder):
    """The master plan's rows as stages (G19.152): each with its plain line; a dropped or parked row is no stage."""
    from fieldkit import masterplan
    rows = {k: r for k, r in masterplan.entries(folder).items() if masterplan.kind(r["state"]) not in ("dropped", "parked")}
    done = {k: masterplan.kind(r["state"]) == "done" for k, r in rows.items()}
    stages = []
    for k in sorted(rows, key=lambda k: (done[k], k))[:12]:
        stages.append({"id": k, "title": _plain_line(k, rows[k]), "state": "done" if done[k] else "todo"})
    return stages


def guess_stages(folder):
    """-> (stages, where they came from). Asks nothing: plan rows, else a README checklist, else three empty stages."""
    folder = Path(folder)
    stages = _plan_stages(folder)
    if stages:
        return stages, "plan rows"
    for name in ("README.md", "README.txt", "README", "TODO.md", "TODO"):
        try:
            text = (folder / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        stages = []
        for line in text.splitlines():
            m = re.match(r"\s*[-*]\s*\[( |x|X)\]\s*(.+)", line)
            if m:
                stages.append({"title": m.group(2).strip()[:80], "state": "todo" if m.group(1) == " " else "done"})
            elif line.lstrip().startswith("#"):
                continue                                # a heading ("## TODO") names a list, it is not a step
            elif re.search(r"\bTODO\b", line):
                stages.append({"title": re.sub(r"^[\s#*\-]*(TODO:?)?\s*", "", line).strip()[:80] or "TODO", "state": "todo"})
        if stages:
            return stages[:12], name
    return [{"title": t, "state": "todo"} for t in ("First step", "Second step", "Done")], "empty"


def init(folder=".", force=False):
    folder = Path(folder).resolve()
    target = folder / FILE
    if target.exists() and not force:
        return {"ok": True, "path": str(target), "made": False, "line": f"{target} already exists (--force replaces it)"}
    stages, where = guess_stages(folder)
    cfg = {"name": folder.name, "out": "ROADMAP.md", "stages": stages,
           "sources": {"git": True, "github": "auto", "plan_rows": "auto"}}
    head = ("# Where this project stands. Edit by hand: give each stage a plain title and a state (done, doing, todo),\n"
            "# or a rule: done_when: {commit: WORD} / {pr_merged: WORD} / {row: ID} / {file: PATH}. Then: fk roadmap\n")
    target.write_text(head + core.yaml_module().safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n")
    return {"ok": True, "path": str(target), "made": True, "from": where,
            "line": f"made {target} from {where}: {len(stages)} stage(s)"}


def project_cfg(folder):
    """The roadmap.yaml of a folder, or the one `init` would make (never written)."""
    folder = Path(folder).resolve()
    p = folder / FILE
    if p.exists():
        return core.load_yaml(p.read_text(encoding="utf-8")) or {}
    stages, _ = guess_stages(folder)
    return {"name": folder.name, "out": "ROADMAP.md", "stages": stages}


# ---- commands --------------------------------------------------------------------------------------------------

def _refresh_plan_copy(job):
    """G19.504: write the master plan copy named by the job's `plan_copy` key. -> {plan_copy} or {plan_copy_error}.
    A failure is said in the result, never raised: the roadmap page itself is already written."""
    from fieldkit import masterplan
    try:
        path, _note = masterplan.write_copy(job_repo(job), job["plan_copy"])
        return {"plan_copy": str(path)} if path else {"plan_copy_error": "no copy path"}
    except OSError as e:
        return {"plan_copy_error": str(e)}


def tick(force=False, now=None, jobs=None):
    """Refresh each job that is due (every 15 min at most). Reads only. -> list of {job, out, refreshed, stale}."""
    res = []
    for name, job in sorted((load_jobs() if jobs is None else jobs).items()):
        out = job_out(name, job)
        if force or core.due(out, now, int(job.get("every_min") or core.EVERY_MIN)):
            try:
                text = core.write(job, job_repo(job), out, now, leave=jobs is None)
            except OSError as e:                      # one page that cannot be written never stops the other pages
                res.append({"job": name, "out": str(out), "refreshed": True, "stale": True, "error": str(e)})
                continue
            row = {"job": name, "out": str(out), "refreshed": True, "stale": core.STALE_MARK in text}
            if job.get("plan_copy"):                  # G19.504: the master plan copy beside the page, in the same pass
                row.update(_refresh_plan_copy(job))
            res.append(row)
        else:
            res.append({"job": name, "out": str(out), "refreshed": False, "stale": False})
    return res


def rows_check(repo=".", write=False):
    """-> {ok, rows: [{id, state, true}]}: the false rows of origin/main. With write, also the file the keeper's verify jobs read."""
    repo = Path(repo).resolve()
    rows, where = core.rows_at(repo)
    c = core.check_rows(rows, repo)
    got = c["rows"]
    if write:
        core.leave_false_rows({"false_rows": got, "unread": {"rows": c["unread_rows"]}}, where)
    return {"ok": True, "from": where, "rows": got, "unread_prs": c["unread_prs"], "unread_jobs": c["unread_jobs"],
            "unread_rows": c["unread_rows"]}


def first_time(cfg, as_json=False):
    """Ask a person for the language, once. A pipe, a job or a model is never asked: it gets English."""
    from fieldkit import review
    from fieldkit.core import uilang
    if not as_json and not uilang.chosen(cfg.get("language")) and review.can_ask():
        uilang.ask()


def language(code, emit):
    from fieldkit import review
    from fieldkit.core import uilang
    if code and not uilang.short(code):
        return emit({"ok": False, "error": f"no language {code}"},
                    f"Nothing was changed. {code} is not one of: {', '.join(uilang.LANGUAGES)}.\nNEXT: fk roadmap language en")
    if code:
        uilang.save(code)
    elif review.can_ask():
        uilang.ask()
    now = uilang.pick()
    return emit({"ok": True, "language": now, "languages": list(uilang.LANGUAGES)},
                f"Language: {uilang.NAMES[now]}. To change it: fk roadmap language CODE ({', '.join(uilang.LANGUAGES)})")


def newest_job_page(folder, jobs=None):
    """G19.504: a folder with no project of its own (no roadmap.yaml, no plan rows, no checklist) has no page worth
    showing: `fk roadmap` typed in the home folder printed three empty stages while the real page lay on the Desktop.
    -> (job name, its file, the lines the keeper last wrote there) of the newest job that has a page, else None."""
    folder = Path(folder).resolve()
    if (folder / FILE).exists() or guess_stages(folder)[1] != "empty":
        return None
    jobs = load_jobs() if jobs is None else jobs
    for name in reversed(list(jobs)):
        out = job_out(name, jobs[name])
        try:
            return name, out, out.read_text(encoding="utf-8", errors="replace").splitlines(), core.language(jobs[name])
        except OSError:
            continue                                    # a job whose page was never written: the next newest
    return None


def show_job_page(page, as_json=False):
    name, out, lines, lang = page
    w = core.words(lang)
    lines = [w["job_page"].format(name=name), w["job_file"].format(file=out), w["job_list"], ""] + lines
    if as_json:
        print(json.dumps({"name": name, "job": name, "out": str(out), "lines": lines}, ensure_ascii=False))
    elif sys.stdout.isatty():
        from fieldkit.ui import layout
        layout.show(f"roadmap: {name}", lines, "fk roadmap list: every roadmap and its file")
    else:
        print("\n".join(lines))
    return 0


def folder_typed(rest):
    """Did the person name a folder? Then that folder is shown as it is, also when it holds nothing."""
    return any(not a.startswith("-") for a in rest)


def checkout_of(folder):
    """G19.506 step 3: the Fieldkit checkout (rules_root) when `folder` is no project and the checkout has plan rows, so the
    status commands answer the same from the home folder as from the checkout. Else None."""
    from fieldkit.core.rulesroot import rules_root
    folder = Path(folder).resolve()
    if guess_stages(folder)[1] != "empty" or (folder / FILE).is_file():
        return None
    root = rules_root(Path(__file__).resolve().parents[2])
    if root.resolve() == folder or not (root / "docs" / "plan").is_dir():
        return None
    return root


def view(folder, as_json=False, typed=True):
    root = None if typed else checkout_of(folder)
    folder = root or folder
    page = None if typed or root else newest_job_page(folder)   # only when no folder was typed: a typed folder is shown as it is
    if page:
        return show_job_page(page, as_json)
    cfg = project_cfg(folder)
    first_time(cfg, as_json)
    m = core.model(cfg, Path(folder).resolve())
    lines = core.render(m, core.language(cfg), text=True)
    if as_json:
        print(json.dumps({"name": cfg.get("name"), "stages": [{"title": s.get("title"), "state": s["_state"]} for s in m["stages"]],
                          "warns": m["warns"], "notes": m["notes"], "lines": lines}, ensure_ascii=False))
        return 0
    if sys.stdout.isatty():
        from fieldkit.ui import layout
        layout.show(f"roadmap: {cfg.get('name', '')}", lines, "fk roadmap --write saves ROADMAP.md · fk roadmap init makes roadmap.yaml")
    else:
        print("\n".join(lines))
    return 0


def main(args):
    args = list(args)
    js = "--json" in args
    args = [a for a in args if a != "--json"]
    if args[:1] in (["-h"], ["--help"], ["help"]):
        print(__doc__.strip())
        return 0
    verb = args[0] if args and args[0] in ("init", "write", "tick", "list", "language", "rows") else None
    rest = args[1:] if verb else args
    force = "--force" in rest
    rest = [a for a in rest if a != "--force"]

    def opt(name):
        if name in rest:
            i = rest.index(name)
            v = rest[i + 1] if i + 1 < len(rest) else ""
            del rest[i:i + 2]
            return v
        return None

    def emit(d, line):
        print(json.dumps(d, ensure_ascii=False) if js else line)
        return 0 if d.get("ok", True) else 1

    if verb == "language":
        return language(rest[0] if rest else "", emit)
    if verb == "init":
        r = init(rest[0] if rest else ".", force)
        return emit(r, r["line"] + "\nNEXT: fk roadmap")
    if verb == "tick":
        r = tick(force)
        return emit({"ok": True, "jobs": r}, "\n".join(f"{x['job']}: {'refreshed' if x['refreshed'] else 'fresh'}"
                                                         f"{' (NOT REFRESHED line on top)' if x['stale'] else ''}" for x in r)
                    or f"no jobs in {state_file()}")
    if verb == "rows":
        r = rows_check(rest[0] if rest and not rest[0].startswith("-") else ".", "--write" in rest)
        lines = [f"{x['id']}: {x['state'][:70]}  ->  {x['true']}" for x in r["rows"]]
        bad = len(r["unread_prs"]) + len(r["unread_jobs"])
        tail = [f"{bad} could not be checked (PR {r['unread_prs']}, job {r['unread_jobs']}): this count may be too low"] if bad else []
        return emit(r, "\n".join(lines + [f"{len(lines)} row(s) out of date (read at {r['from']}); none edited"] + tail) +
                    "\nNEXT: bring each row up to date with its proof; DONE only when the whole row is proven")
    if verb == "list":
        jobs, res = load_jobs(), {}
        for k, v in jobs.items():
            line = core.age_line(job_out(k, v), None, int(v.get("every_min") or core.EVERY_MIN), core.language(v))
            clash, unread = [], {}
            try:
                mm = core.model(v, job_repo(v))
                clash, unread = mm.get("clash") or [], mm.get("unread") or {}
            except Exception as e:
                unread = {"error": f"{type(e).__name__}: {e}"[:120]}
            res[k] = {"out": str(job_out(k, v)), "old": line, "clash": clash, "unread": unread}
        text = []
        for k, d in res.items():
            text += [f"{k}  {d['out']}"] + ([f"  {d['old']}"] if d["old"] else [])
            u = d["unread"]
            if u.get("error"):
                text.append(f"  COULD NOT CHECK: {u['error']}")
            elif any(u.get(x) for x in ("prs", "jobs", "stages")):
                text.append(f"  COULD NOT CHECK: PR {u.get('prs', [])}, job {u.get('jobs', [])}; stage(s) shown unconfirmed: {u.get('stages', [])}")
            text += [f"  WARNING: stage {c['stage']} typed {c['typed']}, the plan or GitHub says {c['true']}" for c in d["clash"]]
        return emit({"ok": True, "jobs": res}, "\n".join(text) or f"no jobs in {state_file()}")
    if verb == "write":
        name, out, cfgfile = opt("--job"), opt("--out"), opt("--config")
        if cfgfile:
            job = core.load_yaml(Path(cfgfile).read_text(encoding="utf-8")) or {}
            name = name or job.get("name") or "roadmap"
            repo = Path(job.get("repo") or Path(cfgfile).resolve().parent)
        else:
            jobs = load_jobs()
            if name not in jobs:
                return emit({"ok": False, "error": f"no job {name}"},
                            f"no job {name!r} in {state_file()}; known: {', '.join(jobs) or 'none'}")
            job, repo = jobs[name], job_repo(jobs[name])
        target = Path(out) if out else job_out(name, job)
        text = core.write(job, repo, target, leave=not cfgfile)
        return emit({"ok": True, "out": str(target), "stale": core.STALE_MARK in text}, f"written {target}")
    folder = next((a for a in rest if not a.startswith("-")), ".")
    if "--write" in rest:
        cfg = project_cfg(folder)
        first_time(cfg, js)
        target = Path(folder).resolve() / (cfg.get("out") or "ROADMAP.md")
        text = core.write(cfg, Path(folder).resolve(), target)
        return emit({"ok": True, "out": str(target), "stale": core.STALE_MARK in text}, f"written {target}")
    return view(folder, js, typed=folder_typed(rest))
