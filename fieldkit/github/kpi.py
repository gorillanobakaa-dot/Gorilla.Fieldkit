"""`fk kpi`: the 9 KPIs of the 2000-merges goal, each with a threshold, an alarm and ONE responsible actor (G12.2).

Owner 2026-12-13: "we also need KPIs to find out when we're going down, and who is responsible". No model: plain code
over what Fieldkit already reads - `ghspeed` (history), `ghnow` (live), the keeper's own ports (slots, open rows),
`idle` (sessions) and `costguard` (money). The keeper starts one detached `--compute` pass every `every_min` minutes;
every other reader (`fk kpi`, a sitrep) only opens the saved answer, so it costs no GitHub call.

A KPI that cannot be read is `unknown` with the reason, never green. An alarm goes to Zero (`fieldkit zero send`),
never to the owner, once per episode. Long horizon: nothing here stops, closes or retries anything.

    fk kpi                 the table from the last pass (computes one when there is none)
    fk kpi --line          the one sitrep line
    fk kpi --compute       a pass now: read, judge, save, send new alarms
    fk kpi where           the narrowest place now, from this computer's files (also: compare --at TIME, batch, seconds, rows,
                           refusals: refused calls per 1,000, day by day, before and after a repair)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from ..core import heldfile
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
QUEUED = ("queued", "waiting", "pending", "requested")
BLOCKED_QUERY = ("query($q:String!){search(query:$q,type:ISSUE,first:100){nodes{... on PullRequest{number "
                 "mergeStateStatus repository{nameWithOwner} commits(last:1){nodes{commit{statusCheckRollup{state}}}}}}}}")


def config():
    return load_yaml((HERE / "kpi.yaml").read_text(encoding="utf-8"))


def home():
    from fieldkit.core import settings
    return Path(os.environ.get("FIELDKIT_KPI_DIR") or (Path(settings.state_root()) / "state" / "kpi"))


def limit(cfg):
    """-> (absolute, working): the one limits reader when it is there, else the documented fallback of kpi.yaml."""
    try:
        from fieldkit.github import limits
        return int(limits.absolute()["total"]), int(limits.working()["total"])
    except (ImportError, OSError, KeyError, ValueError):
        f = cfg["limit_fallback"]
        return int(f["absolute"]), int(f["working"])


# ---- reading ------------------------------------------------------------------------------------------------------
def read_speed(cfg, gh, now):
    from . import ghhist, ghspeed
    return ghspeed.speed(since_s=ghhist.parse_since(cfg["since"]), gh=gh, now=now, max_jobs=cfg["max_jobs"])


def read_live(gh, now):
    from . import ghnow
    cfg = ghnow.config()
    seen = []
    res = ghnow.snapshot(gh=gh, now=now, limits=cfg.get("limits") or {}, reads_out=seen)
    hosted = [res["runners"].get(o) or {} for o in ghnow.OS_NAMES]
    return {"busy": sum(r.get("busy", 0) for r in hosted), "waiting": sum(r.get("waiting", 0) for r in hosted),
            "prs_waiting": res["prs"].get("waiting", 0), "red_main": res["recent"]["red_main"], "owner": res["owner"],
            "held_by_our_cap": held_by_cap([j for r in seen for j in r["jobs"]]),
            "pending_runs": read_pending(gh, sorted({i["repo"] for i in res["prs"]["items"]})),
            "oldest_green": oldest_green(res["prs"]["items"], now)}


def oldest_green(items, now):
    """-> {"pr", "min"}: the green pull request, not a draft, whose last commit is the oldest, or None (G18.120).

    A median of merged pull requests is made of the ones that got through; the one still waiting is in none of them.
    A draft is how a green pull request is parked on purpose, so a draft is never named here."""
    late = [(i["pushed"], f"{i['repo']}#{i['number']}") for i in items
            if i.get("state") == "green" and not i.get("draft") and i.get("pushed")]
    if not late:
        return None
    t, pr = min(late)
    return {"pr": pr, "min": max(0, round((now - t) / 60))}


def held_by_cap(jobs):
    """-> queued jobs whose own run already has a job running: our max-parallel or matrix cap holds them, not GitHub."""
    running = {j.get("run_id") for j in jobs if j["status"] == "in_progress"}
    return sum(1 for j in jobs if j["status"] in QUEUED and j.get("run_id") in running)


def read_pending(gh, repos):
    """-> runs GitHub holds back for a concurrency group of our own workflows (they have no jobs yet)."""
    n = 0
    for repo in repos:
        d, _why = gh.json("api", f"repos/{repo}/actions/runs?status=pending&per_page=1")
        n += int((d or {}).get("total_count") or 0)
    return n


def read_batches(repo):
    """-> batches the merge train built that no merge followed: work that waits although GitHub may show no job for it."""
    from ..method import batch
    rows = batch.read_journal(repo, kinds=("built", "merged"))
    after = max((i for i, r in enumerate(rows) if r.get("kind") == "merged"), default=-1)
    return sum(1 for r in rows[after + 1:] if r.get("kind") == "built")


def read_main_red(gh, repos, now):
    """-> minutes the oldest still-open red spell of a default branch has lasted (0 = none red)."""
    from . import ghspeed, replaced
    worst = 0
    for repo in repos:
        runs, _cut = ghspeed.read_runs(gh, repo, ghspeed.windows(now - 3 * ghspeed.DAY, now))
        runs = replaced.mark(runs, replaced.api_jobs(gh, repo))
        for start, end, _wf, _run in ghspeed.red_main(runs, ghspeed.default_branch(gh, repo)):
            if end is None:
                worst = max(worst, int((now - start) // 60))
    return worst


def main_red_from_speed(speed, repos, read_rest):
    """-> the oldest open red spell in minutes, from the runs this pass's speed read already listed; only a repository
    speed did not read is listed again (read_rest), so one pass lists each repository's runs once."""
    known = {r.get("repo"): r for r in (speed or {}).get("repos") or [] if isinstance(r, dict)}
    worst = max((int(known[r].get("main_red_open_min") or 0) for r in repos if r in known), default=0)
    rest = [r for r in repos if r not in known]
    return max(worst, read_rest(rest)) if rest else worst


