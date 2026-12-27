"""fieldkit analytics: Gorilla.Analytics, GitHub failure mining across all the owner's repositories (I-57).

    fieldkit analytics run [--repos A,B] [--budget N] [--handoff N]   collect new failures, classify, report (fk gh-lessons)
    fieldkit analytics collect [--repos A,B] [--budget N] [--reserve N] [--no-logs]   the network stage only
    fieldkit analytics classify [--engine python|PATH] [--threads N]  the local stage only (no network, no tokens)
    fieldkit analytics handoff [--start N] [--agent opencode]         a brief per NEW cluster; start N headless
    fieldkit analytics status                                         watermarks, queues, the shared API limit
    fieldkit analytics machine                                        cores, RAM and AVX2 the engine sizes its pools by

Every command takes --json and prints the next step as NEXT:. Exit codes: 0 fine, 1 error, 2 bad usage,
3 findings (new clusters no signature knows). A paused collection (the API reserve or the run's budget reached) is
not an error: the queue is kept and the next run resumes it.

Data: state/analytics/ of the main checkout (git-ignored; never committed: Fieldkit is public). The HTTP cache and
the shared limit: ~/.fieldkit/gh-cache/ (FIELDKIT_GH_CACHE), readable by every Fieldkit tool. Nothing is sent to any
service but api.github.com, read-only. Deleting runs on GitHub is never done here: only the owner may, at a terminal,
after a verified local archive.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import classify as classify_mod
from . import collect as collect_mod
from . import handoff as handoff_mod
from .ghclient import BUDGET, RESERVE, Client, cache_dir


def state_root():
    env = os.environ.get("FIELDKIT_ANALYTICS_DIR")
    if env:
        return Path(env)
    from fieldkit.core.settings import state_root as main_root
    return Path(main_root()) / "state" / "analytics"


def _emit(data, as_json, lines, nxt):
    if as_json:
        print(json.dumps(data | {"next": nxt}, indent=1, default=str))
    else:
        for line in lines:
            print(line)
        print(f"NEXT: {nxt}")


def _repos(client, given):
    if given:
        return [r.strip() for r in given.split(",") if r.strip()]
    status, me, _ = client.get("user")
    owner = (me or {}).get("login") if status == 200 else ""
    if not owner:
        raise RuntimeError("GitHub did not say who you are: gh auth status")
    return collect_mod.list_repos(client, owner)


def _when(reset):
    return time.strftime("%H:%M", time.localtime(reset)) if reset else "later"


def cmd_collect(a, root):
    client = Client(budget=a.budget, reserve=a.reserve)
    repos = _repos(client, a.repos)
    res = collect_mod.collect(repos, root, client=client, logs=not a.no_logs)
    lines = [f"  {r['repo']:<45} runs {r.get('runs', 0):>4}  jobs {r.get('jobs', 0):>5}  up to run "
             f"{r.get('watermark', '-')}" + (f"  PAUSED: {r['paused']}" if r.get("paused") else "")
             + (f"  CUT: listing stopped at {collect_mod.MAX_PAGES} pages, older runs not collected"
                if r.get("cut") else "")
             for r in res["repos"]]
    left = sum(r.get("left", 0) for r in res["repos"])
    done = sum(r.get("done_now", 0) for r in res["repos"])
    if res["paused"]:
        more = -(-left // done) if done else 0
        lines.append(f"PAUSED: {left} run(s) queued, {len(res['not_reached'])} repositories not reached; a resume "
                     f"job: fieldkit analytics run --wait N" + (f" (about {more} more round(s) at this pace of "
                     f"{done} runs per round of {a.budget} calls)" if more else ""))
    res["rounds_needed"] = (-(-left // done) if done else 0) if res["paused"] else 0
    lines.append(f"calls {res['calls']} (+{res['free_304']} free 304), waited {res['waited_s']} s; "
                 f"{len(res['not_reached'])} repositories not reached yet")
    nxt = (f"resume after {_when(res['reset'])}: fieldkit analytics run" if res["paused"]
           else "fieldkit analytics classify")
    return res, lines, nxt


def cmd_classify(a, root):
    last, clusters = classify_mod.classify(root, engine=a.engine, threads=a.threads)
    lines = [f"{last['jobs']} failed jobs -> {last['clusters']} clusters: {last['known']} known, {last['new']} new, "
             f"{last['handed_off']} handed off (engine {last['engine'].get('engine')}, "
             f"{last['engine'].get('threads', 1)} threads)",
             f"report: {root / 'report.md'}"]
    for c in [c for c in clusters if c["status"] == "new"][:10]:
        lines.append(f"  NEW {c['jobs']:>4} jobs  {c['key']}  {c['norm'][:90]}")
    if last["engine"].get("why_python"):
        lines.append(f"  engine: {last['engine']['why_python']}")
    nxt = "fieldkit analytics handoff --start 3" if last["new"] else "nothing new: fieldkit analytics run tomorrow"
    return last, lines, nxt


def cmd_handoff(a, root):
    try:
        clusters = json.loads((root / "clusters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": "no clusters yet"}, ["no clusters yet"], "fieldkit analytics run"
    res = handoff_mod.handoff(root, clusters, start=a.start, agent=a.agent)
    (root / "clusters.json").write_text(json.dumps(clusters, indent=1, ensure_ascii=False), encoding="utf-8")
    lines = [f"{len(res['briefs'])} brief(s) in {root / 'handoff'}; started {len(res['started'])} with {a.agent}"]
    lines += [f"  FAILED to start {f['key']}: {f['error']}" for f in res["failed"]]
    nxt = ("fieldkit task status" if res["started"] else
           f"fieldkit analytics handoff --start 3 --agent {a.agent}" if res["briefs"] else "fieldkit analytics status")
    return res, lines, nxt


def cmd_status(a, root):
    marks = collect_mod._read(root / "watermarks.json", {})
    pending = {p.stem: len(collect_mod._read(p, {}).get("runs", [])) for p in sorted((root / "pending").glob("*.json"))}
    last = collect_mod._read(root / "last-classify.json", {})
    limits = Client(token="").limits()
    data = {"state": str(root), "cache": str(cache_dir()), "watermarks": marks, "pending": pending,
            "last_classify": last, "limits": limits}
    lines = [f"data: {root}", f"cache: {cache_dir()}"]
    lines += [f"  {r:<45} up to run {m.get('run_id')}  ({m.get('at')})" for r, m in sorted(marks.items())]
    lines += [f"  queued: {k.replace('__', '/')} {n} run(s) left" for k, n in pending.items()]
    for res, lim in sorted(limits.items()):
        lines.append(f"  GitHub {res}: {lim.get('remaining')} left, resets {_when(lim.get('reset'))}")
    if last:
        lines.append(f"  last classify {last.get('at')}: {last.get('clusters')} clusters, {last.get('new')} new")
    nxt = "fieldkit analytics run" + (" (resumes the queue)" if pending else "")
    return data, lines, nxt


def cmd_machine(a, root):
    exe = classify_mod.engine_path()
    data = {"engine": str(exe) if exe else "", "cores": os.cpu_count() or 1}
    if exe:
        from fieldkit import proc as fkproc
        r = fkproc.run([str(exe), "machine"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            data |= json.loads(r.stdout)
        except ValueError:
            pass
    lines = [f"cores {data.get('cores')}, RAM {data.get('ram_mb', '?')} MB, AVX2 {data.get('avx2', '?')}, "
             f"engine {'rust: ' + data['engine'] if exe else 'python (rust not built)'}"]
    return data, lines, ("fieldkit analytics run" if exe else "fieldkit emerge run gorilla-analytics")


def cmd_run(a, root, sleep=time.sleep, clock=time.time):
    res, lines, nxt = cmd_collect(a, root)
    rounds = 0
    while res["paused"] and a.wait and rounds < a.wait:   # long-horizon: wait for the limit's reset, then resume
        rounds += 1
        pause = max(60, int(res.get("reset") or 0) - int(clock()) + 30)
        print(f"paused ({res['paused']}); resuming at {_when(clock() + pause)} (round {rounds} of {a.wait})",
              flush=True)
        sleep(pause)
        res, more, nxt = cmd_collect(a, root)
        lines += more
    last, l2, n2 = cmd_classify(a, root)
    data = {"collect": res, "classify": last}
    lines += l2
    if a.handoff and last["new"]:
        a.start = a.handoff
        h, l3, n2 = cmd_handoff(a, root)
        data["handoff"] = h
        lines += l3
    if res["paused"]:
        n2 = nxt
        lines.append(f"PAUSED, not finished after {rounds} wait round(s): resume with `fieldkit analytics run`")
    return data, lines, n2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit analytics", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("action", nargs="?", default="status",
                    choices=["run", "collect", "classify", "handoff", "status", "machine"])
    ap.add_argument("--repos", default="", help="OWNER/NAME,... (default: every repository of the signed-in owner)")
    ap.add_argument("--budget", type=int, default=BUDGET,
                    help=f"most API calls one round spends; --wait resumes at the hourly reset (default {BUDGET})")
    ap.add_argument("--reserve", type=int, default=RESERVE, help=f"calls always left for others (default {RESERVE})")
    ap.add_argument("--no-logs", action="store_true", help="annotations only; no job logs")
    ap.add_argument("--engine", default=None, help="python, or the path of a gorilla-analytics program")
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--wait", type=int, default=0, help="run: when paused, wait for the limit's reset and resume, "
                    "at most this many times (0: stop at the first pause)")
    ap.add_argument("--handoff", type=int, default=0, help="run: start this many NEW clusters' briefs")
    ap.add_argument("--start", type=int, default=0, help="handoff: start this many briefs headless")
    ap.add_argument("--agent", default=handoff_mod.DEFAULT_AGENT, help="the agent for `fieldkit task start`")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = state_root()
    root.mkdir(parents=True, exist_ok=True)
    fn = {"run": cmd_run, "collect": cmd_collect, "classify": cmd_classify, "handoff": cmd_handoff,
          "status": cmd_status, "machine": cmd_machine}[a.action]
    try:
        data, lines, nxt = fn(a, root)
    except RuntimeError as e:
        _emit({"error": str(e)}, a.json, [f"analytics: {e}"], "gh auth status")
        return 1
    _emit(data, a.json, lines, nxt)
    new = (data.get("classify") or data).get("new", 0) if isinstance(data, dict) else 0
    return 3 if a.action in ("run", "classify") and new else 0


if __name__ == "__main__":
    sys.exit(main())
