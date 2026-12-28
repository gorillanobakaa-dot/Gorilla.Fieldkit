"""fieldkit cookbook: the deterministic project load (P41a; design docs/COOKBOOK-VISION.md).

    cookbook load ID | --cwd PATH [--budget N] [--json]   a bounded brief: what the project is, where its cookbook and
                                                           recipes are, the current state, the next command. An unknown
                                                           cwd prints "no project", exit 0, loads nothing.
    cookbook home NAME                                     which project a tool, recipe, skill, document or project
                                                           belongs to, and everything that project owns (fk home)
    cookbook list                                          every registered project
    cookbook show ID                                       the project record
    cookbook check                                         validate every projects/*/project.yaml and cookbook.yaml (CI):
                                                           also that each published repo has PHILOSOPHY.md at its root;
                                                           exit 3 on a problem
    cookbook next ID PROCEDURE [--set K=V ...] [--json]    the ONE step to do now: what it does, its command, its check
    cookbook done ID PROCEDURE [--step S] [--set K=V ...] [--cwd DIR] [--json]
                                                           run that step's check; exit 0 records it and prints the next
                                                           step, a failing check stops the procedure (exit 3, no next)
    cookbook reset ID PROCEDURE                            start the procedure again from its first step
    cookbook text ID                                       the cookbook in words for people, generated from the YAML
    cookbook audit [ID]                                    flag a step whose check never touches what the step makes (same
                                                           check twice, main's CI only, its own run command, a PR number
                                                           that passes once merged); exit 3 on any
    cookbook proof workflow NAME (--pr N | --tag vX)       the workflow's newest run for that commit must have succeeded
    cookbook proof assets VERSION [--dir D] [--policy F]   every installer of the policy exists once with its checksum
    cookbook new ID --name N --purpose P --github OWNER/REPO --recipe R [--platforms linux,windows] [--platforms-why W]
                                                           write the skeleton of a new project: its record and its cookbook
    cookbook add ID PROCEDURE --step S --does D --run R --check C --enforced-by KIND:NAME --evidence URL [--after S]
                                                           the one way to add a step (with --title: a new procedure);
                                                           refused unless sound, new, proven and free of personal data
    cookbook update ID PROCEDURE --evidence URL [--step S --run R ...]
                                                           change a step, or only record that it was seen working today
    cookbook deprecate ID PROCEDURE --why W [--use OTHER]  readable, but `next` refuses it from now on
    cookbook stale [ID] [--days 90]                        the procedures nobody has proved lately; exit 3 on any

Registry only: no file search, no filesystem walk (projects/<id>/project.yaml, see projects/README.md). The one
cookbook form (procedures of steps): fieldkit/cookbook/schema.py."""
import argparse
import json
import subprocess
from fieldkit import proc as fkproc
import sys

from . import registry, schema, steps

TOKEN_CHARS = 4  # a token is about 4 characters


def _emerge_line(recipe):
    try:
        r = fkproc.run([sys.executable, "-m", "fieldkit", "emerge", "status", recipe], capture_output=True,
                           text=True, timeout=20)
        d, _ = json.JSONDecoder().raw_decode(r.stdout)   # the JSON, then a NEXT: line
    except (OSError, ValueError, subprocess.SubprocessError):
        return f"{recipe}: no status here"
    st = d.get("stages") or []
    bad = [s.get("id") for s in st if s.get("status") not in ("pass", "skip", "skipped", "cached")]
    return (f"{recipe}: {'ok' if d.get('ok') else 'NOT ok'} ({d.get('mode')}, {d.get('started')}, {len(st)} stages"
            + (f", not passed: {', '.join(bad[:4])}" if bad else "") + ")")