def read_blocked(gh, owner):
    d, why = gh.json("api", "graphql", "-f", f"query={BLOCKED_QUERY}", "-f", f"q=is:pr is:open archived:false user:{owner}")
    if not d:
        raise ValueError(why or "no answer")
    out = []
    for n in d["data"]["search"]["nodes"]:
        c = ((n.get("commits") or {}).get("nodes") or [{}])[0].get("commit") or {}
        if n.get("mergeStateStatus") == "BLOCKED" and (c.get("statusCheckRollup") or {}).get("state") == "SUCCESS":
            out.append(f"{n['repository']['nameWithOwner']}#{n['number']}")
    return out


def read_free_slots(ports, now, st=None):
    """-> open plan rows a free job slot could serve (0 when the pool is full, each row waits for the release
    or a day, or `st`, the keeper's state, says its starter found no open row)."""
    from ..lifecycle import slotfill
    if slotfill.none_can_start(st):
        return 0
    ok, _why = ports.admit(ports.ledger(), None)
    return len(slotfill.startable_today(ports.plan_rows(), now)) if ok else 0


def read_idle(idle_min, now):
    """-> minutes nothing has acted while work is open, when that gap is still going on; 0 otherwise."""
    from ..lifecycle import idle
    from ..lifecycle.tasks import ledger
    g = idle.report(idle._room_lines(), list(ledger().values()), [], since="3h", min_minutes=idle_min, now=now)["gaps"]
    return max((x["minutes"] for x in g if x["end"] >= now - 60), default=0)


def read_budget(now):
    """-> the share of today's money cap still left (the worst provider); raises when no cap is set."""
    from ..lifecycle import costguard
    pol = costguard.policy()
    cap = float(pol["caps"]["daily_usd"])
    if cap <= 0:
        raise ValueError("no daily money cap set (fk cap): model usage left is not measured")
    spend = costguard.read_spend(now)
    today = costguard._day(now)
    return max(0.0, 1 - max((d.get(today, 0.0) for d in spend.values()), default=0.0) / cap)


def read_findings(now):
    """-> ids of measured findings still `open` after 24 h (G12.10: a measurement that sits unseen is the alarm)."""
    from . import findings
    return [r["id"] for r in findings.overdue(findings.load(), now)]

