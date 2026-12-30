"""fieldkit - one command line for every harness. Add --json for machine output.

    fieldkit host                                  what machine is this
    fieldkit tools list [--harness H] [--all]      registered tools (+ every toolbox script)
    fieldkit tools check [--run-tests] [--id ...]  exists? safe to probe? tested?
    fieldkit tools external CATALOG_DIR            inspect external cards as data; never runs them

    fieldkit office read FILE [--engine builtin|markitdown|docling] [--out F]
    fieldkit office create SPEC.(json|yaml) OUT [--force]
    fieldkit office check FILE...
    fieldkit office form-bbox-check FIELDS.json     form overlaps and entry-height findings
    fieldkit office fillable-check FILE.pdf         count fillable fields without exposing their names
    fieldkit office pptx-chart-check FILE.pptx       known chart XML failure patterns (read-only)
    fieldkit office pptx-master-check FILE.pptx      known shared-theme master pattern (read-only)
    fieldkit office pptx-schema-verdict ERRORS.txt   classify known fatal schema diagnostics
    fieldkit office scrub FILE... [--check] [--term WORD...] [--no-backup]
    fieldkit office deliver FILE...              check, scrub names, recheck, privacy scan: safe to send?

    fieldkit pipeline list
    fieldkit pipeline plan NAME [--var k=v ...]
    fieldkit pipeline run  NAME [--only S ...] [--from S] [--dry-run] [--force] [--var k=v]
    fieldkit pipeline status NAME
    fieldkit pipeline reset NAME [--stage S]

    fieldkit triage LOG [--set auto|firefox-windows|debian-kernel|debian-packaging|go|install|release|agent-shell]
    fieldkit triage self-test|checks --kind install|release [--home DIR --root DIR --branch B]
    fieldkit pycache audit|warm|profile|compare   Python compiled once on the hot path: stale .pyc, the .pth, cold vs warm import time
    fieldkit repair ACTION ...              11 small repair/check tools (cp1252, imports, conflicts, braces, ps1, pids, worktrees, Mach-O)
    fieldkit pyliterals FILE... [--apply]   stray backslashes in Python strings; raw only when the value stays
    fieldkit triage-learn --set SET --id ID --log-line L --pattern RX --cause T --fix T [--repair CMD ...] | --audit
    fieldkit privacy scan PATH... [--git] [--allow-paths] [--allow-emails] [--images]
    fieldkit image doctor|squash|compare|ocr|privacy ...   pictures offline: compress, compare, read, redact (fieldkit/image)
    fieldkit gather [--only NAME...] [--check|--test] [--offline]   bring tools in per imports.yaml
    fieldkit harvest [--root DIR] | --find WORDS...   index every script; search it
    fieldkit harvest discover                         find every coding agent's stores on this computer
    fieldkit next PIPELINE                       the one next thing to do: DO / BLOCKED / CANNOT HERE / DONE
    fieldkit agent discover WORDS... | describe TOOL | run TOOL --input k=v [--mode preview] [--approve] | undo RUN
    fieldkit release check releases/X.yaml       published == tested, and every claim proven (no --force)
    fieldkit release prove releases/X.yaml       run the tag's tests HERE; record evidence for this platform
    fieldkit mcp                                 the agent interface over MCP (LM Studio, Gorilla OpenCode, Claude)
    fieldkit mcp-remote inspect|call URL ...     speak MCP to any remote HTTP / SSE server (inspect tools, one-shot call, --dry-run)
    fieldkit cards list [--level L] | show ID    the contract of every tool, with its trust level
    fieldkit readiness [--write-docs]            how much of the collection an agent can rely on
    fieldkit sweep [--run-tests]                 the weekly walk through the scratch folders: what is not in the harness yet
    fieldkit sync [--apply] [--repo DIR]         this machine vs GitHub; --apply fast-forwards only to commits CI proved on both systems
    fieldkit compileonce [build|check] [--force] pre-compile all Python modules to .pyc bytecode ahead of time
    fieldkit once run|check|watch|forget|list    a command that already succeeded is not run or asked again (done:true JSON)
    fieldkit guard -- CMD ...                    any compile job with the fan check and the ~70 C build governor
    fieldkit admit [--kind K] -- CMD | suite | status   one machine-wide gate: at most N heavy jobs at once, the rest queue
    fieldkit many LIST | --files LIST -- PROG {}   many commands in one console: workers, ceilings, one result each
    fieldkit liveness check [--act] [--json]     every harness long run: OK, STALLED or ORPHAN (exit 3); --act stops its own
    fieldkit appcapture start|show|stop|recycle|status APP   a desktop app's real requests via a local proxy, tokens redacted
    fieldkit modelcatalog verify --provider P ...  a client's model ids, headers, catalogue vs the backend's real reply (exit 3)
    fieldkit procs check|reap [--json]           every process tree Fieldkit started: zombies, orphans, CPU, age (exit 3)
    fieldkit adopt NAME... [--into G] [--apply]  move a Scripts tool into local/kits, repoint shortcuts/skills/memory
    fieldkit adopt --finish [--apply]            remove old copies of adopted tools once nothing runs from them
    fieldkit refcheck manifest|markdown|python|regex TARGET   every named thing must exist (exit 3 if not)
    fieldkit repro compare A B [--root RA RB]     two builds byte for byte: REPRODUCED, or what differs and why (exit 3)
    fieldkit laptop cpu|alerts|sound|volume|video|wallpaper|rules ...   a laptop's everyday repairs (fieldkit/laptop)
    fieldkit voice status|on|off|mute|hook ...            alerts only when there is something new (fieldkit/voice)
    fieldkit watchdog status|run|test|pause|resume|install ...  keep the laptop online, or say so out loud (fieldkit/watchdog)
    fieldkit network [help|show|diagnose|connect|scan|radios|on|off|profiles|routes|router|devices|watchdog ...]
                                                 unified human Wi-Fi, routing, router & offline-watchdog CLI (alias: `fieldkit wlan`)
    fieldkit show [all|radios|routes|networks|profiles|devices|router|events|watchdog]
                                                 quick overview of Wi-Fi radios, active link, routes & internet
    fieldkit diagnose [SSID] [--fix-auto]        offline diagnostic of a Wi-Fi network or the whole stack (alias: `fieldkit diag`)
    fieldkit connect [to] [SSID]                 switch radio on if needed, join saved Wi-Fi, verify internet (aliases: `join`, `reconnect`)
    fieldkit net route|compare|kind|router|antenna      which interface carries traffic; what antenna the bands need (fieldkit/net)
    fieldkit zero [open|rollcall|checkin|check|time|handover|send|ack|log|close|schedule|doctor|task|release|orders]   the agent net: is Zero
                                                 established, roll call / sitrep, comms check; also `fieldkit net VERB` (fieldkit/zero)
    fieldkit explain [TOPIC] [--lang ro]                a written explanation from a file: no model, no tokens (fieldkit/explain)
    fieldkit sitrep template|check|render|example|doctor|gather [FILE] [--lang ro] [--order classic] [--md]   a status report a reader can take in pieces (fieldkit/sitrep)
    fieldkit teach [SESSION|newest] --out LOG.md [--since T] [--tools Bash,PowerShell]   every command a session ran, with what came back (fieldkit/teach)
    fieldkit teach propose LOG.md --out DIR [--name N]   a pipeline draft, signature stubs and card candidates from a teaching log
    fieldkit terminal doctor|ask|run|history [-- COMMAND ...]   open a terminal window in front of a person with the command ready; history = every window's outcome (fieldkit/terminal)
    fieldkit update [--only apt|github|native] [--apply]   what is behind what was published (fieldkit/update)
    fieldkit wifi doctor|scan|upgrade                   why the wifi is slow, from the hardware (fieldkit/wifi)
    fieldkit wifi channels [--why|--check CH|--networks] which channel is free, and the argument for it
    fieldkit wifi card                                  what this machine's radio can actually do
    fieldkit wifi gui                                   the same thing in a clickable window
    fieldkit shot read|speedtest|verdict FILE...        read numbers off a screenshot (fieldkit/shot)
    fieldkit shot grid|crop|zoom|stack|sheet|text|text-compare   crop, enlarge, compare screenshots, measure text
    fieldkit snapshot take NAME [--path DIR...] [--services --tasks --programs --processes]
    fieldkit snapshot diff BEFORE AFTER          exit 3 when something changed
    fieldkit lifecycle SPEC.yaml --approve       install, verify, uninstall; report leftovers (exit 3)
    fieldkit exam run --model ID... [--toolset raw kit] [--task ...]   measure models with/without the kit
    fieldkit exam report
    fieldkit docs plan|prep|fill|render|check|index [GROUP...]   dual-track docs (Gorilla.Documentation.IBM.Style)
    fieldkit docs guide                          how to write for a reader who has never opened a terminal
    fieldkit docs philosophy                     why: the Gorilla Open Source Philosophy
    fieldkit release-page compose|check          a release page with both tracks in full on it, plain language first
    fieldkit release table|verify                the page's file table measured from SHA256SUMS; a published tag checked
    fieldkit lmstudio-log [--day D]              a local model's speed per request (LM Studio log); Vulkan device lost
    fieldkit testcost plan|run --fast|report     the cheapest test set that is enough; a passed tree is never re-tested
    fieldkit next-order [leases|release|free]    a worker's next order at the end of its turn: held PR, Zero, oldest row
    fieldkit who NAME | crashed | locks | memory | talks   who started a program and why; why it crashed; who locks a
                                                 file; where the memory went; who talks on the network (fk who)
    fieldkit analytics run|status|handoff        GitHub failures of every repo mined into clusters, new ones to a model
    fieldkit fit [setup NAME|list]               what kind of developer machine this is; the cards that apply (fk fit)
    fieldkit rules check|install                 the one core in every agent's rules file; size limit; no repeats
    fieldkit plan next [--write]                 where the harness plan stands: phase, open items, what merges finished
    fieldkit plan progress [--since 48h]         the plan burndown from git history: shrinking or growing (fk progress)
    fieldkit overhead [JOB] [--session ID]       how much longer than the bare build a job took, and where the time went
    fieldkit capture hook|scan|find|ledger|verify|status|self-test   zero-loss capture of what agents make and run
    fieldkit integration check|fix|self-test     is a capability built in (6 surfaces)? check --repo PATH [--changed BASE]
    fieldkit pins check|self-test                helper sources immutable and sha256-pinned? check --repo PATH [--json]
    fieldkit parity manifest|compare|align|preflight|doctor   same pinned versions + capabilities on every machine
    fieldkit accept list|run|report              everyday-jobs acceptance suite for Gorilla OpenCode (any model, both OSes)
    fieldkit emerge plan|run|status|repro RECIPE  compile jobs like Portage: content-addressed stages, a model only on failure
    fieldkit session-cost [--list N] [--live]    what an AI coding session costs in dollars (Claude Code, Antigravity)
    fieldkit trim -- CMD ARGS...                 run it, print the output trimmed; its exit code is kept
    fieldkit token-audit --all                   where the tokens went: context per call, cache reads, hook text
    fieldkit cost daily                          one line: yesterday's $, the most expensive session, both machines
    fieldkit cost report --since DATE [--bill $] both machines per day, by source, the real bill beside it
    fieldkit cost firstcall [--parts]            a session's first call here, in tokens, by part (MCP, skills, tools)
    fieldkit goal-cost [SESSION] [--write]       what /goal costs: the warning, or a session's turns priced by what started them
    fieldkit rotate check|handover|finished      OK / WARN / ROTATE per session; hand a monster session over to a fresh one
    fieldkit kernel localversion --base 7.1.2 --tags unleashed gorilla eapd
    fieldkit kernel fragment INJECTOR.py [--out fragment.yaml]
    fieldkit build-harness latest|vault|start|approve|next|status|submit|unblock|log ...
                                                 Firefox & kernel builds in small checked steps (see buildh/cli.py)
    fieldkit build-harness migrate plan|sitrep|check|advance|work ... TASK
    fieldkit build-harness netbench [TASK] [--bench B1,...] / compare A B   network benches, local servers only
    fieldkit build-harness replay TASK              the public patch set on pristine upstream = the compiled tree (S9)
    fieldkit build-harness repro TASK [--run]       the binary reproduced: built again elsewhere, packages byte for byte
    fieldkit build-harness techniques TASK          the ideas behind Gorilla's fixes: do they still hold in this tree?
    fieldkit build-harness probe TASK js=NAME       ask a copy of the build a question / try a JS fix without a build
    fieldkit build-harness probe-compare A B        two saved probe outputs (TOK|...): LOST / changed / now-set
    fieldkit build-harness stats TASK [--since D]   the task's journal counted: builds, attempts, stops, hand edits
    fieldkit build-harness leakgate-status TASK     a (running) leak gate: runs started of expected, alive, CPU since start
    fieldkit build-harness leakgate-context TASK [HOST...]  each host in the install's omni.ja: path:line and context
    fieldkit build-harness leakgate-proposal TASK RESULT.json...  reviewers' rows -> proposed dispositions (never approved)
    fieldkit build-harness release-check TASK       every release check in order, one verdict, the fix for each failure
                                                 migration control: stages, gates, SITREP, drift guard (see migrate/cli.py)

Exit codes: 0 fine, 1 error, 2 bad usage, 3 findings (problems, secrets, failed stage).
"""
import argparse
from fieldkit import pager
import os
import re
import json
import sys
import time
from pathlib import Path

from . import __version__
from .core import settings
from fieldkit.core.settings import load_yaml

PIPE_DIR = Path(__file__).resolve().parent / "build" / "pipelines"


def _emit(data, as_json, human=None):
    if as_json:
        print(json.dumps(data, indent=1, default=str, ensure_ascii=False))
    elif human:
        human(data)
    else:
        print(json.dumps(data, indent=1, default=str, ensure_ascii=False))


def _vars(pairs):
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"--var needs k=v, got {p!r}")
        k, v = p.split("=", 1)
        out[k] = v
    return out


def _pipeline_path(name):
    p = Path(name)
    if p.suffix in (".yaml", ".yml", ".json") and p.is_file():
        return p
    for ext in (".yaml", ".yml", ".json"):
        c = PIPE_DIR / f"{name}{ext}"
        if c.is_file():
            return c
    raise SystemExit(f"no pipeline {name!r}; have: {', '.join(sorted(q.stem for q in PIPE_DIR.glob('*.y*ml')))}")


# -- handlers -----------------------------------------------------------------
def cmd_host(a):
    from .core.host import host
    _emit(host(), a.json)
    return 0


def cmd_where(a):
    """The Fieldkit folder, so a document can say `cd (fieldkit where)` instead of a blank the reader must fill in
    (2026-10-10: `cd "<your Fieldkit folder>"`, pasted as given, failed in C:\\WINDOWS\\system32)."""
    from .core import settings
    root = str(settings.ROOT)
    _emit({"fieldkit": root}, a.json, lambda d: print(d["fieldkit"]))
    return 0


def cmd_doctor(a):
    from .core import doctor
    # 2026-10-23: the stranger on the MacBook Air typed `fieldkit doctor --lean` and got "unrecognized arguments";
    # only `python -m fieldkit.core.doctor --lean` knew it. The same flags at both doors.
    if getattr(a, "probe", False):
        r = doctor.probe()
        _emit(r, a.json, lambda d: print("\n".join(doctor.probe_lines(d))))
        return 0 if r["ready_to_install"] else 3
    if getattr(a, "wheel", False):
        from .core import editable
        return editable.wheel(force=True)
    if getattr(a, "install", False):
        from . import completion
        from .core import editable
        repaired = editable.repair()
        from .voice import hook as vh
        for line in vh.wire_lines(vh.wire()):   # a hook that speaks on every turn end becomes the quiet one
            print(line)
        return completion.install() or repaired
    way = None if doctor.git_state() == "real" else "zip"
    r = doctor.check(a.pipeline, lean=getattr(a, "lean", False), way=way)
    if not getattr(a, "lean", False):
        r = _with_session_tags(r)
    r = _with_command_check(r)
    r = _with_idle_slots(r)
    _emit(r, a.json, lambda d: print("\n".join(doctor.lines(d))))
    return 0 if r["ok"] else 3


def _with_idle_slots(r, check=None):
    """doctor's row when the keeper's slot_fill step is OFF while a job slot is free and plan rows are open (2026-12-12:
    3 slots empty for 6 hours, 79 rows open). No row when the step is on or nothing is open (lifecycle/slotfill.py)."""
    try:
        from .lifecycle import slotfill
        row = (check or slotfill.idle_row)()
    except Exception:  # noqa: BLE001 - a check that cannot run adds no row
        return r
    if row is None:
        return r
    return dict(r, rows=r["rows"] + [row], ok=False, next=r["next"] if not r["ok"] else row["install"])


def _with_command_check(r, check=None, sandbox=None):
    """doctor's row when the installed `fk` runs other code than this checkout, or when an editable install is read
    from a sandbox that may not read the checkout (G10.2) (core/editable.py); none when fine."""
    from .core import editable
    for row in ((sandbox or editable.sandboxed)(), (check or editable.stale)()):
        if row is not None:
            r = dict(r, rows=r["rows"] + [row], ok=False, next=r["next"] if not r["ok"] else row["install"])
    return r


def _with_session_tags(r, check=None):
    """doctor's row for the session titles on THIS computer (machine.py; the peers: `fieldkit sessions tag --check`).
    A check that cannot run is said, never a pass."""
    try:
        from .peers import machine
        c = (check or machine.check)(peers=False)
        bad = c["rows"]
        row = {"kind": "sessions", "name": "machine-tag", "ok": not bad,
               "detail": (f"{len(bad)} live session(s) without {c['machines'][0]['tag'] or 'the machine tag'}: "
                          + "; ".join(x["title"][:40] or x["id"][:12] for x in bad[:3]) if bad else
                          f"every live session starts with {c['machines'][0]['tag']}"),
               "install": ""}
    except Exception as e:  # noqa: BLE001
        row = {"kind": "sessions", "name": "machine-tag", "ok": False, "detail": f"not checked: {e}"[:200],
               "install": ""}
    rows = r["rows"] + [row]
    ok = r["ok"] and row["ok"]
    nxt = r["next"] if row["ok"] or not r["ok"] else "rename the sessions listed by `fieldkit sessions tag --check`"
    return dict(r, rows=rows, ok=ok, next=nxt)


def cmd_audio(a):
    from fieldkit import proc as fkproc
    action = getattr(a, "audio_action", None)
    if action in ("loudness-fix", "loudness-status"):
        from pathlib import Path
        from .core import settings
        tool = Path(settings.expand("${FIELDKIT}")) / "toolbox" / "speaker-loudness-fix" / "speaker_loudness_setup.py"
        if not tool.is_file():
            print(f"NOT GATHERED: {tool} (run: fieldkit gather --only speaker-loudness-fix)", file=sys.stderr)
            return 3
        flag = "--yes" if action == "loudness-fix" else "--status"
        extra = list(getattr(a, "args", None) or [])
        r = fkproc.run([sys.executable, str(tool), flag, *extra])
        return r.returncode
    from .audio import chain
    r = chain.run()
    _emit(r, a.json, lambda d: print("\n".join(chain.lines(d))))
    return 0 if r["ok"] else 3


def cmd_backup(a):
    from .core import backup
    if a.action:
        from .core import usbcopy
        if a.action == "remind":
            r = usbcopy.remind(speak=not a.quiet)
        elif a.check:
            r = usbcopy.check(a.drive, a.stick)
        else:
            r = usbcopy.copy(a.drive, a.stick, a.source)
        _emit(r, a.json, lambda d: print("\n".join(usbcopy.lines(d))))
        return 0 if r["ok"] else (2 if r["status"] in ("ask", "no-backup") else 3)
    r = backup.backup(to=a.to)
    _emit(r, a.json, lambda d: print("\n".join(backup.lines(d))))
    return 0 if r["ok"] else (2 if r["status"] in ("ask", "refused") else 1)


def _check_lines(d):
    print(f"cv: {d['file']} - {d['verdict']} ({d['lang']}, {d['words']} words, {d['pages']} page(s) "
          f"{d['pages_how']}); trades: {', '.join(d['trades']) or 'none'}"
          + (f"; licences seen: {', '.join(d['licences'])}" if d["licences"] else ""))
    for i, f in enumerate(d["findings"], 1):
        print(f"  {i:>2}. {f['severity'].upper():<6} {f['message']}" + (f" (line {f['line']})" if f["line"] else ""))
        if f["excerpt"]:
            print(f"        \"{f['excerpt']}\"")
    print("QUESTIONS (ask every one; wait for the answers):")
    for q in d["questions"]:
        print(f"  - {q['text']}" + (f"   [the CV says: {q['cv_says']}]" if q["cv_says"] else ""))
    print(f"NEXT: {d['next']}")


def _kv_lines(d):
    for k, v in d.items():
        if k != "next":
            print(f"{k}: {v}")
    if d.get("next"):
        print(f"NEXT: {d['next']}")


def cmd_cv(a):
    from .career import cv, store
    from .career.profile import BadProfile
    try:
        if a.action == "init":
            r = store.init(name=a.name, lang=a.lang or "en")
            if r.get("status") == "ask":
                _emit(r, a.json, lambda d: print(f"QUESTION: {d['question']}\nNEXT: {d['next']}"))
                return 2
        elif a.action == "import":
            r = store.import_original(a.file)
        elif a.action == "check":
            r = cv.check(a.file, lang=a.lang, trades=a.trade)
            _emit(r, a.json, _check_lines)
            return 0 if r["ok"] else 3
        elif a.action in ("ats", "export"):
            from .career import cvexport
            try:
                r = cvexport.ats(a.file) if a.action == "ats" else cvexport.export(a.file, a.out, a.pt)
            except LookupError as e:
                _emit({"ok": False, "error": str(e)}, a.json, lambda d: print(f"REFUSED: {d['error']}"))
                return 4
            def _ats_lines(d):
                print(("PASS" if d["ok"] else "FAIL") + f": {d.get('pdf') or d.get('file')}")
                for x in d["problems"]:
                    print(f"  PROBLEM: {x}")
                for x in d["warnings"]:
                    print(f"  note: {x}")
                print(f"NEXT: {d['next']}")
            _emit(r, a.json, _ats_lines)
            return 0 if r["ok"] else 3
        else:
            r = cv.render(variant=a.variant, lang=a.lang or "en")
    except (BadProfile, FileNotFoundError, TypeError) as e:
        msg = "a file is needed: fieldkit cv check FILE" if isinstance(e, TypeError) else str(e)
        _emit({"ok": False, "error": msg}, a.json, lambda d: print(f"REFUSED: {d['error']}"))
        return 2
    _emit(r, a.json, _kv_lines)
    return 0 if r.get("ok", True) else 3