def _plan_rows(proj):
    """The open rows of the ONE master plan (`fk master`) that name this project."""
    from .. import masterplan, planrows
    words = [w.lower() for w in proj.get("plan_words") or []]
    rows = masterplan.entries(registry.ROOT)
    return [f"{i}: {' '.join(rows[i]['text'].split())[:110]}" for i in sorted(rows, key=planrows.natural)
            if not rows[i]["private"] and planrows.kind(rows[i]["state"]) == "open"
            and any(w in f"{i} {rows[i]['text']}".lower() for w in words)]


def build(proj, with_state=True):
    p = {"id": proj["id"], "name": proj["name"], "purpose": proj["purpose"],
         "platforms": proj.get("platforms"),
         "cookbook": [f"{c['path']} ({c['repo']}): {c.get('what', '')}" for c in proj.get("cookbook") or []],
         "recipes": proj.get("recipes"),
         "entry": [f"{e['cmd']} - {e.get('what', '')}" for e in proj.get("entry") or []],
         "tests": [f"{t['cmd']}  [{', '.join(t['paths'])}]" for t in proj.get("tests") or []]}
    if proj.get("release"):
        p["release"] = proj["release"]
    dec = proj.get("decisions")
    if dec:
        base = registry.repo_path(proj, dec["repo"])
        p["decisions"] = f"{dec['path']} in repo {dec['repo']}" + (f" ({base})" if base else "")
    p["state"] = ([_emerge_line(r) for r in proj.get("recipes") or []] if with_state else [])
    p["plan"] = _plan_rows(proj) if with_state else []
    p["next"] = (proj.get("entry") or [{}])[0].get("cmd")
    return p


def render(p, budget):
    L = [f"PROJECT {p['id']}: {p['name']} - {p['purpose']}",
         "Platforms: " + ", ".join(p["platforms"] or []),
         "Cookbook (read these, search nothing):"] + [f"  {x}" for x in p["cookbook"]]
    L += ["Recipes: " + ", ".join(p["recipes"] or []), "Entry commands:"] + [f"  {x}" for x in p["entry"]]
    if release := p.get("release"):
        L.append("Release targets: " + ", ".join(release.get("targets", {})))
        L.append("Publish: fieldkit ship gh-release TAG -- --candidate FILE")
    if p.get("decisions"):
        L.append("Owner decisions (settled, do not re-argue): " + p["decisions"])
    L += ["Tests: " + "; ".join(p["tests"])]
    if p["state"]:
        L += ["State:"] + [f"  {x}" for x in p["state"]]
    if p["plan"]:
        L += ["Open plan rows:"] + [f"  {x}" for x in p["plan"][:6]]
    L.append(f"NEXT: {p['next']}")
    text = "\n".join(L)
    cap = budget * TOKEN_CHARS
    if len(text) > cap:  # keep the head and the NEXT line, cut the middle
        tail = L[-1]
        text = text[: cap - len(tail) - 40].rstrip() + "\n  ... (cut to the token budget; `fieldkit cookbook show " + p["id"] + "`)\n" + tail
    return text


TWO_TRACKS_LINE = "\nDocuments: two tracks, one for everyone and one for developers: fieldkit cookbook next {id} document-two-tracks"


def hook(stdin_text):
    """SessionStart hook, Python only (no sh, no jq: the same on Linux and Windows). Prints nothing for an unknown cwd.
    In a Firefox project it appends the migration brief (what the old hook gave)."""
    try:
        cwd = (json.loads(stdin_text or "{}") or {}).get("cwd")
    except ValueError:
        cwd = None
    proj = registry.by_cwd(cwd) if cwd else None
    vision = ""
    try:                      # G12.6: a project with an empty vision.yaml starts with the short interview (or a draft)
        from ..project import starter
        vision = starter.hook_line(cwd) if cwd else ""
    except Exception as e:  # noqa: BLE001 - a hook never fails a session
        print(f"fieldkit: project vision line skipped: {type(e).__name__}: {e}", file=sys.stderr)   # G19.318 W173
    if not proj:
        if vision:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": vision}}))
        return 0
    text = render(build(proj), 2000)
    text += TWO_TRACKS_LINE.format(id=proj["id"])
    if vision:
        text += "\n" + vision
    if proj["id"] == "firefox":
        try:
            r = fkproc.run([sys.executable, "-m", "fieldkit", "build-harness", "migrate", "brief"],
                               capture_output=True, text=True, timeout=25)
            if r.stdout.strip():
                text += "\nFirefox migration state:\n" + r.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext":
          "Project brief (fieldkit cookbook load --cwd; the registry, so no file search is needed):\n" + text}}))
    return 0