class Ports:
    """The real readers, one method per source. A test passes its own object with the same names."""

    def __init__(self, cfg, repo=".", gh=None):
        self.cfg, self.repo, self._gh = cfg, repo, gh
        self._live = None
        self._speed = None

    def gh(self):
        if self._gh is None:
            from . import ghcore
            self._gh = ghcore.reader()
        return self._gh

    def speed(self, now):
        if self._speed is None:
            self._speed = read_speed(self.cfg, self.gh(), now)
        return self._speed

    def live(self, now):
        if self._live is None:
            self._live = read_live(self.gh(), now)
        return self._live

    def batches(self, now):
        return read_batches(self.repo)

    def main_red(self, now):
        red = self.live(now)["red_main"]
        return main_red_from_speed(self._speed, red, lambda rest: read_main_red(self.gh(), rest, now))

    def blocked(self, now):
        return read_blocked(self.gh(), self.live(now)["owner"])

    def free_slots(self, now):
        from ..lifecycle import keeper

        class P(keeper.Ports):
            def ledger(self):
                from ..lifecycle.tasks import ledger
                return ledger()
        return read_free_slots(P(self.repo), now, keeper.load_state())

    def idle(self, now):
        return read_idle(int(self.cfg["kpis"]["idle"]["idle_min"]), now)

    def model_budget(self, now):
        return read_budget(now)

    def findings(self, now):
        return read_findings(now)


def collect(ports, now):
    """Every source on its own: its value, or {"error": why}. One that fails never costs the others."""
    facts = {}
    for name in ("speed", "live", "batches", "main_red", "blocked", "free_slots", "idle", "model_budget", "findings"):
        try:
            facts[name] = getattr(ports, name)(now)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as e:  # noqa: BLE001 - ghcore.Stop (rate limit, signed out) included
            facts[name] = {"error": str(getattr(e, "text", e))[:200] or type(e).__name__}
    return facts


def _err(v):
    return v.get("error") if isinstance(v, dict) else None


# ---- judging (pure) -----------------------------------------------------------------------------------------------
def queue_time(sp, max_min):
    """-> (value, text, bad): green to merged. G18.120: the median hid a 2 h tail, so the slowest 1 in 10 is judged too."""
    known = [r for r in sp["repos"] if r.get("green_to_merge_median_s") is not None and r.get("green_known", 0) >= 3]
    if not known:
        return None, "NOT MEASURED: fewer than 3 merged PRs with a known green time", None
    m, repo = max((r["green_to_merge_median_s"] / 60, r["repo"]) for r in known)
    slow = max((r.get("green_to_merge_p90_s") or 0) / 60 for r in known)
    text = f"median {round(m)} min ({repo})"
    if round(slow) > round(m):
        text += f", the slowest 1 in 10 over {round(slow)} min"
    return round(m), text, max(m, slow) > max_min


def with_oldest_green(got, live, max_min):
    """-> `got` with the green pull request still waiting: no number made of merged pull requests has it."""
    og = None if _err(live) else live.get("oldest_green")
    if not og:
        return got
    value, text, bad = got
    return (value, f"{text}; oldest green PR still open: {og['pr']}, {og['min']} min since its last commit",
            True if og["min"] > max_min else bad)