def cmd_jobs(a):
    import json as _json
    from .career import pack, pipeline, store, takehome
    from .career import profile as prof
    from .career import sources
    if a.action == "takehome":
        if a.gross is None:
            print("fieldkit jobs takehome --gross N (a year, in pounds)", file=sys.stderr)
            return 2
        r = takehome.take_home(a.gross, a.pension)
        _emit(r, a.json, _kv_lines)
        return 0
    try:
        p = prof.load()
        t = store.Tracker()
        if a.action == "run":
            r = pipeline.run(p, t, top=a.top, do_search=not a.no_search, pension=a.pension)
            def show(d):
                print(f"searched {d['searched']}, seen {d['results_seen']}, new {d['new_jobs']}, "
                      f"rescored {d['rescored']}, errors {len(d['errors'])}")
                for e in d["errors"][:10]:
                    print(f"  ERROR [{e['source']}] {e['query']}: {e['error']}")
                for j in d["shortlist"]:
                    print(f"  {j['score']:>3}  {j['cv']:<12} {j['salary_status']:<9} {j['title'][:44]:<44} "
                          f"{(j['employer'] or '')[:28]}  {j['key']}")
                for h in d["human_actions"]:
                    print(f"  TO DO: {h}")
                print(f"report: {d['report_md']}")
            _emit(r, a.json, show)
            return r["exit_code"]
        if a.action == "add":
            data = prof.load_yaml(a.key)
            r = {"new": pipeline.add_manual(t, data.get("jobs", data) if isinstance(data, dict) else data),
                 "rescored": pipeline.rescore(p, t), "next": "fieldkit jobs run --no-search"}
        elif a.action == "rescore":
            r = {"rescored": pipeline.rescore(p, t), "next": "fieldkit jobs run --no-search"}
        elif a.action == "list":
            rows = [j for j in t.all() if (a.all or not j["excluded"]) and (not a.status or j["status"] == a.status)
                    and (j["score"] or 0) >= a.min_score]
            rows.sort(key=lambda j: (-(j["score"] or 0), j["key"]))
            r = {"jobs": [{k: j[k] for k in ("key", "score", "status", "cv", "salary_status", "title", "employer",
                                             "location", "excluded")} for j in rows], "count": len(rows)}
            def show(d):
                for j in d["jobs"]:
                    print(f"  {j['score'] or 0:>3}  {j['status']:<17} {j['cv'] or '-':<12} {j['salary_status'] or '':<9} "
                          f"{(j['title'] or '')[:42]:<42} {(j['employer'] or '')[:26]}  {j['key']}"
                          + (f"  EXCLUDED: {j['excluded']}" if j["excluded"] else ""))
                print(f"{d['count']} job(s)")
            _emit(r, a.json, show)
            return 0
        elif a.action == "ingest-advert":
            from pathlib import Path as _P
            r = pipeline.ingest_advert(p, t, a.key, _P(a.text_file).read_text(encoding="utf-8"), a.apply_url)
        elif a.action == "verify":
            r = pipeline.verify(p, t, a.key, a.salary_min, a.salary_max, a.closes, a.apply_url, a.note)
        elif a.action == "pack":
            job = t.get(a.key)
            if not job:
                raise KeyError(f"no job {a.key!r}")
            d = pack.build(p, job, pension=a.pension)
            if job["status"] == "new":
                t.set_status(a.key, "pack_ready", "pack built")
            r = {"pack": str(d), "next": f"fieldkit jobs apply {a.key}"}
        elif a.action == "check-letter":
            job = t.get(a.key)
            f = store.base() / "packs" / store.safe_key(a.key) / "cover_letter.md"
            if not job or not f.is_file():
                raise KeyError(f"no pack for {a.key!r}: fieldkit jobs pack {a.key}")
            bad = pack.check_letter(p, job, f.read_text(encoding="utf-8"))
            r = {"ok": not bad, "not_approved": bad, "letter": str(f),
                 "next": "done" if not bad else "remove these sentences, or add them to profile.yaml "
                         "letter.extra_allowed ONLY if the candidate confirms they are true"}
            _emit(r, a.json, _kv_lines)
            return 0 if not bad else 6
        elif a.action == "apply":
            job = t.get(a.key)
            if not job:
                raise KeyError(f"no job {a.key!r}")
            d = store.base() / "packs" / store.safe_key(a.key)
            r = {"job": f"{job['title']} - {job['employer']}  [{job['status']}]",
                 "apply_at": job["apply_url"] or job["url"],
                 "verified": job["verified_at"] or "NO - check pay, closing date and link first (ingest-advert/verify)",
                 "cv": pack.latest_cv(job["cv"], pack.lang_of(p)) or
                 f"none yet: fieldkit cv render --variant {job['cv']} --lang {pack.lang_of(p)}",
                 "cover_letter": str(d / "cover_letter.md") if d.is_dir() else f"none: fieldkit jobs pack {a.key}",
                 "check": ", ".join(_json.loads(job["flags"] or "[]")) or "nothing flagged",
                 "next": f"YOU press Submit; then: fieldkit jobs status {a.key} submitted_by_user"}
        elif a.action == "status":
            t.set_status(a.key, a.status, a.note or "")
            r = {"key": a.key, "status": a.status, "next": "fieldkit jobs list"}
        elif a.action == "salary":
            hist = sources.adzuna_histogram(sources.keys(), a.key, a.where)
            r = {"what": a.key, "where": a.where, "histogram": hist, "next": "-"}
        elif a.action == "export":
            import csv as _csv
            rows = t.all()
            import datetime as _dt
            a.key = a.key or str(store.base() / f"jobs_{_dt.date.today().isoformat()}.csv")
            with open(a.key, "w", newline="", encoding="utf-8") as fh:
                w = _csv.DictWriter(fh, fieldnames=[c for c in store.COLUMNS if c not in ("advert_text",)],
                                    extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            r = {"rows": len(rows), "file": a.key, "next": "-"}
    except (prof.BadProfile, ValueError) as e:
        _emit({"ok": False, "error": str(e)}, a.json, lambda d: print(f"REFUSED: {d['error']}"))
        return 2
    except KeyError as e:
        _emit({"ok": False, "error": str(e).strip("'\"")}, a.json, lambda d: print(f"REFUSED: {d['error']}"))
        return 2
    except sources.MissingKey as e:
        _emit({"ok": False, "error": str(e)}, a.json, lambda d: print(f"NEEDS A KEY: {d['error']}"))
        return 4
    _emit(r, a.json, _kv_lines)
    return 0


def cmd_icons(a):
    from .icons import iconkit
    return iconkit.main(a.args, prog="fieldkit icons")


def cmd_project(a):
    from .project import starter
    return starter.main(a.args, prog="fieldkit project")


def cmd_cookbook(a):
    from .cookbook import cli as cbcli
    return cbcli.main(a.args, prog="fieldkit cookbook")


def cmd_economy(a):
    from .economy import cli as ecocli
    return ecocli.main(a.args, prog="fieldkit economy")


def cmd_agents(a):
    from .agents import cli as agcli
    return agcli.main(a.args, prog="fieldkit agents")


def cmd_firefox(a):
    from .firefox import cli as ffcli
    return ffcli.main(a.args, prog="fieldkit firefox")


def cmd_macair(a):
    from .macair import macair
    return macair.main(a.args, prog="fieldkit macair")


def cmd_mac(a):
    from .mac import macssh
    return macssh.main(a.args, prog="fieldkit mac")


def cmd_firmware(a):
    from .firmware import fwcheck
    return fwcheck.main(a.args, prog="fieldkit firmware")


def cmd_leftovers(a):
    from .leftovers import leftovers
    return leftovers.main(a.args, prog="fieldkit leftovers")


def cmd_gtk_theme(a):
    from .gtktheme import gtkcheck
    return gtkcheck.main(a.args, prog="fieldkit gtk-theme")


def cmd_profile(a):
    # the kit is one standalone file (copied to machines without Fieldkit); load it from kits/, do not duplicate it
    import importlib.util
    path = Path(__file__).resolve().parents[1] / "kits" / "profilefix" / "profilefix.py"
    spec = importlib.util.spec_from_file_location("profilefix", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.main(a.args, prog="fieldkit profile")


def cmd_audit(a):
    from . import auditall
    return auditall.main(a.args)


def cmd_size(a):
    from .desk import size
    return size.main(a.args)


def tools_find(words, rows):
    """-> the registry rows that match WORDS, best first: a word in the id or title counts 3, elsewhere 1 (every
    field of the card is searched). Rule USE THE HARNESS names this command; until 2026-11-01 it did not exist."""
    ws = [w.lower() for w in words if w.strip()]
    scored = []
    for t in rows:
        head = f"{t.get('id', '')} {t.get('title', '')}".lower()
        body = " ".join(str(v) for v in t.values()).lower()
        score = sum(3 if w in head else 1 if w in body else 0 for w in ws)
        if score and all(w in body for w in ws[:1]) or score >= 2 * len(ws):
            scored.append((-score, t.get("id", ""), t))
    return [t for _s, _i, t in sorted(scored, key=lambda x: (x[0], x[1]))]


def cmd_tools(a):
    from .desk import registry
    if a.action == "measure":                       # G15.11: the base-system merge, measured against the audit
        from .desk import base_measure
        d = base_measure.measure(registry.load())
        _emit(d, a.json, lambda x: print(base_measure.human(x)))
        return 0
    if a.action == "external":
        from .desk import external
        if len(a.words) != 1:
            raise SystemExit("fieldkit tools external CATALOG_DIR")
        try:
            report = external.inspect(a.words[0])
        except (FileNotFoundError, NotADirectoryError, OSError, RuntimeError, ValueError) as exc:
            print(f"REFUSED: {exc}")
            return 2

        def human(d):
            for tool in d["tools"]:
                print(f"{tool['status']:<14} {tool['id']:<32} {tool['title']}")
                for issue in tool.get("issues", []):
                    print(f"  - {issue}")
            for workflow in d["workflows"]:
                print(f"{workflow['status']:<14} {workflow['path']}")
                for issue in workflow["issues"]:
                    print(f"  - {issue}")
            counts = d["counts"]
            print(f"\n{counts['tools']} card(s), {counts['compatible_untrusted']} compatible but untrusted, "
                  f"{counts['incompatible']} incompatible, {counts['workflows']} workflow file(s); "
                  f"{counts['runnable']} runnable")
            if d["scan_limited"]:
                print("inventory truncated at a safety limit")
            print(f"NEXT: {d['next']}")
        _emit(report, a.json, human)
        return 3 if report["counts"]["incompatible"] or report["counts"]["workflows"] or report["scan_limited"] else 0
    if a.action == "find":
        if not a.words:
            raise SystemExit("fieldkit tools find WORDS")
        known = registry.load()
        if not a.all:
            known = [t for t in known if not str(t.get("id", "")).startswith(("tb-", "prog-"))]
        from .desk import finder                     # the one search first, then every card that has the words
        found = [x[5:] for x in finder.search(a.words, "tool") or []]
        rows = [t for name in found for t in known if t["id"] == name]
        rows = (rows + [t for t in tools_find(a.words, known) if t["id"] not in found])[:15]
        _emit(rows, a.json, lambda rs: print("\n".join(f"{t['id']:<26} {t.get('title', '')}" for t in rs)
                                             + ("\n" if rs else "") + (f"NEXT: fieldkit cards show {rs[0]['id']}"
                                                                        if rs else "nothing matches: NEXT: fieldkit tools list --all")))
        return 0 if rows else 3
    if a.action == "list" and a.plain:
        from .desk import finder
        return finder.plain_tools(a.json)
    if a.action == "list":
        from .desk import cards as cardmod            # G9.2: --harness takes the job (windows) or the old code name
        rows = [t for t in registry.load() if not a.harness or a.harness in (t.get("harness"), cardmod.domain(t))]
        if not a.all:
            rows = [t for t in rows if not str(t.get("id", "")).startswith(("tb-", "prog-"))]
        if a.all:
            from .desk import discover
            known = {str(t.get("path")) for t in rows}
            rows += [dict(t, harness=cardmod.domain(t), changes=True) for t in discover.discover() if t["path"] not in known]

        def human(rows):
            for t in rows:
                where = t.get("repo") if not t.get("path") else ""
                tested = t.get("test") or t.get("tests")
                flags = ("changes " if t.get("changes", True) else "read-only ") + ("tested" if tested else "NO TEST")
                if t.get("discovered") and not t.get("portable"):
                    flags += f" hard-coded-home:{t['hardcoded_home_paths']}"
                print(f"{t['id']:<26} {t.get('harness', ''):<7} {','.join(t.get('platforms') or []):<14} {flags:<20} "
                      f"{t['title']}{('  [' + where + ']') if where else ''}")
        _emit(rows, a.json, human)
        return 0
    rows = registry.check(run_tests=a.run_tests, only=a.id)

    def human(rows):
        for r in rows:
            extra = ""
            if "probe_safe" in r:
                extra = "probe-safe" if r["probe_safe"] else f"DO NOT PROBE ({r['probe_reason']})"
            if "test_ok" in r:
                extra += f"  test {'PASS' if r['test_ok'] else 'FAIL'}"
            print(f"{r['id']:<26} {r['status']:<8} {'tested' if r['has_test'] else 'no test':<8} {extra}")
        gaps = [r["id"] for r in rows if not r["has_test"] and r["status"] == "present" and not r["retired"]]
        print(f"\n{len(rows)} tools; {len(gaps)} present without a test: {', '.join(gaps)}")
    _emit(rows, a.json, human)
    failed = [r for r in rows if r.get("test_ok") is False or r["status"] == "missing"]
    return 3 if failed else 0


def cmd_office(a):
    from .office import check, create, read, scrub
    if a.action == "form-bbox-check":
        from .office import forms
        report = forms.check_bbox_file(a.files[0])
        _emit(report, a.json, lambda d: forms.show_bbox_report(d))
        return 1 if report.get("error") else 0 if report["ok"] else 3
    if a.action == "fillable-check":
        from .office import forms
        report = forms.check_fillable_pdf(a.files[0])
        _emit(report, a.json, lambda d: forms.show_fillable_report(d))
        return 1 if report.get("error") else 0 if report["field_count"] else 3
    if a.action in ("pptx-chart-check", "pptx-master-check", "pptx-schema-verdict"):
        from .office import pptx_checks
        try:
            if a.action == "pptx-chart-check":
                report = pptx_checks.check_charts(a.files[0])
            elif a.action == "pptx-master-check":
                report = pptx_checks.check_masters(a.files[0])
            else:
                report = pptx_checks.check_schema_diagnostics(a.files[0])
        except (OSError, pptx_checks.PptxCheckError) as exc:
            report = {"ok": False, "error": str(exc), "next": "provide a readable local input within the safety limits"}
            _emit(report, a.json, lambda d: print(f"FAIL: {d['error']}\nNEXT: {d['next']}"))
            return 1
        if a.action == "pptx-chart-check":
            has_findings = bool(report["findings"])
            name, count = "chart", report["chart_count"]
        elif a.action == "pptx-master-check":
            has_findings = bool(report["shared_theme_findings"])
            name, count = "master", report["master_count"]
        else:
            has_findings = bool(report["findings"])
            name, count = "known fatal schema issue", sum(report["findings"].values())

        def human(d):
            if a.action == "pptx-schema-verdict":
                print(f"{'FINDINGS' if has_findings else 'PASS'}: {count} {name}(s)")
                for category, number in sorted(d["findings"].items()):
                    print(f"- {category}: {number}")
            else:
                print(f"{'FINDINGS' if has_findings else 'PASS'}: {count} {name} part(s), "
                      f"{d.get('shared_theme_findings', sum(d.get('findings', {}).values()))} finding(s)")
            print(f"NEXT: {d['next']}")
        _emit(report, a.json, human)
        return 3 if has_findings else 0
    if a.action == "render":
        from .office import render
        try:
            rep = render.render(a.files[0], a.out, a.scale, a.pages, a.sheet)
        except LookupError as e:
            sysname = "windows" if sys.platform == "win32" else "linux"
            _emit({"ok": False, "error": str(e), "install": render.INSTALL[sysname]}, a.json,
                  lambda d: print(f"NEEDS: {d['error']}\nINSTALL: {d['install']}"))
            return 4
        except (FileNotFoundError, RuntimeError) as e:
            _emit({"ok": False, "error": str(e)}, a.json, lambda d: print(f"REFUSED: {d['error']}"))
            return 2
        _emit(rep, a.json, lambda d: print(f"{d['pages']} page(s); drawn: {len(d['rendered'])}\n"
                                           + "\n".join(d['rendered']) + (f"\nsheet: {d['sheet']}" if d.get('sheet') else "")
                                           + f"\nNEXT: {d['next']}"))
        return 0
    if a.action == "convert":
        from .office import convert
        try:
            if len(a.files) == 1:
                rep = convert.convert_file(
                    a.files[0],
                    out_path=a.out,
                    lines_spec=getattr(a, "lines", None),
                    summary_only=bool(getattr(a, "summary_only", False)),
                )
                if a.json:
                    _emit(rep, True)
                elif getattr(a, "summary_only", False):
                    print(f"CONVERTED {rep['source']} -> {rep['output_path']} ({rep['total_lines']} lines, {rep['bytes']} bytes, sha256={rep['output_sha256'][:12]})")
                else:
                    if hasattr(sys.stdout, "reconfigure"):
                        sys.stdout.reconfigure(encoding="utf-8")
                    print(f"[saved: {rep['output_path']} | lines {rep['line_range']} of {rep['total_lines']} | {rep['bytes']} bytes]")
                    print(rep.get("text", ""))
                return 0
            reps = [
                convert.convert_file(
                    f,
                    lines_spec=getattr(a, "lines", None),
                    summary_only=bool(getattr(a, "summary_only", False)),
                )
                for f in a.files
            ]
            _emit({"count": len(reps), "results": reps}, a.json,
                  lambda d: [print(f"CONVERTED {r['source']} -> {r['output_path']} ({r['total_lines']} lines, {r['bytes']} bytes)") for r in d["results"]])
            return 0
        except (OSError, ValueError, convert.ConvertError) as exc:
            _emit({"ok": False, "error": str(exc)}, a.json, lambda d: print(f"FAIL: {d['error']}", file=sys.stderr))
            return 1
    if a.action == "read":
        text = read.read(a.files[0], engine=a.engine)
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            _emit({"file": a.files[0], "out": a.out, "chars": len(text)}, a.json)
        elif a.json:
            _emit({"file": a.files[0], "text": text}, True)
        else:
            sys.stdout.reconfigure(encoding="utf-8")
            print(text)
        return 0
    if a.action == "create":
        spec = settings.read_file(a.files[0])
        rep = create.create(spec, a.files[1], force=a.force)
        _emit(rep, a.json)
        return 0
    if a.action == "check":
        reps = [check.check(f) for f in a.files]
        _emit(reps, a.json, lambda rs: [print(f"{'OK  ' if not r['problems'] else 'FAIL'} {r['file']}  {r['info']}"
                                              + "".join(f"\n     - {p}" for p in r['problems'])) for r in rs])
        return 3 if any(r["problems"] for r in reps) else 0
    if a.action == "scrub":
        from .core import privacy
        terms = (a.term or []) + privacy.private_terms()
        reps = []
        for f in a.files:
            if a.check:
                found = scrub.inspect(f, terms)
                reps.append({"file": f, "found": found})
            else:
                reps.append({"file": f} | scrub.scrub(f, terms, backup=not a.no_backup))
        _emit(reps, a.json)
        return 3 if a.check and any(r["found"] for r in reps) else 0
    if a.action == "deliver":
        import hashlib
        from .core.pipeline import Pipeline
        reps = []
        for f in a.files:
            key = hashlib.sha256(str(Path(f).resolve()).lower().encode()).hexdigest()[:12]
            pipe = Pipeline.load(PIPE_DIR / "office-deliver.yaml", overrides={"file": f, "no_backup": "1" if a.no_backup else ""},
                                 state_dir=settings.state_root() / "state" / "office-deliver" / key)
            reps.append({"file": f} | pipe.run(force=True))

        def show(rs):
            for r in rs:
                print(f"{'SAFE TO SEND' if r['ok'] else 'NOT SAFE'}  {r['file']}")
                for st in r["stages"]:
                    res = st.get("result") or {}
                    print(f"  {st['status']:<15} {st['id']}: {res.get('detail', '') if isinstance(res, dict) else ''}")
        _emit(reps, a.json, show)
        return 0 if all(r["ok"] for r in reps) else 3
    return 2


def screen_command(a, log, argv=None):
    """The pipeline command line for a screen session: this same run without --screen, every word quoted."""
    import shlex
    argv = list(argv if argv is not None else sys.argv[1:])
    out, skip = [], False
    for x in argv:
        if skip:
            skip = False
            continue
        if x == "--screen":
            skip = True
            continue
        if x.startswith("--screen="):
            continue
        out.append(x)
    inner = " ".join(shlex.quote(x) for x in [settings.self_cmd()] + out)
    return f"{inner} > {shlex.quote(str(log))} 2>&1; echo \"pipeline exit $?\" >> {shlex.quote(str(log))}"


def _pipeline_in_screen(a):
    """Owner, 2026-10-15: the Firefox compile runs in screen, and the harness is told how. Long runs (a Firefox build is
    hours on the VAIO) must survive the terminal or the session that started them; the log is dated (an artifact)
    and the last line says the pipeline's exit status, so silence never looks like success."""
    import shutil
    import subprocess
    from fieldkit import proc as fkproc
    import time
    if not shutil.which("screen"):
        print("fieldkit pipeline: GNU screen is not installed (sudo apt install screen); nothing was started")
        return 2
    name = a.screen
    if fkproc.run(["screen", "-ls", name], capture_output=True, text=True).stdout.count(f".{name}\t"):
        print(f"fieldkit pipeline: a screen session named {name} is already running; nothing was started")
        return 2
    logs = settings.state_root() / "state" / "pipelines"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"{a.name}-{name}-{time.strftime('%y-%m-%d-%H-%M')}.log"
    cmd = screen_command(a, log)
    fkproc.run(["screen", "-dmS", name, "bash", "-c", cmd], check=True)
    print(f"started in screen session {name}\n  log:    {log}\n  watch:  tail -f {log}\n"
          f"  attach: screen -r {name}   (detach again with Ctrl-a d)\n  done when the log's last line is 'pipeline exit N'")
    return 0


def cmd_pipeline(a):
    from .core.pipeline import Pipeline
    if a.action == "list":
        rows = []
        for p in sorted(PIPE_DIR.glob("*.y*ml")):
            d = settings.read_file(p)
            rows.append({"name": d["name"], "stages": [s["id"] for s in d["stages"]], "description": d.get("description", "")})
        _emit(rows, a.json, lambda rs: [print(f"{r['name']:<18} {' > '.join(r['stages'])}") for r in rs])
        return 0
    path = _pipeline_path(a.name)
    if a.action == "run" and getattr(a, "screen", None) and not a.dry_run:
        return _pipeline_in_screen(a)
    strict = a.action == "run" and not a.dry_run
    pl = Pipeline.load(path, overrides=_vars(a.var), strict=strict)
    if a.action == "plan":
        _emit(pl.plan(), a.json, lambda p: [print(f"{s['id']:<14} {'here' if s['runs_here'] else 'NOT HERE':<9} "
                                                 f"{s['platforms']}  last={s['last_status']}  "
                                                 f"{s['run'].get('cmd') or s['run'].get('python')}") for s in p["stages"]])
        return 0
    if a.action == "status":
        _emit(pl.state(), a.json)
        return 0
    if a.action == "reset":
        pl.reset(a.stage)
        _emit({"reset": a.stage or "all"}, a.json)
        return 0
    rep = pl.run(only=a.only, start=a.start, dry_run=a.dry_run, force=a.force)

    def human(r):
        for s in r["stages"]:
            res = s.get("result") if isinstance(s.get("result"), dict) else {}
            print(f"{s['id']:<14} {s['status']:<18} {s.get('detail') or res.get('detail') or ''}")
            for v in s.get("verify", []):
                print(f"               {v}")
            if s.get("triage"):
                t = s["triage"]
                print(f"               triage: {t['verdict']}")
                for m in t["matches"]:
                    print(f"                 {m['id']}: {m['cause']}\n                 fix: {m['fix']}")
        print(f"\n{'OK' if r['ok'] else 'STOPPED at ' + str(r.get('stopped_at'))}")
    _emit(rep, a.json, human)
    return 0 if rep["ok"] else 3


def cmd_triage_kind(a):
    """triage self-test|checks --kind install|release: the stored checks of a failure kind."""
    from .build import failure_checks
    if a.kind not in ("install", "release"):
        print("triage self-test|checks needs --kind install or --kind release")
        return 2
    if a.log == "self-test":
        ok, rows = failure_checks.self_test(a.kind)
        _emit({"ok": ok, "kind": a.kind, "rows": rows}, a.json, lambda r: (
            [print(f"{'PASS' if x['ok'] else 'FAIL'} {a.kind}/{x['id']}: {x['why']}") for x in r["rows"]],
            print(f"triage self-test --kind {a.kind}: {'OK' if r['ok'] else 'FAILED'}")))
        return 0 if ok else 3
    ctx = {k: v for k, v in (("home", a.home), ("root", a.root or "."), ("branch", a.branch)) if v}
    hits = failure_checks.run(a.kind, ctx)
    _emit({"kind": a.kind, "hits": hits}, a.json, lambda r: print(
        chr(10).join(failure_checks.lines(r["hits"])) or f"{a.kind}: every stored check is clean"))
    return 3 if hits else 0


def cmd_triage(a):
    if a.log in ("self-test", "checks"):
        return cmd_triage_kind(a)
    from .build import triage
    rep = triage.triage_file(a.log, a.set)

    def human(r):
        print(f"log: {r['log']}\nerror lines: {r['error_count']}   verdict: {r['verdict'].upper()}")
        for e in r["errors"][:10]:
            print(f"  [{e['kind']}] {e['line'][:160]}")
        for m in r["matches"]:
            print(f"\n  KNOWN {m['id']} ({m['set']}){'  [check: ' + m['check'] + ']' if m.get('check') else ''}"
                  f"\n    cause: {m['cause']}\n    fix:   {m['fix']}")
        if r.get("stub"):
            print("\n  New failure. Add to the signature set:\n" + r["stub"])
        if r.get("hint"):
            print("\n  " + r["hint"])
    _emit(rep, a.json, human)
    return 0 if rep["verdict"] == "known" else 3


def cmd_pyliterals(a):
    from .build import pyliterals
    return pyliterals.main(a.files + (["--apply"] if a.apply else []) + (["--json"] if a.json else []))


def cmd_pycache(a):
    from . import pycache
    return pycache.run(a.action, a.args + (["--json"] if a.json else []))


def cmd_repair(a):
    from . import repair
    return repair.run(a.action, a.args + (["--json"] if a.json else []))


def cmd_triage_learn(a):
    from .build import review_fix
    if a.audit:
        rows = review_fix.audit(a.set)
        _emit({"rows": rows}, a.json, lambda r: [print(f"{'ok  ' if x['ok'] else 'FAIL'} {x['set']}/{x['id']}: {x['why']}")
                                                  for x in r["rows"]] or print("no signature stores a log line yet"))
        return 3 if any(not x["ok"] for x in rows) else 0
    need = ("id", "pattern", "cause", "fix", "log_line")
    if a.set == "auto" or any(not getattr(a, k) for k in need):
        print("triage-learn needs --set (a real set) and " + ", ".join("--" + k.replace("_", "-") for k in need))
        return 2
    res = review_fix.learn(a.set, a.id, a.pattern, a.cause, a.fix, a.log_line, a.check, a.repair or None)
    _emit(res, a.json, lambda r: print(f"recorded {r['id']} in {r['file']}" if r["ok"] else f"NOT recorded: {r['why']}"))
    return 0 if res["ok"] else 3


def cmd_privacy(a):
    from .core import privacy
    if a.action == "install-hook":
        # privacy install-hook REPO...: every push of that repository is scanned as pushed (pre-push hook)
        from .core import settings as _st
        for p in a.paths:
            print(f"installed: {privacy.install_hook(p, _st.self_cmd())}")
        return 0
    if a.action == "push-check":
        # privacy push-check REPO --range A..B: exactly what a push publishes; browser profile data always fails
        if not a.range:
            print("push-check needs --range A..B (the pre-push hook passes it)")
            return 2
        r = privacy.push_check(a.paths[0], a.range)
        try:                       # R9: a placeholder or personal email on a commit being pushed is credited to a stranger
            from .method import identity
            bad = identity.check_range(a.paths[0], a.range)
        except Exception as e:  # noqa: BLE001 - what could not be read is one more finding, beside the others
            bad = [f"identity not checked: {e}"]
        if bad:
            r["report"]["(commit identity)"] = [{"line": 0, "kind": "commit-identity", "excerpt": b[:100]} for b in bad[:20]]
        for f, hits in r["report"].items():
            print(f)
            for h in hits[:20]:
                print(f"   line {h['line']:<5} {h['kind']:<30} {h['excerpt']}")
        if r["profile"]:
            print(f"BROWSER PROFILE DATA in {len(r['profile'])} file(s): bookmarks, history, cookies, passwords or "
                  "sessions are never published. Remove them from the commits (and add them to .gitignore).")
        from .core import scanlist
        print(scanlist.count_line("privacy-push-check", sum(len(h) for h in r["report"].values()),
              f"PUSH-CHECK {'REFUSED' if r['report'] else 'CLEAN'}: {sum(len(h) for h in r['report'].values())} "
              f"finding(s) in {len(r['report'])} of {r['files']} pushed file(s), range {a.range}",
              scanlist.findings_rows(r["report"])) if r["report"] else
              f"PUSH-CHECK CLEAN: 0 finding(s) in 0 of {r['files']} pushed file(s), range {a.range}")
        if not r["files"]:
            print("  (the range publishes no file: only deletions or nothing)")
        return 3 if r["report"] else 0
    rep = {}
    # count what was EXAMINED, not only what was flagged. "0 findings in 0
    # files" reads as "nothing was scanned", which is the one thing a privacy
    # gate must never be mistaken for. It misled a reader into reporting a
    # vacuous pass twice on 2026-10-13; the scan had in fact examined 662 files.
    # The count comes BACK from the scanner, which is the only thing that knows
    # which files it opened. Counting a.paths here instead reported "out of 1
    # file(s) scanned" for a folder of five (found 2026-10-13, same day as the
    # message was added, by reading its own output on this release's notes).
    counted = []
    for p in a.paths:
        # a git checkout is scanned as git would publish it unless --all says otherwise (2026-10-19: `privacy scan .`
        # in Fieldkit walked the ignored state/ folder - leak-gate build copies and packet captures - for three hours
        # at a full core; survey.py already scanned repositories this way)
        git_only = a.git or (Path(p).is_dir() and (Path(p) / ".git").exists() and not getattr(a, "all", False))
        if git_only and not a.git and not a.json:
            print(f"  {p}: a git checkout - scanning what git would publish (--all scans every file, ignored ones too)")
        rep.update(privacy.scan_path(p, git_only=git_only, examined=counted,
                                     allow_paths=a.allow_paths, allow_emails=a.allow_emails))
    examined = sum(counted)
    if getattr(a, "images", False):
        from .image import ocr as image_ocr
        rep.update(image_ocr.scan_images(a.paths, git_only=a.git))

    def human(r):
        for f, hits in r.items():
            print(f)
            for h in hits[:20]:
                print(f"   line {h['line']:<5} {h['kind']:<26} {h['excerpt']}")
        scope = "git would publish" if a.git else "scanned"
        from .core import scanlist
        n = sum(len(h) for h in r.values())
        line = f"\n{n} finding(s) in {len(r)} file(s), out of {examined} file(s) {scope}"
        print(scanlist.count_line("privacy-scan", n, line, scanlist.findings_rows(r)) if r else line)
        if not r and not examined:
            print("NOTHING WAS EXAMINED. That is not a pass: check the path and whether "
                  "--git is excluding everything.")
    _emit(rep, a.json, human)
    return 3 if rep else 0


def cmd_gather(a):
    from . import gather
    rows = gather.gather(only=a.only, offline=a.offline, check=a.check, test=a.test)

    def human(rows):
        for r in rows:
            if a.test:
                if r["ok"] is None:
                    print(f"{r['name']:<28} no tests")
                for run in r["runs"]:
                    print(f"{r['name']:<28} {'PASS' if run['ok'] else 'FAIL'}  {run['cmd']:<52} {(run['tail'] or [''])[-1][:70]}")
                continue
            if "error" in r:
                print(f"{r['name']:<28} ERROR  {r['error']}")
            elif a.check:
                extra = "" if r["status"] == "in-sync" else "  " + ", ".join(
                    f"{k}={len(v)}" for k, v in r.items() if isinstance(v, list) and v)
                print(f"{r['name']:<28} {r['status']}{extra}")
            else:
                warn = []
                if r["compile_errors"]:
                    warn.append(f"{len(r['compile_errors'])} .py do not compile")
                if r["privacy_findings"]:
                    warn.append(f"privacy findings in {len(r['privacy_findings'])} file(s)")
                print(f"{r['name']:<28} {r['files']:>4} files  @{r['commit'] or 'local':<9} {'; '.join(warn)}")
    _emit(rows, a.json, human)
    bad = [r for r in rows if "error" in r or r.get("status") == "drift" or r.get("compile_errors") or r.get("ok") is False]
    return 3 if bad else 0


def cmd_harvest(a):
    from . import gather, harvest
    root = Path(a.root) if a.root else gather.TOOLBOX
    out = Path(a.out) if a.out else settings.ROOT / "harvest"
    if a.find:
        idx_file = out / "harvest.json"
        index = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.is_file() else harvest.build(root)
        hits = harvest.find(index, " ".join(a.find), limit=a.limit)
        def human(hs):
            for h in hs:
                print(f"{h['score']:>3}  {h['id']}")
                print(f"     {h['title'][:110]}")
            if not hs:
                print("no match")
        _emit(hits, a.json, human)
        return 0 if hits else 3
    index = harvest.build(root)
    out.mkdir(parents=True, exist_ok=True)
    (out / "harvest.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "HARVEST.md").write_text(harvest.to_markdown(index), encoding="utf-8")
    tools = [e for e in index if not e["is_test"]]
    summary = {"scripts": len(tools), "tests": len(index) - len(tools),
               "undocumented": sum(1 for e in tools if not e["title"]),
               "not_portable": sum(1 for e in tools if not e["portable"]),
               "out": str(out)}
    _emit(summary, a.json)
    return 0


def _inputs(pairs):
    """--input k=v (repeatable). JSON values allowed: --input size=3 --input tags='["a","b"]' --input v=true."""
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"--input needs name=value, got {p!r}")
        k, v = p.split("=", 1)
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def cmd_agent(a):
    from . import agent
    try:
        if a.action == "discover":
            res = agent.discover(" ".join(a.args), include_drafts=a.include_drafts)
            def row(r):
                if r.get("kind") == "recipe":                  # read, never run: no safety, no inputs
                    return f"{'recipe':<9} {'read only':<12} {r['tool']:<34} {r['title'][:60]}"
                return (f"{r['trust']:<9} {str(r['safety']):<12} {r['tool']:<34} "
                        f"{r['title'][:60]}  [{', '.join(r['inputs'])}]")
            _emit(res, a.json, lambda rs: [print(row(r)) for r in rs]
                  or (None if rs else print("no reviewed tool fits; try other words or --include-drafts")))
            return 0 if res else 3
        if a.action == "describe":
            _emit(agent.describe(a.args[0]), a.json)
            return 0
        if a.action == "undo":
            res = agent.undo(a.args[0], approve=getattr(a, "approve", False))
            _emit(res, a.json, lambda r: print(chr(10).join(r["answer"])))
            return 0
        rec = agent.run(a.args[0], _inputs(a.input), mode=a.mode, approve=a.approve)
        _emit(rec, a.json, lambda r: print(chr(10).join(r["answer"])))
        return 0 if rec.get("ok") and rec.get("verified") is not False else 3
    except agent.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3


def cmd_release(a):
    from . import release
    if a.action == "page":
        from .build import relpage
        if not a.src or not a.dir:
            print("REFUSED: page needs --src REPO and --dir FOLDER-WITH-SHA256SUMS")
            return 2
        try:
            page = relpage.compose(a.src, a.spec, a.dir, a.commit)
        except ValueError as e:
            print(f"REFUSED: {e}")
            return 2
        if not a.out:
            print(page, end="")
            return 0
        from pathlib import Path
        Path(a.out).write_text(page, encoding="utf-8", newline="\n")
        print(f"{a.out}: {len(page):,} chars" + chr(10) + f"NEXT: fieldkit ship gh-release {a.spec} -- --title ... "
              f"--notes-file {a.out} FILES...")
        return 0
    if a.action in ("init", "prove-local", "checklist"):
        return _release_installer(a)
    if a.action in ("table", "verify", "candidate"):
        return _release_files(a)
    if a.action == "prove":
        ev, path = release.prove(a.spec)
        _emit({"evidence": str(path)} | ev, a.json, lambda e: print(
            f"{'PASSED' if ev['passed'] else 'FAILED'} on {ev['platform']} for {ev['name']} {ev['tag']} "
            f"(tree {ev['tree'][:12]})" + chr(10) + f"evidence: {path}" + chr(10) +
            "NEXT: bring this file back; `fieldkit release check` accepts it for this platform."))
        return 0 if ev["passed"] else 3
    r = release.before_publish(a.spec) if a.before_publish else release.check(a.spec)
    _emit(r, a.json, lambda r: print(chr(10).join(release.lines(r))))
    return 0 if r["clear"] else 3


def _release_installer(a):
    from pathlib import Path
    from .method import installproof, releasecandidate as rc, releaseinit
    try:
        if a.action == "checklist":
            print(load_yaml((Path(rc.__file__).with_name("installer_checklist.yaml")).read_text(encoding="utf-8"))["rule"])
            for kind, items in rc.checklist().items():
                print(kind + ":" + chr(10) + chr(10).join(f"  [ ] {k}: {v}" for k, v in items.items()))
            return 0
        if a.action == "init":
            local = dict(x.split("=", 1) for x in a.local)
            files = releaseinit.init(a.repo or ".", a.app, a.kinds.split(",") if a.kinds else None, local_hosts=local)
            print(chr(10).join(f"wrote {f}" for f in files) or "nothing to write: the files exist")
            print("NEXT: fieldkit ship release-ready vX.Y.Z")
            return 0
        if not (a.spec and a.host and a.installer and a.checks and a.version and a.out):
            print("REFUSED: prove-local needs TARGET --host H --installer F --checks F --version V --out F")
            return 2
        installproof.prove_local(Path(a.repo or "."), a.spec, a.host, a.version, a.installer, a.checks, a.out)
        print(f"local proof written: {a.out}" + chr(10) + "NEXT: add it to the candidate (local_proofs) and ship gh-release")
        return 0
    except (ValueError, OSError) as e:
        print(f"REFUSED: {e}")
        return 3


def _release_candidate(a, relfiles):
    from pathlib import Path
    if not (a.spec and a.repo and a.run_id and a.check and a.out):
        print("REFUSED: release candidate needs VERSION --repo OWNER/NAME --run-id RUN --check PAGE --out FOLDER")
        return 2
    policy = Path(a.dir or ".") / ".github" / "fieldkit-release.yaml"
    f = relfiles.candidate(a.spec, a.repo, a.run_id, a.check, a.out, policy)
    print(f"OK  {f}\nNEXT: fieldkit ship gh-release v{a.spec} -- --candidate {f}")
    return 0


def _release_table(a, relfiles):
    from pathlib import Path
    if a.check:
        folder = Path(a.dir) if a.dir else Path(a.spec).parent
        sums = relfiles.parse_sums(Path(a.spec))
        bad = relfiles.check_table(Path(a.check).read_text(encoding="utf-8"), sums,
                                   {n: (folder / n).stat().st_size for n in sums if (folder / n).is_file()})
        _emit({"ok": not bad, "problems": bad}, a.json, lambda r: print(
            "OK  the page's table matches " + Path(a.spec).name if not bad else
            chr(10).join(["FAILED  the page's table is not the measured one:"] + ["  " + x for x in bad])))
        return 0 if not bad else 3
    print(relfiles.table(a.spec, a.dir), end="")
    return 0


def _release_files(a):
    from pathlib import Path
    from .build import relfiles
    from .core import settings
    try:
        if a.action == "table":
            return _release_table(a, relfiles)
        if a.action == "candidate":
            return _release_candidate(a, relfiles)
        if not a.repo:
            print("REFUSED: verify needs --repo OWNER/NAME")
            return 2
        folder = Path(a.dir) if a.dir else (settings.state_root() / "state" / "release-verify" /
                                            f"{a.repo.replace('/', '_')}-{a.spec}-{time.strftime('%Y%m%d-%H%M%S')}")
        r = relfiles.verify(a.spec, a.repo, folder, dispatch=not a.no_dispatch, run_id=a.run_id, wait=a.wait,
                            xz_cap_mib=a.xz_cap_mib)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"REFUSED: {e}")
        return 2
    _emit(r, a.json, lambda r: print(chr(10).join(relfiles.lines(r))))
    return 0 if r["ok"] else 3


def cmd_mcp(a):
    from . import mcp
    mcp.serve()
    return 0


def cmd_cards(a):
    from .desk import cards
    if a.action == "rationale":
        from .desk import rationalecheck
        return rationalecheck.main((["--json"] if a.json else []) + (["--private"] if a.scope == "private" else []))
    if a.action == "distill":                          # G11.36: sort the local tools into publish, local, merge
        from .desk import distill
        return distill.main(as_json=a.json, write=a.write)
    if a.action in ("check", "draft"):
        from .desk import cardcheck
        try:
            if a.action == "draft":
                if not a.id:
                    raise FileNotFoundError("fieldkit cards draft FILE.py")
                print(cardcheck.draft(a.id), end="")
                return 0
            r = cardcheck.check(a.id)
        except (KeyError, FileNotFoundError) as e:
            print(f"REFUSED: {str(e).strip(chr(39))}")
            return 2
        _emit(r, a.json, lambda d: [print(f"FAIL {c['id']}\n" + "\n".join(f"     - {p}" for p in c["problems"]))
                                    for c in d["cards"]] and None or
              [print(f"note {n}") for n in d["not_here"]] and None or
              print(f"{d['checked']} card(s) checked, {d['failing']} failing"))
        return 0 if r["ok"] else 3
    if a.action == "adopt":
        r = cards.adopt(a.id or "", write=a.write)
        _emit({k: v for k, v in r.items() if k != "cards"}, a.json, lambda d: print(
            f"{d['adopted']} script(s) {'carded in local/tools.yaml' if d['written'] else 'would be carded'}"
            + "".join(f"\n  skipped {n}: {why}" for why, n in d["skipped"].items())
            + ("" if d["written"] else "\nNEXT: fieldkit cards adopt " + (a.id or "") + " --write")))
        return 0
    if a.action == "smoke":                           # G9.4: one check per card that cannot change anything
        from .desk import smoke
        rep = smoke.run(a.id, scope=a.scope, local=a.local)
        _emit(rep, a.json, lambda d: print(chr(10).join(smoke.lines(d))))
        return 3 if rep["counts"][smoke.FAIL] else 0
    if a.action == "commands":                        # G3.10: no command without a card
        from .desk import command_cards
        added = command_cards.write()[0] if a.write else []
        rows, missing, stale = command_cards.catalogue()
        _emit({"commands": len(rows) + len(missing), "missing": missing, "stale": stale, "added": added}, a.json,
              lambda d: print(f"{d['commands']} commands, {len(d['missing'])} without a card, {len(d['stale'])} line(s) "
                              "for commands that are gone"
                              + "".join(f"\n  {n}" for n in d["missing"] + d["stale"])
                              + ("\nNEXT: fieldkit cards commands --write" if d["missing"] or d["stale"] else "")))
        return 3 if missing or stale else 0
    results = cards.test_results()
    if a.action == "show":
        c = cards.one_card(a.id)                        # G19.154: one card is built alone, never every tool
        if not c:
            raise SystemExit(f"no card {a.id!r}; see: fieldkit cards list")
        c["trust"], c["trust_blockers"] = cards.trust(c, results)
        from .desk import card_debt
        c["example"] = card_debt.example(c)
        _emit(c, a.json)
        return 0
    all_c = cards.all_cards()
    if a.action == "export":
        # 2026-10-19: Gorilla OpenCode embeds this so it can match a person's request against Fieldkit's tools in
        # milliseconds, with no server start, and put the fitting names in front of a small model (Gemma answered
        # "no such tool" without searching). Reviewed or tested tools only: a draft is never suggested.
        out = cards.catalogue(all_c, results)
        if a.id:
            Path(a.id).write_bytes((json.dumps(out, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))  # LF on Windows too
            print(f"wrote {a.id}: {len(out['tools'])} tool(s) from Fieldkit {out['fieldkit_commit']}")
        else:
            print(json.dumps(out, indent=1, ensure_ascii=False))
        return 0
    rows = []
    for c in all_c:
        lvl, why = cards.trust(c, results)
        if a.level and lvl != a.level:
            continue
        rows.append({"id": c["id"], "level": lvl, "safety": c.get("safety"), "title": c.get("title", ""),
                     "blocker": why[0] if why else ""})

    def human(rows):
        for r in rows:
            print(f"{r['level']:<9} {str(r['safety']):<12} {r['id'][:56]:<56} {r['blocker'][:60]}")
        print(f"\n{len(rows)} card(s)")
    _emit(rows, a.json, human)
    return 0


def cmd_readiness(a):
    from .desk import readiness
    r = readiness.write_docs() if a.write_docs else readiness.report()
    out = {k: v for k, v in r.items() if k != "rows"}
    _emit(out, a.json, lambda o: print(chr(10).join(readiness.lines(r))))
    return 0


def cmd_recipes(a):
    """Recipes: how something was done before, to read and adapt (fieldkit/desk/recipes.py)."""
    from .desk import recipes
    if a.action == "check":
        problems = recipes.check()
        _emit({"problems": problems, "ok": not problems}, a.json,
              lambda o: print(chr(10).join(problems or [f"RECIPES OK: {len(recipes.load())} recipe(s) meet the contract"])))
        return 3 if problems else 0
    if a.action == "show":
        if not a.rest:
            print("fieldkit recipes show ID")
            return 2
        r = next((x for x in recipes.load() if x["id"] == a.rest[0]), None)
        if r is None:
            print(f"no recipe '{a.rest[0]}'. NEXT: fieldkit recipes list")
            return 2
        _emit(r, a.json, lambda o: print(recipes.text(r)))
        return 0
    if a.action == "capture":
        if len(a.rest) != 2:
            print("fieldkit recipes capture ID SOURCE")
            return 2
        recipes.capture(a.rest[0], a.rest[1])
        return 0
    rs = recipes.load()
    _emit(rs, a.json, lambda o: print(chr(10).join(
        [f"{r['id']:<34} {'published' if r['public'] else 'own':<9} {r.get('title', '')}" for r in rs]
        or ["no recipes yet"])))
    return 0


def _ap_modelcheck(r, a):
    """P143/P146: refuse a run that answered with another model; one line per run in state/autopilot/runs.jsonl."""
    from .lifecycle import modelcheck
    return modelcheck.checked(r, cwd=a.cwd, timeout=a.wall_minutes * 60 if a.wall_minutes else None)


def cmd_autopilot(a):
    from .autopilot import run, quiet
    if a.action in ("on", "off"):
        r = run.switch(a.action == "on", " ".join(a.rest))
    elif a.action == "stop":
        r = run.stop(" ".join(a.rest) or "the owner said stop")
    elif a.action == "resume":
        r = run.resume()
    elif a.action == "workspace":
        r = {"settings": str(run.workspace(a.rest[0] if a.rest else None))}
    elif a.action == "antigravity":
        if a.rest:
            r = run.agent_run("antigravity", " ".join(a.rest), cwd=a.cwd,
                              timeout=a.wall_minutes * 60 if a.wall_minutes else None,
                              model=a.model, thinking=getattr(a, "thinking", None))
            r = _ap_modelcheck(r, a)
        else:
            r = run.antigravity()
    elif a.action in ("agy", "gemini", "codex", "gorilla-opencode"):
        if not a.rest:
            print(f"autopilot {a.action} PROMPT [--cwd DIR] [--model MODEL] [--thinking LEVEL]")
            return 2
        r = run.agent_run(a.action, " ".join(a.rest), cwd=a.cwd, max_turns=a.max_turns or 10000,
                          timeout=a.wall_minutes * 60 if a.wall_minutes else None,
                          model=a.model, thinking=getattr(a, "thinking", None))
        r = _ap_modelcheck(r, a)
    elif a.action == "login":
        if "--check" in a.rest or "check" in a.rest:
            r = {"logged_in": run.logged_in(), "command": run.paste_command()}
        else:
            r = run.login()
    elif a.action == "claude":
        if not a.rest:
            print("autopilot claude PROMPT [--cwd DIR]")
            return 2
        from .lifecycle import models as _models
        ag_ok, ag_why = _models.agent_availability("claude", probe=True)        # (available, why): a tuple, not a dict
        if not ag_ok:
            print(json.dumps({"ok": False, "error": f"REFUSED: coding agent 'claude' is blocked ({ag_why})",
                              "choose": _models.CHOICE_PROMPT}, indent=1))
            return 3
        job_dir = a.job or os.environ.get("FIELDKIT_JOB_DIR")
        if job_dir:
            # a budgeted job: checkpoints, resumes, exit 75 = paused-resumable (fieldkit/autopilot/job.py)
            from .autopilot import job
            b = json.loads(os.environ.get("FIELDKIT_JOB_BUDGET") or "{}")
            b.update({k: v for k, v in (("turns", a.max_turns), ("wall_minutes", a.wall_minutes),
                                        ("cost_usd", a.cost_usd)) if v is not None})
            r = job.run_job(job_dir, " ".join(a.rest), a.cwd or os.getcwd(), budget=b, model=a.model,
                            max_continuations=int(os.environ.get("FIELDKIT_JOB_CONTINUATIONS") or a.max_continuations))
            print(json.dumps({k: v for k, v in r.items() if k != "checkpoint"}, indent=1, ensure_ascii=False))
            return r["rc"]
        r = run.claude(" ".join(a.rest), cwd=a.cwd, max_turns=a.max_turns or 10000,
                       timeout=a.wall_minutes * 60 if a.wall_minutes else None, model=a.model)
    elif a.action == "quiet" and getattr(a, "restore", False):
        print("started again: " + (", ".join(quiet.restore_units()) or "nothing was recorded"))
        return 0
    elif a.action == "quiet":
        rows = quiet.noisy(also=(int(a.hold),) if a.hold else ())
        for x in rows:
            print(f"  {x['name']:<32} PID {x['pid']:<7} sockets {x['net']:<3} {x.get('why', ''):<22} {x['exe']}")
        talking = []
        quiet.noisy(also=(int(a.hold),) if a.hold else (), talking_system=talking)
        for x in talking:
            print(f"  (system, not stopped) {x['name']:<20} PID {x['pid']:<7} sockets {x['net']:<3} {x['exe']}")
        if not a.apply:
            print(f"QUIET: {len(rows)} process(es) would be stopped (add --apply; --hold PID keeps them stopped)")
            return 0
        quiet.stop(rows)
        if a.hold or getattr(a, "minutes", None):
            from .autopilot.hardlines import STOP_FILE as _stop
            quiet.hold(a.hold, minutes=getattr(a, "minutes", None), stop_file=_stop)
        return 0
    else:
        r = run.status()
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 0 if r.get("ok", True) else 3


def cmd_inbox_door(a):
    """A bare `fk inbox` at the person's own terminal asks on its first screen; anywhere else it lists (owner
    2026-12-25: it listed, and told them to go and run something else)."""
    from .buildh import task
    bare = a.action is None
    a.action = a.action or "list"
    if bare and not (a.json or a.all) and task.owner_terminal():
        from . import review
        return review.main([])
    return cmd_inbox(a)


def cmd_inbox(a):
    from .autopilot import inbox
    if a.action == "add":
        if len(a.rest) < 2:
            print("inbox add TITLE WHY [COMMAND]")
            return 2
        ex = {k: getattr(a, "x_" + k, "") or "" for k in inbox.EXPLAIN}
        if not ex["story"]:
            ex["story"] = inbox.auto_story(a.rest[0], a.rest[1])
        if a.kind in inbox.OWNER_KINDS and not re.search(inbox.ZERO_REASON, ex["owner_only_because"]):
            miss = inbox.explain_missing(ex)
            if miss:
                print("inbox add: a hardline item must explain its impact in plain words. " + "; ".join(miss) + ". "
                      "Why: the owner decides with full context or not at all.")
                print("NEXT: add the flags, one plain sentence each; one complete example:")
                print("  " + inbox.example_add())
                return 2
        bad_cmd = inbox.command_problem(a.rest[2] if len(a.rest) > 2 else "")
        if bad_cmd:
            print("inbox add: not filed, " + bad_cmd + ".")
            print("NEXT: fix the COMMAND (fk what WORDS finds the right one) and add it again")
            return 2
        from .lifecycle import onestart
        from .method import undo
        how, old = (inbox.asked_before(a.rest[0]) if a.kind in inbox.OWNER_KINDS and not getattr(a, "changed", "")
                    else ("", None))
        if how == "similar":                              # the same question in other words (six times, 2026-12)
            print(f"ASKED BEFORE, IN OTHER WORDS: {inbox.answer_line(old)}")
            print(f"  that item's title: {old.get('title')}")
            print("NOT added for the owner. If yours is the same question, act on that answer.")
            print('NEXT: only if yours is another question or a fact changed, add it again with --changed "WHAT IS DIFFERENT"')
            return 3
        with undo.record("setting", [inbox.INBOX], journal=inbox.INBOX.parent / "undo",
                         what="of the owner inbox (a new item)"):
            it = onestart.guard_inbox(a.rest[0], a.rest[1], a.rest[2] if len(a.rest) > 2 else "") or \
                inbox.add(a.rest[0], a.rest[1], a.rest[2] if len(a.rest) > 2 else "", kind=a.kind, plan=a.plan or "",
                          what=a.what or "", if_approve=a.if_approve or "", if_leave=a.if_leave or "",
                          covers=a.covers or "", check=getattr(a, "check", ""), repo=a.item_repo or "", branch=a.branch or "", model=a.model or "",
                          snapshot=getattr(a, "snapshot", "") or "", platform=getattr(a, "platform", "") or "", changed=getattr(a, "changed", "") or "", options=a.option, recommend=a.recommended, plain=True, explain=ex)
        if it.get("routed") == "refused":                 # P54: the refusal first, then ONE complete example
            print("REFUSED: " + it["why"])
            print("NEXT: one complete example:\n  " + inbox.example_add())
            return 3
        if it.get("routed") == "answered":                # 2026-12-22: an answered question is not asked twice
            print(f"ALREADY ANSWERED: {it['asked_before']}")
            print("NOT added for the owner. Act on that answer.")
            print('NEXT: only if a fact changed since that answer, add it again with --changed "WHAT CHANGED"')
            return 3
        print(f"ADDED [{it.get('n')}]")                  # P54: the id is the first line, never buried in the JSON
        print(json.dumps(it, indent=1, ensure_ascii=False))
        if it.get("routed") == "zero":
            print("NOT an owner item: its only reason is a missing GitHub login or a refusal by the mandate. It went "
                  "to Zero, who does it; the review lists it under DONE FOR YOU.")
            return 0
        if it.get("mandate_approved"):
            print(f"APPROVED BY MANDATE ({it['mandate_approved']['why']}): a job for Zero, who does it and closes it "
                  f"with fieldkit inbox done {it['n']}")
        if it.get("routed") == "refused":
            print("REFUSED: " + it["why"])
            return 3
        if it.get("routed") == "ledger":
            print("NOT an owner item: routed to the agent ledger (only --kind hardline reaches the owner; owner, "
                  "2026-11-01: zero owner steps). Decide it yourself inside the rules and carry on.")
        _one_request_command(it)
        return 0
    if a.action == "explain":
        if not a.rest:
            print("inbox explain N --project P --touches T --plain W --approve-effect W --drop-effect W --leave-effect W --ties-to W "
                  "--worst-case W --undo W --story W --recommend W --owner-only-because W")
            return 2
        it, bad = inbox.explain(a.rest[0], **{k: getattr(a, "x_" + k, "") for k in inbox.EXPLAIN})
        if bad:
            print("inbox explain: " + bad)
            return 2
        print(f"item {it['n']} explained. NEXT: fk inbox show {it['n']}")
        return 0
    if a.action == "self-test":
        from .autopilot import inbox_selftest
        rc = inbox_selftest.run()
        print("NEXT: " + ("none, the owner inbox is empty by construction" if rc == 0 else
                          "fix the refusal named FAIL in fieldkit/autopilot/inbox.py or fieldkit/zero/net.py"))
        return rc
    if a.action == "ledger":
        rows = []
        if inbox.ledger_file().is_file():
            for line in inbox.ledger_file().read_text(encoding="utf-8").splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        for r in rows[-int(a.rest[0]) if a.rest else 0:] if rows else []:
            print(f"  {r.get('added')}  {r.get('kind'):<9} {r.get('title')}")
        print(f"agent ledger: {len(rows)} row(s) in {inbox.ledger_file()} (never shown to the owner)")
        return 0
    if a.action == "done":
        from . import review
        with review._journal("inbox-done", int(a.rest[0])):
            rest = list(a.rest[1:])
            code = 0
            if "--exit" in rest:
                i = rest.index("--exit")
                code = int(rest[i + 1]) if i + 1 < len(rest) else 1
                del rest[i:i + 2]
            r = inbox.done(int(a.rest[0]), " ".join(rest), exit_code=code)
        print(json.dumps(r, indent=1))
        if code:
            print(f"NOT closed: the command failed (exit {code}). {r['next_step']}")
        return 0
    its = inbox.items(None if a.all else "open")
    if getattr(a, "x_project", None):                    # G15.50: list --project P keeps one project's items
        its = inbox.for_project(its, a.x_project)
    if a.action == "show" and a.rest:
        its = [i for i in inbox.items(None) if i["n"] == int(a.rest[0])]
        if getattr(a, "json", False):
            print(json.dumps(its, indent=1, ensure_ascii=False))
        elif its:
            from .autopilot import inbox_card
            from . import review
            page = inbox_card.painted(inbox_card.card(its[0], here=False, can=not review.no_answer_here()),
                                      inbox_card.use_color())
            if its[0].get("state") == "open":
                _answer_inbox(its[0]["n"], page)         # paged by the answer path: `a` on page 1 is the yes
            else:
                print("\n".join(page))
        else:
            print(f"No item {a.rest[0]}. Copy this:\n  fk inbox")
        return 0
    if not a.all and not getattr(a, "json", False):
        _answer_inbox(text=inbox.lines(its))             # the answer path prints the list, page by page
    else:
        print("\n".join(inbox.lines(its)))
    return 0


def _one_request_command(it):
    """What an agent hands to the person for this request (owner, 2026-12-24)."""
    if it.get("state") == "open" and not it.get("mandate_approved"):
        print(f"GIVE THE OWNER this command, it opens this request alone: fk inbox show {it['n']}\n"
              "Never the whole list for one request: a key pressed twice there answers the others.")


def _answer_inbox(n=None, text=None):
    from . import ideas, review, typedyes
    try:
        if n is not None and typedyes.answer(n) is not None:
            return
        review.answer_inbox(n, text=text, index=n is None)
    except (review.Refused, ideas.Refused) as ex:
        review.say_error(f"fk inbox: {ex}")


def cmd_publish(a):
    from .autopilot import inbox
    if getattr(a, "sums", None):
        for l in inbox.write_sums(a.asset, a.sums):
            print("  " + l)
        print(f"written: {a.sums} (add it with --asset; publish checks it against every file)")
        return 0
    return inbox.publish(a.repo, a.release, a.notes, a.asset, dry_run=a.dry_run)


def cmd_telemetry(a):
    """fieldkit telemetry scan PATH | machine [--fix OUT.ps1] (fieldkit/core/telemetry.py; owner rule 2026-10-18)."""
    from .core import telemetry as tm
    if a.action == "scan":
        r = tm.scan(a.path)
        if a.json:
            print(json.dumps(r, indent=1))
        else:
            for f in r["findings"]:
                print(f"  TELEMETRY {f['kind']:<9} {f['file']}:{f['line']}  {f['match']}  | {f['text'][:90]}")
            for f in r["marked"]:
                print(f"  marked    {f['kind']:<9} {f['file']}:{f['line']}  {f['match']}  (telemetry-ok on the line)")
            print(f"TELEMETRY SCAN: {len(r['findings'])} finding(s) in {r['files']} file(s); {len(r['marked'])} marked")
        bad = len(r["findings"])
        for exe in a.artifact:
            ar = tm.scan_artifact(exe)
            for f in ar["findings"]:
                print(f"  TELEMETRY {f['kind']:<9} {exe}: {f['match']} x{f['count']}")
            print(f"TELEMETRY ARTIFACT: {len(ar['findings'])} finding(s) in {exe} ({ar['bytes']} bytes)")
            bad += len(ar["findings"])
        return 3 if bad else 0
    rows = tm.machine_rows()
    for r in rows:
        print(f"  [{'ok' if r['ok'] else 'OPEN'}] {r['check']}: {r['evidence']}")
    open_ = [r for r in rows if not r["ok"]]
    print(f"TELEMETRY MACHINE: {len(rows) - len(open_)} of {len(rows)} closed")
    if a.fix:
        Path(a.fix).write_text(tm.fix_script(rows), encoding="utf-8")
        print(f"fix script written: {a.fix} (run it elevated; it backs up, checks itself and ends with a verdict line)")
    return 3 if open_ else 0


def cmd_eta(a):
    from .core import eta
    x = a.args
    if a.action == "calibrate":
        from .core import calibrate
        from .thermal.buildguard import BuildRefused
        try:
            r, p = calibrate.calibrate(minutes=a.minutes, quick=a.quick)
        except BuildRefused as e:
            print(f"REFUSED: {e}")
            return 2
        _emit(r, a.json, lambda o: print("\n".join(calibrate.lines(o, p))))
        return 3 if (r.get("governor") or {}).get("verdict") else 0
    if a.action == "record":
        eta.record(x[0], float(x[1]))
        return 0
    if a.action == "history":
        eta.import_build_logs()
        steps = [x[0]] if x else sorted({json.loads(l)["step"] for l in eta.HISTORY.read_text(encoding="utf-8").splitlines() if l.strip()}) if eta.HISTORY.is_file() else []
        for s in steps:
            print(f"  {s}: {[round(d / 60, 1) for d in eta.durations(s)]} min")
        return 0
    if a.action == "leakgate":
        if not x:
            print("usage: fieldkit eta leakgate <run folder> (the gate's run folder, printed when it starts)")
            return 2
        r = eta.leakgate(x[0])
    elif a.action == "build":
        r = eta.build(x[0] if x else "build", objdir=x[1] if len(x) > 1 else None)
    elif a.action == "delete":
        r = eta.delete(x[0])
    else:
        r = eta.copy(x[0], x[1])
    print(json.dumps(r, indent=1) if a.json else eta.human(r))
    return 0 if r["remaining_s"] is not None else 3


def cmd_runbook(a):
    return runbook_main(a.action, a.file, fix=not a.no_fix)


def runbook_main(action, file, fix=True):
    from .autopilot import runbook, run as aprun
    if action == "status":
        print("\n".join(runbook.lines(file)))
        return 0
    if action == "check":
        try:
            print("\n".join(runbook.check(file)))
        except ValueError as e:
            print(f"RUNBOOK CHECK: FAILED - {e}")
            return 3
        return 0
    if action == "start":
        from .buildh import window
        r = window.launch(["runbook", "run", str(Path(file).resolve())])
        print(f"started in its own window (PID {r.get('pid')}); log {r.get('log')}")
        return 0
    from .lifecycle import jobcard
    jobcard.hold_title(file)                           # the agent CLI renames the console to "claude"
    from .core import prepare                          # prepare first, execute second (P9): the runbook's own words
    if not prepare.gate(file):
        return 3
    claude = (lambda prompt, cwd=None: aprun.claude(prompt, cwd=cwd, max_turns=200, timeout=3600)) if fix else None
    r = runbook.run(file, claude=claude)
    print(json.dumps(r, indent=1))
    return 0 if r["ok"] else 75 if r["paused"] and not r["failed"] else 3


def cmd_goal(a):
    from .autopilot import goal
    x = a.args
    if a.action == "new":
        if not x:
            print("goal new ID --from SPEC.json | --objective TEXT --criterion CMD ...")
            return 2
        if a.from_file:
            spec = json.loads(Path(a.from_file).read_text(encoding="utf-8"))
            spec["id"] = x[0]
        else:
            spec = {"id": x[0], "objective": a.objective or "",
                    "criteria": [{"id": f"c{i}", "run": c} for i, c in enumerate(a.criterion, 1)],
                    "cwd": a.cwd or os.getcwd()}
        # owner 2026-10-27: a goal never asks the laptop for a whole suite; such a line becomes touched tests + CI green
        from .method import suitegate
        spec, warns = suitegate.mark_goal(spec)
        for w in warns:
            print(f"GOAL NEW: WARNING {w}")
        from .method import undo
        gd = goal.gdir(x[0])
        try:
            with undo.record("setting", [gd / n for n in ("goal.json", "state.json", "GOAL.md", "PREAPPROVALS.yaml")],
                             what=f"of the goal {x[0]}"):
                d = goal.new(spec, force=a.force)
        except ValueError as e:
            print(f"GOAL NEW: REFUSED - {e}")
            return 2
        print(f"GOAL NEW: {d}\n  read {d / 'GOAL.md'}; record decisions in {d / 'PREAPPROVALS.yaml'}, then "
              f"fieldkit goal approve {x[0]}; start: fieldkit goal run {x[0]}")
        return 0
    if a.action == "status":
        print("\n".join(goal.status_lines(x[0] if x else None)))
        return 0
    if a.action == "stop":
        gid = None if a.all else (x[0] if x else None)
        if not gid and not a.all:
            print("goal stop ID | --all [why]")
            return 2
        from .method import undo
        with undo.record("setting", [goal.gdir(g) / "STOP" for g in ([gid] if gid else goal.unfinished())],
                         what=f"of the goal stop ({gid or 'all'})"):
            stopped = goal.stop(gid, " ".join(x[1:]) or "the owner said stop")
        print("STOPPED: " + (", ".join(stopped) or "nothing"))
        return 0
    if a.action == "resume":
        if not x:
            print("goal resume ID WHY (only a goal the stall check blocked)")
            return 2
        from .method import undo
        with undo.record("setting", [goal.gdir(x[0]) / "state.json"], what=f"of the goal {x[0]} (resumed)"):
            ok, text = goal.resume(x[0], " ".join(x[1:]))
        print(("RESUMED: " if ok else "NOT RESUMED: ") + text)
        print(f"NEXT: fieldkit goal run {x[0]}" if ok else "NEXT: read fieldkit goal status " + x[0])
        return 0 if ok else 3
    if a.action == "approve":
        if not x:
            return 2
        from .method import undo
        with undo.record("bh-approve", [goal.gdir(x[0]) / "APPROVAL.json"], what=f"the pre-approvals of the goal {x[0]}"):
            return goal.approve(x[0])
    if a.action == "reverify":
        if len(x) < 2:
            print("goal reverify GOAL JOB (re-run one job's checks on a fresh origin/main tree and record the verdict)")
            return 2
        from .autopilot import goal_fresh
        ok, text = goal_fresh.reverify(x[0], x[1])
        print(text)
        print("NEXT: fieldkit goal status " + x[0] if ok else "NEXT: read the FAIL lines above; the worker's branch must be merged to origin/main")
        return 0 if ok else 3
    if a.action == "report":
        goal.report(x[0])
        print((goal.gdir(x[0]) / "REPORT.md").read_text(encoding="utf-8"))
        return 0
    if a.action == "supervisor-script":
        if sys.platform != "win32":
            out = Path(x[0] if x else goal.GOALS / "register-goal-supervisor.sh")
            out.parent.mkdir(parents=True, exist_ok=True)
            sh, svc, tmr = goal.supervisor_script_linux(out)
            print(f"written: {sh}, {svc}, {tmr}\n  the owner runs it once: sh \"{sh}\"")
            return 0
        out = Path(x[0] if x else goal.GOALS / "register-goal-supervisor.ps1")
        ps, xml = goal.supervisor_script(out)
        print(f"written: {ps} and {xml}\n  the owner runs it once: powershell -NoProfile -ExecutionPolicy Bypass -File \"{ps}\"")
        return 0
    if a.action == "run":
        from .lifecycle import onestart
        onestart.at_start("goal", job=x[0] if x else "")
    if x and not a.once:                                # prepare first, execute second (P9): the goal's own words
        from .core import prepare
        g = Path(goal.GOALS) / x[0] / "goal.json"
        if not prepare.gate(g.read_text(encoding="utf-8", errors="replace") if g and g.is_file() else x[0]):
            return 3
    return goal.supervise(x or None, once=a.once)


def cmd_sync(a):
    from .core import sync
    code = sync.from_source(sync.words_of(a))              # a wheel holds no rules, hooks or skills: its source folder does the work
    if code is not None:
        return code
    from . import refusals                      # P23: the refusals ledger of both computers meets at every sync
    refusals.sync_quiet()
    rows = sync.run(do_apply=a.apply, extra=a.repo, fetch=not a.no_fetch)
    print(json.dumps(sync.as_json(rows), indent=1) if getattr(a, "json", False) else "\n".join(sync.lines(rows)))
    if a.apply:                                 # an update also swaps a hook that speaks on every turn end
        try:
            from .voice import hook as vh
            said = vh.after_update()
        except Exception as e:  # noqa: BLE001 - the update itself succeeded
            said = f"voice: hooks not checked ({e}); run fieldkit doctor --install"
        if said and not getattr(a, "json", False):
            print(said)
    return sync.exit_code(rows)


def cmd_sweep(a):
    from .desk import sweep, registry
    rows = sweep.scan()
    out = {"rows": rows, "summary": sweep.summary(rows)}
    if a.run_tests:
        ids = sorted({i for r in rows for i in r["cards"]})
        out["tests"] = registry.check(run_tests=True, only=ids) if ids else []
        rows = sweep.scan()
        out["rows"], out["summary"] = rows, sweep.summary(rows)

    def human(o):
        print(chr(10).join(sweep.lines(o["rows"])))
        for tr in o.get("tests", []):
            print(f"test {tr.get('id')}: {'ok' if tr.get('test_ok') else 'FAILED'}" + ("" if tr.get('test_ok') else " " + " | ".join(tr.get('test_tail') or [])))
    _emit(out, a.json, human)
    return sweep.exit_code(rows)


def cmd_guard(a):
    from .thermal import buildguard
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        print("usage: fieldkit guard -- CMD ...   (e.g. fieldkit guard -- cargo build --release)")
        return 2
    return buildguard.run(cmd)


def cmd_adopt(a):
    from .desk import adopt
    if a.finish:
        rows = adopt.finish(do_apply=a.apply)
        _emit({"old_copies": rows}, a.json, lambda o: print(chr(10).join(
            f"{'removed' if r['removed'] else ('in use by PID ' + ','.join(map(str, r['running'])) if r['running'] else 'removable')}  {r['folder']}"
            for r in o["old_copies"]) or "no old copies of adopted tools"))
        return 0
    if not a.names:
        print("name the folder(s) under Documents/Scripts to adopt, or --finish")
        return 2
    p = adopt.plan(a.names, into=a.into)
    if not a.apply or not p.get("ok"):
        _emit(p, a.json, lambda o: print(chr(10).join(adopt.lines(o)) + ("" if not o.get("ok") else
                                                                            chr(10) + "NEXT: the same command with --apply")))
        return 0 if p.get("ok") else 2
    r = adopt.apply(p, run_tests=not a.no_tests)
    _emit(r, a.json, lambda o: print(json.dumps(o, indent=1, default=str)))
    return 0 if r.get("ok") else 1


def cmd_next(a):
    from .core import next as nxt
    from .core.pipeline import Pipeline
    d = nxt.decide(Pipeline.load(_pipeline_path(a.name), overrides=_vars(a.var), strict=False))
    _emit(d, a.json, lambda d: print(chr(10).join(nxt.lines(d))))
    return {"DO": 0, "DONE": 0}.get(d["kind"], 3)


def cmd_refcheck(a):
    from .build import refcheck
    if a.rule == "manifest":
        r = refcheck.check_manifest(a.target, a.base)
    elif a.rule == "markdown":
        r = refcheck.check_markdown(a.target)
    elif a.rule == "python":
        r = refcheck.check_python(a.target)
    else:
        if not a.pattern:
            raise SystemExit("refcheck regex needs --pattern with one capture group")
        r = refcheck.check_regex(a.target, a.pattern, a.glob)
    _emit(r, a.json, lambda r: [print(line) for line in refcheck.lines(r)])
    return 0 if r["ok"] else 3


def cmd_snapshot(a):
    from .core import snapshot
    if a.action == "list":
        rows = sorted(p.stem for p in snapshot.SNAP_DIR.glob("*.json")) if snapshot.SNAP_DIR.is_dir() else []
        _emit(rows, a.json, lambda rs: [print(r) for r in rs] or (print("no snapshots") if not rs else None))
        return 0
    if a.action == "take":
        if not a.names or len(a.names) != 1:
            raise SystemExit("snapshot take needs one NAME")
        parts = [p for p in ("services", "tasks", "programs", "processes") if getattr(a, p)]
        if not a.path and not parts:
            raise SystemExit("say what to record: --path DIR and/or --services --tasks --programs --processes")
        try:
            out = snapshot.take(a.names[0], a.path or [], parts)
        except ValueError as e:
            raise SystemExit(f"fieldkit: {e}")
        _emit({"snapshot": str(out)}, a.json)
        return 0
    if not a.names or len(a.names) != 2:
        raise SystemExit("snapshot diff needs two names: BEFORE AFTER")
    try:
        d = snapshot.diff(*a.names)
    except ValueError as e:
        raise SystemExit(f"fieldkit: {e}")
    _emit(d, a.json, lambda d: print(chr(10).join(snapshot.summary_lines(d))))
    return 3 if d else 0


def cmd_lifecycle(a):
    from .build import lifecycle
    try:
        r = lifecycle.run(a.spec, approve=a.approve)
    except PermissionError as e:
        raise SystemExit(str(e))
    _emit(r, a.json, lambda r: print(chr(10).join(lifecycle.lines(r))))
    return 0 if r["clean"] else 3


def cmd_exam(a):
    from .exam import runner
    out = Path(a.out) if a.out else settings.ROOT / "exam-results"
    if a.action == "report":
        recs = []
        for p in sorted(out.rglob("*.json")):
            rec = json.loads(p.read_text(encoding="utf-8"))
            rec.setdefault("run", p.parent.name)          # results from before runs were named
            recs.append(rec)
    else:
        from .exam import guard                         # I-61: no big model load on a busy computer
        recs = []
        for m in a.model:
            st = guard.before(m, a.base)
            if not st["ok"]:
                print(f"REFUSED: {st['why']}\nNEXT: fieldkit who memory")
                return 3
            print(f"  memory check: {st['why']}")
            try:
                recs += runner.run(m, toolsets=a.toolset, task_ids=a.task, base=a.base, out_dir=out,
                                   max_rounds=a.max_rounds)
            finally:
                print(f"  after the run: {guard.after(m, st)}")
    rows = runner.summary(recs)

    def human(rows):
        print()
        print(f"{'run':<22} {'model':<30} {'toolset':<7} {'passed':<8} {'prompt tok':>10} {'seconds':>8} {'calls':>6} "
              f"{'fmt miss':>8} {'chose kit tool':>14}")
        for r in rows:
            chose = f"{r['chose_kit_tool']}/{r['tasks']}" if r["toolset"] == "kit" else "-"
            print(f"{r['run'][:22]:<22} {r['model'][:30]:<30} {r['toolset']:<7} "
                  f"{str(r['passed']) + '/' + str(r['tasks']):<8} "
                  f"{r['prompt_tokens']:>10} {r['seconds']:>8.0f} {r['tool_calls']:>6} {r['format_misses']:>8} "
                  f"{chose:>14}")
    _emit(rows, a.json, human)
    return 0


def cmd_kernel(a):
    """P26: a kernel migration step (migrate-apply/check/verify) records what it does, like an emerge run or a
    Firefox migration: capture on at its start, off and distilled at its finish (a hand-set capture is left alone)."""
    if str(getattr(a, "action", "")).startswith("migrate-"):
        from .capture import loop
        with loop.job("kernel", a.action):
            return _cmd_kernel(a)
    return _cmd_kernel(a)


def _cmd_kernel(a):
    from .build import kernel
    if a.action == "migrate-apply":
        from .build import kmigrate
        r = kmigrate.apply(a.project, a.new)
        _emit(r, a.json, lambda d: print("\n".join(
            [f"wrote {n}" for n in d["written"]] + [f"ported {p}: {'; '.join(h)}" for p, h in d["ported"].items()]
            + [f"PROBLEM: {x}" for x in d["problems"]] + [("APPLIED" if d["ok"] else "NOTHING WRITTEN"), f"NEXT: {d['next']}"])))
        return 0 if r["ok"] else 3
    if a.action in ("migrate-check", "migrate-verify"):
        from .build import kmigrate
        if a.action == "migrate-check":
            r, human = kmigrate.check(a.project, a.old, a.new), kmigrate.check_lines
        else:
            r, human = kmigrate.verify(a.project, a.new, a.old_patches), kmigrate.verify_lines
        if a.out:
            Path(a.out).write_text("\n".join(human(r)) + "\n", encoding="utf-8")
        _emit(r, a.json, lambda d: print("\n".join(human(d))))
        return 0 if r["ok"] else 3
    if a.action == "localversion":
        _emit(kernel.localversion(a.base, a.tags, year_digits=a.year), a.json)
        return 0
    flags = kernel.fragment_from_injector(a.injector)
    if a.out:
        import yaml
        Path(a.out).write_text(yaml.safe_dump({"flags": flags}, sort_keys=False), encoding="utf-8")
    _emit({"flags": len(flags), "out": a.out} if a.out else {"flags": flags}, a.json)
    return 0


# -- parser ---------------------------------------------------------------------
WIFI_HELP = """\
fieldkit wifi: examples (the unified cross-platform equivalents follow below)
  fieldkit wifi doctor                       why the Wi-Fi is slow, from the hardware (Linux; Windows/macOS -> network diagnose)
  fieldkit wifi scan                         every network in range (Windows/macOS -> network scan)
  fieldkit wifi channels --band 5            which channel is clearest, and why
  fieldkit wifi channels --check 6           what overlaps channel 6
  fieldkit wifi card                         what this machine's radio can tune (Windows/macOS -> network radios)
  fieldkit wifi rate --mbps 2401             decode a reported link rate
  fieldkit wifi watch --ssid "MyHomeWiFi"    repeated signal samples
  fieldkit wifi devices                      devices on your own LAN (Windows, Linux, macOS)
  fieldkit wifi calibrate --at 2.0:-35 --at 8.0:-55   fit this building's path loss

"""
# the agent net's verbs (fieldkit/zero/net.py): `fieldkit net VERB` goes there; the network tool keeps its own verbs
ZERO_VERBS = ("status", "open", "establish", "rollcall", "sitrep", "checkin", "check", "comms", "time", "handover",
              "send", "ack", "log", "close", "doctor", "schedule", "task", "release", "orders")
# docs/METHODS.md: how the work gets done, as tools. name -> (module in fieldkit/method, one line)
METHODS = {
    "wait": ("wait", "wait on a condition, never on a clock (--until CMD --matches RE --timeout S)"),
    "mutate": ("mutate", "prove a test can fail: break a rule, run the test, restore the file (FILE --swap A B -- TEST)"),
    "regress": ("regress", "test failures by name before and after a change (record LABEL -- CMD; compare A B)"),
    "funcs": ("funcdiff", "the functions of a file or folder before and after an edit: MOVED, CHANGED with the parts, LOST, ADDED (BEFORE AFTER)"),
    "drift": ("drift", "does a committed generated file still match its generator? reports, never rewrites"),
    "merge-driver": ("mergedriver", "cards and generated indexes merged entry by entry, so two branches adding cards "
                                    "never conflict (check | install)"),
    "mcp-probe": ("mcp_probe", "speak MCP to a server as a client does: handshake, tools and their size, one call"),
    "mcp-remote": ("mcp_remote", "speak MCP to any remote HTTP/SSE server: inspect tools or run one-shot calls without installing it"),
    "i18n": ("i18n", "translation tables: complete, unique per language, every used string covered; disjoint word lists"),
    "ship": ("ship", "the git side of shipping: status, sync a squash-merged branch (merge -s ours), push, "
                     "merge into main only under a project mandate; never forces"),
    "ci-steps": ("cilocal", "the CI workflow's job for this OS, run in this tree: the step runner `fieldkit ship "
                            "ci-local` sends over the cable when GitHub's runner is down (--os --base --report)"),
    "lessons": ("lessons", "the lesson loop: CI failure signatures counted per commit; seen twice needs a gate "
                           "(record --log F | check | rate | causes | fixcheck)"),
    "strikes": ("strikes", "TWO STRIKES: only a PR's OWN red counts; 3 on one model climbs to the next stronger model, parked past the strongest allowed "
                           "(list | park ID | unpark ID | check BRANCH)"),
    "handover": ("handover", "fixes to someone else's tool as a handover: before/after, why, test, proof; checked to apply"),
    "survey": ("survey", "facts about a repository before reading it: languages, tests, licence, big files, privacy"),
    "flaky": ("flaky", "a test that fails sometimes: failure rate over fresh runs, the swallowed thread error, shared OS names (repeat TEST | log | scan)"),
    "canary": ("canary", "prove a CHECK can fail: a planted input it must flag, a clean control it must pass; a second witness reads the artifact (run | witness | list)"),
    "stranger": ("stranger", "download a project the way someone else would: fresh clone, venv and home folder, install, tests, cards ([REPO] [--ref R] [--keep])"),
    "release-cycle": ("releasecycle", "one release, the whole cycle, each stage proven by its artefact: audit, build, checksums, "
                                      "screenshots, notes, on-base, publish, verify-page, leftovers (PROJECT plan|next|run)"),
    "heal-round": ("healloop", "a self-healing build loop that cannot oscillate: one hypothesis per round; a round that "
                               "does not lower the error count is undone, its changes kept in the trash (start|end|status)"),
    "version-sync": ("versionsync", "every place a project states its version agrees, and the built program says the same (PATH [--expect V] [--binary EXE])"),
    "install": ("installverify", "a program is installed, purged or verified on Linux and Windows: binary, .desktop/.lnk, icons, caches, registry (verify PRODUCT | self-test | app SRC --name APP | purge APP)"),
    "default-terminal": ("default_terminal", "which program opens console windows on Windows: Windows Terminal or the old window, and its font (status | set wt|conhost|auto | font [FACE] | undo)"),
    "powertoys": ("powertoys", "PowerToys profiles: which modules are on (profile list | show NAME | apply NAME [--apply] | undo)"),
    "undo": ("undo", "one action journal and one undo for review, inbox, ideas and more: the last 10 actions in plain words, type a number to reverse one (last | N | --json)"),
    "xzcheck": ("xzcheck", "an xz archive (.xz, .tar.xz, a .deb's members) is as small as xz makes it and unpacks within a memory cap (FILE... [--cap-mib 128])"),
    "escalate": ("escalate", "Low effort first, a fresh high-effort retry only on a failed check (run | cache | ledger)"),
    "recyclebin": ("recyclebin", "Windows Recycle Bin viewer: list, preview, open, copy out, restore chosen items, never delete (list | preview | open | copy | restore | gui | install-explorer | uninstall-explorer)"),
    "trashmenu": ("trashmenu", "Windows 11 first right-click menu: Empty with Gorilla Trash... (build | install-admin | register | status)"),
    "programs": ("programs", "installed programs (PowerToys, Sysinternals, the rest on PATH) found and carded in their harness (find | cards [--apply])"),
}


class _Parser(argparse.ArgumentParser):
    """For a person (typed through `fk`): a wrong word shows ready examples in plain words, never the usage dump.
    Raw usage stays behind --help, and for programs (no FIELDKIT_PLAIN_USAGE) (finding 26)."""

    def error(self, message):
        if not os.environ.get("FIELDKIT_PLAIN_USAGE"):
            return super().error(message)
        first = (self.prog.split() + [""])[1] if " " in self.prog else ""
        path = Path(__file__).parent / "desk" / "usage_examples.yaml"
        examples = (load_yaml(path.read_text(encoding="utf-8")) or {}).get(first) or []
        print("That did not work. Ready examples:", file=sys.stderr)
        for one in examples:
            print(f"{one['say']}  {one['type']}", file=sys.stderr)
        print(f"Every option: fk {first} --help" if first else "Every option: fk --help", file=sys.stderr)
        raise SystemExit(2)

# A tool card that has no command of its own gets one here: `fieldkit NAME` is `fieldkit agent run NAME`, with the same
# safety rules. `fk integrate` writes the lines.
CARD_COMMANDS = {
    "bugreport": 'File, merge, amend and illustrate a bug report or feature request upstream, one step per verb',
    "catchup": 'Machine catch-up handover: repos (ahead/behind, token-free remotes), collect (memory, instructions, private tools, unpushed diffs/patches/untracked, bundles for repos with no remote), check (secrets fail it), public-check (Romanian text and private names before anything goes public), pack (verified zip to a stick, never overwrites)',
    "code-review": 'Run the installed static analysers on a folder or file and return verified findings as JSON (builds the target: trusted code only)',
    "code-review-doctor": "Which code analysers are installed for a project's languages, what is missing and how to install it",
    "debian-kernel-project": 'Kernel patches, audited config change-set, patch tooling, self-test (data for the debian-kernel pipeline)',
    "fk-aliases": 'fk: short plain-English names for long Fieldkit commands (fk machine, fk ready, fk mac ...); prints the full command before running it, so a person always sees what runs',
    "gpudecode": "Prove a browser decodes video on the GPU's video engine (Windows; an old Mac over SSH from Linux: mac-ab, mac-verdict): doctor (GPUs, drivers, the no-driver trap, which methods work), engines (engine number -> type; WPA node = engine + 1), live (built-in counters, no admin), trace (wpr, one UAC prompt) + export (wpaexporter) + verdict (VideoDecode packets per process, steady rate), adk plan/install (Windows Performance Toolkit only, Microsoft-signed, CEIP off)",
    "hdmi-tv-wake": 'Turn the TV on with a Wake-on-LAN packet',
    "install-ps1": 'Install Fieldkit on Windows without git (GitHub zip, private .venv, lean set, doctor --lean, INSTALLED.txt)',
    "install-sh": "Install Fieldkit on a macOS or Linux computer WITHOUT git, Homebrew or admin rights: GitHub's zip with curl (or a browser), a private environment in the folder, the lean set, the doctor, and a list of everything it did; asks before each download or install",
    "inventory": 'Count code, tests, config and skills per project folder',
    "linkcheck": 'A direct cable between two computers: setup (a private address, no gateway, no DNS; idempotent, read back), serve (the other end: TCP sink/source + UDP echo bound to one address, one allowed peer, idle stop), check PEER (speed, duplex, Energy Efficient Ethernet, RTT p50/p99/jitter/loss, TCP throughput both ways with its own sender, path MTU; one LINK line), status, doctor; Windows + Linux, standard library',
    "longpath": "Long paths by default for every tool that walks or deletes files - the extended-length form (Windows up to 32,767 characters), the platform's standard direct delete with links never followed, and the machine's long-path state (LongPathsEnabled, git core.longpaths)",
    "model-eval": 'Rank language models by honesty under pressure: runs scripted research tasks against paid model providers',
    "model-eval-grade": 'Score the saved model-eval runs offline: no model, no network, the same runs always get the same score',
    "rental-inventory-photos": 'Rental inventory for people who cannot type: sort, comment on and upload a tenant photos against a letting agent report (no argument: the steps in plain words)',
    "photokit": 'Old name of rental-inventory-photos (still runs)',
    "platform-check": "Hold every tool card's platforms to its tests; a new single-system card needs a port or a reason",
    "room": 'The shared room - every AI session on this machine sees what the others did on shared ground (commits, history changes, shared-file edits, process starts and stops, network and heavy steps, messages and owner approvals), written by a hook, not by memory',
    "sensors-gorilla": 'Terminal dashboard of every readable hardware sensor (Linux)',
    "thermal-profile-daemon": "Step the Sony VAIO's firmware fan profile (silent, balanced, performance, forced) with the temperature (Linux)",
    "toolrouter": "Tool router - a command that does by hand what a harness tool does (recursive file search, folder sizes, text search over a tree) is refused with the tool's command, for Claude Code and Antigravity",
    "videokit": 'Phone video: doctor (check/install + per-video VFR/HDR/rotation), analyse (cached, real timestamps), events/draft, shake/shakecompare (phase-correlation jitter), flow (freezes, hard joins), lock (OpenCV gimbal/tripod/similarity, streamed), render (best-second waits, per-segment stabiliser by measured jitter, dissolves, gamma, sharpen)',
    "wintrace": "Inspect your own Windows computer for intrusion, read-only, with Windows' own APIs (the Linux reflexes Windows lacks): ss (sockets + process + signer + hosted services; flags network-reachable listeners whose binary is not validly signed), fuser (who holds a file open, Restart Manager), modules (every DLL/EXE/.node mapped into a process and its signer), svc (services in a process), whodraws (windows in Z order; which windows of other processes lie over a process's window or sit at a point; no screenshots), opensnoop (files opened per process for N <= 120 s: Kernel-File ETW via logman, tracerpt to CSV, one UAC click), doctor",
}


def build_parser():
    ap = _Parser(prog="fieldkit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-V", "-v", "--version", action="version", version=f"fieldkit {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    sub.add_parser("host", parents=[common], help="what machine this is").set_defaults(fn=cmd_host)

    sub.add_parser("where", parents=[common], help="print the Fieldkit folder: cd (fieldkit where)").set_defaults(fn=cmd_where)

    dr = sub.add_parser("doctor", parents=[common], help="what this machine still needs, and the line that installs it")
    dr.add_argument("--lean", action="store_true", help="only the packages a small or old computer needs (requirements.json lean)")
    dr.add_argument("--probe", action="store_true", help="the machine itself and the way in (git or zip, lean or full)")
    dr.add_argument("--for", dest="pipeline", help="also the programs this pipeline needs (e.g. debian-kernel)")
    dr.add_argument("--install", action="store_true", help="Tab completion for fk and fieldkit in bash and PowerShell; "
                    "a voice hook that speaks on every turn becomes the quiet one")
    dr.add_argument("--wheel", action="store_true",
                    help="install Fieldkit as a wheel, not editable, so an agent in a sandbox (Antigravity) can import "
                         "it without WinError 5; the sandbox is not widened")
    dr.set_defaults(fn=cmd_doctor)

    bk = sub.add_parser("backup", parents=[common],
                        help="a complete, dated, verified zip of the Fieldkit folder (the folder is never guessed)")
    bk.add_argument("action", nargs="?", choices=["usb", "remind"],
                    help="usb: copy the newest backup to a USB stick and verify it there (never deletes anything on "
                         "the stick); remind: how old the last copy on a stick is")
    bk.add_argument("--to", help="the backup folder (default: backup.dir in fieldkit.local.json)")
    bk.add_argument("--from", dest="source", help="usb: the folder holding the backups (default: backup.dir)")
    bk.add_argument("--drive", help="usb: the stick's drive letter (Windows) or mount folder")
    bk.add_argument("--stick", help="usb: the folder of the stick, named directly")
    bk.add_argument("--check", action="store_true", help="usb: list the copies on the stick; change nothing")
    bk.add_argument("--quiet", action="store_true", help="remind: do not say it aloud")
    bk.set_defaults(fn=cmd_backup)

    cvp = sub.add_parser("cv", parents=[common], help="check a CV against fixed rules; ats FILE: will a job-board parser read it; export SPEC OUT.pdf: plain layout PDF; write CVs from the profile")
    cvp.add_argument("action", choices=["init", "import", "check", "render", "ats", "export"])
    cvp.add_argument("file", nargs="?", help="ats: the .docx/.pdf to check; export: the CV spec (YAML/JSON)")
    cvp.add_argument("out", nargs="?", help="export: the PDF to write (a plain DOCX is written beside it)")
    cvp.add_argument("--pt", type=float, default=10.5, help="export: font size in points (10.5 keeps most CVs to 2 pages)")
    cvp.add_argument("--trade", action="append", help="check: a trade's rules (driver, security, warehouse ...); "
                                                      "default: the trades the CV looks like")
    cvp.add_argument("--variant", help="render: which cv_variants entry of the profile")
    cvp.add_argument("--name", help="init: the candidate's full name (asked for, never assumed)")
    cvp.add_argument("--lang", choices=["en", "es", "pt", "it", "de", "ro"], help="English, Spanish, Portuguese, Italian, German or Romanian")
    cvp.set_defaults(fn=cmd_cv)

    jb = sub.add_parser("jobs", parents=[common], formatter_class=argparse.RawDescriptionHelpFormatter,
                        help="the UK job hunt: search official APIs, score, packs, tracking (never submits)",
                        description="run [--top N] [--no-search] | add JOBS.yaml | ingest-advert KEY --text-file F | "
                                    "verify KEY ... --note SRC | rescore | list | pack KEY | check-letter KEY | "
                                    "apply KEY | status KEY STATUS | takehome --gross N | salary TITLE | export F.csv\n"
                                    "exit: 0 ok, 2 bad input, 3 no source could search, 4 no API key, "
                                    "5 search errors, 6 letter sentence not approved")
    jb.add_argument("action", choices=["run", "add", "ingest-advert", "verify", "rescore", "list", "pack",
                                       "check-letter", "apply", "status", "takehome", "salary", "export"])
    jb.add_argument("key", nargs="?", help="the job key (reed:123, adzuna:456, manual:...), or a file for add/export")
    jb.add_argument("status", nargs="?", choices=["new", "shortlisted", "pack_ready", "submitted_by_user",
                                                  "interview", "offer", "rejected", "skipped"])
    jb.add_argument("--top", type=int, default=8)
    jb.add_argument("--no-search", action="store_true")
    jb.add_argument("--pension", type=float, default=0.0, help="employee pension %% (net pay arrangement)")
    jb.add_argument("--gross", type=float)
    jb.add_argument("--text-file")
    jb.add_argument("--apply-url")
    jb.add_argument("--salary-min", type=float)
    jb.add_argument("--salary-max", type=float)
    jb.add_argument("--closes")
    jb.add_argument("--note")
    jb.add_argument("--where")
    jb.add_argument("--all", action="store_true", help="list: also excluded jobs, with the reason")
    jb.add_argument("--min-score", type=int, default=0)
    jb.set_defaults(fn=cmd_jobs)

    sub.add_parser("signin", add_help=False,
                   help="list the coding agents installed here and open one's free-account sign-in, in your language "
                        "(fieldkit signin [NUMBER] [--lang N] [--run])").add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("deadend", add_help=False,
                   help="walk the first-run screens; fails when one ends with no key or command to go on "
                        "(fieldkit deadend)").add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("kit", add_help=False,
                   help="small stand-alone tools: file checks, instruction cost, network and TV triage (fieldkit kit)"
                   ).add_argument("args", nargs=argparse.REMAINDER)
    ic = sub.add_parser("icons", add_help=False,
                        help="crisp desktop icons: why they are soft, rebuild the icon cache, make and check .ico "
                             "(fieldkit icons --help)")
    ic.add_argument("args", nargs=argparse.REMAINDER)
    ic.set_defaults(fn=cmd_icons)
    gt = sub.add_parser("gtk-theme", add_help=False,
                        help="a GTK theme that changes when a window loses focus, or a fix that does not show: "
                             "unfocused colours and fades the user stylesheet misses, apps still on the old one "
                             "(fieldkit gtk-theme check)")
    gt.add_argument("args", nargs=argparse.REMAINDER)
    gt.set_defaults(fn=cmd_gtk_theme)
    lo = sub.add_parser("leftovers", add_help=False,
                        help="what removed packages, other desktops, VMs and old installs left behind on Linux "
                             "(login launchers, menu entries, user services, sessions): scan, clean, restore "
                             "(fieldkit leftovers scan)")
    lo.add_argument("args", nargs=argparse.REMAINDER)
    lo.set_defaults(fn=cmd_leftovers)
    fw = sub.add_parser("firmware", add_help=False,
                        help="does every device plugged in have the firmware its driver needs: failed loads from the "
                             "kernel log, built-in drivers included (fieldkit firmware check)")
    fw.add_argument("args", nargs=argparse.REMAINDER)
    fw.set_defaults(fn=cmd_firmware)
    mc = sub.add_parser("mac", add_help=False,
                        help="reach an old Mac over SSH: find it when its address changes, doctor, info, fix the ssh "
                             "alias, run a command on it (fieldkit mac doctor)")
    mc.add_argument("args", nargs=argparse.REMAINDER)
    mc.set_defaults(fn=cmd_mac)
    ma = sub.add_parser("macair", add_help=False,
                        help="Gorilla for the MacBook Air (old Intel Macs, macOS 10.13): status, preflight of the Mac "
                             "decisions, 11-inch budget, export the patch series, recreate, install, verify on the Mac")
    ma.add_argument("args", nargs=argparse.REMAINDER)
    ma.set_defaults(fn=cmd_macair)
    ff = sub.add_parser("firefox", add_help=False,
                        help="the one Firefox cookbook (Linux .deb, Windows, macOS 10.13): status, next, release, "
                             "handover VERSION --to windows|mac, lessons, knowledge")
    ff.add_argument("args", nargs=argparse.REMAINDER)
    ff.set_defaults(fn=cmd_firefox)
    cb = sub.add_parser("cookbook", add_help=False,
                        help="the deterministic project load (P41a): load ID|--cwd PATH, list, show ID, check")
    cb.add_argument("args", nargs=argparse.REMAINDER)
    cb.set_defaults(fn=cmd_cookbook)
    pj = sub.add_parser("project", add_help=False,
                        help="the project starter kit (G12.6): new NAME, check [PATH], draft, fix, interview")
    pj.add_argument("args", nargs=argparse.REMAINDER)
    pj.set_defaults(fn=cmd_project)
    ec = sub.add_parser("economy", add_help=False,
                        help="deterministic agent economy enforcer: check, apply, strip, restore")
    ec.add_argument("args", nargs=argparse.REMAINDER)
    ec.set_defaults(fn=cmd_economy)
    ag = sub.add_parser("agents", add_help=False,
                        help="two-way agent bridge in Economy mode: ask, doctor")
    ag.add_argument("args", nargs=argparse.REMAINDER)
    ag.set_defaults(fn=cmd_agents)
    from .tidy.cli import configure as configure_tidy
    configure_tidy(sub.add_parser("tidy", help="prove and reconcile repository drift"))
    fi = sub.add_parser("find", add_help=False,
                        help="say what you want to do, in your own words, and see what Fieldkit has for it (files: size find)")
    fi.add_argument("args", nargs=argparse.REMAINDER)
    au = sub.add_parser("audit", add_help=False,
                        help="every audit: requests, ci, claims, supervisor, slate, tokens; and gorilla-audit (md, sessions, deps, "
                             "folder and Git audits; same as the short `ga` (fieldkit audit --help)")
    au.add_argument("args", nargs=argparse.REMAINDER)
    au.set_defaults(fn=cmd_audit)
    sz = sub.add_parser("size", add_help=False,
                        help="how big folders are, where the space went, what can go (gorilla-size: every core, "
                             "read-only; doctor --install builds it; fieldkit size --help)")
    sz.add_argument("args", nargs=argparse.REMAINDER)
    sz.set_defaults(fn=cmd_size)
    pr = sub.add_parser("profile", add_help=False,
                        help="Windows: repair a renamed user profile (registry still pointing at the old folder, "
                             "installers writing into it) and purge a program completely (fieldkit profile --help)")
    pr.add_argument("args", nargs=argparse.REMAINDER)
    pr.set_defaults(fn=cmd_profile)

    for name, (_, text) in METHODS.items():
        mp = sub.add_parser(name, add_help=False, help=text)
        mp.add_argument("args", nargs=argparse.REMAINDER)

    ac = sub.add_parser("academic", add_help=False,
                        help="academic work in 7 countries: the deadline asked, references, style, language, words, "
                             "plagiarism pre-check, the next step (fieldkit academic)")
    ac.add_argument("args", nargs=argparse.REMAINDER)
    ac.set_defaults(fn=lambda a: __import__("fieldkit.academic.cli", fromlist=["main"]).main(a.args))
    hd = sub.add_parser("hdmi", add_help=False,
                        help="the HDMI Harness: status, diagnostics, connect the TV (with the GPU-driver repair, "
                             "elevated) (fieldkit hdmi)")
    hd.add_argument("args", nargs=argparse.REMAINDER)
    hd.set_defaults(fn=lambda a: __import__("fieldkit.hdmi.cli", fromlist=["main"]).main(a.args))
    bg = sub.add_parser("bugreport", add_help=False,
                        help="report a bug or ask for a feature upstream, one step per verb: new, dupes, check, file, "
                             "pictures, add, fold, status (fk bug.report)")
    bg.add_argument("args", nargs=argparse.REMAINDER)
    bg.set_defaults(fn=lambda a: __import__("fieldkit.bugreport.cli", fromlist=["main"]).main(a.args))
    ses = sub.add_parser("session", add_help=False,
                         help="one front door for every AI-session tool: list, find, read, export, cost, audit, verify, "
                              "send, control; no verb shows them as a tree (fk session)")
    ses.add_argument("args", nargs=argparse.REMAINDER)
    ses.set_defaults(fn=lambda a: __import__("fieldkit.session.cli", fromlist=["main"]).main(a.args))
    flw = sub.add_parser("flow", add_help=False,
                         help="the one runner: workflows as data with checkpoints and resume; plan, bench, report (fk flow)")
    flw.add_argument("args", nargs=argparse.REMAINDER)
    flw.set_defaults(fn=lambda a: __import__("fieldkit.flow.cli", fromlist=["main"]).main(a.args))
    sd = sub.add_parser("send", add_help=False,
                        help="send a note, file or picture to any agent or link: fieldkit send TARGET text (fk send)")
    sd.add_argument("args", nargs=argparse.REMAINDER)
    sd.set_defaults(fn=lambda a: __import__("fieldkit.send.cli", fromlist=["main"]).main(a.args))
    sub.add_parser("mandate", add_help=False, help="one owner approval per project, valid on both computers")
    pe = sub.add_parser("peers", add_help=False,
                        help="messages between AI sessions on this computer, in Gorilla OpenCode's protocol: list, "
                             "send, wait (fieldkit peers --help)")
    pe.add_argument("args", nargs=argparse.REMAINDER)
    pe.set_defaults(fn=lambda a: __import__("fieldkit.peers.peers", fromlist=["main"]).main(a.args))
    sub.add_parser("orchestrate", add_help=False,
                   help="the boss's side of the household: every device (--check asks each), one note to many, each device's load, a suite placed where there is room")
    sub.add_parser("admit", add_help=False,
                   help="one machine-wide gate for heavy jobs (suite, mutate, builds, go test): N at once, the rest "
                        "queue and never ask (fieldkit admit status)")

    sub.add_parser("hung", add_help=False,
                   help="list Fieldkit programs stuck waiting for a key nobody can press (no console); --stop ends them")
    sub.add_parser("many", add_help=False,
                   help="run many commands at once in one console, without overloading the computer: a list of "
                        "commands, or one command and many files (fieldkit many --help)")
    pf = sub.add_parser("pfind", add_help=False, help="search locally with prepared pfind bytecode")
    pf.add_argument("args", nargs=argparse.REMAINDER)
    pf.set_defaults(_external_parser=True)
    sub.add_parser("ownership", add_help=False, help="Windows Take Ownership and Explorer registration")
    w11 = sub.add_parser("win11", add_help=False,
                         help="the Windows 11 tweaks framework: modules, fit to this PC, OEM check, run a module "
                              "safely (fieldkit win11)")
    w11.add_argument("args", nargs=argparse.REMAINDER)
    w11.set_defaults(fn=lambda a: __import__("fieldkit.win11.cli", fromlist=["main"]).main(a.args))
    wad = sub.add_parser("winadmin", add_help=False,
                         help="every Windows admin and diagnostic command in one numbered menu (fk wa)")
    wad.add_argument("args", nargs=argparse.REMAINDER)
    wad.set_defaults(fn=lambda a: __import__("fieldkit.winadmin.cli", fromlist=["main"]).main(a.args))
    wtw = sub.add_parser("wintweak", add_help=False,
                         help="every Windows tweak as one tool: preview, apply, undo, verify; old card ids as aliases")
    wtw.add_argument("args", nargs=argparse.REMAINDER)
    wtw.set_defaults(fn=lambda a: __import__("fieldkit.wintweak.cli", fromlist=["main"]).main(a.args))
    ktw = sub.add_parser("kerneltweak", add_help=False,
                         help="the kernel scripts that set values as one tool: .config change-set and patched files; "
                              "preview, apply, undo, verify; old card ids as aliases")
    ktw.add_argument("args", nargs=argparse.REMAINDER)
    ktw.set_defaults(fn=lambda a: __import__("fieldkit.kerneltweak.cli", fromlist=["main"]).main(a.args))
    asn = sub.add_parser("agent-sessions", add_help=False,
                         help="list, find, read and export the sessions of every coding agent: Claude Code, Codex, "
                              "Antigravity, agy, Gorilla OpenCode, Kiro, IBM Bob, ChatGPT (fieldkit agent-sessions)")
    asn.add_argument("args", nargs=argparse.REMAINDER)
    asn.set_defaults(fn=lambda a: __import__("fieldkit.sessioncontrol.engine", fromlist=["x"]).agent_sessions_main(a.args))
    wkb = sub.add_parser("win-kb", add_help=False,
                         help="Microsoft's own Windows documentation, searched offline, with the learn.microsoft.com "
                              "address to cite (get | find WORDS | status | sources)")
    wkb.add_argument("args", nargs=argparse.REMAINDER)
    wkb.set_defaults(fn=lambda a: __import__("fieldkit.winkb.cli", fromlist=["main"]).main(a.args))
    lexp = sub.add_parser("lex", add_help=False,
                          help="UK legislation searched offline, with the legislation.gov.uk address to cite "
                               "(get | find WORDS | status | sources)")
    lexp.add_argument("args", nargs=argparse.REMAINDER)
    lexp.set_defaults(fn=lambda a: __import__("fieldkit.lex.cli", fromlist=["main"]).main(a.args))
    psuap = sub.add_parser("psua", formatter_class=argparse.RawDescriptionHelpFormatter,
                           epilog="options after the words: --json (machine-readable), --sandbox FOLDER (a practice home), "
                                  "--user-home FOLDER, --out FOLDER, --yes, --ladder, --summary, --format md|txt|csv|json",
                           help="list, back up, pause, remove and restore the plugins and skills of six AI coding "
                                "programs, and what they cost (list plugins --json | backup | disable | remove | undo)")
    psuap.add_argument("args", nargs=argparse.REMAINDER)
    psuap.set_defaults(fn=lambda a: __import__("fieldkit.psua.cli", fromlist=["main"]).main(a.args))
    lm = sub.add_parser("lmstudio-log", add_help=False,
                        help="why a local model is slow: LM Studio's server log per request, Vulkan device lost "
                             "and its fix (fieldkit lmstudio-log)")
    lm.add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("hookd", add_help=False,
                   help="the resident hook server: switch Claude Code's hooks to it, or back (fieldkit hookd on|off|status)")
    sub.add_parser("screen", add_help=False,
                   help="screen guard: is the owner at the keyboard? computer-use is refused unless away "
                        "(fieldkit screen away WHY | back | status)").add_argument("args", nargs=argparse.REMAINDER)
    hg = sub.add_parser("hog", add_help=False,
                        help="the resource watchdog: RAM, idle local models, leaks, orphans, pinned CPU, heat, disk; "
                             "check, act, watch every 5 min (fieldkit hog)")
    hg.add_argument("args", nargs=argparse.REMAINDER)
    ob = sub.add_parser("observe", add_help=False,
                        help="see inside the machine, the same on Linux, Windows and macOS: open-file, port, proc, "
                             "watch, trace, usage, events (fieldkit/observe)")
    ob.add_argument("args", nargs=argparse.REMAINDER)
    sub.add_parser("free", add_help=False,
                   help="a file somebody left open never stops the work: free PATH closes only the window showing it, "
                        "never one with unsaved text; free list (fieldkit/core/heldfile.py)"
                   ).add_argument("args", nargs=argparse.REMAINDER)
    ap_ = sub.add_parser("app", add_help=False,
                         help="find and start any program by name on Windows, Linux and macOS: app find NAME, "
                              "app start NAME [-- ARGS] (fieldkit/app)")
    ap_.add_argument("args", nargs=argparse.REMAINDER)
    sw_ = sub.add_parser("software", add_help=False,
                         help="find out what programs are installed on this computer or another one: find NAME, where, "
                              "version, list, audit; the same probes on Windows, Linux and macOS (fieldkit/software)")
    sw_.add_argument("args", nargs=argparse.REMAINDER)
    lv = sub.add_parser("liveness", add_help=False,
                        help="process liveness: every harness long run OK, STALLED or ORPHAN; --act stops the "
                             "harness's own orphans and overdue steps (fieldkit liveness)")
    lv.add_argument("args", nargs=argparse.REMAINDER)
    pr_ = sub.add_parser("procs", add_help=False,
                         help="every process tree Fieldkit started: zombies, orphans, CPU share, age; check, reap "
                              "(only Fieldkit's own, by PID + creation time; fieldkit procs)")
    pr_.add_argument("args", nargs=argparse.REMAINDER)
    for _n, _h in (("appcapture", "capture a desktop app's real requests through a local proxy, tokens redacted: start, show, stop, recycle, status (fieldkit appcapture)"),
                   ("modelcatalog", "verify a client's model ids, headers and catalogue against the backend's real reply (fieldkit modelcatalog verify)"),
                   ("tinymodel", "data for a tiny local model: dataset writes one brief-and-report pair per finished job (fieldkit tinymodel dataset)")):
        _p = sub.add_parser(_n, add_help=False, help=_h)
        _p.add_argument("args", nargs=argparse.REMAINDER)
    zr = sub.add_parser("zero", add_help=False,
                        help="the agent net: is Zero established, roll call / sitrep, comms check, time, handover, "
                             "net log (fieldkit zero; also fieldkit net VERB)")
    zr.add_argument("args", nargs=argparse.REMAINDER)
    sc = sub.add_parser("scratch", add_help=False,
                        help="the scratch root: marked job folders, deleted fast and only when yours or stale; "
                             "report, doctor, the owner's Defender exclusion script (fieldkit scratch)")
    sc.add_argument("args", nargs=argparse.REMAINDER)
    pg = sub.add_parser("pages", add_help=False,
                        help="build or check the public site (site/ and llms.txt) from README.md (fieldkit pages)")
    pg.add_argument("args", nargs=argparse.REMAINDER)
    for name, text in (("session-review", "find and export saved agent conversations to Markdown"),
                       ("session-cost", "what an AI coding session costs in dollars, live or afterwards (Claude Code, "
                                        "Antigravity; fieldkit session-cost)"),
                       ("trim", "run a command and print its output trimmed: head, tail, error lines (fieldkit trim -- CMD)"),
                       ("token-audit", "where the tokens of Claude Code sessions went: context per call, cache reads, "
                                       "hook text (fieldkit token-audit)"),
                       ("cost", "one daily cost line: yesterday's dollars here, the most expensive session and what it "
                                "did, both machines' total when the other's numbers came over the cable (fieldkit cost)"),
                       ("goal-cost", "what /goal (repeat until done) costs: the warning shown before it, or a session's turns priced by what started them"),
                       ("agent-models", "keep Claude Code's Explore subagent on Haiku: check, enforce (template back), audit (models subagents really ran on)"),
                       ("installed", "the installed Fieldkit follows origin/main: check (PASS/FAIL), sync (fast-forward, verify), where"),
                       ("rotate", "session rotation: OK / WARN / ROTATE per session by context per call and dollars; "
                                  "handover to a fresh session; finished sessions to archive (fieldkit rotate)")):
        sub.add_parser(name, add_help=False, help=text).add_argument("args", nargs=argparse.REMAINDER)
    for name, text in (("friction", "everything that can wait on a person, here and on every peer over the cable, with "
                                    "the fix (fieldkit/lifecycle)"),
                       ("route", "solo or multiplayer and the model router: choose mode + strongest model once a day, "
                                 "jobs go to the cheapest model their risk needs (fieldkit/lifecycle/routing.py)"),
                       ("cmd", "does this command exist? every fieldkit command in a text checked against the live command "
                               "tree, with the closest real one (cmd check TEXT|--file F; fieldkit/core/cmdtree.py)"),
                       ("onestart", "the one ask at the start: every owner-only action a job may need, checked and "
                                    "approved once before it begins (onestart check|ask --kind K; "
                                    "fieldkit/lifecycle/onestart.py)"),
                       ("models", "the cost guard's ledger: expensive model starts and refusals per device and day "
                                  "(models report); models gguf FILE|URL: dense or MoE, active parameters and the expected "
                                  "tokens/s on this machine before a local model is loaded; models tune MODEL [--apply]: "
                                  "the load settings that suit this host, loaded through lms; models bench run: measure "
                                  "them; models preset: LM Studio presets "
                                  "(fieldkit/lifecycle/models.py, gguf.py, tune.py, lmbench/)"),
                       ("task", "start a job from a brief with no click: headless autopilot here, the peer's link "
                                "listener with --on; status, report (fieldkit/lifecycle)"),
                       ("keeper", "work never waits for a model turn: a timer-run pass updates BEHIND PRs, starts one fix job for "
                                  "a red PR, restarts a died job once, starts queued briefs, wakes Zero; tick, status, "
                                  "install (fieldkit/lifecycle/keeper.py)"),
                       ("queue", "what the keeper starts next: list the briefs in line, add BRIEF.md, remove BRIEF.md "
                                 "(fieldkit/lifecycle/slotfill.py)"),
                       ("permanence", "check: a session's work that is uncommitted, unpushed or unmerged; blocks the turn end "
                                      "and archive_session until shipped (fieldkit/lifecycle/permanence.py)"),
                       ("idle", "idle report --since 24h: the gaps where work was open and nothing acted "
                                "(fieldkit/lifecycle/idle.py)"),
                       ("handoff", "find a saved session and prepare a cross-provider handoff"),
                       ("antigravity", "Antigravity Harness: sidebar admin (list, archive, delete [--backup], pin, start-session, dispatch, sweep, watchdog, audit, skills, export), session bridge (sessions, send, stream, listen, station), and config checks (check, doors, migrate-workflows) (fieldkit/lifecycle/antigravity_harness.py, fieldkit/antigravity)"),
                       ("pool", "plan Zero's session pool: keep, recycle idle sessions into a reserve, archive extras, "
                                "top up; exact app-tool calls in order (fieldkit/lifecycle/pool.py)"),
                       ("sessions", "finished / idle agent sessions with their RAM and CPU for archiving; the done "
                                     "protocol and the standing rule; `sessions tag --check`: titles without "
                                     "their machine tag; `sessions procs`: every AI process here by provider, "
                                     "headless or not, who started it, spend (fieldkit/lifecycle)"),
                       ("machine", "this machine's tag ([VAIO-LNX]) from the household registry; every device "
                                   "with tag, OS, address, last seen; `machine reach`: each device of household.yaml by its "
                                   "own path, which are up (fieldkit/peers/machine.py, household.py)"),
                       ("hub", "the Hub as the agents' live net: start, join, say, read after N, who, comms check, "
                               "answer, hook; signed members, no radio, no cloud (fieldkit/hub, I-54/I-55)"),
                       ("board", "every finished session has its Board row in PLAN.md: check (with / all today), "
                                 "add from the transcript, no model (fieldkit/lifecycle/board.py)"),
                       ("brevity", "0-token brevity codes: sitrep / endex a session from disk without waking it, hold and "
                                   "resume pushes and merges (fieldkit/lifecycle/brevity.py)"),
                       ("roundup", "read every open desktop session from disk (sitreps), write one brief each plus a "
                                   "finisher brief (handover), list the ones ready to archive (retire); wakes "
                                   "nobody, no model (fieldkit/lifecycle/roundup.py)")):
        sub.add_parser(name, add_help=False, help=text).add_argument("args", nargs=argparse.REMAINDER)
    pr = sub.add_parser("prepare", add_help=False,
                        help="before a job starts: find every missing tool and dependency from the requirements table, "
                             "set up what needs no root, ONE ask for the rest (fieldkit/core/prepare.py)")
    pr.add_argument("args", nargs=argparse.REMAINDER)
    em = sub.add_parser("emerge", add_help=False,
                        help="compile jobs like Gentoo's Portage: a recipe per product, every stage content-addressed "
                             "(skipped when its key was built), offload to the other machine, a model only on failure "
                             "(fieldkit emerge)")
    em.add_argument("args", nargs=argparse.REMAINDER)
    ca = sub.add_parser("ciaudit", add_help=False,
                        help="what CI really ran: whole suite vs targeted per PR run, minutes, the files that sent it "
                             "to the whole suite (fieldkit ciaudit)")
    ca.add_argument("args", nargs=argparse.REMAINDER)
    ci = sub.add_parser("ci", add_help=False,
                        help="CI speed: per-test durations kept as an artifact, and what the shard split uses "
                             "(fieldkit ci durations|plan|quarantine)")
    ci.add_argument("args", nargs=argparse.REMAINDER)
    kp = sub.add_parser("kpi", add_help=False,
                        help="the KPIs of the 2000-merges goal: merges today, CI machines in use, main-red minutes, "
                             "top blocker (fk kpi)")
    kp.add_argument("args", nargs=argparse.REMAINDER)
    po = sub.add_parser("portable", add_help=False,
                        help="does a new computer get every hook, skill, rules file and guard: check, table, apply, prove "
                             "(fk portable; G11.32)")
    po.add_argument("args", nargs=argparse.REMAINDER)
    gp = sub.add_parser("gaps", add_help=False,
                        help="what this computer has that a fresh install would not: scan, rows, install (fk gaps; G11.45)")
    gp.add_argument("args", nargs=argparse.REMAINDER)
    gh_ = sub.add_parser("gh", add_help=False,
                         help="a GitHub sitrep: runners used and free per system, the queue, pull requests, the last hour "
                              "(fk gh; read-only)")
    gh_.add_argument("args", nargs=argparse.REMAINDER)
    wh = sub.add_parser("who", add_help=False,
                        help="who started a program and why, why it crashed, who locks a file, where the memory went, "
                             "who talks on the network (fieldkit who NAME|started|crashed|locks|memory|talks|record|tools)")
    wh.add_argument("args", nargs=argparse.REMAINDER)
    rm = sub.add_parser("roadmap", add_help=False,
                        help="where a job or project stands on one page, written by a program: fieldkit roadmap "
                             "[init|write|tick|list] (fk roadmap)")
    rm.add_argument("args", nargs=argparse.REMAINDER)
    nx = sub.add_parser("next-order", add_help=False,
                        help="a worker's next order at the end of its turn: its held PR, Zero's unread order, an orphaned "
                             "order, the oldest free plan row with a lease (fieldkit next-order [leases|release|free])")
    nx.add_argument("args", nargs=argparse.REMAINDER)
    cgp = sub.add_parser("costguard", add_help=False,
                         help="never pay for a cold wake: wake cost, retire idle sessions, optional spend caps")
    cgp.add_argument("args", nargs=argparse.REMAINDER)
    an = sub.add_parser("analytics", add_help=False,
                        help="Gorilla.Analytics: every failed CI run of every repository, paced and cached, classified "
                             "into clusters on all cores; only new clusters go to a model (fieldkit analytics run)")
    an.add_argument("args", nargs=argparse.REMAINDER)
    ft = sub.add_parser("fit", add_help=False,
                        help="the experience layer: what kind of developer machine this is (Firefox, kernel, local "
                             "models, GitHub CI, laptop heat, Windows dev) and which cards apply (fieldkit fit)")
    ft.add_argument("args", nargs=argparse.REMAINDER)
    tc = sub.add_parser("testcost", add_help=False,
                        help="what the checks cost and the cheapest set that is enough: tree-hash cache, test planner, "
                             "budgets, refusals logged (fieldkit testcost)")
    tc.add_argument("args", nargs=argparse.REMAINDER)
    sn = sub.add_parser("sessions-nested", add_help=False,
                        help="archive never takes a live side session with it: the children still nested under a "
                             "session (check), a child that detached itself (ok)")
    sn.add_argument("args", nargs=argparse.REMAINDER)
    ho = sub.add_parser("honesty", add_help=False,
                        help="a report's claims backed by what the tools printed: success words need a quoted line "
                             "from the recorded tool output, merged/pushed/wrote checked at the source, a NOT verified "
                             "field (fieldkit honesty check REPORT --session ID)")
    ho.add_argument("args", nargs=argparse.REMAINDER)
    ru = sub.add_parser("rules", add_help=False,
                        help="the one core (rules/CORE.md) in every agent's rules file, every rules file under its size "
                             "limit, no core text repeated (fieldkit rules check|install)")
    ru.add_argument("args", nargs=argparse.REMAINDER)
    pl = sub.add_parser("plan", add_help=False,
                        help="where the harness plan stands: the current phase of docs/HARNESS-PLAN.md, its open "
                             "items, the ones merged pull requests finished (fieldkit plan next)")
    pl.add_argument("args", nargs=argparse.REMAINDER)
    aap = sub.add_parser("autoaccept", add_help=False,
                         help="what the harness accepted by itself (checks + an independent higher-rung reviewer), "
                              "the policy switch, and the owner's after-the-fact review (fieldkit autoaccept status)")
    aap.add_argument("args", nargs=argparse.REMAINDER)
    idp = sub.add_parser("ideas", add_help=False,
                         help="parked suggestions: written down while a job runs, never added to the running plan; "
                              "only the owner at a terminal accepts, keeps or forgets (fieldkit ideas list)")
    idp.add_argument("args", nargs=argparse.REMAINDER)
    rsp = sub.add_parser("rsi", add_help=False,
                         help="capture and learning as one tree: capture, mistakes, share, floors (fieldkit rsi)")
    rsp.add_argument("args", nargs=argparse.REMAINDER)
    gop = sub.add_parser("goals", add_help=False,
                         help="this project's own goal in three layers (vision, project, session), what was reached "
                              "and stays as a floor (fieldkit goals show)")
    gop.add_argument("args", nargs=argparse.REMAINDER)
    ovp = sub.add_parser("override", add_help=False,
                         help="pass a broken WORKFLOW gate once with a reason; logged, opens one repair per gate; "
                              "hard lines never (fieldkit override GATE --why TEXT)")
    ovp.add_argument("args", nargs=argparse.REMAINDER)
    tmp_ = sub.add_parser("timers", add_help=False,
                          help="every place that stops, cancels or takes over and reads a clock, and why it is safe "
                               "(slow is not stuck); check fails on a new one (fieldkit timers [show|check|write])")
    tmp_.add_argument("args", nargs=argparse.REMAINDER)
    rfp = sub.add_parser("refusals", add_help=False,
                         help="refusals repeated by train, ship, guard, goal or task: each repeated reason opens one "
                              "defect row (fieldkit refusals list)")
    rfp.add_argument("args", nargs=argparse.REMAINDER)
    rvp = sub.add_parser("review", add_help=False,
                         help="ONE review of everything waiting on the owner (parked ideas and inbox items), answered "
                              "once at a terminal; --open opens state/REVIEW.md")
    rvp.add_argument("args", nargs=argparse.REMAINDER)
    thp = sub.add_parser("theme", add_help=False,
                         help="readable colours for every screen: no argument opens the picker (Up/Down, Enter saves, "
                              "Esc keeps); list | audit | ID (G15.49)")
    thp.add_argument("args", nargs=argparse.REMAINDER)
    mt = sub.add_parser("metrics", add_help=False,
                        help="long-horizon proof from the harness's own records: days running, Zero epochs, session "
                             "changes, sub-jobs, devices, money, tokens, tool calls executed/refused/repeated, PRs, CI, "
                             "failures; what cannot be read is listed, never estimated (fieldkit metrics)")
    mt.add_argument("args", nargs=argparse.REMAINDER)
    gh = sub.add_parser("github", add_help=False,
                        help="the GitHub harness, one front door: administration, pull requests, tests, merging, loops, "
                             "releases, settings profiles, limits (fieldkit github)")
    gh.add_argument("args", nargs=argparse.REMAINDER)
    tr = sub.add_parser("tree", add_help=False,
                        help="every harness as one tree: GitHub, sessions, icons, screens, Firefox, kernel, OpenCode; its "
                             "commands and its cookbook at a glance (fk tree, fk tree firefox)")
    tr.add_argument("args", nargs=argparse.REMAINDER)
    oh = sub.add_parser("overhead", add_help=False,
                        help="how much longer than the bare build script a job took and where the extra time went: "
                             "rework, tests, LLM, waiting for the owner, idle; budget WARN (fieldkit overhead)")
    oh.add_argument("args", nargs=argparse.REMAINDER)
    pa = sub.add_parser("parity", add_help=False,
                        help="test parity: manifest per machine, compare over the link (SAME/DRIFT), align to the pinned "
                             "release checked by sha256, the preflight's shared-ground check (fieldkit parity)")
    pa.add_argument("args", nargs=argparse.REMAINDER)
    ac = sub.add_parser("accept", add_help=False,
                        help="everyday-jobs acceptance suite for Gorilla OpenCode: list, run --model M, report (fieldkit accept)")
    ac.add_argument("args", nargs=argparse.REMAINDER)
    cp = sub.add_parser("capture", add_help=False,
                        help="zero-loss capture of every script and command an agent makes or runs: hook, find, "
                             "ledger, verify, status, self-test (fieldkit capture)")
    cp.add_argument("args", nargs=argparse.REMAINDER)
    ig = sub.add_parser("integration", add_help=False,
                        help="is a capability built in? carried, known to the AI, visible, on the release page, on "
                             "every system, tested: check a repo (--changed BASE), self-test (fieldkit integration)")
    ig.add_argument("args", nargs=argparse.REMAINDER)
    pn = sub.add_parser("pins", add_help=False,
                        help="refuse rolling (latest, nightly, master) or sha256-unpinned helper source URLs of a "
                             "Gorilla OpenCode tree: check --repo PATH, self-test (fieldkit pins)")
    pn.add_argument("args", nargs=argparse.REMAINDER)
    co = sub.add_parser("compileonce", add_help=False,
                        help="pre-compile all Python modules in fieldkit/ and kits/ into validated .pyc bytecode "
                             "ahead of time: build [--force], check (fieldkit compileonce)")
    co.add_argument("args", nargs=argparse.REMAINDER)
    on = sub.add_parser("once", add_help=False,
                        help="a command that already succeeded is skipped: run|check [--key K] [--state PATH] -- CMD, "
                             "watch --key K (stop on no news), forget KEY, list; one JSON line done:true|false (fieldkit once)")
    on.add_argument("args", nargs=argparse.REMAINDER)
    sk = sub.add_parser("skills", add_help=False,
                        help="Agent Skills (agentskills.io): validate every spec rule, network doors, installed "
                             "copies, align, vendor third-party skills (fieldkit skills)")
    sk.add_argument("args", nargs=argparse.REMAINDER)
    for name, text in (("webtest", "start local servers, wait for their ports, run a (Playwright) test, stop them "
                                   "(adopted webapp-testing skill)"),
                       ("prefix-diff", "offline: what changed between consecutive Messages API requests (prompt-cache "
                                       "and thinking-prefix breaks), or --scan a repo (adopted claude-api skill)"),
                       ("mcp-eval", "a model answers evaluation questions through an MCP server; opt-in, --api-base "
                                    "required (adopted mcp-builder skill)")):
        sub.add_parser(name, add_help=False, help=text).add_argument("args", nargs=argparse.REMAINDER)
    ev = sub.add_parser("evidence", add_help=False,
                        help="research evidence that can be checked later: fetch pages into a store, import a run's "
                             "findings, check every claim (fieldkit evidence)")
    ev.add_argument("args", nargs=argparse.REMAINDER)
    ev.set_defaults(fn=lambda a: __import__("fieldkit.evidence.cli", fromlist=["main"]).main(a.args))

    im = sub.add_parser("image", add_help=False, help="pictures offline: doctor, squash (compress/convert), compare, ocr, "
                                                      "privacy (personal text in images) (fieldkit image)")
    im.add_argument("args", nargs=argparse.REMAINDER)
    im.set_defaults(fn=lambda a: __import__("fieldkit.image.cli", fromlist=["main"]).main(a.args))

    wb = sub.add_parser("web", add_help=False, help="search the internet and read pages with Gorilla Web, direct, no browser opened; a "
                                                     "headless browser only when a page blocks the plain reader (fieldkit web search|fetch|doctor)")
    wb.add_argument("args", nargs=argparse.REMAINDER)
    wb.set_defaults(fn=lambda a: __import__("fieldkit.web.cli", fromlist=["main"]).main(a.args))

    au = sub.add_parser("audio", parents=[common],
                        help="Linux: every stage the sound passes through, what is done twice, and the fix (changes nothing)")
    au_sub = au.add_subparsers(dest="audio_action", metavar="subcommand")
    p_lf = au_sub.add_parser("loudness-fix", help="Loudness compressor for quiet laptop speakers (PipeWire/PulseAudio)")
    p_lf.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed to speaker_loudness_setup.py")
    p_lf.set_defaults(fn=cmd_audio)
    p_ls = au_sub.add_parser("loudness-status", help="Is the speaker loudness compressor installed and active? (read-only)")
    p_ls.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed to speaker_loudness_setup.py")
    p_ls.set_defaults(fn=cmd_audio)
    au.set_defaults(fn=cmd_audio)

    t = sub.add_parser("tools", parents=[common], help="find and list the registered tools")
    t.add_argument("action", choices=["list", "check", "find", "external", "measure"])
    t.add_argument("words", nargs="*", help="find: words to search; external: catalog directory to inspect")
    t.add_argument("--harness")
    t.add_argument("--all", action="store_true", help="also tb-* and prog-* cards and every script discovered in toolbox/")
    t.add_argument("--run-tests", action="store_true")
    t.add_argument("--id", nargs="*")
    t.add_argument("--plain", action="store_true", help="list: every tool A-Z, one plain line each (for people and small models)")
    t.set_defaults(fn=cmd_tools)

    o = sub.add_parser("office", parents=[common], help="read, check and prepare office documents")
    o.add_argument("action", choices=["read", "convert", "create", "check", "scrub", "deliver", "render",
                                      "form-bbox-check", "fillable-check", "pptx-chart-check",
                                      "pptx-master-check", "pptx-schema-verdict"])
    o.add_argument("files", nargs="+")
    o.add_argument("--engine", default="builtin", choices=["builtin", "markitdown", "docling"])
    o.add_argument("--out")
    o.add_argument("--lines", help="convert: 1-based START:END line slice to print (full Markdown is still saved)")
    o.add_argument("--summary-only", action="store_true", help="convert: save full Markdown and print metadata/preview only")
    o.add_argument("--check", action="store_true", help="scrub: report only")
    o.add_argument("--term", action="extend", nargs="+", metavar="WORD",
                   help="scrub: extra words to hunt; put them after the files, or repeat: --term A --term B")
    o.add_argument("--no-backup", action="store_true",
                   help="scrub/deliver: keep no backup (backups go to state/office-backups, never beside the file)")
    o.add_argument("--force", action="store_true", help="create: replace an existing output file")
    o.add_argument("--scale", type=float, default=0.6, help="render: pixels per point")
    o.add_argument("--pages", type=int, default=6, help="render: how many pages to draw")
    o.add_argument("--sheet", action="store_true", help="render: also one contact sheet of the pages side by side")
    o.set_defaults(fn=cmd_office)

    p = sub.add_parser("pipeline", parents=[common], help="list and describe the pipelines")
    p.add_argument("action", choices=["list", "plan", "run", "status", "reset"])
    p.add_argument("name", nargs="?")
    p.add_argument("--var", nargs="+", action="extend", help="k=v; repeat --var or list several after one")
    p.add_argument("--only", nargs="*")
    p.add_argument("--from", dest="start")
    p.add_argument("--stage")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--screen", metavar="NAME", help="run: start the run in a detached GNU screen session NAME, with a "
                                                     "dated log, and return at once (long builds survive a closed terminal)")
    p.set_defaults(fn=cmd_pipeline)

    tr = sub.add_parser("triage", parents=[common], help="recognize the failure in a log file")
    tr.add_argument("log")
    tr.add_argument("--set", default="auto")
    tr.add_argument("--kind", help="with `self-test` or `checks` as LOG: install or release")
    tr.add_argument("--home", help="checks: the HOME to inspect (default: this user's)")
    tr.add_argument("--root", help="checks: the folder or repo to inspect")
    tr.add_argument("--branch", help="checks: the branch to judge against the push mandate")
    tr.set_defaults(fn=cmd_triage)

    pl = sub.add_parser("pyliterals", parents=[common], help="stray backslashes in Python strings; --apply makes them raw only when the value stays the same")
    pl.add_argument("files", nargs="+")
    pl.add_argument("--apply", action="store_true")
    pl.set_defaults(fn=cmd_pyliterals)

    pc = sub.add_parser("pycache", parents=[common], help="Python compiled once on the hot path: audit stale/missing .pyc, warm the cache, the bytecode .pth, profile, compare a worktree")
    from . import pycache as _pycache
    pc.add_argument("action", choices=sorted(_pycache.ACTIONS))
    pc.add_argument("args", nargs=argparse.REMAINDER, help="the verb's own arguments (fieldkit pycache VERB --help)")
    pc.set_defaults(fn=cmd_pycache)
    rp = sub.add_parser("repair", parents=[common], help="small repair and check tools: cp1252, missing imports, conflict markers, brace parity, ps1 syntax, pid-guarded stop, worktrees, Board rows, Mach-O, TPFan ini")
    from . import repair as _repair
    rp.add_argument("action", choices=sorted(_repair.ACTIONS))
    rp.add_argument("args", nargs=argparse.REMAINDER, help="the tool's own arguments (fieldkit repair ACTION --help)")
    rp.set_defaults(fn=cmd_repair)

    tl = sub.add_parser("triage-learn", parents=[common], help="record a review fix as a triage signature (I8)")
    tl.add_argument("--set", default="auto")
    tl.add_argument("--id")
    tl.add_argument("--pattern")
    tl.add_argument("--log-line", dest="log_line")
    tl.add_argument("--cause")
    tl.add_argument("--fix")
    tl.add_argument("--check")
    tl.add_argument("--repair", nargs="+", help="the deterministic repair as an argv; without it the entry is advice only")
    tl.add_argument("--audit", action="store_true", help="every stored log line must still select its signature")
    tl.set_defaults(fn=cmd_triage_learn)

    pr = sub.add_parser("privacy", parents=[common], help="scan for personal data before publishing")
    pr.add_argument("action", choices=["scan", "push-check", "install-hook"])
    pr.add_argument("--range", help="push-check: the commits a push publishes, A..B")
    pr.add_argument("paths", nargs="+")
    pr.add_argument("--allow-paths", action="store_true")
    pr.add_argument("--allow-emails", action="store_true")
    pr.add_argument("--git", action="store_true", help="scan only what git would publish (respects .gitignore)")
    pr.add_argument("--images", action="store_true", help="scan: also read the text in picture files (Tesseract) "
                    "and scan it; a picture that cannot be read is a finding. Off by default")
    pr.add_argument("--all", action="store_true", help="in a git checkout, scan every file, ignored ones too "
                    "(default there: what git would publish)")
    pr.set_defaults(fn=cmd_privacy)

    g = sub.add_parser("gather", parents=[common], help="bring outside tools in, as imports.yaml lists them")
    g.add_argument("--only", nargs="*")
    g.add_argument("--offline", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--test", action="store_true", help="run each source's tests (imports.yaml)")
    g.set_defaults(fn=cmd_gather)

    hv = sub.add_parser("harvest", parents=[common], help="index every script and search the index")
    hv.add_argument("--root", help="folder to index (default: toolbox/)")
    hv.add_argument("--out", help="where to write harvest.json and HARVEST.md (default: harvest/)")
    hv.add_argument("--find", nargs="+", help="plain words: which scripts do this?")
    hv.add_argument("--limit", type=int, default=10)
    hv.set_defaults(fn=cmd_harvest)

    ag = sub.add_parser("agent", parents=[common], help="find, describe, run and undo a tool as an agent")
    ag.add_argument("action", choices=["discover", "describe", "run", "undo"])
    ag.add_argument("args", nargs="+", help="discover: goal words; describe/run: TOOL; undo: RUN_ID")
    ag.add_argument("--input", action="append", help="run: name=value (repeat; JSON values allowed)")
    ag.add_argument("--mode", choices=["preview", "apply"], default="apply")
    ag.add_argument("--approve", action="store_true", help="run: the owner approves an irreversible change")
    ag.add_argument("--include-drafts", action="store_true")
    ag.set_defaults(fn=cmd_agent)

    rl = sub.add_parser("release", parents=[common], help="build and publish release material")
    rl.add_argument("action", choices=["check", "prove", "table", "candidate", "verify", "page", "release-cycle", "release-page", "publish", "version-sync",
                             "init", "prove-local", "checklist"],
                    help="table: the page's File|Bytes|SHA-256 table measured from SHA256SUMS; candidate: the release "
                         "folder made from the installers one GitHub run built and proved; verify: download a "
                         "published tag, check it, run linux-install.yml (fieldkit/build/relfiles.py); page: the "
                         "whole release page from the notes + the measured table (fieldkit/build/relpage.py)")
    rl.add_argument("spec", nargs="?", default="", help="prove-local: the target name; check/prove: release spec YAML (see fieldkit/release.py); table: a SHA256SUMS "
                                 "file; verify, page: the tag, e.g. v0.1.152; candidate: the version, no v")
    rl.add_argument("--app", help="init: the program's lowercase name")
    rl.add_argument("--kinds", help="init: comma list of windows,deb,arch,macos (default all)")
    rl.add_argument("--local", action="append", default=[], metavar="KIND=HOST",
                    help="init: this kind is proven locally on that household host, e.g. macos=macair")
    rl.add_argument("--host", help="prove-local: the household host that installed it, e.g. macair")
    rl.add_argument("--installer", help="prove-local: the installer file that was installed")
    rl.add_argument("--checks", help="prove-local: the JSON the install command wrote (FIELDKIT_CHECKS)")
    rl.add_argument("--version", help="prove-local: the product version, no v")
    rl.add_argument("--src", help="page: the repository (holds ReleaseNotes/openings and Changelogs)")
    rl.add_argument("--commit", default="", help="page: the commit every file was built from, for the table line")
    rl.add_argument("--out", help="page: write the page here (default: print it); candidate: a new folder")
    rl.add_argument("--dir", help="table: the folder with the files (default: next to SHA256SUMS); verify: a new "
                                  "empty folder for the downloads (default: state/release-verify/<repo>-<tag>-<time>)")
    rl.add_argument("--check", metavar="PAGE", help="table: check this page's table instead of printing one; candidate: the notes page")
    rl.add_argument("--repo", help="verify, candidate: OWNER/NAME on GitHub")
    rl.add_argument("--no-dispatch", action="store_true", help="verify: do not run the linux-install workflow")
    rl.add_argument("--run-id", type=int, help="verify: read this workflow run instead of dispatching a new one; candidate: the run with the installers")
    rl.add_argument("--wait", type=float, default=1800, help="verify: seconds to wait for the workflow")
    rl.add_argument("--xz-cap-mib", type=int, default=128,
                    help="verify: most memory unpacking a published .deb/.xz may need (fieldkit xzcheck)")
    rl.add_argument("--before-publish", action="store_true",
                    help="check: only the gates that need nothing published (privacy, tests) - run it before publishing")
    rl.set_defaults(fn=cmd_release)

    sub.add_parser("mcp", help="serve the agent interface over MCP (stdio)").set_defaults(fn=cmd_mcp, json=False)

    cd = sub.add_parser("cards", parents=[common], help="show the tool cards")
    cd.add_argument("action", choices=["list", "show", "check", "draft", "export", "adopt", "smoke", "rationale",
                                       "distill", "commands"],
                    help="check: every reviewed card against its command; rationale: every card says why it exists "
                         "(fieldkit/desk/rationale/); draft FILE.py: a card to review; "
                         "export [FILE]: the catalogue Gorilla OpenCode embeds (carded or better); "
                         "adopt [FOLDER]: card the toolbox scripts that have none, into local/tools.yaml (--write); "
                         "distill: sort the local tools into publish, local or merge (--write saves the ledger); "
                         "commands: the commands without a card (--write drafts them from --help)")
    cd.add_argument("--write", action="store_true", help="adopt, commands: write the cards (without it: only count)")
    cd.add_argument("id", nargs="?")
    cd.add_argument("--scope", choices=["all", "public", "private"], default="all", help="smoke: which cards; rationale: private = the LOCAL check of local/rationale/ (never in CI)")
    cd.add_argument("--local", help="smoke: the private card file (default: local/tools.yaml of this checkout)")
    cd.add_argument("--level", choices=["gathered", "carded", "tested", "verified"])
    cd.set_defaults(fn=cmd_cards)

    rd = sub.add_parser("readiness", parents=[common], help="how much of the collection an agent can rely on")
    rd.add_argument("--write-docs", action="store_true", help="refresh local/READINESS.md (this machine's numbers, never published)")
    rd.set_defaults(fn=cmd_readiness)

    rcp = sub.add_parser("recipes", parents=[common],
                         help="how something was done before, to read and adapt, never run: list | show ID | check | "
                              "capture ID SOURCE")
    rcp.add_argument("action", nargs="?", default="list", choices=["list", "show", "check", "capture"])
    rcp.add_argument("rest", nargs="*")
    rcp.set_defaults(fn=cmd_recipes)

    sw = sub.add_parser("sweep", parents=[common], help="find scratch scripts that are not in the harness yet")
    sw.add_argument("--run-tests", action="store_true", help="also run the tests of the registered tools under the sweep roots")
    sw.set_defaults(fn=cmd_sweep)

    apl = sub.add_parser("autopilot", parents=[common], help="turn unattended running on or off and see its state")
    apl.add_argument("action", choices=["on", "off", "status", "stop", "resume", "claude", "workspace", "quiet",
                                        "antigravity", "agy", "gemini", "codex", "gorilla-opencode", "login"])
    apl.add_argument("rest", nargs="*", help="stop: the reason; claude/agy/gemini/codex/gorilla-opencode: the prompt; workspace: the folder")
    apl.add_argument("--cwd", help="claude/agy/gemini/codex/gorilla-opencode: the folder the run works in")
    apl.add_argument("--max-turns", type=int, default=None, help="claude: turns per session (10000)")
    apl.add_argument("--wall-minutes", type=float, help="claude: wall time per session; the tree is killed after it")
    apl.add_argument("--cost-usd", type=float, help="claude --job: dollars per session")
    apl.add_argument("--job", help="claude: a job folder: budgeted, checkpointed, resumable (exit 75 = paused)")
    apl.add_argument("--model", help="the specific model the run uses (hydrogen, argon, carbon, codex-mini, o4-mini, o3, gpt-5-codex, qwen3-coder, sonnet, haiku)")
    apl.add_argument("--thinking", help="reasoning/thinking level: lowest, low, medium, high, max")
    apl.add_argument("--max-continuations", type=int, default=3, help="claude --job: resumes after a budget end")
    apl.add_argument("--hold", type=int, help="quiet: keep the apps stopped until this PID exits")
    apl.add_argument("--minutes", type=float, help="quiet: keep the apps stopped this many minutes (or until the STOP file)")
    apl.add_argument("--restore", action="store_true", help="quiet (Linux): start again the system services a run stopped")
    apl.add_argument("--apply", action="store_true", help="quiet: stop them (without it: list only)")
    apl.set_defaults(fn=cmd_autopilot)

    ib = sub.add_parser("inbox", parents=[common], help="what only the owner may do, for one review")
    ib.add_argument("action", choices=["list", "show", "add", "done", "ledger", "explain", "self-test"], nargs="?")
    ib.add_argument("--kind", default="approval", help="add: only 'hardline' reaches the owner; anything else goes to "
                                                         "the agent ledger (fieldkit inbox ledger)")
    ib.add_argument("rest", nargs="*", help="show/done: N [note]; add: TITLE WHY [COMMAND]")
    ib.add_argument("--all", action="store_true", help="list: done items too")
    ib.add_argument("--plan", help="add: the plan row this belongs to (P5, W10 ...)")
    ib.add_argument("--what", help="add: what it is, in plain words")
    ib.add_argument("--if-approve", dest="if_approve", help="add: what happens if the owner approves")
    ib.add_argument("--if-leave", dest="if_leave", help="add: what happens if the owner leaves it")
    ib.add_argument("--check", default="", help="add: a command that reads the result (a registry value); `inbox done` closes the item only when it exits 0")
    ib.add_argument("--covers", help="add: the item's class, which a signed mandate's inbox door may approve by itself "
                                     "(rule-pointer, add-protection, approved-not-done, model-in-ladder, own-repo-push, "
                                     "parked-row, undo-own-change, github-blocking-check; fieldkit mandate inbox)")
    ib.add_argument("--snapshot", help="add: the ruleset snapshot file of state/github/rulesets to restore "
                                       "(undo-own-change, github-blocking-check)")
    ib.add_argument("--item-repo", dest="item_repo", help="add: the repository the item is about (own-repo-push)")
    ib.add_argument("--branch", help="add: the branch the item is about (own-repo-push)")
    ib.add_argument("--model", help="add: the model the item chooses (model-in-ladder)")
    ib.add_argument("--changed", help="add: the owner closed this question in the last 30 days; say in plain words what "
                    "changed since, and it is asked again with that line on top")
    ib.add_argument("--platform", choices=["windows", "linux", "macos"], help="add: the one system COMMAND is for (needed when it "
                    "names a program of one system only; better: put the work in a fieldkit command)")
    ib.add_argument("--option", action="append", default=[], metavar="CHOICE|RESULT",
                    help="add: one answer the owner can pick with a key (1, 2 ...); give 2 to 9; plain words only")
    ib.add_argument("--recommended", default="", metavar="KEY", help="add: the option Enter picks (default 1)")
    for _k, _h in (("project", "which project it is about"), ("touches", "one or more of: program, build and tests, "
                   "GitHub, this computer, accounts (comma between)"), ("plain", "what it is, one plain sentence"),
                   ("approve-effect", "what changes if the owner presses a"), ("drop-effect", "what changes if the owner presses f (drop)"),
                   ("leave-effect", "what happens if left"), ("ties-to", "does it tie the owner to a device, account, money or waiting? say No plainly"),
                   ("pros", "optional: 2-3 good points of approving, ; between"), ("cons", "optional: 2-3 bad points, ; between"),
                   ("recommend", "Zero's advice with a one-line reason"),
                   ("owner-only-because", "why only the owner can do it"),
                   ("story", "THE STORY: who filed it (agent, job id, job title), what the job was doing, what went wrong or "
                    "is needed, what it already tried, why a person must do it, links; name devices L15 Windows / VAIO Linux / "
                    "Mac Air (filled from the job when the job is known)"),
                   ("worst-case", "the worst thing that can happen if the owner presses a, and if nothing is done"),
                   ("refuses", "for a rule, limit or check: how many of the owner's tools and files it refuses, counted, and what happens to them (or none: why)"),
                   ("undo", "can it be undone: yes or no, and how")):
        ib.add_argument("--" + _k, dest="x_" + _k.replace("-", "_"), default="", help="add/explain: " + _h)
    ib.set_defaults(fn=cmd_inbox_door)

    pb = sub.add_parser("publish", parents=[common],
                        help="push after the privacy checks and a typed yes (releases: ship gh-release)")
    pb.add_argument("--repo", default=".")
    pb.add_argument("--release")
    pb.add_argument("--notes")
    pb.add_argument("--sums", metavar="OUT", help="write OUT (SHA256SUMS.txt) from the --asset files, then stop")
    pb.add_argument("--asset", action="append", default=[])
    pb.add_argument("--dry-run", action="store_true")
    pb.set_defaults(fn=cmd_publish)

    tm = sub.add_parser("telemetry", parents=[common],
                        help="telemetry off and cut out: scan a project's source, or check this machine's toolchains")
    tm.add_argument("action", choices=["scan", "machine"])
    tm.add_argument("path", nargs="?", default=".", help="scan: the project folder")
    tm.add_argument("--fix", metavar="OUT.ps1", help="machine: write the one script the owner runs elevated")
    tm.add_argument("--artifact", metavar="FILE", action="append", default=[],
                    help="scan: also a built program (exe, dll, asar): the telemetry module paths its bytes carry")
    tm.set_defaults(fn=cmd_telemetry)

    et = sub.add_parser("eta", parents=[common], help="estimate how long a build or copy will take")
    et.add_argument("action", choices=["leakgate", "build", "history", "delete", "copy", "record", "calibrate"])
    et.add_argument("args", nargs="*", help="leakgate RUN_DIR; build [build|package] [OBJDIR]; history [STEP]; "
                                             "delete PATH; copy SRC DEST_DIR; record STEP SECONDS; calibrate")
    et.add_argument("--minutes", type=float, default=10.0, help="calibrate: longest thermal load (stops at 70 C first)")
    et.add_argument("--quick", action="store_true", help="calibrate: no thermal load")
    et.set_defaults(fn=cmd_eta)

    rb = sub.add_parser("runbook", parents=[common], help="run a written runbook step by step")
    rb.add_argument("action", choices=["run", "status", "start", "check"])
    rb.add_argument("file")
    rb.add_argument("--no-fix", action="store_true", help="never call a model on a failed step")
    rb.set_defaults(fn=cmd_runbook)

    gl = sub.add_parser("goal", parents=[common], help="long horizon goals: planner, workers, verifier, supervisor")
    gl.add_argument("action", choices=["new", "status", "run", "stop", "resume", "approve", "report", "reverify", "supervisor-script"])
    gl.add_argument("args", nargs="*", help="new ID; status [ID]; run [ID ...]; stop ID [why]; resume ID WHY; approve ID; report ID; reverify GOAL JOB")
    gl.add_argument("--from", dest="from_file", help="new: the goal spec (goal.json shape)")
    gl.add_argument("--objective", help="new: the objective (without --from)")
    gl.add_argument("--criterion", action="append", default=[], help="new: a command that must exit 0 (repeatable)")
    gl.add_argument("--cwd", help="new: the goal's folder")
    gl.add_argument("--force", action="store_true", help="new: overwrite an existing goal")
    gl.add_argument("--all", action="store_true", help="stop: every unfinished goal")
    gl.add_argument("--once", action="store_true", help="run: one round per goal, then exit")
    gl.set_defaults(fn=cmd_goal)

    sy = sub.add_parser("sync", parents=[common], help="compare this machine with GitHub and fast-forward safely")
    sy.add_argument("--apply", action="store_true", help="fast-forward to upstream commits CI proved on Windows and Linux")
    sy.add_argument("--repo", action="append", default=[], help="another repository to sync (also: sync.repos in fieldkit.local.json)")
    sy.add_argument("--no-fetch", action="store_true", help="judge what was fetched before; no network")
    sy.set_defaults(fn=cmd_sync)

    gd = sub.add_parser("guard", parents=[common],
                        help="run any compile job (cargo build, go build, make ...) with the fan check and the build governor")
    gd.add_argument("cmd", nargs=argparse.REMAINDER, help="-- then the command")
    gd.set_defaults(fn=cmd_guard)

    ad = sub.add_parser("adopt", parents=[common],
                        help="move a tool out of Documents/Scripts (or another sweep root) into local/kits and repoint "
                             "everything (plan first)")
    ad.add_argument("names", nargs="*", help="folders (or loose files, with --into) under Documents/Scripts or another "
                                             "sweep root (all names in one folder)")
    ad.add_argument("--into", help="the local/kits folder that loose files share")
    ad.add_argument("--apply", action="store_true", help="do it (backed up, tested, rolled back on any failure)")
    ad.add_argument("--finish", action="store_true", help="remove old copies of adopted tools that nothing runs from")
    ad.add_argument("--no-tests", action="store_true", help="skip running the moved tools' card tests")
    ad.set_defaults(fn=cmd_adopt)

    nx = sub.add_parser("next", parents=[common], help="the one next step of a pipeline")
    nx.add_argument("name", help="pipeline name or file")
    nx.add_argument("--var", nargs="+", action="extend", help="k=v; repeat --var or list several after one")
    nx.set_defaults(fn=cmd_next)

    rc = sub.add_parser("refcheck", parents=[common], help="check that every named file or symbol exists")
    rc.add_argument("rule", choices=["manifest", "markdown", "python", "regex"])
    rc.add_argument("target", help="manifest file, or the folder to scan")
    rc.add_argument("--base", help="manifest: folder the listed paths are relative to (default: its folder)")
    rc.add_argument("--pattern", help="regex: pattern with one capture group naming a path")
    rc.add_argument("--glob", default="*", help="regex: which files to scan")
    rc.set_defaults(fn=cmd_refcheck)

    sn = sub.add_parser("snapshot", parents=[common], help="record the machine's state to compare later")
    sn.add_argument("action", choices=["take", "diff", "list"])
    sn.add_argument("names", nargs="*")
    sn.add_argument("--path", nargs="*", help="files/folders to record (content hashed)")
    for part in ("services", "tasks", "programs", "processes"):
        sn.add_argument(f"--{part}", action="store_true")
    sn.set_defaults(fn=cmd_snapshot)

    lc = sub.add_parser("lifecycle", parents=[common], help="install, verify, uninstall and report leftovers")
    lc.add_argument("spec", help="lifecycle spec (YAML): watch, install, upgrade, uninstall")
    lc.add_argument("--approve", action="store_true", help="the owner's go-ahead: this installs software")
    lc.set_defaults(fn=cmd_lifecycle)

    ex = sub.add_parser("exam", parents=[common], help="measure models with and without the kit")
    ex.add_argument("action", choices=["run", "report"])
    ex.add_argument("--model", nargs="+", default=[], help="model ids as the server lists them")
    ex.add_argument("--toolset", nargs="+", default=["raw", "kit"], choices=["raw", "kit"])
    ex.add_argument("--task", nargs="*", help="task ids (default: all)")
    ex.add_argument("--base", default="http://localhost:1234/v1", help="OpenAI-compatible server (LM Studio)")
    ex.add_argument("--out", help="results folder (default: exam-results/)")
    ex.add_argument("--max-rounds", type=int, default=10)
    ex.set_defaults(fn=cmd_exam)

    from .gdocs import cli as gdocs_cli                  # fieldkit docs ... (fieldkit/gdocs/cli.py)
    gdocs_cli.register(sub, common)

    k = sub.add_parser("kernel", parents=[common], help="Linux kernel build helpers")
    ks = k.add_subparsers(dest="action", required=True)
    lv = ks.add_parser("localversion", parents=[common], help="make the kernel version suffix")
    lv.add_argument("--base", required=True)
    lv.add_argument("--tags", nargs="+", required=True)
    lv.add_argument("--year", type=int, choices=(2, 4), default=2)
    fr = ks.add_parser("fragment", parents=[common], help="make a kernel config fragment from an injector script")
    fr.add_argument("injector")
    fr.add_argument("--out")
    mc = ks.add_parser("migrate-check", parents=[common], help="before porting: what carries over to the new kernel")
    mc.add_argument("--project", required=True, help="the kernel project (patches/, registry, shipped files)")
    mc.add_argument("--old", required=True, help="pristine tree of the version the patches were made for")
    mc.add_argument("--new", required=True, help="pristine tree of the new version")
    mc.add_argument("--out", help="also write the report here (evidence for the release notes)")
    ma = ks.add_parser("migrate-apply", parents=[common], help="write the ported files when every anchor is unambiguous")
    ma.add_argument("--project", required=True)
    ma.add_argument("--new", required=True, help="pristine tree of the new version")
    mv = ks.add_parser("migrate-verify", parents=[common], help="after porting: same lines, byte-for-byte rebuild")
    mv.add_argument("--project", required=True)
    mv.add_argument("--new", required=True, help="pristine tree of the new version")
    mv.add_argument("--old-patches", required=True, help="a copy of the patches/ folder before the migration")
    mv.add_argument("--out", help="also write the report here")
    k.set_defaults(fn=cmd_kernel)

    lp = sub.add_parser("laptop", parents=[common], help="a laptop's everyday repairs: cpu, alerts, sound, volume, "
                                                         "video, wallpaper, rules (fieldkit/laptop)")
    lp.add_argument("area", choices=["cpu", "alerts", "sound", "volume", "video", "wallpaper", "rules"])
    lp.add_argument("action", nargs="?", help="cpu: check|guard|install|uninstall|status; alerts: say|hook|watch|"
                                              "install; sound: diagnose|fix|undo|open|drivers; rules: check|sync")
    lp.add_argument("args", nargs="*", help="alerts say: done|focus|look; sound open: sound|devices|settings|maker; "
                                            "rules: SOURCE COPY...")
    lp.add_argument("--apply", action="store_true", help="sound fix, video, alerts install: do it (without: the plan)")
    lp.add_argument("--set", type=int, help="volume: set the master volume to this percent")
    lp.add_argument("--claude-code", dest="claude_code", action="store_true", help="alerts install: Claude Code's hooks")
    lp.add_argument("--antigravity", action="store_true", help="alerts install: the watcher, started at login")
    lp.set_defaults(fn=cmd_laptop)

    tp = sub.add_parser("tester-path", parents=[common], help="check the commands a tester will be given: each is run from an empty "
                        "home folder and must read clearly (no path-only errors, tracebacks, cut words, ? counts)")
    tp.add_argument("commands", nargs="*", help="the fk commands, each in quotes, e.g. 'fk next' 'fk sitrep'")
    tp.add_argument("--file", help="a file with one command per line")
    tp.add_argument("--sweep", action="store_true", help="every short name of fk, with no arguments")
    tp.add_argument("--shard", help="I/N: run every Nth short name, starting at I")
    tp.set_defaults(fn=cmd_tester_path)

    vp = sub.add_parser("voice", parents=[common], help="voice alerts that speak only when there is something new for "
                                                        "you (status, on, off, mute); on Linux also a better voice")
    vp.add_argument("action", nargs="?", default="status",
                    choices=["status", "on", "off", "mute", "unmute", "test", "hook", "drain", "wire", "doctor", "install", "say", "clean"])
    vp.add_argument("--event", choices=["stop", "notification"], help="hook: which hook calls (JSON on stdin)")
    vp.add_argument("--agent", default="claude", help="hook: the adapter in voice/hook.yaml")
    vp.add_argument("--add", action="store_true", help="wire: also where no speech hook exists (a fresh install)")
    vp.add_argument("args", nargs="*", help="say: the sentence; mute, unmute: a word from the session title")
    vp.add_argument("--apply", action="store_true", help="install, clean: do it (without: the plan)")
    vp.set_defaults(fn=cmd_voice)

    wd = sub.add_parser("watchdog", parents=[common], help="keep this laptop online, or say so out loud: "
                                                           "status, run, test, pause, resume, install (fieldkit/watchdog)")
    wd.add_argument("action", choices=["status", "run", "test", "pause", "resume", "install", "uninstall", "windows-task"])
    wd.add_argument("args", nargs="*", help="pause: how many minutes; windows-task: optional output folder")
    wd.add_argument("--apply", action="store_true", help="install: do it (without: the plan)")
    wd.add_argument("--alarm-after", type=int, default=90, help="offline seconds before the alarm (90)")
    wd.add_argument("--reconnect-after", type=int, default=20, help="offline seconds before rejoining (20)")
    wd.set_defaults(fn=cmd_watchdog)

    for _n, _h in (
        ("network", "unified Wi-Fi, routing, router, LAN & offline-watchdog toolkit with human aliases & examples (fieldkit/network)"),
        ("wlan", "human alias for `fieldkit network` (Wi-Fi radios, scan, connect, diagnose, channels, routes)"),
        ("show", "quick overview of Wi-Fi radios, active link, routes, profiles, devices, router & watchdog (fieldkit/network)"),
        ("diagnose", "Fully offline Wi-Fi & network diagnostic: radios, air, profile, OS logs, DHCP, NCSI, routes (fieldkit/network)"),
        ("diag", "short human alias for `fieldkit diagnose`"),
        ("connect", "switch Wi-Fi radio on if needed, join `[to] SSID` (or strongest saved), verify internet (fieldkit/network)"),
        ("join", "human alias for `fieldkit connect`"),
        ("reconnect", "human alias for `fieldkit connect`"),
    ):
        sub.add_parser(_n, add_help=False, help=_h).add_argument("args", nargs=argparse.REMAINDER)

    for _n, (_m, _h) in LESSON_TOOLS.items():
        sub.add_parser(_n, add_help=False, help=_h).add_argument("args", nargs=argparse.REMAINDER)

    wf = sub.add_parser("wifi", parents=[common], help="why the wifi is slow, answered from the "
                                                       "hardware: doctor, scan, channels, card, "
                                                       "upgrade, help (fieldkit/wifi)")
    # devices and calibrate exist in the standalone file and were missing here.
    # The two entry points must offer the same things as well as print the same
    # numbers: the layman track described `fieldkit wifi devices` and it did not
    # exist (found 2026-10-13, second divergence between these two front doors).
    wf.add_argument("action", choices=["help", "doctor", "scan", "channels", "card", "upgrade", "gui",
                                       "watch", "rate", "devices", "calibrate"])
    wf.add_argument("--mbps", type=float, help="rate: the 'connection speed' a device reports")
    wf.add_argument("--ssid", help="watch: the network name, exactly, punctuation included")
    wf.add_argument("--bssid", help="watch: the radio's MAC, when one name covers both bands")
    wf.add_argument("--samples", type=int, default=8, help="watch: how many scans (8)")
    wf.add_argument("--band", default="2.4", choices=["2.4", "5"], help="which band (2.4)")
    wf.add_argument("--avoid", default="", help="channels you control elsewhere, e.g. 6")
    wf.add_argument("--check", type=int, metavar="CH", help="what does channel CH overlap")
    wf.add_argument("--why", action="store_true", help="the argued rationale only")
    wf.add_argument("--networks", action="store_true", help="every network, not the channels")
    wf.add_argument("--profile", help="a named tuning profile. NEVER automatic: without this "
                                      "the values are neutral and suit any machine")
    wf.add_argument("--list-profiles", action="store_true", help="what profiles exist")
    wf.add_argument("--mine", action="append", default=None, metavar="SSID",
                    help="your OWN access point, never counted against itself")
    wf.add_argument("--count-mine", action="store_true", help="include your own AP (biased)")
    wf.add_argument("--devices", choices=["mixed", "local"], default=None,
                    help="'local': YOU confirm every device here can use channels 12 and 13. "
                         "Never guessed, because only you can know it")
    wf.add_argument("--technical", action="store_true", help="the full engineering table")
    wf.add_argument("--no-sweep", action="store_true",
                    help="devices: read the address table without waking anything")
    wf.add_argument("--anonymise", "--anonymize", action="store_true", dest="anonymise",
                    help="replace the neighbours' names and the unique half of their "
                         "addresses, so the output can be shown to somebody. Every "
                         "MEASUREMENT stays real")
    wf.add_argument("--at", action="append", default=None, metavar="METRES:DBM",
                    help="calibrate: a reading at a KNOWN distance, e.g. --at 2.88:-34. "
                         "Repeat at two or more DIFFERENT distances to fit this building")
    wf.add_argument("--score", type=int, metavar="CH", help="the arithmetic behind one score")
    wf.add_argument("--case", type=int, metavar="CH", help="argue YOUR channel vs the pick")
    wf.set_defaults(fn=cmd_wifi)

    up = sub.add_parser("update", parents=[common],
                        help="what on this machine is behind what was published, and the "
                             "line that fixes it (fieldkit/update)")
    up.add_argument("--only", choices=["apt", "github", "native"],
                    help="one source instead of all three")
    up.add_argument("--apply", action="store_true",
                    help="do the ones that need no root, then read the artifact back")
    up.set_defaults(fn=cmd_update)

    nt = sub.add_parser("net", parents=[common], help="which interface carries your traffic, "
                                                      "what kind of line it is, and what antenna "
                                                      "the cellular bands need (fieldkit/net)")
    nt.add_argument("action", choices=["route", "compare", "kind", "router", "risk",
                                       "cellular", "antenna"])
    nt.add_argument("--iface", help="interface, for prefer/unprefer")
    nt.add_argument("--ip", help="the router's address (default: the gateway)")
    nt.add_argument("--bands", help="carriers in use, e.g. B3+B3+B7+n78+n78")
    nt.add_argument("--cable-m", type=float, default=5.0, help="planned coax run, metres (5)")
    nt.add_argument("--cable", default="RG174 (thin, supplied with most kits)",
                    help="coax type, for the loss budget")
    nt.set_defaults(fn=cmd_net)

    ex = sub.add_parser("explain", parents=[common], help="a written explanation, from a file: "
                                                          "no model, no tokens (fieldkit/explain)")
    ex.add_argument("topic", nargs="?", help="omit to list what can be explained")
    ex.add_argument("--lang", help="a language code, e.g. ro. Falls back to English and says so")
    ex.add_argument("--check", action="store_true", help="verify every translation has an original")
    ex.set_defaults(fn=cmd_explain)

    tm = sub.add_parser("terminal", parents=[common],
                        help="open a terminal window in front of a person with a command ready: doctor, ask (wait for "
                             "their Enter), run (fieldkit/terminal)")
    tm.add_argument("action", choices=["doctor", "ask", "run", "history"])
    tm.add_argument("command", nargs=argparse.REMAINDER, help="the command, after --; give the program's full path")
    tm.add_argument("--title", default=None)
    tm.add_argument("--say", action="store_true", help="also speak the first line, for a reader who hears better than reads")
    tm.set_defaults(fn=cmd_terminal)

    te = sub.add_parser("teach", parents=[common],
                        help="a teaching log from a session transcript: every command run, in order, with what came "
                             "back (fieldkit/teach)")
    te.add_argument("session", nargs="?", default="newest",
                    help="session id prefix, a .jsonl path, 'newest', or 'propose' (then LOG is the teaching log)")
    te.add_argument("log", nargs="?", help="with propose: the teaching log to read")
    te.add_argument("--out", required=True, help="the markdown log to write; with propose, the folder for the drafts")
    te.add_argument("--name", default=None, help="with propose: the pipeline name for the draft")
    te.add_argument("--since", default="", help="ISO time; commands before it are left out")
    te.add_argument("--tools", default="Bash,PowerShell", help="tool names to include, comma-separated")
    te.add_argument("--max-chars", type=int, default=4000, help="output kept per command")
    te.add_argument("--title", default=None)
    te.set_defaults(fn=cmd_teach)

    st = sub.add_parser("sitrep", parents=[common],
                        help="a situation report a reader can take in a few seconds at a time: template, check, "
                             "render, example, doctor (fieldkit/sitrep)")
    st.add_argument("action", nargs="?", default="gather", choices=["template", "check", "render", "example", "doctor", "gather", "types",
                                       "state", "rhythm", "roundup", "open", "numbers"])
    st.add_argument("file", nargs="?", help="the filled-in report (check, render); state: write|refresh|check|"
                                            "import|list")
    st.add_argument("target", nargs="?", help="state: the job folder")
    st.add_argument("--type", dest="rtype", default=None,
                    help="template/check: report type sitrep|brief|order|state|aar (fieldkit/reports/schema.yaml)")
    st.add_argument("--interval-min", type=float, default=None, help="rhythm: the roll call interval")
    st.add_argument("--out", default=None, help="template/example: write the skeleton to this file (an agent's "
                                                "`> file` is paged; --out never is)")
    st.add_argument("--all", dest="all_sessions", action="store_true", help="roundup: include archived sessions")
    st.add_argument("--session", help="check: also back every claim with this session's tool output "
                                      "(fieldkit honesty; rule HONESTY)")
    st.add_argument("--lang", default=None, help="heading language: en es it pt ro (default: the one you chose, else English)")
    st.add_argument("--order", choices=["ask-first", "classic"], default="ask-first",
                    help="ask-first puts 'What I need from you' second; classic is the military order, asks last")
    st.add_argument("--md", action="store_true", help="render as markdown instead of plain text")
    st.add_argument("--render", action="store_true", help="gather: the facts as a checked report, no model")
    st.add_argument("--since", default=None, help="gather --type: how far back, 2h, 1d, 30m or a date; default "
                                                  "since the last report of that type")
    st.add_argument("--words", action="store_true", help="gather: one Haiku call writes the prose (never above haiku)")
    st.add_argument("--hours", type=int, default=24, help="gather: tasks that ended within this many hours")
    st.set_defaults(fn=cmd_sitrep)

    sh = sub.add_parser("shot", parents=[common], help="read numbers off a screenshot: read, "
                                                       "speedtest, verdict (fieldkit/shot)")
    sh.add_argument("action", choices=["read", "speedtest", "verdict"])
    sh.add_argument("files", nargs="+", help="the image files")
    sh.add_argument("--wan", choices=["fixed", "cellular"], help="verdict: the kind of line (`fieldkit net kind` says which)")
    sh.set_defaults(fn=cmd_shot)

    rp = sub.add_parser("repro", parents=[common],
                        help="two builds compared byte for byte: REPRODUCED, or which bytes differ (inside archives) and why")
    rp.add_argument("action", choices=["compare"])
    rp.add_argument("a", help="the first build: a file or a folder")
    rp.add_argument("b", help="the second build, made elsewhere")
    rp.add_argument("--root", nargs=2, metavar=("ROOT_A", "ROOT_B"),
                    help="the two build folders, so a folder baked into a binary is named as the cause")
    rp.set_defaults(fn=cmd_repro)

    th = sub.add_parser("thermal", parents=[common], help="CPU temperature: proven sources, a thermald-like governor for builds")
    th.add_argument("action", choices=["status", "prove", "watch", "profile", "monitor", "autostart", "log", "journal", "ensure", "budget", "sensors"])
    th.add_argument("--install", action="store_true", help="ensure: also install the keeper (Task Scheduler / systemd user timer) that runs ensure at logon, every 5 min and on resume")
    th.add_argument("value", nargs="?", help="profile: quiet|balanced|performance|off; autostart: on|off")
    th.add_argument("--stop", action="store_true", help="monitor: stop the running monitor (the cap goes back to 100%%)")
    th.add_argument("--seconds", type=int, default=60, help="watch: how long")
    th.add_argument("--forever", action="store_true",
                    help="watch: the always-on machine-wide governor (started at logon); one per computer")
    th.add_argument("--target", type=float, default=75.0, help="watch: target C for the cap")
    th.add_argument("--interval", type=int, default=60, help="log (Linux): seconds between lines")
    th.add_argument("--until-pid", dest="until_pid", type=int, help="log (Linux), monitor (both systems): run until this "
                                                                     "process ends (a build); log ignores --seconds then")
    th.set_defaults(fn=cmd_thermal)

    pw = sub.add_parser("power", parents=[common], help="why a computer shut down or slept: incidents classed beside the thermal journal; the ibmpmsvc sleep drift check; investigate ranks the suspects of an unexplained cut")
    pw.add_argument("action", choices=["incidents", "drift", "audit", "investigate", "sleep", "hibernate", "hybrid-sleep", "off", "wake"])
    pw.add_argument("--mac", help="wake: the other computer's wired MAC address")
    pw.add_argument("--broadcast", help="wake: broadcast address (default 255.255.255.255)")
    pw.add_argument("--write-fix", action="store_true", help="audit: write the one self-elevating script for the missing admin steps")
    pw.add_argument("--callers", help="audit: who started PROCESS (e.g. powercfg.exe), from Security 4688")
    pw.add_argument("--since", help="incidents, investigate: YYYY-MM-DD (default 7 days ago)")
    pw.add_argument("--days", type=int, default=7, help="drift: how many days back")
    pw.add_argument("--apply", action="store_true", help="sleep/hibernate/hybrid-sleep/off: really do it (without: only says what it would run); drift: set the sleep button on AC to do nothing (no admin; before/after recorded)")
    pw.set_defaults(fn=cmd_power)

    bh = sub.add_parser("build-harness", parents=[common],
                        help="Firefox & kernel build harness: vault, checked steps, checkpoints")
    bh.add_argument("action", choices=["latest", "vault", "start", "approve", "next", "status", "submit",
                                       "unblock", "request", "rewind", "log", "watch", "report", "drive", "compare", "audit", "preflight", "build-gate", "build-run", "build-verify", "install", "post-install", "truthbound", "repair", "capture", "leakgate", "leakgate-approve", "leakgate-propose", "leakgate-baseline", "leakgate-dispositions", "leakgate-rejudge", "export-hand", "rebase-set", "platform-steps", "release-roundtrip", "record", "decisions", "claims", "creep", "brief", "briefs", "decide", "deferred", "verify", "snapshot", "visual", "migrate", "netbench", "replay", "techniques", "probe", "release-check", "ui-check", "check-change", "images", "weigh", "about-pages", "about-registry", "hidden-pages-doc", "release-cover", "timebombs", "lists-refresh", "calibrate", "stops", "leakgate-summary", "leakgate-scope", "installer-test", "release-publish", "night-pack", "satellite", "window", "awake", "follow",
                                       "probe-compare", "stats", "leakgate-status", "leakgate-context", "leakgate-runs", "set-proof",
                                       "leakgate-proposal", "leakgate-selftest", "leakgate-ci", "herald", "repro", "proposals", "accept", "drop", "lessons", "describe", "fluent-check", "withdraw", "companions", "api-drift", "archive-gap", "loss-audit", "decode-test", "pref-bisect", "clip-check", "symptom", "binary-patches", "whole-files", "profile-fresh", "profile-check", "profile-keep", "pref-conflicts", "runbook", "search-strip", "carry", "profile-diff", "release-page", "release-shots"])
    bh.add_argument("--apply", action="store_true", help="companions, api-drift: apply what checks cleanly and checkpoint the work tree")
    bh.add_argument("--since", help="stats: only journal events from this date or time on (2026-10-02, 2026-10-02 08:00)")
    bh.add_argument("--until", help="stats: only journal events up to this date (the whole day) or time")
    bh.add_argument("--park", help="migration control: do NOT run this record/repair/build-run/decide; park it as a ticket with this reason")
    bh.add_argument("--static", action="store_true", help="visual, ui-check: only the static layer (the ported tree; no browser is started)")
    bh.add_argument("--out", help="snapshot: where to write the captured set (default Build.Work/snapshot-<version>); "
                                  "netbench: the results folder (default <firefox.root>/bench)")
    bh.add_argument("--prove", action="store_true", help="snapshot: rebuild a pristine copy from the set and compare it with the live tree")
    bh.add_argument("--reopen", action="store_true", help="verify: put every false completion back to pending")
    bh.add_argument("--run", action="store_true", help="repro: make the second build, then compare (hours)")
    bh.add_argument("--compare", action="store_true", help="repro: only compare a second build already made")
    bh.add_argument("args", nargs="*")
    bh.add_argument("--fix-locks", action="store_true", help="preflight: remove stale git locks (only when no git process runs)")
    bh.add_argument("--force", action="store_true", help="build-run: pass --force to the owner's build stage when ONLY build-dependent blockers fail; unblock skip / deferred --do: the owner away from a terminal proves it with the signing-key passphrase (a model cannot)")
    bh.add_argument("--no-backup", action="store_true", dest="no_backup", help="install: skip the backup (never the default)")
    bh.add_argument("--drive", action="store_true", help="post-install: allow the checks that take the keyboard (announced, 20 s countdown)")
    bh.add_argument("--strict", action="store_true", help="decisions: a pending decision counts as not done (release, baseline); "
                                                          "claims: every claim PROVEN, every patch IMPLEMENTED or explained")
    bh.add_argument("--report", help="claims: where to write the public audit report (default <owner>/claims/AUDIT-<major>.md)")
    bh.add_argument("--release", action="store_true", help="leakgate: release run (full durations, 3 repetitions, packets required)")
    bh.add_argument("--repeat", type=int, help="leakgate: repetitions per scenario; netbench: repetitions per bench (default 3)")
    bh.add_argument("--bench", help="netbench: comma list of B1,B2,B3,B4,B5 (default all)")
    bh.add_argument("--profile", choices=["normal", "satellite", "slow", "satellite-emulated", "slow-emulated", "upstream-buffers", "upstream-memcache", "upstream-both"], help="netbench: browser mode level or RAM variant (default normal)")
    bh.add_argument("--links", help="netbench: comma list of broadband,starlink,geo,austere (default all)")
    bh.add_argument("--label", help="netbench: the name of this result (e.g. before-build16)")
    bh.add_argument("--moz-log", dest="moz_log", help="netbench: MOZ_LOG modules written per visit into a kept folder "
                                                       "beside the result (e.g. cache2:5,nsHttp:5)")
    bh.add_argument("--keep-profile", dest="keep_profile", action="store_true",
                    help="netbench: keep a copy of every profile (its cache) beside the result")
    bh.add_argument("--no-images", dest="no_images", action="store_true",
                    help="netbench: the profiles load no images (permissions.default.image 2) on top of --profile")
    bh.add_argument("--soak", type=int, help="leakgate: startup-idle duration in seconds (spec: 1800 or 3600)")
    bh.add_argument("--firewall", action="store_true", help="leakgate (elevated): outbound block rule for the direct build copy, removed at the end")
    bh.add_argument("--packets-only", action="store_true", dest="packets_only", help="capture: only the frame-level pktmon pass (needs an admin shell)")
    bh.add_argument("--only", help="post-install: comma list of check names to run; visual: comma list of about: pages (a partial run is never OK); migrate check: comma list of stages (S0,S4)")
    bh.add_argument("--restore", help="install: put a backup directory back instead of installing")
    bh.add_argument("--install-dir", dest="install_dir", help="install: the directory to install into (default: the registered install)")
    bh.add_argument("--build", action="store_true", help="preflight: also check what a compile needs (disk, fan control)")
    bh.add_argument("--fast", action="store_true", help="release-check: skip the post-install rows (read as \"--fast\" in the arguments, never declared, so it was refused until 2026-10-18)")
    bh.add_argument("--truth-task", dest="truth_task", help="truthbound: the task whose tree is the truth (default firefox-155.0.1)")
    bh.add_argument("--model", action="store_true", help="preflight: also check that the model server answers")
    bh.add_argument("--technical", action="store_true", help="brief: the full technical brief instead of the plain-words one")
    bh.add_argument("--do", help="brief: the exact sentence the brief told you to type, to carry out the safe fix")
    bh.add_argument("--words", help="decide: what the maintainer decided, in their own words (recorded as the provenance)")
    bh.add_argument("--task")
    bh.add_argument("--pin", help="start: a stable version instead of the latest (e.g. 155.0.1)")
    bh.add_argument("--source", help="start: repository URL or local git path holding the release tag")
    bh.add_argument("--budget", type=int, default=100_000, help="the model's context window, in tokens")
    bh.add_argument("--workdir")
    bh.add_argument("--version", help="vault verify/restore: a version other than the newest")
    bh.add_argument("--note", help="submit: a note for the log; request: why; unblock skip: the reason, journaled (the audit row \x27no step skipped without a reason\x27 reads it)")
    bh.add_argument("--all", action="store_true", help="accept: every waiting proposal, in one go (the command the harness prints for the owner)")
    bh.add_argument("--dry-run", action="store_true", help="submit: run the check only; no attempt spent, nothing changed (try it before every submit)")
    bh.add_argument("--hand", action="store_true", help="submit: a PERSON ported this hunk by hand; judge it by meaning (removed lines gone, added text's tokens present), not by the letter")
    bh.add_argument("--adapted", default="", help="submit: the MODEL declares an adapted port (a symbol renamed upstream, code moved) with its reason; judged by meaning, saved as a proposal for the owner's one-go acceptance, no attempt spent")
    bh.add_argument("--session", help="watch/report: a Gorilla OpenCode session id (default: the newest)")
    bh.add_argument("--harness", help="start: the Gorilla.firefox folder to read patches from (default firefox.root)")
    bh.add_argument("--emerge", action="store_true", help="start: record the tree `fieldkit emerge` already patched (--pin, --workdir, --harness); idempotent")
    bh.add_argument("--agent", help="drive: the agent command (default gorilla-opencode)")
    bh.add_argument("--max-jobs", type=int, help="drive: stop after this many jobs")
    bh.add_argument("--job-timeout", help="drive: time limit per job, e.g. 45m")
    bh.add_argument("--reference", help="compare: a person-made result folder (the answer key)")
    bh.add_argument("--tools", action="store_true", help="drive: let the model edit with tools instead of answering in text")
    bh.add_argument("--line-ops", action="store_true", help="drive: use line operations (DELETE/CHANGE/INSERT) instead of REMOVE/KEEP questions")
    bh.set_defaults(fn=cmd_build_harness)
    sf = sub.add_parser("searchfox", help="Search Firefox source on Mozilla's Searchfox index")
    sf_sub = sf.add_subparsers(dest="sf_action", metavar="subcommand")
    for sf_name, sf_help in _SEARCHFOX_SUBCOMMANDS.items():
        p_sf = sf_sub.add_parser(sf_name, help=sf_help)
        p_sf.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed to searchfox_tools.py")
        p_sf.set_defaults(fn=cmd_searchfox)
    sf.set_defaults(fn=cmd_searchfox)
    dt = sub.add_parser("dual-track", help="Prepare, render, check and clean up plain-language and developer documents")
    dt_sub = dt.add_subparsers(dest="dt_action", metavar="subcommand")
    for dt_name, (_, dt_help) in _DUAL_TRACK_SUBCOMMANDS.items():
        p_dt = dt_sub.add_parser(dt_name, help=dt_help)
        p_dt.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed to dual_track.py")
        p_dt.set_defaults(fn=cmd_dual_track)
    dt.set_defaults(fn=cmd_dual_track)
    for name, what in CARD_COMMANDS.items():
        if name not in sub.choices:
            sub.add_parser(name, add_help=False, help=what.replace("%", "%%")).add_argument("args", nargs=argparse.REMAINDER)
    return ap


def cmd_build_harness(a):
    from .buildh import cli as bh, task
    try:
        return bh.run(a, lambda obj, human: _emit(obj, a.json, human))
    except task.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


_SEARCHFOX_SUBCOMMANDS = {
    "search": "Search Firefox source on Mozilla's Searchfox index: matching lines with file and line number",
    "symbol": "Where a Firefox symbol is defined and used, from Searchfox",
    "includers": "Firefox files that include a header, from Searchfox",
    "deps": "The include lines of one Firefox file, from Searchfox",
    "blast-radius": "Every Firefox file that mentions a name, with how many times (impact map), from Searchfox",
    "map": "Where a Firefox class is defined, plus usages with nearby lines, from Searchfox",
    "file": "The Searchfox web address of a Firefox source file (works offline)",
    "svg-keeplist": "Is an SVG referenced anywhere in Firefox, from Searchfox",
}
_SEARCHFOX_ALIASES = {f"searchfox-{k}": k for k in _SEARCHFOX_SUBCOMMANDS if k != "search"}


def cmd_searchfox(a):
    from fieldkit import proc as fkproc
    from pathlib import Path
    from .core import settings
    action = getattr(a, "sf_action", None)
    if not action:
        print("usage: fieldkit searchfox {" + ",".join(_SEARCHFOX_SUBCOMMANDS) + "} ...", file=sys.stderr)
        return 2
    tool = Path(settings.expand("${FIELDKIT}")) / "toolbox" / "searchfox-tools" / "searchfox_tools.py"
    if not tool.is_file():
        print(f"NOT GATHERED: {tool} (run: fieldkit gather --only searchfox-tools)", file=sys.stderr)
        return 3
    extra = list(getattr(a, "args", None) or [])
    r = fkproc.run([sys.executable, str(tool), action, *extra])
    return r.returncode


_DUAL_TRACK_SUBCOMMANDS = {
    "code-prep": (["code", "prep"], "Prepare plain-language and developer documents for a source file or folder"),
    "code-render": (["code", "render"], "Turn the filled document specs into Markdown and check them"),
    "precheck": (["precheck"], "Rule check of source files or a patch for left-behind defects"),
    "session-prep": (["session", "prep"], "Prepare documents about the work done in a git folder"),
    "session-render": (["session", "render"], "Turn the filled session specs into Markdown and check them"),
    "release-prep": (["release", "prep"], "Prepare release notes from a changelog or diff file"),
    "release-render": (["release", "render"], "Turn the filled release-note specs into Markdown and check them"),
    "cleanup": (["cleanup"], "Move the working files out of a docs folder once its Markdown is committed"),
}
_DUAL_TRACK_ALIASES = {
    "dual-track-generator": "code-prep",
    "dual-track-code-render": "code-render",
    "dual-track-precheck": "precheck",
    "dual-track-session-prep": "session-prep",
    "dual-track-session-render": "session-render",
    "dual-track-release-prep": "release-prep",
    "dual-track-release-render": "release-render",
    "dual-track-cleanup": "cleanup",
}


def _dual_track_argv(args):
    """argparse.REMAINDER drops a leading option (--input FILE): a `--` after the subcommand keeps all of it (G19.153)."""
    ok = args[:1] == ["dual-track"] and args[1:2] and args[1] in _DUAL_TRACK_SUBCOMMANDS and args[2:3] not in (["--"], ["--help"], ["-h"])
    return [*args[:2], "--", *args[2:]] if ok and args[2:] else args


def cmd_dual_track(a):
    from fieldkit import proc as fkproc
    from pathlib import Path
    from .core import settings
    action = getattr(a, "dt_action", None)
    if not action or action not in _DUAL_TRACK_SUBCOMMANDS:
        print("usage: fieldkit dual-track {" + ",".join(_DUAL_TRACK_SUBCOMMANDS) + "} ...", file=sys.stderr)
        return 2
    tool = Path(settings.expand("${FIELDKIT}")) / "toolbox" / "dual-track-doc-generator" / "dual_track.py"
    if not tool.is_file():
        print(f"NOT GATHERED: {tool} (run: fieldkit gather --only dual-track-doc-generator)", file=sys.stderr)
        return 3
    sub_args, _ = _DUAL_TRACK_SUBCOMMANDS[action]
    extra = list(getattr(a, "args", None) or [])
    extra = extra[extra[:1] == ["--"]:]
    r = fkproc.run([sys.executable, str(tool), *sub_args, *extra])
    return r.returncode


def cmd_wifi(a):
    from . import wifi
    if getattr(a, "anonymise", False):
        # Through the environment, not an argument: the sanitising happens at the
        # scan boundary so EVERY view inherits it, including the window, the JSON
        # and anything written later that forgets to ask for it.
        from .wifi import channelsurvey as _cs
        os.environ[_cs.ANONYMISE_ENV] = "1"
    if a.action == "help":
        from .network import cli as network_cli
        print(WIFI_HELP + "\n" + network_cli.HELP_EXAMPLES, end="")
        return 0
    if a.action == "doctor":
        d = wifi.doctor()
        _emit(d, a.json, lambda x: print("\n".join(wifi.lines(x))))
        return wifi.exit_code(d)
    if a.action == "scan":
        nets = wifi.scan()
        _emit({"networks": nets}, a.json, lambda x: print("\n".join(
            f"  {n['signal']:>3}%  ch {n['channel']:<3} {n['band']:<8} {n['ssid']}"
            for n in sorted(x["networks"], key=lambda n: -n["signal"]))))
        return 0
    if a.action == "upgrade":
        _emit(wifi.upgrade(), a.json, lambda x: print(json.dumps(x, indent=1, default=str)))
        return 0
    if a.action == "rate":
        from .wifi import channelsurvey as cs
        if a.mbps is None:
            print("REFUSED: pass --mbps with the number your device shows, e.g. --mbps 2401",
                  file=sys.stderr)
            return 2
        d = cs.decode_rate(a.mbps)
        _emit(d, a.json, lambda x: print("\n".join(cs.rate_lines(x))))
        return 2 if "standard" not in d else 0
    if a.action == "watch":
        from .wifi import channelsurvey as cs
        if not (a.ssid or a.bssid):
            print("REFUSED: pass --ssid or --bssid. Watching 'the network' is ambiguous when "
                  "several are in range.", file=sys.stderr)
            return 2
        d = cs.watch(a.ssid, a.bssid, samples=a.samples)
        _emit(d, a.json, lambda x: print("\n".join(cs.watch_lines(x))))
        return 2 if "error" in d else 0
    if a.action == "devices":
        from .wifi import channelsurvey as cs
        devs = cs.local_devices(sweep=not a.no_sweep)
        _emit(devs, a.json, lambda x: print("\n".join(cs.device_lines(x))))
        return 0
    if a.action == "calibrate":
        from .wifi import channelsurvey as cs
        pts = []
        for item in a.at or ():
            m = re.match(r"\s*([0-9.]+)\s*:\s*(-?[0-9.]+)\s*$", item)
            if not m:
                print(f"REFUSED: {item!r} is not METRES:DBM, e.g. 2.88:-34", file=sys.stderr)
                return 2
            pts.append((float(m.group(1)), float(m.group(2))))
        d = cs.calibrate(pts)
        _emit(d, a.json, lambda x: print("\n".join(cs.calibration_lines(x))))
        return 2 if "error" in d else 0
    if a.action in ("channels", "card", "gui"):
        from .wifi import channelsurvey as cs
        if a.list_profiles:
            for n in cs.list_profiles():
                cfg, _ = cs.load_profile(n)
                print(f"  {n:<12} {cfg.get('description', '')}")
            print("\nWithout --profile the values are neutral and suit any machine.")
            return 0
        if a.action == "gui":
            return cs.gui()
        if a.action == "card":
            c = cs.card_report()
            _emit(c, a.json, lambda x: print(cs.card_lines(x)))
            return 0 if c["read"] else 3
        cfg, prob = cs.load_profile(a.profile)
        if a.devices:
            cfg["devices"] = a.devices
        if prob:
            print("REFUSED: " + prob, file=sys.stderr)
            return 2
        nets, problem = cs.scan()
        if problem:
            print("REFUSED: " + problem, file=sys.stderr)
            return 2
        excl = {int(x) for x in re.findall(r"\d+", a.avoid)}
        # the SAME own-AP rule as the standalone file: the two entry points must
        # never disagree about the numbers they print (they did, 2026-10-13)
        mine = set(a.mine or ())
        if not mine and not a.count_mine:
            here = cs.current_network()
            if here:
                mine.add(here)
        if a.count_mine:
            mine = set()
        rows, rules = cs.analyse(nets, a.band, avoid=excl, cfg=cfg, mine=mine)
        rec = cs.recommend(rows, a.band, cfg=cfg)
        here_ch = next((n.channel for n in nets if n.ssid in mine), None)
        if a.json:
            print(cs.to_json(nets, rows, rec, rules, a.band, cfg))
        elif a.score is not None:
            print("\n".join(cs.breakdown_lines(
                cs.score_breakdown(nets, a.score, a.band, cfg, mine))))
        elif a.case is not None:
            print("\n".join(cs.case_for(rows, rec, a.case, rules, cfg)))
        elif a.check is not None:
            print("\n".join(cs.warn_about(rows, a.check)))
        elif a.networks:
            print(cs.network_table(nets, a.band))
        elif a.why:
            print("\n".join(cs.rationale(rows, rec, rules, a.band, cfg)))
        elif a.technical:
            print(cs.text_report(nets, rows, rec, rules, a.band, cfg))
        else:
            print(cs.plain_report(nets, rows, rec, rules, a.band, cfg, here_ch))
        return 0
    raise SystemExit("fieldkit wifi doctor|scan|channels|card|gui|upgrade|watch|rate|devices|calibrate")


def cmd_update(a):
    """What is behind. Reports by default; --apply does only the rootless ones."""
    from . import update as U
    r = U.survey()
    if a.only:
        keep = {"apt": {"apt": r["apt"]}, "github": {"github": r["github"]},
                "native": {"native": r["native"]}}[a.only]
        r = dict(r, **{k: ([] if k != a.only and isinstance(v, list) else v)
                       for k, v in (("apt", {"status": U.OK, "items": []}),
                                    ("github", []), ("native", []))})
        r.update(keep)
        r["behind_count"] = sum(1 for x in (r["github"] + r["native"]) if x["status"] == U.BEHIND)
        r["behind_count"] += len(r["apt"].get("items") or [])
        r["unknown_count"] = sum(1 for x in (r["github"] + r["native"]) if x["status"] == U.UNKNOWN)
        r["unknown_count"] += 1 if r["apt"]["status"] == U.UNKNOWN else 0

    if not a.apply:                             # a report changes nothing: no hook, no policy file, no program
        plan = U.apply_plan(r)
        _emit(dict(r, plan=plan), a.json, lambda x: print("\n".join(U.lines(x))))
        if not a.json and plan["needs_root"]:
            print("\nNEEDS ROOT, so it is printed and not run:")
            for item in plan["needs_root"]:
                print(f"  {item['what']}:\n    {item['command']}")
        return 3 if (r["behind_count"] or r["unknown_count"]) else 0

    plan = U.apply_plan(r)
    try:                                        # G15.12: an update replaces the old bare speech hooks
        from .voice import hook as vh
        said = vh.after_update()
    except Exception as e:  # noqa: BLE001 - the update itself goes on
        said = f"voice: hooks not checked ({e}); run fieldkit doctor --install"
    if said and not a.json:
        print(said)
    try:                                        # P54: an upgrade brings every enrolled repo's release policy to the new schema
        from .method import releaseinit
        for moved in releaseinit.migrate_enrolled():
            print(f"release policy upgraded (old file kept as .bak): {moved}")
    except Exception as e:  # noqa: BLE001 - the update itself goes on
        print(f"release policy not checked ({e}); run fieldkit release init --repo . --app NAME")
    done, refused = [], plan["needs_root"]
    for item in plan["doable"]:
        rc, out = U._run(["sh", "-c", item["command"]])
        # Never trust the exit code: read the artefact back (directive 2).
        after = U.survey()
        still = [x for x in after["native"] if x["name"] == item["what"]
                 and x["status"] == U.BEHIND]
        done.append({"what": item["what"], "exit": rc, "fixed": not still,
                     "detail": out.strip()[-200:] if rc else "verified by re-reading the launcher"})
    _emit({"applied": done, "refused": refused}, a.json, lambda x: print(
        "\n".join([f"{'fixed' if d['fixed'] else 'DID NOT TAKE'}  {d['what']}: {d['detail']}"
                    for d in x["applied"]] or ["nothing could be done without root"])
        + ("\n\nNEEDS ROOT, so it is printed and not run:\n" +
           "\n".join(f"  {i['what']}:\n    {i['command']}" for i in x["refused"])
           if x["refused"] else "")))
    return 3 if refused or any(not d["fixed"] for d in done) else 0


def cmd_net(a):
    from .net import route, router, cellular
    # the band maths is pure arithmetic and works anywhere; everything else
    # reads Linux state and must REFUSE rather than report an empty result
    blocked = route.unsupported_here()
    if blocked and a.action not in ("cellular", "antenna"):
        print("REFUSED: " + blocked, file=sys.stderr)
        return 4
    if a.action == "route":
        d = route.route_for()
        _emit(d, a.json, lambda x: print("\n".join(route.lines(x))))
        return route.exit_code(d)
    if a.action == "compare":
        d = route.compare()
        _emit(d, a.json, lambda x: print(json.dumps(x, indent=1, default=str)))
        return 0
    if a.action == "kind":
        d = route.kind()
        _emit(d, a.json, lambda x: print(json.dumps(x, indent=1, default=str)))
        return 0
    if a.action == "router":
        warn = route.gateway_warning()
        if warn and not a.json:
            print("  ! " + warn + "\n", file=sys.stderr)
        d = router.identify(a.ip)
        if warn:
            d["other_routers"] = route.gateways()
        _emit(d, a.json, lambda x: print("\n".join(router.lines(x))))
        return 0
    if a.action == "risk":
        # reads the lockout policy BEFORE any credential is used, so a probe
        # cannot cost the owner access to their own hub
        d = router.risk(a.ip)
        _emit(d, a.json, lambda x: print("\n".join(router.lines(x))))
        return 0
    if a.action in ("cellular", "antenna"):
        if not a.bands:
            print("REFUSED: pass --bands with the hub's own band line, e.g. "
                  "--bands B3+B3+B7+n78+n78. Without it any antenna advice is a guess, "
                  "and a mismatched antenna receives WORSE than none.", file=sys.stderr)
            return 2
        carriers = cellular.parse_bands(a.bands)
        if a.action == "cellular":
            d = cellular.read_status(a.bands)
            _emit(d, a.json, lambda x: print("\n".join(cellular.lines(x))))
            return 0
        d = cellular.antenna_spec(carriers, cable_m=a.cable_m, cable=a.cable)
        _emit(d, a.json, lambda x: print("\n".join(cellular.spec_lines(x))))
        return 2 if "error" in d else 0
    raise SystemExit("fieldkit net route|compare|kind|router|risk|cellular|antenna")


def cmd_explain(a):
    from . import explain
    if a.check:
        d = explain.check()
        _emit(d, a.json, lambda x: print("\n".join(explain.lines(x))))
        return explain.exit_code(d)
    if not a.topic:
        have = explain.topics()
        _emit({"topics": have}, a.json, lambda x: print("\n".join(
            f"  {t:<22} {'+'.join(langs)}" for t, langs in sorted(x["topics"].items()))))
        return 0
    d = explain.explain(a.topic, a.lang)
    _emit(d, a.json, lambda x: print("\n".join(explain.lines(x))))
    return explain.exit_code(d)


def cmd_terminal(a):
    from . import terminal
    if a.action == "doctor":
        d = terminal.doctor()
        _emit(d, a.json, lambda x: print("\n".join(terminal.lines(x))))
        return 0 if d["ok"] else 3
    if a.action == "history":
        rows = terminal.history()
        _emit({"windows": rows}, a.json, lambda x: print("\n".join(terminal.history_lines(x["windows"]))))
        return 0
    cmd, title = terminal.split_args(a.command, a.title)
    # 2026-10-23: `terminal ask --help` opened a window in front of the owner that ran "--help" (and the voice told
    # them to read it); a command is a program, never an option
    if not cmd or cmd[0].startswith("-"):
        raise SystemExit(f"fieldkit terminal {a.action} [--title T] -- /full/path/PROGRAM ARGS ...")
    d = terminal.open_window(cmd, mode=a.action, title=title, say=a.say)
    _emit(d, a.json, lambda x: print("\n".join(terminal.lines(x))))
    return 0 if d["ok"] else 3


def cmd_teach(a):
    from . import teach
    if a.session == "propose":
        if not a.log:
            raise SystemExit("fieldkit teach propose LOG.md --out DIR")
        d = teach.propose(a.log, a.out, name=a.name)
        _emit(d, a.json, lambda x: print(
            f"  wrote {x['out']}: {x['stages']} stage(s), {x['signatures']} signature stub(s), {x['cards']} card "
            f"candidate(s) from {x['commands']} command(s) ({x['failed']} failed). Edit, then fieldkit pipeline plan."
            if x["ok"] else f"  REFUSED: {x['why']}"))
        return 0 if d["ok"] else 3
    d = teach.write(a.session, a.out, since=a.since, tools=tuple(t for t in a.tools.split(",") if t),
                    max_chars=a.max_chars, title=a.title)
    _emit(d, a.json, lambda x: print(f"  wrote {x['out']}: {x['commands']} command(s), {x['failed']} failed, from {x['source']}"
                                     if x["ok"] else f"  REFUSED: {x['why']}"))
    return 0 if d["ok"] else 3


def _sitrep_state(a):
    """fieldkit sitrep state write|refresh|check|import|list [DIR] (fieldkit/reports/jobstate.py)."""
    from .reports import jobstate
    verb = a.file or "list"
    if verb == "list":
        rows = [{"dir": d, "session": r.get("session"), "stale": jobstate.staleness(d)}
                for d, r in sorted(jobstate.registry().items())]
        _emit({"jobs": rows}, a.json, lambda x: print("\n".join(
            [f"  {'STALE' if r['stale'] else 'FRESH'}  {r['dir']}" + (f"  ({r['stale']})" if r["stale"] else "")
             for r in x["jobs"]] or ["  no job folder registered"])))
        return 3 if any(r["stale"] for r in rows) else 0
    if not a.target:
        raise SystemExit(f"fieldkit sitrep state {verb} DIR")
    try:
        if verb in ("write", "refresh"):
            sid = getattr(a, "session", None) or os.environ.get("CLAUDE_CODE_SESSION_ID")
            d = jobstate.write(a.target, session=sid)
        elif verb == "check":
            d = jobstate.check(a.target)
        elif verb == "import":
            d = jobstate.import_readme(a.target)
        else:
            raise SystemExit(f"fieldkit sitrep state write|refresh|check|import|list, not '{verb}'")
    except (OSError, ValueError) as e:
        raise SystemExit(f"REFUSED: {e}")
    def show(x):
        out = [f"  file: {x.get('file')}"]
        if x.get("counts"):
            out.append("  " + ", ".join(f"{v} {k}" for k, v in x["counts"].items()))
        out += [f"  {p}" for p in x.get("problems", [])]
        out.append("  OK" if x.get("ok") else f"  NEXT: {x.get('next') or 'fix the FAIL lines above'}")
        print("\n".join(out))
    _emit(d, a.json, show)
    return 0 if d.get("ok") else 3


def _sitrep_draft(a):
    """fieldkit sitrep gather --type TYPE [--since 2h] [--lang ro] [--out FILE]: the facts filled in, writer slots marked."""
    from .reports import fill
    try:
        r = fill.finish(a.rtype or "sitrep", a.lang, a.since)
    except ValueError as e:
        raise SystemExit(f"REFUSED: {e}")
    text, chk, left = r["text"], r["check"], r["slots"]
    if getattr(a, "out", None):
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text.rstrip("\n") + "\n")
    if a.json:
        print(json.dumps({"type": r["type"], "text": text, "check": chk, "writer_slots": left}, indent=1,
                         ensure_ascii=False))
    else:
        print(text)
        print("\n".join(f"  {p}" for p in chk.get("problems", [])[:5]))
        print(f"  writer slots left: {len(left)}" if left else "  no writer slots: all facts filled")
        nxt = (f"replace each [WRITE] line, then python -m fieldkit sitrep check {a.out or 'FILE'} --type {r['type']}"
               if left else "none, the report passed its check")
        print("NEXT: " + (nxt if chk.get("ok") else "fix the FAIL lines above, then run the check again"))
    return 0 if chk.get("ok") else 3


def cmd_sitrep(a):
    from . import sitrep
    from .core import uilang
    a.lang = uilang.short(a.lang) or uilang.pick()   # G17.50: the chosen language, else English; never the computer's
    if a.action == "doctor":
        from . import reports as _r
        d = sitrep.doctor()
        rd = _r.doctor()
        d["problems"] = list(d["problems"]) + rd["problems"]
        d["ok"] = d["ok"] and rd["ok"]
        _emit(d, a.json, lambda x: print("\n".join(
            [f"  languages: {', '.join(x['languages'])}"] + [f"  {p}" for p in x["problems"]] +
            ["  OK: sitrep can run here" if x["ok"] else "  NEXT: fix the lines above"])))
        return 0 if d["ok"] else 3
    if a.action == "numbers":
        from .sitrep import gather
        return gather.numbers()
    if a.action == "gather" and (a.rtype or not (a.render or a.words or a.json)):
        return _sitrep_draft(a)                       # fk aar|brief|order|sitrep: the pre-filled, checked draft
    if a.action == "gather":
        from .sitrep import gather
        return gather.main(a)
    from . import reports
    def _give(text):                                  # --out writes the whole file; stdout may be paged for an agent
        if getattr(a, "out", None):
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            from .core import uilang as _ul
            print(_ul.say(os.path.join(os.path.dirname(__file__), "sitrep", "wrote_words.yaml"), "wrote", path=a.out) + f"\nNEXT: fill it in, then python -m fieldkit sitrep check {a.out}")
        else:
            print(text, end="")
        return 0
    if a.action == "types":
        rows = reports.type_rows()
        _emit({"types": rows}, a.json, lambda x: print("\n".join(
            f"  {r['type']:<7} {r['title']}: {r['plain']}\n          military: {r['military']}; IT: {r['it_term']}"
            for r in x["types"])))
        return 0
    if a.action == "rhythm":
        from .reports import rhythm
        d = rhythm.run(a.interval_min)
        _emit(d, a.json, lambda x: print("\n".join(rhythm.lines(x))))
        return 0 if d["ok"] else 3
    if a.action == "open":                            # G14.63: a long report is a file: 3 lines, its path, the open command
        if not a.file:
            raise SystemExit("fieldkit sitrep open FILE")
        from .reports import pointer
        try:
            with open(a.file, encoding="utf-8-sig") as fh:
                ptr = pointer.pointer(a.file, fh.read())
        except OSError as e:
            raise SystemExit(f"REFUSED: cannot read {a.file}: {e.strerror}")
        _emit(ptr, a.json, lambda x: print("\n".join("  " + ln for ln in x["lines"])))
        return 0
    if a.action == "roundup":                         # the session roundup, read from disk (fieldkit/lifecycle/roundup.py)
        from .lifecycle import roundup
        return roundup.main(["sitreps"] + (["--all"] if a.all_sessions else []) + (["--json"] if a.json else []))
    if a.action == "state":
        return _sitrep_state(a)
    if a.action == "template":
        if a.rtype and a.rtype != "sitrep":
            try:
                return _give(reports.template(a.rtype))
            except ValueError as e:
                raise SystemExit(f"REFUSED: {e}")
        return _give(sitrep.template(a.lang, a.order))
    if a.action == "example":
        try:
            return _give(reports.example(a.rtype or "sitrep"))
        except ValueError as e:
            raise SystemExit(f"REFUSED: {e}")
    if not a.file:
        raise SystemExit(f"fieldkit sitrep {a.action} FILE")
    try:
        with open(a.file, encoding="utf-8-sig") as fh:
            text = fh.read()
    except OSError as e:
        raise SystemExit(f"REFUSED: cannot read {a.file}: {e.strerror}")
    rtype = a.rtype or reports.detect(text) or "sitrep"
    if a.action == "check" and rtype != "sitrep":
        from .sitrep import hidden
        d = reports.check(text, rtype, jobs=hidden.running_jobs())
        _emit(d, a.json, lambda x: print("\n".join(reports.lines(x))))
        return 0 if d["ok"] else 3
    if a.action == "check":
        from .sitrep import hidden
        d = sitrep.check(text, jobs=hidden.running_jobs())
        from .lifecycle import finishgate             # DONE protocol: the finish reasons fail the report
        why = finishgate.reasons(os.environ.get("CLAUDE_CODE_SESSION_ID") or getattr(a, "session", None))
        if why:
            d["problems"] = list(d.get("problems") or []) + [f"FAIL {w}" for w in why]
            d["ok"] = False
        if getattr(a, "session", None):               # rule HONESTY: every claim backed by recorded tool output
            from .method import honesty
            ev, _kind = honesty.session_evidence(a.session)
            bad = honesty.check(text, ev, require_nv=False)
            d["problems"] = list(d.get("problems") or []) + [f"FAIL honesty {x['kind']} line {x['line']}: "
                                                              f"{x['detail']}" for x in bad]
            d["ok"] = bool(d.get("ok")) and not bad
        from .lifecycle import sitrepgate             # the archive gate needs the pass; a later fail revokes it
        sid = sitrepgate.session_id(getattr(a, "session", None))
        try:                                          # owner order 2026-12-10: no DONE while notes wait unread
            from .peers import unread_ledger
            bad_unread = unread_ledger.sitrep_problems(sid)
        except Exception as e:  # noqa: BLE001 - fail closed: an unreadable ledger is not an empty one
            bad_unread = [f"FAIL unread: the ledger could not be read ({type(e).__name__})"] if sid else []
        if bad_unread:
            d["problems"] = list(d.get("problems") or []) + bad_unread
            d["ok"] = False
        _emit(d, a.json, lambda x: print("\n".join(sitrep.lines(x))))
        if sid:
            sitrepgate.record(sid, text, d.get("ok"), a.lang, a.file)
            if not a.json:
                print(f"  recorded for the archive gate: session {sid}" +
                      (" (now print the report in chat, then archive)" if d.get("ok") else " (FAILED)"))
        return sitrep.exit_code(d)
    d = sitrep.render(text, lang=a.lang, order=a.order, md=a.md)
    _emit(d, a.json, lambda x: print("\n".join(sitrep.lines(x))))
    return sitrep.exit_code(d)


def cmd_shot(a):
    from . import shot
    if a.action == "read":
        for f in a.files:
            text, err = shot.read_text(f)
            _emit({"file": f, "text": text, "error": err}, a.json,
                  lambda x: print(x["text"] or f"  {x['error']}"))
        return 0
    results = [shot.speedtest(f) for f in a.files]
    if a.action == "speedtest":
        _emit({"results": results}, a.json, lambda x: print("\n".join(
            (f"  {r['file']:<14} down {r['download']:>8.2f}  up {r['upload']:>7.2f}  ping {r['ping']}"
             if r["complete"] else f"  {r['file']:<14} INCOMPLETE: {r['error']}")
            for r in x["results"])))
        return 0 if any(r["complete"] for r in results) else 3
    v = shot.verdict(results, wan=a.wan)
    _emit(v, a.json, lambda x: print("\n".join(shot.lines(x))))
    return shot.exit_code(v)


def cmd_watchdog(a):
    from . import watchdog
    from .watchdog import install as wdinstall
    if a.action == "status":
        st = watchdog.status()
        _emit(st, a.json, lambda d: print("\n".join(
            [f"online: {d['online']}", f"network: {d['ssid'] or 'unknown'}", f"alarms paused: {d['paused']}",
             f"log: {d['log']}"] + ([f"MISSING: {', '.join(d['missing_tools'])}"] if d["missing_tools"] else []))))
        return 0 if st["ok"] else 3
    if a.action == "test":
        r = watchdog.speak(watchdog.TEST)
        _emit({"result": r}, a.json, lambda d: print(d["result"]))
        return 0 if r == "spoken" else 3
    if a.action == "pause":
        if not a.args:
            raise SystemExit("fieldkit watchdog pause MINUTES")
        _emit(watchdog.set_pause(float(a.args[0])), a.json,
              lambda d: print(f"alarms paused for {d['paused_minutes']} minutes"))
        return 0
    if a.action == "resume":
        _emit(watchdog.clear_pause(), a.json, lambda _: print("alarms resumed (pause cleared)"))
        return 0
    if a.action == "windows-task":
        out_dir = a.args[0] if a.args else None
        r = wdinstall.windows_event_hook_scripts(out_dir)
        _emit(r, a.json, lambda d: print(d.get("preview") or str(d.get("script"))))
        return 0
    if a.action == "run":
        watchdog.loop(alarm_after=a.alarm_after, reconnect_after=a.reconnect_after)
        return 0
    if a.action == "install":
        r = wdinstall.apply() if a.apply else wdinstall.plan()
        _emit(r, a.json, lambda d: print(json.dumps(d, indent=1, default=str)))
        return 0 if r.get("status") in ("running", "plan", "not-this-platform") else 3
    if a.action == "uninstall":
        _emit(wdinstall.uninstall(), a.json, lambda d: print(json.dumps(d, indent=1, default=str)))
        return 0
    raise SystemExit("fieldkit watchdog status|run|test|pause|install|uninstall")


def cmd_tester_path(a):
    from .method import tester_path
    argv = list(a.commands)
    if a.file: argv += ["--file", a.file]
    if a.sweep: argv.append("--sweep")
    if a.shard: argv += ["--shard", a.shard]
    if getattr(a, "json", False): argv.append("--json")
    return tester_path.main(argv)


def cmd_voice(a):
    from . import voice
    from .voice import hook as vh
    if a.action == "hook":
        if not a.event:
            raise SystemExit("fieldkit voice hook --event stop|notification")
        ad = vh.data()["adapters"].get(a.agent) or {}
        payload = {} if ad.get("env_payload") else vh.read_payload()
        vh.run(payload, a.event, a.agent)
        if ad.get("reply") and a.event in ad.get("reply_events", ["stop", "notification"]):
            print(ad["reply"])                               # some agents want JSON back, the others nothing
        return 0
    if a.action == "drain":
        vh.drain()
        return 0
    if a.action == "wire":
        for line in vh.wire_lines(vh.wire(add=a.add)):
            print(line)
        return 0
    if a.action in ("status", "on", "off", "mute", "unmute"):
        if a.action in ("on", "off"):
            vh.set_setting("enabled", a.action == "on")
            if a.action == "on":
                vh.wire(add=True)
        if a.action in ("mute", "unmute"):
            word = " ".join(a.args)
            if not word:
                raise SystemExit(f"fk voice {a.action} WORD_FROM_THE_SESSION_TITLE")
            muted = [m for m in vh.config()["mute"] if m != word] + ([word] if a.action == "mute" else [])
            vh.set_setting("mute", muted)
        r = vh.status()
        _emit(r, a.json, lambda x: print("\n".join(
            [f"voice alerts: {'ON' if x['enabled'] else 'OFF'} ({x['language']})",
             f"muted: {', '.join(x['mute']) or 'nothing'}",
             "speech program: " + ("found" if x["speaker"] else "none (alerts stay silent)"),
             f"settings: {x['settings_file']}"] + x["last"] +
            ["NEXT: fk voice test, fk voice off, fk voice mute WORD"])))
        return 0
    if a.action == "test":
        d = vh.data()
        cfg = vh.config(d)
        ok = vh.say(f"{cfg['name']} {d['phrases'].get(cfg['language'], d['phrases']['en'])['test']}".strip(), d, cfg)
        _emit({"spoken": ok}, a.json, lambda x: print("spoken (did you hear it?)" if x["spoken"] else "silent: no speech program worked"))
        return 0 if ok else 3
    if a.action == "doctor":
        d, text, code = voice.doctor_for_this_system()
        _emit(d, a.json, lambda x: print(text))
        return code
    if a.action == "say":
        if not a.args:
            raise SystemExit('fieldkit voice say "the sentence to speak"')
        r = voice.speak(" ".join(a.args))
        note = voice.language_note_here()
        _emit({"result": r, "text": " ".join(a.args), "note": note}, a.json,
              lambda x: print(voice.written(x) + (("\n" + x["note"]) if x["note"] else "")))
        return 0 if r in ("spoken", "not-this-platform") else 3
    if a.action == "install":
        if a.apply:
            from .method import undo
            from .voice import install as _vi
            with undo.record("setting", [_vi.WRAPPER, _vi.SD_MODULE, _vi.SD_CONF], what="the neural voice wiring"):
                r = voice.apply()
        else:
            r = voice.plan()
        _emit(r, a.json, lambda x: print(json.dumps(x, indent=1, default=str)))
        return 0 if r.get("status") in ("ready", "plan", "not-this-platform") else 3
    if a.action == "clean":
        r = voice.clean(apply_it=a.apply)
        _emit(r, a.json, lambda x: print(json.dumps(x, indent=1, default=str)))
        return 0 if r.get("status") != "refused" else 3
    raise SystemExit("fieldkit voice status|on|off|mute|unmute|test|hook|wire|doctor|install|say|clean")


def cmd_laptop(a):
    from .laptop import alerts, cpu, desktop, rules, sound
    act = a.action
    if a.area == "cpu":
        act = act or "check"
        if act in ("check", "guard"):
            st = cpu.check(fix=act == "guard")
            if act == "guard":
                from .core import usbcopy                     # the stick reminder rides along, as it did
                try:
                    usbcopy.remind(speak=True)
                except Exception:
                    pass
            _emit(st, a.json, lambda d: print("\n".join(cpu.lines(d))))
            return cpu.exit_code(st)
        if act in ("install", "uninstall"):
            r = cpu.install(remove=act == "uninstall")
            _emit(r, a.json, _kv_lines)
            return 0 if r["ok"] else 3
        _emit(cpu.status(), a.json)
        return 0
    if a.area == "alerts":
        if act == "say":
            kind = (a.args or ["look"])[0]
            if kind not in alerts.PHRASES:
                raise SystemExit("fieldkit laptop alerts say done|focus|look")
            from .buildh import herald
            print(herald.say(alerts.sentence(kind)))
            return 0
        if act == "hook":
            raw = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except ValueError:
                payload = {}
            alerts.hook(payload)
            return 0                                       # a hook never blocks the assistant
        if act == "watch":
            alerts.watch()
            return 0
        if act == "install":
            r = {}
            if a.claude_code or not a.antigravity:
                r["claude_code"] = alerts.install_claude(apply=a.apply)
            if a.antigravity or not a.claude_code:
                r["antigravity"] = alerts.install_antigravity(apply=a.apply)
            r["next"] = "done" if a.apply else "the same with --apply writes it"
            _emit(r, a.json)
            return 0
        raise SystemExit("fieldkit laptop alerts say|hook|watch|install")
    if a.area == "sound":
        act = act or "diagnose"
        fn = {"diagnose": lambda: sound.diagnose(), "fix": lambda: sound.fix(a.apply), "undo": lambda: sound.undo(),
              "drivers": lambda: sound.drivers(),
              "open": lambda: sound.open_window((a.args or ["sound"])[0])}.get(act)
        if not fn:
            raise SystemExit("fieldkit laptop sound diagnose|fix|undo|open|drivers")
        try:
            r = fn()
        except RuntimeError as e:
            print(f"REFUSED: {e}")
            return 2
        _emit(r, a.json, lambda d: print("\n".join(sound.lines(d))))
        return 0 if r["ok"] else 3
    if a.area == "volume":
        r = sound.volume(a.set)
        _emit(r, a.json, lambda d: print("\n".join(sound.lines(d))))
        return 0 if r["ok"] else 3
    if a.area == "video":
        r = desktop.video(a.apply)
        _emit(r, a.json, _kv_lines)
        return 0 if r["ok"] else 3
    if a.area == "wallpaper":
        r = desktop.wallpaper()
        _emit(r, a.json, _kv_lines)
        return 0 if r["ok"] else 3
    rows = a.args or []
    r = (rules.sync if act == "sync" else rules.check)(rows[0] if rows else None, rows[1:])
    _emit(r, a.json, lambda d: print("\n".join(rules.lines(d))))
    return 0 if r["ok"] else 3


def cmd_repro(a):
    from .build import repro
    r = repro.compare(a.a, a.b, roots=a.root or [])
    _emit(r, a.json, lambda d: print("\n".join(repro.lines(d))))
    return 0 if r["identical"] else 3


def cmd_power(a):
    from .power import drift, incidents
    if a.action in ("sleep", "hibernate", "hybrid-sleep", "off", "wake"):     # G14.36
        from .power import control
        return control.run_cmd(a.action, apply=a.apply, mac=a.mac, broadcast=a.broadcast, as_json=a.json)
    if a.action == "audit":
        from .power import audit
        return audit.run_cmd(write_fix=a.write_fix, proc=a.callers, since=a.since, as_json=a.json)
    if a.action == "drift":
        return drift.run(days=a.days, do_apply=a.apply, as_json=a.json)
    if a.action == "investigate":
        from .power import investigate
        return investigate.run(since=a.since, as_json=a.json)
    return incidents.run(since=a.since, as_json=a.json)


def cmd_thermal(a):
    if a.action == "sensors":                             # G14.26: the sensors-gorilla dashboard on Windows
        from .thermal import dashboard
        s = dashboard.snapshot()
        def human(s):
            print("\n".join(dashboard.render(s)))
            print("NEXT: " + ("fieldkit thermal status (the proven CPU reading)" if s.get("supported") else "sensors-gorilla"))
        _emit(s, a.json, human)
        return 0 if s.get("supported") else 3
    if a.action == "budget":                              # GO or WAIT for a new job (fk heat)
        from .thermal import budget
        return budget.main(["--json"] if a.json else [])
    if a.action == "ensure":
        from .thermal import keeper
        inst = keeper.install() if a.install else None
        r = keeper.ensure()
        k = keeper.installed()
        def human(d):
            print(keeper.line(d, k))
            if inst is not None:
                print(f"  install: {'OK' if inst['ok'] else 'FAILED'} {inst.get('detail') or inst.get('error') or ''}")
            print("NEXT: " + ("nothing to do" if d["ok"] and k else "fieldkit thermal ensure --install" if d["ok"]
                              else "read state/thermal/watch-*.log, fix, run ensure again"))
        _emit(dict(r, keeper=k, install=inst), a.json, human)
        return 0 if r["ok"] and k and (inst is None or inst["ok"]) else 3
    if a.action == "journal":
        from .thermal import journal
        return 0 if journal.run() else 1
    if sys.platform.startswith("linux") and a.action in ("status", "log"):
        # the Sony VAIO, through the owner's sensors.gorilla (2026-10-15). profile, monitor, prove and watch run on
        # both systems (2026-10-20): sensors.providers() and governor.set_cap pick this system's own sources and cap.
        from .thermal import vaio
        if a.action == "status":
            s = vaio.snapshot()
            _emit(s, a.json, lambda s: print(vaio.line(s)))
            return 0 if s.get("tool") else 2
        out = Path(a.value) if a.value else settings.state_root() / "state" / "thermal" / f"vaio-{time.strftime('%y-%m-%d-%H-%M')}.log"
        out.parent.mkdir(parents=True, exist_ok=True)
        n = vaio.log(out, interval=a.interval, until_pid=a.until_pid, seconds=None if a.until_pid else a.seconds)
        print(f"{n} line(s) in {out}")
        return 0
    from .thermal import governor, sensors
    if a.action in ("profile", "monitor", "autostart"):
        from .thermal import profiles
        if a.action == "profile":
            if a.value:
                from .method import undo
                with undo.record("setting", [profiles._dir() / "profile.json"], what="the cooling profile"):
                    r = profiles.choose(a.value)
            else:
                r = {"ok": True, "profile": profiles.chosen(),
                     "profiles": {k: v["about"] for k, v in profiles.PROFILES.items()}}
            _emit(r, a.json, _kv_lines)
            return 0
        if a.action == "autostart":
            if a.value not in ("on", "off"):
                raise SystemExit("fieldkit thermal autostart on|off")
            r = profiles.autostart(a.value == "on")
            _emit(r, a.json, _kv_lines)
            return 0 if r["ok"] else 3
        if a.stop:
            _emit(profiles.stop_monitor(), a.json, _kv_lines)
            return 0
        profiles.monitor(until_pid=a.until_pid)
        return 0
    if a.action == "status":
        for name, fn in sensors.providers():
            print(f"  {name:14} {fn()}")
        print(f"  cap (PROCTHROTTLEMAX): {governor.read_cap()}%  perf: {sensors.perf_percent()}")
        return 0
    if a.action == "prove":
        name, fn, detail = sensors.best(prove=True)
        print(f"{'PROVEN' if name else 'NO LIVE SOURCE'}: {name}: {detail}")
        return 0 if name else 3
    if getattr(a, "forever", False):
        from .thermal import watch
        return watch.forever(target=a.target)
    name, fn, detail = sensors.best(prove=True)
    if not name:
        print("no live source: " + detail)
        return 3
    print(f"watching {name} for {a.seconds}s, target {a.target} C (the cap moves; nothing is killed)")
    gov = governor.Governor(fn, target_c=a.target, interval=3.0, kill=lambda why: print("  would kill: " + why))
    gov.start()
    import time as _t
    end = _t.time() + a.seconds
    try:                                                   # Ctrl+C must still put the power plan's cap back
        while _t.time() < end and gov.is_alive():
            _t.sleep(3)
            print(f"  {fn()} C  cap {gov.cap}%  peak {gov.peak}")
    finally:
        gov.stop()
        gov.join(timeout=15)
    return 0


# G9.15 (owner 2026-12-09): the tools made from the SECOND.BRAIN scripts and lessons. name -> (module, what it is).
LESSON_TOOLS = {
    "aiclean": ("fieldkit.aiclean.cli", "map and clean the files of 83 AI tools (map | menu | slate | tidy | leftovers | "
                "uninstall); everything goes to the Recycle Bin (G19.197)"),
    "ff-ftl-repair": ("fieldkit.firefox.ftl_repair", "Fluent locale files damaged by a brand rename: collapse doubled "
                      "brand words, fix PLATFORM() variant keys, graft missing messages, parse gate (dry run unless --apply)"),
    "ff-manifest-verify": ("fieldkit.firefox.manifest_verify", "a source tree against the sha256 manifests of a snapshot"),
    "ff-lesson-preflight": ("fieldkit.firefox.lesson_preflight", "Firefox source checks from the 154 lessons, and a prefs "
                            "file against the telemetry-off list"),
    "kernel-preflight": ("fieldkit.build.kernel_lessons", "a kernel build script and patch registry checked before the "
                         "build (.deb names, registry, read-only vault)"),
    "net-webrtc-diag": ("fieldkit.network.webrtc_diag", "WebRTC diagnosis of a Firefox-based browser: CPU per process "
                        "role and UDP sockets, or a tshark capture"),
    "brain-lessons": ("fieldkit.brain.lessons", "the owner's Estate.Memory lesson atoms on this computer: list, find by words "
                      "(the cue to look and the wrong instinct), check against the atom rules"),
    "brain": ("fieldkit.brain.brain", "SECOND.BRAIN concepts: search (FTS5), recall (Chroma, only if installed), write a "
              "lesson, rebuild brain.db from the XML; paths from fieldkit.local.json"),
    "uk-data": ("fieldkit.brain.ukdata", "UK open data on this computer (postcodes, TfL, Ofcom, area codes), read-only: "
                "tables, find, get; every answer names its source table and publisher"),
    "size-dupfuncs": ("fieldkit.core.dupfuncs", "Python functions defined under the same name in more than one file"),
}


@pager.limited                                      # one page of output, never --json
def main(argv=None):
    """The entry point. A file of the package itself that is missing means a broken install: say so in one plain line
    and the next step, never a traceback (E10 test 1, 2026-12-11)."""
    from .core import nowindow
    nowindow.attach_terminal()                       # fk.exe written for pythonw: take the person's window
    nowindow.ensure_stdio()                          # a timer has no output at all: never crash on that (2026-12-22)
    if sys.stderr.isatty():                          # G15.46: say once when this runs from a checkout behind main
        from .core import installed as _inst
        _old = _inst.running_behind()
        if _old:
            print(_old, file=sys.stderr)
    try:
        return _main(argv)
    except (FileNotFoundError, ModuleNotFoundError) as e:
        pkg = str(Path(__file__).resolve().parent).lower()
        if os.environ.get("FIELDKIT_DEBUG") or pkg not in str(getattr(e, "filename", "") or e).lower().replace("/", os.sep):
            raise
        print(f"Fieldkit is missing one of its own files ({Path(str(e.filename or e)).name}): the install is damaged.\n"
              "NEXT: install it again with the installer, or run: python -m pip install --force-reinstall fieldkit", file=sys.stderr)
        return 1


def _polite(args):
    """Background and scanning verbs run at below-normal priority; in a person's window, closing it ends every
    program it started (core/lowprio.py, heat emergency 2026-12-11)."""
    from .core import lowprio
    lowprio.lower_for(args)
    if sys.stdin and sys.stdin.isatty():
        lowprio.kill_on_close()


def _opens_a_tree(args):
    """fk tree and fk github always; fk icons and fk firefox without a word."""
    return args[:1] in (["tree"], ["github"]) or args in (["icons"], ["firefox"])


def _main(argv=None):
    from .core import nowindow
    nowindow.prepare()                               # no console of its own (pythonw): children start windowless
    for stream in (sys.stdout, sys.stderr):          # Windows consoles default to cp1252
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    from .core import asuser
    asuser.adopt()                                   # under sudo: act for the invoking user (P27), files chowned back at exit
    args = sys.argv[1:] if argv is None else list(argv)
    if args[:2] != ["ci", "generated"]:
        from .core import generated
        generated.ensure()                           # cmdtree.json and friends are built, not committed (G4)
    _polite(args)
    if args and args[0] in ("--version", "-version", "-V", "-v", "version", "-release", "--release") and all(x == "--json" for x in args[1:]):
        if "--json" in args[1:]:
            print(json.dumps({"program": "fieldkit", "version": __version__,
                              "root": str(Path(__file__).resolve().parent.parent)}))
        else:
            print(f"fieldkit {__version__}")
        return 0
    if len(args) > 1 and sys.stdin and sys.stdin.isatty():        # "fieldkit wifi merge prost" from a person
        from .desk import finder
        if finder.not_a_subcommand(args):
            answered = finder.spoken(args)
            if answered is not None:
                return answered
    from . import front
    front.say_first(args)                            # on a person's screen only: what this command is and does
    # The platform gate (2026-10-20), never a refusal since P9 (2026-11-11): a command whose card names another
    # system runs its equivalent here, runs on the other machine over the cable, or says not-this-platform and exits
    # 0 (core/crossos.py, the rows in core/crossos.yaml).
    from .core import crossos
    routed = crossos.handle(args, main)
    if routed is not None:
        return routed
    if args[:1] == ["tidy"]:
        from .tidy import cli as tidy
        return tidy.main(args[1:])
    if args[:1] == ["find"]:                          # every word after it is the person's own: no option parsing here
        from .desk import finder
        return finder.main(args[1:])
    if args[:1] == ["audit"]:                         # gorilla-audit has its own parser: every argument goes to it
        from . import auditall
        return auditall.main(args[1:])
    if _opens_a_tree(args):                           # the front doors of the harnesses (fieldkit/harness)
        from . import harness
        return harness.front(args)
    if args[:1] == ["icons"]:                         # IconKit has its own parser: every argument goes to it, --help too
        from .icons import iconkit
        return iconkit.main(args[1:], prog="fieldkit icons")
    if args[:1] == ["shot"] and args[1:2] and args[1] in ("grid", "crop", "zoom", "stack", "sheet", "text",
                                                           "text-compare"):
        from .shot import look                        # look has its own parser; read/speedtest/verdict stay below
        return look.main(args[1:], prog="fieldkit shot")
    if args[:1] == ["project"]:                       # G12.6: the project starter kit has its own parser
        from .project import starter
        return starter.main(args[1:], prog="fieldkit project")
    if args[:1] == ["cookbook"]:                      # the project load has its own parser (P41a)
        from .cookbook import cli as cbcli
        return cbcli.main(args[1:], prog="fieldkit cookbook")
    if args[:1] == ["economy"]:                       # agent economy enforcer
        from .economy import cli as ecocli
        return ecocli.main(args[1:], prog="fieldkit economy")
    if args[:1] == ["agents"]:                        # two-way agent bridge (B1-B4)
        from .agents import cli as agcli
        return agcli.main(args[1:], prog="fieldkit agents")
    if args[:1] == ["firefox"]:                       # the Firefox cookbook has its own parser (P38)
        from .firefox import cli as ffcli
        return ffcli.main(args[1:], prog="fieldkit firefox")
    if args[:1] == ["macair"]:                        # macair has its own parser: every argument goes to it
        from .macair import macair
        return macair.main(args[1:], prog="fieldkit macair")
    if args[:1] == ["mac"]:                           # macssh has its own parser: every argument goes to it
        from .mac import macssh
        return macssh.main(args[1:], prog="fieldkit mac")
    if args[:1] == ["firmware"]:                      # fwcheck has its own parser: every argument goes to it
        from .firmware import fwcheck
        return fwcheck.main(args[1:], prog="fieldkit firmware")
    if args[:1] == ["leftovers"]:                     # leftovers has its own parser: every argument goes to it
        from .leftovers import leftovers
        return leftovers.main(args[1:], prog="fieldkit leftovers")
    if args[:1] == ["gtk-theme"]:                     # gtkcheck has its own parser: every argument goes to it
        from .gtktheme import gtkcheck
        return gtkcheck.main(args[1:], prog="fieldkit gtk-theme")
    if args[:1] == ["size"]:                          # gorilla-size has its own parser: every argument goes to it
        from .desk import size as size_cli
        return size_cli.main(args[1:])
    if args[:1] == ["academic"]:                      # so is the academic module
        from .academic import cli as academic_cli
        return academic_cli.main(args[1:])
    if args[:1] == ["release"] and args[1:2] in (["release-cycle"], ["release-page"], ["publish"], ["version-sync"]):
        return main(args[1:])
    if args[:1] == ["mcp"] and args[1:2] in (["mcp-probe"], ["mcp-remote"], ["mcp-eval"]):
        return main(args[1:])
    if args[:1] == ["bugreport"]:                     # fk bug.report: every verb is one step on a draft folder
        from .bugreport import cli as bugreport_cli
        return bugreport_cli.main(args[1:])
    if args[:1] == ["hdmi"]:                          # the HDMI Harness, elevated and waited for (fieldkit/hdmi)
        from .hdmi import cli as hdmi_cli
        return hdmi_cli.main(args[1:])
    if args[:1] == ["mandate"]:                       # one owner approval per project, both computers (fieldkit/mandate)
        from .mandate import mandate as mandate_cli
        return mandate_cli.main(args[1:])
    if args[:1] in (["network"], ["wlan"]):           # unified human Wi-Fi, routing, router & watchdog CLI (fieldkit/network)
        from .network import cli as network_cli
        return network_cli.main(args[1:], prog=f"fieldkit {args[0]}")
    if args[:1] == ["show"]:                          # top-level human shortcut: `fieldkit show [area]`
        from .network import cli as network_cli
        return network_cli.shortcut_main("show", args[1:], prog="fieldkit show")
    if args[:1] in (["diagnose"], ["diag"]):          # top-level human shortcut: `fieldkit diagnose [SSID]`
        from .network import cli as network_cli
        return network_cli.shortcut_main("diagnose", args[1:], prog=f"fieldkit {args[0]}")
    if args[:1] in (["connect"], ["join"], ["reconnect"]):   # top-level human shortcut: `fieldkit connect [to] [SSID]`
        from .network import cli as network_cli
        return network_cli.shortcut_main("connect", args[1:], prog=f"fieldkit {args[0]}")
    if args[:2] in (["zero", "anchor"], ["zero", "listen"]):   # what Zero keeps across compaction (fieldkit/zero/anchor.py);
        import importlib                              # G19.469: a keeper alarm starts a stopped Zero (fieldkit/zero/listen.py)
        return importlib.import_module(f"fieldkit.zero.{args[1]}").main(args[2:])
    if args[:1] == ["zero"] and args[1:2] in (["on"], ["off"]) and set(args[2:]) <= {"-h", "--help"}:   # the Zero switch (G13.11 part 10)
        from .zero import switch
        return switch.main(args[1])
    if args[:1] == ["zero"] and args[1:2] in (["chain"], ["escalate"]):   # the chain of command (G11.20)
        from .zero import chain
        return chain.main(args[1:], prog="fieldkit zero")
    if args[:1] == ["zero"] or (args[:1] == ["net"] and (len(args) == 1 or args[1] in ZERO_VERBS)):
        from .zero import net as zero_net             # the agent net, "Zero has been established" (fieldkit/zero)
        code = zero_net.main(args[1:], prog="fieldkit " + args[0])
        from .zero import anchor                      # every Zero action rewrites the anchor
        anchor.after_action()
        return code
    if args[:1] == ["hub"]:                           # I-54/I-55: the Hub as the agents' live net (fieldkit/hub)
        from .hub import cli as hub_cli
        return hub_cli.main(args[1:])
    if args[:1] == ["peers"]:                         # messages between sessions on this computer (fieldkit/peers)
        from .peers import peers as peers_cli
        return peers_cli.main(args[1:])
    if args[:1] == ["admit"]:                         # the machine-wide gate for heavy jobs (fieldkit/admission.py)
        from . import admission
        return admission.main(args[1:])
    if args[:1] == ["hung"]:                          # programs waiting at --More-- with no console (fieldkit/hung.py)
        from . import hung
        return hung.main(args[1:])
    if args[:1] == ["many"]:                          # many commands, one console, no overload (fieldkit/many.py)
        from . import many
        return many.main(args[1:])
    if args[:1] == ["orchestrate"]:                   # the boss's side of the household (fieldkit/orchestrate.py)
        from . import orchestrate
        return orchestrate.main(args[1:])
    if args[:1] == ["pfind"]:
        from .desk import pfind
        return pfind.main(args[1:])
    if args[:1] == ["ownership"]:
        from .desk import ownership
        return ownership.main(args[1:])
    if args[:1] == ["win11"]:                         # the Windows 11 tweaks framework (fieldkit/win11)
        from .win11 import cli as win11_cli
        return win11_cli.main(args[1:])
    if args[:1] == ["winadmin"]:                      # the Windows admin menu (fieldkit/winadmin, I-125)
        from .winadmin import cli as winadmin_cli
        return winadmin_cli.main(args[1:])
    if args[:1] == ["wintweak"]:                      # the Windows tweaks as data (fieldkit/wintweak, G9.3)
        from .wintweak import cli as wintweak_cli
        return wintweak_cli.main(args[1:])
    if args[:1] == ["kerneltweak"]:                   # the kernel value scripts as data (fieldkit/kerneltweak, G9.3)
        from .kerneltweak import cli as kerneltweak_cli
        return kerneltweak_cli.main(args[1:])
    if args[:1] == ["pages"]:                         # the public site from README.md (fieldkit/pages, G16.4)
        from . import pages
        return pages.main(args[1:])
    if args[:1] == ["scratch"]:                       # the scratch root has its own parser (fieldkit/scratch)
        from . import scratch
        return scratch.main(args[1:])
    if args[:1] == ["hookd"]:                         # fieldkit/hookd/switch.py
        from .hookd import switch
        return switch.main(args[1:])
    if args[:1] == ["signin"]:                        # the agent sign-in list (fieldkit/signin)
        from . import signin
        return signin.main(args[1:])
    if args[:1] == ["kit"]:                           # the stand-alone kits (fieldkit/kits/cli.py)
        from .kits import cli as kits_cli
        return kits_cli.main(args[1:])
    if args[:1] == ["deadend"]:                       # first-run walk: no screen without a way on (fieldkit/deadend.py)
        from . import deadend
        return deadend.main(args[1:])
    if args[:1] == ["screen"]:                        # the screen guard flag (fieldkit/lifecycle/screenguard.py)
        from .lifecycle import screenguard
        return screenguard.main(args[1:])
    if args[:1] == ["hog"]:                           # the resource watchdog has its own parser (fieldkit/hog)
        from . import hog
        return hog.main(args[1:])
    if args[:1] == ["observe"]:                       # one observe toolkit for three systems (fieldkit/observe)
        from . import observe
        return observe.main(args[1:])
    if args[:1] == ["free"]:                          # make a held file replaceable (fieldkit/core/heldfile.py)
        from .core import heldfile
        return heldfile.main(args[1:])
    if args[:1] == ["app"]:                           # find and start any program (fieldkit/app)
        from . import app as app_cli
        return app_cli.main(args[1:])
    if args[:1] == ["appcapture"]:                    # the real client's requests, tokens redacted (fieldkit/appcapture)
        from . import appcapture
        return appcapture.main(args[1:])
    if args[:1] == ["tinymodel"]:                     # G15.25: data for a tiny local model (fieldkit/tinymodel)
        from .tinymodel import dataset
        return dataset.cli(args[1:])
    if args[:1] == ["modelcatalog"]:                  # model ids checked against the backend's reply (fieldkit/modelcatalog)
        from . import modelcatalog
        return modelcatalog.main(args[1:])
    if args[:1] == ["procs"]:                         # every process tree Fieldkit started (fieldkit/core/procs)
        from .core import procs
        return procs.main(args[1:])
    if args[:1] == ["liveness"]:                      # process liveness: STALLED / ORPHAN / OK (fieldkit/core/liveness)
        from .core import liveness
        return liveness.main(args[1:])
    if args and args[0] in LESSON_TOOLS:              # G9.15: tools made from the SECOND.BRAIN scripts and lessons
        import importlib
        return importlib.import_module(LESSON_TOOLS[args[0]][0]).main(args[1:])
    if args[:1] == ["skills"]:                        # Agent Skills: spec checks, doors, installs (fieldkit/skills)
        from . import skills
        return skills.main(args[1:])
    if args[:1] in (["webtest"], ["prefix-diff"], ["mcp-eval"]):   # adopted Anthropic skills' scripts
        from .skills import adopted
        return getattr(adopted, args[0].replace("-", "_"))(args[1:])
    if args[:1] == ["lmstudio-log"]:                  # why a local model is slow: LM Studio's server log
        from . import lmstudio
        return lmstudio.main(args[1:])
    if args[:1] == ["session-review"]:
        from . import session_review
        return session_review.main(args[1:])
    if args[:1] in (["session-cost"], ["token-audit"], ["trim"], ["rotate"], ["agent-models"]):   # what sessions cost; rotate the monsters
        import importlib
        mod = importlib.import_module(".tokens." + args[0].replace("-", "_"), __package__)
        return mod.main(args[1:])
    if args[:1] == ["installed"]:                     # the installed copy follows origin/main
        from .core import installed
        return installed.main(args[1:])
    if args[:1] == ["goal-cost"]:                     # the warning before /goal and what it costs (tokens/goal_cost, G15.38)
        from .tokens import goal_cost
        return goal_cost.main(args[1:])
    if args[:1] == ["cost"]:                          # one daily cost line for the owner (fieldkit/tokens/cost_daily)
        from .tokens import cost_daily
        return cost_daily.main(args[1:])
    if args[:1] == ["machine"]:                       # machine tags: [MODEL-OS] from the household registry
        from .peers import machine
        return machine.main(args[1:])
    if args[:1] == ["route"]:                         # solo / multiplayer and the model router (lifecycle/routing.py)
        from .lifecycle import routing
        return routing.main(args[1:])
    if args[:1] == ["models"]:                        # the cost guard's ledger (fieldkit/lifecycle/models.py)
        from .lifecycle import models
        return models.main(args[1:])
    if args[:1] in (["friction"], ["task"], ["sessions"], ["board"], ["roundup"]):   # zero friction; every session's Board row
        from . import lifecycle
        return lifecycle.main(args if args[0] != "sessions" else args[1:])
    if args[:1] == ["queue"]:                         # W3: what the keeper starts next (lifecycle/slotfill.py)
        from .lifecycle import slotfill
        return slotfill.main(args[1:])
    if args[:1] == ["keeper"]:                        # P9: work never waits for a model turn (lifecycle/keeper.py)
        from .lifecycle import keeper
        return keeper.main(args[1:])
    if args[:1] == ["brevity"]:                       # G11.34: status and end of exercise without waking a session
        from .lifecycle import brevity
        return brevity.main(args[1:])
    if args[:1] == ["permanence"]:                    # no session's work is lost when it ends (lifecycle/permanence.py)
        from .lifecycle import permanence
        return permanence.main(args[1:])
    if args[:1] == ["idle"]:                          # P9: gaps where work was open and nothing acted
        from .lifecycle import idle
        return idle.main(args[1:])
    if args[:1] == ["handoff"]:
        from . import handoff
        return handoff.main(args[1:])
    if args[:1] == ["session"]:                       # one front door for every session tool (fieldkit/session, G17.29)
        from .session import cli as session_cli
        return session_cli.main(args[1:])
    if args[:1] == ["flow"]:                          # the one runner for every harness (fieldkit/flow, G17.29 stage C)
        from .flow import cli as flow_cli
        return flow_cli.main(args[1:])
    if args[:1] == ["send"]:                          # one send for every agent and link (fieldkit/send, G15.48)
        from .send import cli as send_cli
        return send_cli.main(args[1:])
    if args[:1] == ["antigravity"]:                   # Antigravity Harness: sidebar, audit, export, agy-tools, bridge
        from . import antigravity
        return antigravity.main(args[1:])
    if args[:1] == ["pool"]:                          # Zero's session pool: keep / recycle / archive / start (lifecycle/pool.py)
        from .lifecycle import pool
        return pool.main(args[1:])
    if args[:1] == ["cmd"]:                           # does the command exist? the live command tree (P9, core/cmdtree)
        from .core import cmdtree
        return cmdtree.main(args[1:])
    if args[:1] == ["onestart"]:                      # one ask at the start (P9)
        from .lifecycle import onestart
        return onestart.main(args[1:])
    if args[:1] == ["prepare"]:                       # prepare first, execute second (fieldkit/core/prepare.py)
        from .core import prepare
        return prepare.main(args[1:])
    if args[:1] == ["emerge"]:                        # compile jobs like Portage (fieldkit/emerge)
        from . import emerge
        return emerge.main(args[1:])
    if args[:1] == ["gaps"]:                             # G11.45: this computer against a fresh install
        from . import gaps
        return gaps.main(args[1:])
    if args[:1] == ["portable"]:                         # G11.32: a stranger's computer gets every hook, skill and guard
        from . import portable
        return portable.main(args[1:])
    if args[:1] == ["kpi"]:                              # G12.2: the KPIs of the 2000-merges goal (fk kpi)
        from .github import kpi
        return kpi.main(args[1:])
    if args[:1] == ["gh"] or args[:2] == ["ci", "now"]:   # owner 2026-12-12: the GitHub sitrep (read-only)
        from .github import ghnow
        if args[:2] in (["gh", "pr"], ["gh", "log"]):
            from .github import ghpr
            return ghpr.main(args[1], args[2:])
        if args[:2] in (["gh", "rerun"], ["gh", "update"], ["gh", "close"], ["gh", "supersede"]):
            from .github import ghact
            return ghact.main(args[1], args[2:])
        if args[:2] in (["gh", "runs"], ["gh", "branches"]):
            from .github import ghhist
            return ghhist.main(args[1], args[2:])
        if args[:2] == ["gh", "reds"]:                   # G12.11: red CI jobs by signature, each with its gate
            from .github import ghreds
            return ghreds.main(args[2:])
        if args[:2] == ["gh", "runners"]:                # G12.9: self-hosted runner gate (threat model, switch, same-repo rule)
            from .github import runners
            return runners.main(args[2:])
        if args[:2] == ["gh", "limits"]:                 # P59: documented / measured / working GitHub runner limits
            from .github import limits
            return limits.main(args[2:])
        if args[:2] == ["gh", "docs"]:                   # G12.7: the local GitHub corpus and the cause -> effect rules
            from .github import ghdocs
            return ghdocs.main(args[2:])
        if args[:2] == ["gh", "findings"]:               # G12.10: measured faults not yet turned into a gate
            from .github import findings
            return findings.main(args[2:])
        if args[:2] == ["gh", "speed"]:                  # merges per day, queue, CI wall, slots, red by cause
            from .github import ghspeed
            return ghspeed.main(args[2:])
        if args[:2] in (["gh", "cache"], ["gh", "why"]):  # cache: the 10 GB limit, prune; why (G19.230): why a job is held
            import importlib
            return importlib.import_module(".github." + {"cache": "ghcache", "why": "why"}[args[1]], __package__).main(args[2:])
        return ghnow.main(args[1:] if args[0] == "gh" else args[2:])
    if args[:1] == ["ci"]:                            # CI-SPEED-PLAN C1: durations the shard split balances by
        from .method import ciplan
        return ciplan.main(args[1:])
    if args[:1] == ["agentperms"]:                    # allow-everything agent settings (Kiro, Bob, Antigravity, OpenCode)
        from .method import agentperms
        return agentperms.main(args[1:])
    if args[:1] == ["ciaudit"]:                       # what CI really ran (2026-11-02: 17 of 38 runs, whole suite)
        from .method import ciaudit
        return ciaudit.main(args[1:])
    if args[:1] in (["dispatch"], ["enqueue"]):       # G18.85: removed 2026-12-24, people may still type the name
        print(f"{args[0]}: this command is gone; the merge train does its work: fk train", file=sys.stderr)
        return 2
    if args[:1] == ["who"]:                           # I-63 one command per question about this computer
        from . import who
        return who.main(args[1:])
    if args[:1] == ["roadmap"]:                       # G17.34 one page: where a job or project stands (fieldkit/roadmap)
        from .roadmap import cli as roadmap_cli
        return roadmap_cli.main(args[1:])
    if args[:1] == ["next-order"]:                    # G11.42 no worker sits idle with work left
        from .lifecycle import nextorder
        return nextorder.main(args[1:])
    if args[:1] == ["costguard"]:                     # G11.40 no cold wakes, retire idle sessions, money brake
        from .lifecycle import costguard
        return costguard.main(args[1:])
    if args[:1] == ["fit"]:                           # G11.36 the experience layer: patterns -> cards
        from .experience import cli as fit_cli
        return fit_cli.main(args[1:])
    if args[:1] == ["analytics"]:                     # I-57 Gorilla.Analytics: GitHub failure mining into gates
        from .analytics import cli as analytics_cli
        return analytics_cli.main(args[1:])
    if args[:1] == ["testcost"]:                      # what the checks cost, the cheapest set that is enough
        from . import testcost
        return testcost.main(args[1:])
    if args[:1] == ["sessions-nested"]:               # no archive takes a nested side session with it
        from .lifecycle import nested
        return nested.main(args[1:])
    if args[:1] == ["honesty"]:                       # rule HONESTY: claims backed by recorded tool output
        from .method import honesty
        return honesty.main(args[1:])
    if args[:1] == ["rules"]:                         # the one core in every agent's rules file; every rules file small
        from . import rules
        return rules.entry(args[1:])           # G19.257: one line, never a traceback
    if args[:1] == ["plan"]:                          # where the harness plan stands: phase, open items, merged ones
        from . import plan
        return plan.main(args[1:])
    if args[:1] == ["theme"]:                         # G15.49: one readable colour theme for every screen
        from .ui import theme
        return theme.main(args[1:])
    if args[:1] == ["review"]:                        # the one review: parked ideas and inbox items, answered once
        from . import review
        return review.main(args[1:])
    if args[:2] == ["inbox", "review"]:
        from . import review
        return review.main(args[2:])
    if args[:1] == ["timers"]:                        # owner 2026-12-11 L2: no timer kills on time alone
        from .lifecycle import timers
        return timers.main(args[1:])
    if args[:1] == ["override"]:                      # owner 2026-12-11: a way past a broken workflow gate, logged
        from .autopilot import override
        return override.main(args[1:])
    if args[:1] == ["refusals"]:                      # repeated refusals -> defect rows (plan R14)
        from . import refusals
        return refusals.main(args[1:])
    if args[:1] == ["autoaccept"]:                  # I-04: what the harness accepted by itself, for the owner's review
        from .lifecycle import autoaccept
        return autoaccept.main(args[1:])
    if args[:1] in (["ideas"], ["goals"]):          # parked suggestions (never added to the running plan); the project's own goal
        from . import ideas
        from .method import projectgoal
        return {"ideas": ideas.main, "goals": projectgoal.main}[args[0]](args[1:])
    if args[:1] == ["rsi"]:                           # P170: one tree over capture and learning
        from .method import rsi
        return rsi.main(args[1:])
    if args[:1] == ["metrics"]:                       # long-horizon proof: how long and how much the harness ran
        from . import metrics
        return metrics.main(args[1:])
    if args[:1] == ["overhead"]:                      # the job against the bare build script: ratio + where it went
        from . import overhead
        return overhead.main(args[1:])
    if args[:1] == ["harvest"] and args[1:2] and args[1] in ("discover",):   # the harvest pipeline; no verb = script index
        from .harvest import cli as harvest_cli
        return harvest_cli.main(args[1:])
    if args[:1] == ["capture"]:                       # append-only journal of agent work, preserved before processing
        from .capture import cli as capture_cli
        return capture_cli.main(args[1:])
    if args[:1] == ["photokit"]:                      # old name of rental-inventory-photos
        args = ["rental-inventory-photos", *args[1:]]
    if args and args[0] in _SEARCHFOX_ALIASES:        # old searchfox-* names -> searchfox <subcmd>
        return main(["searchfox", _SEARCHFOX_ALIASES[args[0]], *args[1:]])
    if args[:1] == ["searchfox"] and len(args) > 1 and args[1] not in _SEARCHFOX_SUBCOMMANDS and args[1] not in ("-h", "--help"):
        return main(["searchfox", "search", *args[1:]])
    if args[:1] == ["core-doctor"]:                   # old name of doctor
        return main(["doctor", *args[1:]])
    if args[:1] == ["speaker-loudness-fix"]:          # old name -> audio loudness-fix
        return main(["audio", "loudness-fix", *args[1:]])
    if args[:1] == ["speaker-loudness-status"]:       # old name -> audio loudness-status
        return main(["audio", "loudness-status", *args[1:]])
    if args and args[0] in _DUAL_TRACK_ALIASES:       # old dual-track-* names -> dual-track <subcmd>
        return main(["dual-track", _DUAL_TRACK_ALIASES[args[0]], *args[1:]])
    if args and args[0] in CARD_COMMANDS:             # a tool card run by its own name
        return main(["agent", "run", *args])
    if args[:1] == ["integration"]:                   # built in = carried + known + visible + page + systems + tested
        from .integration import cli as integration_cli
        return integration_cli.main(args[1:])
    if args[:1] == ["accept"]:                        # everyday jobs through gorilla-opencode, judged on the disk
        from . import accept
        return accept.main(args[1:])
    if args[:1] == ["pins"]:                          # helper sources: immutable and sha256-pinned
        from .pins import cli as pins_cli
        return pins_cli.main(args[1:])
    if args[:1] == ["parity"]:                        # the same versions and capabilities before a test
        from . import parity
        return parity.main(args[1:])
    if args[:1] == ["compileonce"]:                   # ahead-of-time .pyc bytecode compilation and check
        from . import compileonce
        return compileonce.main(args[1:])
    if args[:1] == ["once"]:                          # already succeeded? one JSON line done:true|false (P28 E)
        from . import once
        return once.main(args[1:])
    if args[:1] == ["image"]:                         # pictures: squash, compare, ocr, privacy (fieldkit/image)
        from .image import cli as image_cli
        return image_cli.main(args[1:])
    if args[:1] == ["web"]:                           # pages through a real browser when HTTP is blocked (fieldkit/web)
        from .web import cli as web_cli
        return web_cli.main(args[1:])
    if args[:1] == ["evidence"]:                      # and the evidence store (fieldkit/evidence)
        from .evidence import cli as evidence_cli
        return evidence_cli.main(args[1:])
    if args[:1] == ["agent-sessions"]:                # one reader for every coding agent's sessions (G9.14)
        from .sessioncontrol import engine as sessions_engine     # the Rust reader answers, the old one only as fallback
        return sessions_engine.agent_sessions_main(args[1:])
    if args[:1] == ["escalate"]:                      # low effort, fresh high retry on a red (fieldkit/escalate)
        from .escalate import cli as escalate_cli
        return escalate_cli.main(args[1:])
    if args[:1] == ["software"]:                      # what programs are installed here or on a peer (fieldkit/software, P79)
        from .software import cli as software_cli
        return software_cli.main(args[1:])
    if args[:1] == ["programs"]:                      # installed programs become tool cards (fieldkit/desk/programs.py)
        from .desk import programs
        return programs.main(args[1:])
    if args[:1] == ["win-kb"]:                        # Microsoft's Windows documentation, searched offline (fieldkit/winkb, G9.7)
        from .winkb import cli as winkb_cli
        return winkb_cli.main(args[1:])
    if args[:1] == ["lex"]:                           # UK legislation searched offline (fieldkit/lex, G9.13)
        from .lex import cli as lex_cli
        return lex_cli.main(args[1:])
    if args[:1] == ["trashmenu"]:                     # Windows 11 first-menu Gorilla Trash (fieldkit/desk/trashmenu.py)
        from .desk import trashmenu
        return trashmenu.main(args[1:])
    if args[:1] == ["recyclebin"]:                    # Windows Recycle Bin viewer (fieldkit/desk/recyclebin.py)
        from .desk import recyclebin
        return recyclebin.main(args[1:])
    if args[:1] == ["ci-steps"]:                      # the step runner lives in cilocal (no module of its own)
        from .method import cilocal
        return cilocal.steps_main(args[1:])
    if args[:1] and args[0] in METHODS:              # methods as tools (docs/METHODS.md): each has its own parser
        import importlib
        mod = importlib.import_module(f".method.{METHODS[args[0]][0]}", __package__)
        return mod.main(args[1:], prog=f"fieldkit {args[0]}")
    # key=value arguments are accepted after --flags too (2026-10-18: `probe ... --install-dir D file=a=b` was
    # refused as "unrecognized arguments", and the fast CSS loop looked broken); anything else unknown still fails
    if not args:                                      # a person who typed only `fieldkit`: ask what they want
        from .desk import finder
        answered = finder.spoken([])
        if answered is not None:
            return answered
    if args and not args[0].startswith("-"):
        from . import aliases as _fk
        if _fk.fk_only(args[0]):                     # `fieldkit what WORDS` is `fk what WORDS`: one name space, after every
            # shortcut above (`speaker-loudness-fix` is an old name that cli itself sends on)
            return _fk.main(args)
    _p = build_parser()
    if args and not args[0].startswith("-"):          # a mistyped verb: one short line and the nearest names, never
        _sub = next(x for x in _p._actions if getattr(x, "dest", None) == "cmd")   # argparse's wall of 200 verbs
        if args[0] not in _sub.choices:
            from . import aliases
            if len(args) == 1 and aliases.picker_word(args[0]):      # "menu": the same group picker as `fk`
                from .man import main as man
                return man([])
            from .desk import finder
            answered = finder.spoken(args)            # "fieldkit my computer is too hot"
            if answered is not None:
                return answered
            from .core import cmdtree
            near = cmdtree.suggest([args[0]])
            print(f"fieldkit: unknown command '{args[0]}'." + (f" Did you mean: {', '.join(near)}?" if near else ""),
                  file=sys.stderr)
            print("NEXT: `fieldkit find WORDS` finds what you want in your own words.\n"
                  "      `fieldkit --help` lists every command.\n"
                  "      `fieldkit network help` shows the Wi-Fi and network examples.", file=sys.stderr)
            return 2
    a, extra = _p.parse_known_args(_dual_track_argv(args))
    kv = [x for x in extra if "=" in x and not x.startswith("-")]
    if len(kv) != len(extra) or (kv and not isinstance(getattr(a, "args", None), list)):
        _p.error("unrecognized arguments: " + " ".join(x for x in extra if x not in kv or not isinstance(getattr(a, "args", None), list)))
    if kv:
        a.args = list(a.args) + kv
    if a.cmd == "pipeline" and a.action != "list" and not a.name:
        raise SystemExit("pipeline: name required")
    try:
        return a.fn(a)
    except (settings.SettingsError, FileNotFoundError, ValueError, RuntimeError) as e:
        print(f"fieldkit: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