def _audit(a):
    from . import audit
    ids = [a.id] if a.id else [d.get("id") for d in registry.load_all()]
    docs = {i: steps.load(i) for i in ids}
    rows = audit.audit_all(docs)
    enf = audit.audit()
    if a.json:
        print(json.dumps({"ok": not rows and not enf["problems"], "hollow": rows, "enforcement": enf}, indent=1))
    else:
        rc = audit.main()
        for r in rows:
            print(f"HOLLOW {r['project']} {r['procedure']} {r['step']} [{r['kind']}]: {r['why']}")
        print("no hollow check" if not rows else f"{len(rows)} hollow check(s): write a check that reads what the step made")
        return 3 if rows or rc else 0
    return 3 if rows or enf["problems"] else 0


def _proof(a):
    from . import proof
    try:
        if a.what == "workflow":
            if bool(a.pr) == bool(a.tag):
                print("REFUSED: give exactly one of --pr N or --tag vX")
                return 2
            ok, why = proof.workflow_check(a.repo, a.name, pr=a.pr, tag=a.tag)
            probs = [] if ok else [why]
            print(json.dumps({"ok": ok, "why": why}) if a.json else (("PASS " if ok else "FAIL ") + why))
            return 0 if ok else 3
        probs = proof.assets_verdict(proof.load_policy(a.policy), a.name, a.dir)
    except (RuntimeError, OSError, ValueError) as e:
        print(f"FAIL {e}")
        return 3
    print(json.dumps({"ok": not probs, "problems": probs}) if a.json else
          ("\n".join("FAIL " + x for x in probs) if probs else f"PASS every installer of {a.name} exists with its checksum"))
    return 3 if probs else 0


def _step_given(a):
    f = {"id": a.step, "does": a.does, "run": a.run, "check": a.check,
         "systems": a.systems and [x.strip() for x in a.systems.split(",") if x.strip()],
         "enforced_by": a.enforced_by and [{"none": e[5:].strip()} if e.startswith("none:") else e for e in a.enforced_by]}
    return {k: v for k, v in f.items() if v}


def _change(a):
    from . import door
    try:
        if a.cmd == "deprecate":
            door.deprecate(a.id, a.procedure, a.why, a.use)
        else:
            f = _step_given(a)
            said = {"title": a.title, "params": _sets(a.param), "programs": _sets(a.program)}
            if a.cmd == "add":
                door.add(a.id, a.procedure, f, a.evidence, after=a.after, **said)
            else:
                f.pop("id", None)
                door.update(a.id, a.procedure, a.evidence, a.step, f, **said)
    except steps.CookbookError as e:
        print(json.dumps({"ok": False, "error": str(e)}) if a.json else f"REFUSED: {e}")
        return 2
    where = f"projects/{a.id}/cookbook.yaml"
    print(json.dumps({"ok": True, "file": where}) if a.json else
          f"written: {where} ({a.cmd} {a.procedure}); it counts for everybody once its pull request is merged\n"
          f"NEXT: fieldkit cookbook check")
    return 0


def _stale(a):
    from . import door
    docs = {d["id"]: schema.load(steps.path_of(d["id"])) for d in registry.load_all()
            if "_error" not in d and a.id in (None, d["id"])}
    if not docs:
        print(json.dumps({"ok": False, "error": f"no project {a.id}"}) if a.json else f"no project {a.id}")
        return 1
    rows = door.stale(docs, a.days)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        print("\n".join(f"{r['project']} {r['procedure']}: {r['why']}" for r in rows) or
              f"OK: every procedure was proved in the last {a.days} days")
        print("NEXT: " + ("walk one, then fieldkit cookbook update ID PROCEDURE --evidence URL" if rows else "nothing to do"))
    return 3 if rows else 0