def values(facts, cfg, state, now):
    """-> {id: (value, text, bad or None when unknown)}. `state` keeps what needs memory (slots full since)."""
    k, out = cfg["kpis"], {}
    sp, live = facts.get("speed") or {}, facts.get("live") or {}

    def unknown(i, why):
        out[i] = (None, f"NOT MEASURED: {why}", None)

    if _err(sp) or not sp:
        for i in ("merges", "red_share", "queue_time"):
            unknown(i, _err(sp) or "no speed data")
    else:
        days = {}
        for r in sp["repos"]:
            for d, n in r["per_day"].items():
                days[d] = days.get(d, 0) + n
        whole = [n for d, n in sorted(days.items()) if d < sp["today"]][-3:]
        down = len(whole) == 3 and whole[0] > whole[1] > whole[2]
        out["merges"] = (sp["merged_today"], f"{sp['merged_today']} of {cfg['goal']} today; last whole days "
                         f"{', '.join(map(str, whole)) or 'none'}", down)
        runs = red = 0
        causes = {}
        for r in sp["repos"]:
            e = r["events"].get("pull_request")
            if e:
                runs += e["runs"]
                red += sum(e["causes"].values())
                for c, n in e["causes"].items():
                    causes[c] = causes.get(c, 0) + n
        if runs:
            top = ", ".join(f"{c.replace('_', ' ')} {n}" for c, n in sorted(causes.items(), key=lambda x: -x[1]) if n)
            out["red_share"] = (red / runs, f"{round(100 * red / runs)}% of {runs} PR runs ({top or 'none'})",
                                red / runs > k["red_share"]["max_share"])
        else:
            unknown("red_share", "no PR runs in the window")
        out["queue_time"] = queue_time(sp, k["queue_time"]["max_min"])
    out["queue_time"] = with_oldest_green(out["queue_time"], live, k["queue_time"]["max_min"])
    absolute, working = limit(cfg)
    if _err(live) or not live:
        unknown("slots", _err(live) or "no live data")
        state.pop("full_since", None)
    else:
        busy, waiting = live["busy"], live["waiting"]
        if busy >= working:
            state.setdefault("full_since", now)
        else:
            state.pop("full_since", None)
        full_long = now - state.get("full_since", now) > k["slots"]["full_min"] * 60
        batches = facts.get("batches") if isinstance(facts.get("batches"), int) else 0
        work = waiting + live.get("pending_runs", 0) + live["prs_waiting"] + batches
        starving = busy < working and work > 0
        text = f"{busy} of {working} working ({absolute} max), {waiting} jobs queued"
        if starving:
            text += f"; cause: {idle_cause(live, batches)}"
        out["slots"] = (busy, text, starving or full_long)
    mr = facts.get("main_red")
    if _err(mr) or mr is None:
        unknown("main_red", _err(mr) or "not read")
    else:
        out["main_red"] = (mr, f"{mr} min", mr > k["main_red"]["max_min"])
    bl = facts.get("blocked")
    if _err(bl) or bl is None:
        unknown("blocked", _err(bl) or "not read")
    else:
        out["blocked"] = (len(bl), ", ".join(bl[:5]) or "none", bool(bl))
    fs = facts.get("free_slots")
    if _err(fs) or fs is None:
        unknown("free_slots", _err(fs) or "not read")
    else:
        out["free_slots"] = (fs, f"{fs} open rows wait for a free slot" if fs else "none waiting", fs > 0)
    idle = facts.get("idle")
    if _err(idle) or idle is None:
        unknown("idle", _err(idle) or "not read")
    else:
        out["idle"] = (idle, f"nothing acted for {idle} min, work open" if idle else "none", idle > 0)
    mb = facts.get("model_budget")
    if _err(mb) or mb is None:
        unknown("model_budget", _err(mb) or "not read")
    else:
        out["model_budget"] = (mb, f"{round(100 * mb)}% of today's cap left", mb < k["model_budget"]["min_left"])
    fd = facts.get("findings")
    if _err(fd) or fd is None:
        unknown("findings", _err(fd) or "not read")
    else:
        out["findings"] = (len(fd), ", ".join(fd[:5]) + " open over 24 h" if fd else "none overdue", bool(fd))
    return out


def idle_cause(live, batches):
    """Why machines stand idle while work waits (G12.3), first match wins: our concurrency, stall at GitHub, our budget."""
    cap, pending = live.get("held_by_our_cap", 0), live.get("pending_runs", 0)
    free_to_start = live["waiting"] - cap
    if free_to_start > 0:
        return f"stall at GitHub ({free_to_start} queued jobs that no cap of ours holds)"
    if cap or pending:
        return f"our concurrency ({cap} jobs held by max-parallel, {pending} runs held by a concurrency group)"
    return f"our budget: nothing is queued at GitHub ({live['prs_waiting']} PRs wait, {batches} in the merge train, built and not merged)"


def judge(facts, cfg, state, now):
    """-> (result, new state). state[id] = {since, sent}: one alarm per episode; `unknown` never ends an episode."""
    state = dict(state)
    rows = []
    vals = values(facts, cfg, state, now)
    for i, k in cfg["kpis"].items():
        value, text, bad = vals[i]
        ep = state.get(i)
        status = "unknown"
        if bad:
            ep = ep or {"since": now}
            state[i] = ep
            status = "alarm" if now - ep["since"] >= k["after_min"] * 60 else "watch"
        elif bad is False:
            state.pop(i, None)
            ep, status = None, "green"
        rows.append({"id": i, "name": k["name"], "value": value, "text": text, "status": status, "actor": k["actor"],
                     "since": ep["since"] if ep else None})
    alarms = {r["id"]: r for r in rows if r["status"] == "alarm"}
    top = next((alarms[i] for i in cfg["blocker_order"] if i in alarms), None)
    live, sp = facts.get("live") or {}, facts.get("speed") or {}
    res = {"at": now, "goal": cfg["goal"], "merged_today": sp.get("merged_today"), "busy": live.get("busy"),
           "limit": limit(cfg)[1], "main_red_min": facts.get("main_red") if isinstance(facts.get("main_red"), int) else None,
           "top_blocker": f"{top['name']}: {top['text']} (acts: {top['actor']})" if top else "none", "kpis": rows}
    return res, state


def line(res):
    q = lambda v: "?" if v is None else v
    return (f"merges today {q(res.get('merged_today'))} / {res['goal']} · machines {q(res.get('busy'))}/{res['limit']} · "
            f"main red {q(res.get('main_red_min'))} min · top blocker: {res['top_blocker']}")