def _door_parsers(sub):
    for name, text in (("add", "add a step to a procedure, or start a new procedure"),
                       ("update", "change a step, or record that a procedure was seen working"),
                       ("deprecate", "say that a procedure is not to be used any more")):
        sp = sub.add_parser(name, help=text)
        sp.add_argument("id")
        sp.add_argument("procedure")
        if name == "deprecate":
            sp.add_argument("--why", required=True)
            sp.add_argument("--use", help="the procedure to use instead")
            continue
        sp.add_argument("--evidence", required=True, help="the proof it works: an https address or a commit")
        sp.add_argument("--title", help="the title (add: starts a new procedure)")
        sp.add_argument("--step", required=name == "add", help="the step's id, e.g. R3")
        sp.add_argument("--does", required=name == "add", help="one sentence: what the step does")
        sp.add_argument("--run", required=name == "add", help="the one command that does it")
        sp.add_argument("--check", required=name == "add", help="the one command that proves it (exit 0)")
        sp.add_argument("--enforced-by", action="append", required=name == "add", metavar="KIND:NAME",
                        help="what makes it happen: hook:, loop:, gate:, ci:, gap:ROW, or none:WHY")
        sp.add_argument("--systems", help="linux,windows,macos")
        sp.add_argument("--param", action="append", default=[], metavar="K=WHAT", help="declare a {K} the commands use")
        sp.add_argument("--program", action="append", default=[], metavar="K=WHERE", help="declare a program")
        if name == "add":
            sp.add_argument("--after", help="put it after this step (default: at the end)")
    sl = sub.add_parser("stale", help="the procedures nobody has proved lately")
    sl.add_argument("id", nargs="?")
    sl.add_argument("--days", type=int, default=90)


VERBS = {"add": _change, "update": _change, "deprecate": _change, "stale": _stale, "audit": _audit, "proof": _proof}