def saved():
    try:
        return json.loads((home() / "kpi.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def saved_line(now=None):
    """The sitrep line from the last pass, no network. '' when there never was one; says its age when it is old."""
    res = saved()
    if not res:
        return ""
    age = int(((now or time.time()) - res["at"]) // 60)
    tail = f" (read {age} min ago)" if age > 30 else ""
    blocker = str(res.get("top_blocker") or "none")
    out = "KPI: " + line(res) + tail
    if blocker != "none":
        from . import findings                          # SABOTAGE: a blocker line carries its finding id (R-xxxxxx)
        fid = f" (finding {findings.roadblock_id('kpi', blocker.split(':')[0])})"
        words = blocker.split()
        while True:                                     # one sentence of at most 25 words (rules.yaml sentence_words)
            out = "KPI: " + line(dict(res, top_blocker=" ".join(words))) + fid + tail
            if len(out.split()) <= 25 or len(words) <= 1:
                break
            words.pop()
    try:                                                  # G16.8: the weekly traffic, from the saved days (no network)
        from . import traffic
        extra = traffic.saved_line(now)
    except Exception:  # noqa: BLE001 - a broken traffic file never hides the KPIs
        extra = ""
    return out + (" | " + extra if extra else "")


def send_zero(text):
    from ..zero import net
    seat = net.zero_of(net.load_net())
    if not seat:
        raise ValueError("no Zero on the net")
    r = net.send(f"keeper@{net.machine()}", text, to=seat)
    return str(((r or {}).get("entry") or {}).get("id") or "")      # the ladder (alarmladder.py) follows this note


def alarm_text(r):
    return f"KPI ALARM {r['name']}: {r['text']}. Responsible: {r['actor']}. `fk kpi` shows all nine."


def _untold_again(state, r, d):
    """G19.478: an alarm that stands for weeks was sent once; the ladder opens a new episode each time the owner is
    due to hear of it, and that episode had no note: the owner heard "the AI could not be told". An open episode with
    no note is sent again."""
    try:
        from . import alarmladder
        if r["status"] == "alarm" and alarmladder.untold(r["id"], d):
            state[r["id"]].pop("sent", None)
    except Exception:  # noqa: BLE001 - an unreadable ladder changes nothing: the alarm keeps its one send
        pass


def send_alarms(res, state, send, now, d):
    """Send each new alarm to Zero once; the ladder (alarmladder.py) follows the note. A failed send waits for the next pass."""
    for r in res["kpis"]:
        _untold_again(state, r, d)
        if r["status"] == "alarm" and not state[r["id"]].get("sent"):
            try:
                from . import alarmladder
                alarmladder.opened(r["id"], r["text"], now, d)     # the clock starts before the send: no Zero still reaches the owner
            except Exception:  # noqa: BLE001 - the ladder's own tick opens it again
                pass
            try:
                note = send(alarm_text(r))
                state[r["id"]]["sent"] = now
                try:
                    from . import alarmladder
                    alarmladder.told(r["id"], r["text"], str(note or ""), now, d)
                except Exception:  # noqa: BLE001 - the note went out; a diary that fails is not a reason to send it twice
                    pass
                res["sent"].append(r["id"])
            except Exception as e:  # noqa: BLE001 - no net: the alarm waits for the next pass
                res["not_sent"].append(f"{r['id']}: {e}"[:200])


def run(ports, cfg=None, now=None, send=send_zero):
    """One pass: read, judge, save, send each new alarm to Zero once. A send that fails is tried at the next pass."""
    cfg = cfg or config()
    now = time.time() if now is None else now
    d = home()
    d.mkdir(parents=True, exist_ok=True)
    try:
        state = json.loads((d / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    res, state = judge(collect(ports, now), cfg, state, now)
    res["sent"], res["not_sent"] = [], []
    try:                                                  # G12.4: machine-minutes CI reuse saved today (an estimate)
        from ..method import cireuse
        res["reuse_saved_min"] = cireuse.saved_minutes(now=now)
    except Exception:  # noqa: BLE001 - a missing number never costs the nine KPIs
        res["reuse_saved_min"] = None
    send_alarms(res, state, send, now, d)
    res["owner_told"] = ladder_tick(res, now, d) if send is send_zero else []      # a test sender never speaks
    for name, data in (("state.json", state), ("kpi.json", res)):
        tmp = d / (name + ".tmp")
        tmp.write_text(json.dumps(data, default=str), encoding="utf-8", newline="\n")
        heldfile.replace_quiet(tmp, d / name)
    with open(d / f"{time.strftime('%Y-%m-%d', time.gmtime(now))}.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"at": now, **{r["id"]: [r["value"], r["status"]] for r in res["kpis"]}}, default=str) + "\n")
    return res


def ladder_tick(res, now, d, say=None, inbox_add=None):
    """The alarm ladder (alarmladder.py): an alarm the AI left alone is said and filed for the owner. Never costs a pass."""
    try:
        from . import alarmladder
        if say is None:
            from ..watchdog import speak as say
        if inbox_add is None:
            inbox_add = alarmladder.owner_item
        alarms = {r["id"]: r["text"] for r in res["kpis"] if r["status"] == "alarm"}
        green = {r["id"] for r in res["kpis"] if r["status"] == "green"}
        from . import alarmscreen
        return alarmladder.tick(alarms, now, say, inbox_add, d, green=green, show=alarmscreen.show_alarm)
    except Exception:  # noqa: BLE001 - the nine KPIs are saved whatever the ladder does
        return []


def keeper_due(cfg, now):
    """True when a new pass is due: the saved answer and the last start are both older than every_min."""
    newest = 0
    for name in ("kpi.json", "started"):
        try:
            newest = max(newest, (home() / name).stat().st_mtime)
        except OSError:
            pass
    from ..lifecycle import jobpid
    lock = home() / "pass.lock"                        # a pass that still runs (its PID, proven) is never started twice
    if lock.exists():
        if not jobpid.lock_left(lock):
            return False
        lock.unlink(missing_ok=True)                   # G11.45: its program is proven gone, so the lock is let go
    return now - newest >= float(cfg["every_min"]) * 60


def let_go():
    """G11.45: a pass that ends removes its own lock (the parent's PID too: a Windows venv starts Python through a stub)."""
    lock = home() / "pass.lock"
    try:
        if lock.read_text(encoding="ascii").strip() in (str(os.getpid()), str(os.getppid())):
            lock.unlink()
    except (OSError, ValueError):
        pass


def spawn(repo):
    import subprocess
    from fieldkit import proc as fkproc
    home().mkdir(parents=True, exist_ok=True)
    (home() / "started").write_text(str(int(time.time())), encoding="utf-8")
    p = fkproc.Popen([sys.executable, "-m", "fieldkit", "kpi", "--compute"], cwd=str(Path(__file__).resolve().parents[2]),
                     env={**os.environ, "FIELDKIT_KPI_REPO": str(Path(repo).resolve())}, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
    (home() / "pass.lock").write_text(str(p.pid), encoding="ascii")


def rule_kpi(p, cfg, st, ctx, start=spawn):
    """Keeper rule: start a detached pass when one is due, so a slow GitHub read never holds the tick."""
    from ..lifecycle import keeper
    cfg = config()
    if not ctx.get("prs", True) and not any(t.get("status") == "started" for t in (ctx.get("led") or {}).values()):
        cfg = {**cfg, "every_min": cfg["idle_every_min"]}    # no pull request and no job: the numbers stand still
    if ctx.get("dry") or not keeper_due(cfg, ctx["now"]) or not keeper.own_turn(ctx, "kpi"):
        return []
    start(p.repo or ".")
    return []


def render(res):
    mark = {"green": "ok   ", "alarm": "ALARM", "watch": "watch", "unknown": "  ?  "}
    L = [line(res), "", f"read at {time.strftime('%H:%M', time.localtime(res['at']))}"]
    L += [f"  {mark[r['status']]}  {r['name']}: {r['text']}" + (f"  -> {r['actor']}" if r["status"] == "alarm" else "")
          for r in res["kpis"]]
    if res.get("reuse_saved_min") is not None:
        L.append(f"  CI reuse saved about {res['reuse_saved_min']} machine-minutes today (estimate from the shard budget)")
    L.append("NEXT: fk kpi --compute")
    return "\n".join(L)


LOCAL_WORDS = {"alarms": "alarmladder", "chain": "alarmladder", "where": "where", "compare": "where", "batch": "where", "seconds": "wherecheck", "rows": "wherecheck",
               "refusals": "refusalrate"}


def main(argv=None):
    import argparse
    argv = sys.argv[1:] if argv is None else argv
    local = LOCAL_WORDS.get(argv[0]) if argv else None          # G18.106: local files only, no GitHub call
    if local:
        import importlib
        return importlib.import_module("." + local, __package__).main(argv)
    ap = argparse.ArgumentParser(prog="fieldkit kpi", description="the 9 KPIs of the 2000-merges goal; exit 3 when one "
                                 "is in alarm. Examples: fk kpi    fk kpi --line    fk kpi --compute",
                                 epilog="From this computer's files, no GitHub call: fk kpi where (the narrowest place "
                                 "now), fk kpi compare --at TIME (before and after), fk kpi batch (one merge batch step "
                                 "by step), fk kpi seconds (slow keeper rules), fk kpi rows (DONE rows "
                                  "with no proof), fk kpi refusals --at DAY (refused calls per 1,000, before and "
                                  "after a repair); --hours N is the length of their window")
    ap.add_argument("--compute", action="store_true", help="read now, save, send new alarms to Zero")
    ap.add_argument("--line", action="store_true", help="only the sitrep line")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--traffic", action="store_true", help="GitHub views, visitors, clones, stars, referrers: read, "
                    "save by the day (GitHub keeps 14) and print the line")
    a = ap.parse_args(argv)
    if a.traffic:
        from . import traffic
        return traffic.main(["--compute"])
    res = None if a.compute else saved()
    if res is not None:                  # G17.29 wave 2c: the Rust reader, the Python one when it is not here
        from fieldkit.desk import rust_w2c
        from datetime import datetime
        off = int(datetime.fromtimestamp(res.get("at") or 0).astimezone().utcoffset().total_seconds() // 60)
        got = rust_w2c.ask("kpi", ["kpi", "--state", home(), "--tz-minutes", off] + (["--json"] if a.json else ["--line"] if a.line else []))
        if got:
            sys.stdout.write(got[1])
            return got[0]
    if res is None:
        from fieldkit.core import lowprio
        lowprio.lower()
        cfg = config()
        res = run(Ports(cfg, os.environ.get("FIELDKIT_KPI_REPO") or "."), cfg)
        if a.compute:
            from . import traffic
            traffic.copy_days()                           # G16.8: the keeper's pass also copies the traffic days, daily
            let_go()
    print(json.dumps(res, default=str) if a.json else line(res) if a.line else render(res))
    return 3 if any(r["status"] == "alarm" for r in res["kpis"]) else 0