def main(argv=None, prog="fieldkit cookbook"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    _add = sub.add_parser

    def _with_json(name, **kw):
        # --json is taken after the verb too (`cookbook list --json`), the way every other command takes it
        sp = _add(name, **kw)
        sp.add_argument("--json", action="store_true", dest="json_sub")
        return sp
    sub.add_parser = _with_json
    ld = sub.add_parser("load", help="a short brief of one project")
    ld.add_argument("id", nargs="?")
    ld.add_argument("--cwd")
    ld.add_argument("--budget", type=int, default=2000, help="tokens (default 2000)")
    ld.add_argument("--no-state", action="store_true", help="skip emerge status and plan rows (fast)")
    sub.add_parser("list", help="every registered project")
    sh = sub.add_parser("show", help="one project's record")
    sh.add_argument("id")
    sub.add_parser("check", help="validate every project and cookbook file")
    hm = sub.add_parser("home", help="which project a tool or document belongs to")
    hm.add_argument("name", help="a project, tool, recipe, skill or document")
    for name in ("next", "done", "reset"):
        sp = sub.add_parser(name,
            help={"next": "the next step of a procedure", "done": "mark the current step of a procedure done", "reset": "start a procedure over"}[name])
        sp.add_argument("id")
        sp.add_argument("procedure")
        if name != "reset":
            sp.add_argument("--set", action="append", default=[], metavar="K=V", help="a value a step needs")
    dn = sub.choices["done"]
    dn.add_argument("--step", help="refuse unless this is the step to do now")
    dn.add_argument("--cwd", help="run the check in this folder (the project's checkout)")
    dn.add_argument("--timeout", type=int, default=900)
    tx = sub.add_parser("text", help="the cookbook in words for people")
    tx.add_argument("id")
    nw = sub.add_parser("new", help="register a new project")
    nw.add_argument("id")
    nw.add_argument("--name", required=True)
    nw.add_argument("--purpose", required=True)
    nw.add_argument("--github", required=True, help="OWNER/REPOSITORY: the public address")
    nw.add_argument("--recipe", required=True, help="its emerge recipe (fieldkit emerge list)")
    nw.add_argument("--platforms", default="linux,windows")
    nw.add_argument("--platforms-why")
    _door_parsers(sub)
    au = sub.add_parser("audit", help="does every step name a real enforcement, and does its check read what the step makes?")
    au.add_argument("id", nargs="?")
    pf = sub.add_parser("proof", help="a check that reads what a release step produced")
    pf.add_argument("what", choices=["workflow", "assets"])
    pf.add_argument("name", help="workflow: the workflow file (installers-proof.yml); assets: the version")
    pf.add_argument("--pr", type=int)
    pf.add_argument("--tag")
    pf.add_argument("--repo", default=".")
    pf.add_argument("--dir", default=".")
    pf.add_argument("--policy", default=".github/fieldkit-release.yaml")
    sub.add_parser("hook", help="SessionStart hook: reads the hook JSON on stdin, prints the brief as hook JSON")
    a = ap.parse_args(argv)
    a.json = a.json or getattr(a, "json_sub", False)
    if a.cmd == "hook":
        return hook(sys.stdin.read())
    if a.cmd in ("next", "done", "reset", "text"):
        return walk(a)
    if a.cmd in VERBS:
        return VERBS[a.cmd](a)
    if a.cmd == "new":
        from . import skeleton
        try:
            folder = skeleton.new(a.id, a.name, a.purpose, a.github, a.recipe,
                                  [x.strip() for x in a.platforms.split(",") if x.strip()], why=a.platforms_why)
        except ValueError as e:
            print(f"REFUSED: {e}")
            return 2
        print(f"wrote {folder.as_posix()}/project.yaml and cookbook.yaml")
        print(f"NEXT: add a procedure for each job, then fieldkit cookbook check")
        return 0
    if a.cmd == "list":
        rows = [{"id": d.get("id"), "name": d.get("name"), "recipes": d.get("recipes")} for d in registry.load_all()]
        print(json.dumps(rows, indent=1) if a.json else "\n".join(f"{r['id']:18} {r['name']}  recipes: {', '.join(r['recipes'] or [])}" for r in rows))
        print("NEXT: fieldkit cookbook load ID")
        return 0
    if a.cmd == "show":
        d = registry.get(a.id)
        if not d:
            print(f"no project {a.id}")
            return 1
        d = {k: v for k, v in d.items() if k != "_file"}
        print(json.dumps(d, indent=1) if a.json else __import__("yaml").safe_dump(d, sort_keys=False))
        return 0
    if a.cmd == "home":
        pid, kind = registry.home_of(a.name)
        if not pid:
            print(f"{a.name}: no home (not a project, tool, recipe, skill or document)")
            return 1
        d = registry.get(pid)
        if a.json:
            print(json.dumps({"name": a.name, "kind": kind, "project": pid}))
            return 0
        if kind != "project":
            print(f"{a.name} ({kind}) lives in project {pid}")
        for k in ("cookbook", "recipes", "tools", "skills", "docs"):
            vals = [c["path"] if isinstance(c, dict) else c for c in d.get(k) or []]
            if vals and (kind == "project" or k == "cookbook"):
                print(f"  {k}: {', '.join(vals)}")
        print(f"NEXT: fieldkit cookbook load {pid}")
        return 0
    if a.cmd == "check":
        probs = registry.check()
        if a.json:
            print(json.dumps({"ok": not probs, "problems": probs}))
        else:
            print("\n".join(probs) if probs else f"OK: {len(registry.load_all())} project(s) valid")
            print("NEXT: " + ("fix the lines above" if probs else "fieldkit cookbook load ID"))
        return 3 if probs else 0
    proj = registry.get(a.id) if a.id else registry.by_cwd(a.cwd) if a.cwd else None
    if not a.id and not a.cwd:
        print("give an ID or --cwd PATH")
        return 2
    if not proj:
        print(json.dumps({"project": None}) if a.json else "no project")
        return 0 if a.cwd else 1
    p = build(proj, with_state=not a.no_state)
    print(json.dumps(p, indent=1) if a.json else render(p, a.budget))
    return 0


def _sets(items):
    out = {}
    for it in items or []:
        k, eq, v = it.partition("=")
        if not eq or not k.strip():
            raise steps.CookbookError(f"--set wants NAME=VALUE, not {it!r}")
        out[k.strip()] = v
    return out


def _say(v, project, pid, lang="en"):
    w = schema.w
    if v["finished"]:
        return [w(lang, "finished", "{project} {pid}: finished ({title}).", project=project, pid=pid, title=v["title"]),
                "NEXT: fieldkit cookbook list"]
    does = (v.get("say") or {}).get(lang) or v["does"]
    L = [w(lang, "stepline", "{project} {pid} step {n} of {total}: {step} ({systems})", project=project, pid=pid,
           n=v["number"], total=v["of"], step=v["step"], systems=", ".join(v["systems"])),
         f"  {does}", f"  {w(lang, 'run', 'Run')}:   {v['run']}", f"  {w(lang, 'check', 'Check')}: {v['check']}"]
    if v.get("failed"):
        last = w(lang, "last_failed", "Last check FAILED")
        L.append(f"  {last}: " + v["failed"].splitlines()[-1][:200] if v["failed"].strip() else f"  {last}")
    for k, why in (v.get("missing") or {}).items():
        L.append("  " + w(lang, "needs", "Needs --set {name}=...: {why}", name=k, why=why))
    L.append(f"NEXT: run the command above, then fieldkit cookbook done {project} {pid}")
    return L


def walk(a):
    from fieldkit.core import uilang
    lang, w = uilang.screen(), schema.w
    as_json = a.json or getattr(a, "json_sub", False)
    try:
        if a.cmd == "text":
            print(schema.text(steps.load(a.id), (registry.get(a.id) or {}).get("name"), lang))
            return 0
        if a.cmd == "reset":
            steps.reset(a.id, a.procedure)
            print(w(lang, "reset", "{project} {pid}: back to the first step", project=a.id, pid=a.procedure))
            print(f"NEXT: fieldkit cookbook next {a.id} {a.procedure}")
            return 0
        given = _sets(a.set)
        if a.cmd == "next":
            v = steps.view(a.id, a.procedure, given)
            print(json.dumps(v, indent=1) if as_json else "\n".join(_say(v, a.id, a.procedure, lang)))
            return 0
        r = steps.done(a.id, a.procedure, a.step, given, cwd=a.cwd, timeout=a.timeout)
    except steps.CookbookError as e:
        print(json.dumps({"ok": False, "error": str(e)}) if as_json else f"REFUSED: {e}")
        return 2
    if as_json:
        print(json.dumps(r, indent=1))
    elif not r["ok"]:
        print(w(lang, "check_failed", "{project} {pid} step {step}: the check FAILED (exit {rc}): {ran}", project=a.id,
                pid=a.procedure, step=r["step"], rc=r["rc"], ran=r["ran"]))
        if r["output"]:
            print("\n".join("  " + x for x in r["output"].splitlines()))
        print(w(lang, "no_next", "There is no next step until this check passes."))
        print(f"NEXT: fix it, then fieldkit cookbook done {a.id} {a.procedure}")
    else:
        if r.get("done_step"):
            print(w(lang, "passed", "{project} {pid} step {step}: check passed.", project=a.id, pid=a.procedure,
                    step=r["done_step"]))
        print("\n".join(_say(r, a.id, a.procedure, lang)))
    return 0 if r["ok"] else 3
