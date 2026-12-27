"""The dispatcher's events reach the PR's owner, and Zero gets a heartbeat (plan G11.42, owner 2026-12-11).

Two keeper rules (fieldkit/lifecycle/keeper.yaml), no model, no daemon of their own:

  pr_events       every hold, red (culprit / sent back) and merge the dispatcher journals (~/.fieldkit/dispatch/*/
                  journal.jsonl, and holds in state.json) goes to the session or job that owns the PR, once:
                  - the order is written to disk for that station (nextorder.py hands it over at its next stop, so an
                    archived session loses nothing: the next one takes it);
                  - a WARM owner (transcript written within warm_min: its cache is still paid for) gets one net note,
                    which wakes it through its ear or Zero's WAKE relay; that wake is registered here so the fan-out
                    guard counts it apart from model-sent fan-outs (fanout_event_ok);
                  - a hold or red with no warm owner becomes one fresh Sonnet fix job (the keeper's job cap applies).
                  The dispatcher's drain logic is not touched: this only reads what it already writes.
  zero_heartbeat  Zero is turn-based too. One net note to Zero when main had no merge for stall_min while the queue is
                  not empty, and when a job reported done since the last pass (one note for all of them). An inbox item
                  approved and not done for 1 h is the keeper's approved_stale rule already.

Deduplicated by event key in ~/.fieldkit/nextorder/prwake.json. Same on Windows and Linux.
"""
import json
import sys
import time
from pathlib import Path

from .. import proc
from ..core import filecache

from . import nextorder as no


def _state_path():
    return no.home() / "prwake.json"


def load_state():
    st = no._read(_state_path(), {})
    for k in ("sent", "offsets", "done_jobs", "stalls"):
        st.setdefault(k, {})
    return st


def save_state(st):
    st["sent"] = dict(sorted(st["sent"].items(), key=lambda kv: kv[1])[-3000:])
    no._write(_state_path(), st)


def _ledger_dir():
    from ..method import flaky
    return flaky.ledger_dir()


def events(st, root=None):
    """-> [{key, slug, kind, pr, why, at}] new since the last pass: journal lines past the stored offset, plus holds in
    state.json the journal never named (a bisect out of rounds). Pure over the files; offsets are updated in st."""
    out = []
    for home in sorted(Path(root or _ledger_dir()).glob("*")):
        if not home.is_dir():
            continue
        slug = home.name
        j = home / "journal.jsonl"
        if slug not in st["offsets"]:                          # first pass on this computer: history is not news
            st["offsets"][slug] = j.stat().st_size if j.is_file() else 0
            for pr, h in (no._read(home / "state.json", {}).get("held") or {}).items():
                st["sent"][f"{slug}:held:{pr}:{h.get('at')}"] = time.time()
            continue
        off = int(st["offsets"].get(slug) or 0)
        try:
            size = j.stat().st_size
            if size < off:
                off = 0                                        # the journal was rotated: read it again (keys dedupe)
            with open(j, "rb") as f:
                f.seek(off)
                for raw in f:
                    off += len(raw)
                    try:
                        e = json.loads(raw)
                    except ValueError:
                        continue
                    if e.get("pr") is None or e.get("kind") not in ("culprit", "sent-back", "merged"):
                        continue
                    pr = int(e["pr"])
                    why = e.get("how") or e.get("why") or ""
                    if e["kind"] == "merged":
                        for m in e.get("members") or [pr]:
                            out.append({"key": f"{slug}:merged:{m}:{e.get('at')}", "slug": slug, "kind": "merged",
                                        "pr": int(m), "why": f"landed in batch #{pr}", "at": e.get("at")})
                        continue
                    out.append({"key": f"{slug}:{e['kind']}:{pr}:{e.get('at')}", "slug": slug, "kind": e["kind"],
                                "pr": pr, "why": why or f"batch #{e.get('batch')}", "at": e.get("at")})
            st["offsets"][slug] = off
        except OSError:
            pass
        for pr, h in (no._read(home / "state.json", {}).get("held") or {}).items():
            key = f"{slug}:held:{pr}:{h.get('at')}"
            if key not in st["sent"]:
                out.append({"key": key, "slug": slug, "kind": "held", "pr": int(pr), "why": h.get("why", ""),
                            "at": h.get("at")})
    return out


def joiner(repo, run=proc.run):
    """-> gone(pr): why a conflict GitHub reports is nobody's work, or "" when it is real (or git cannot say).
    GitHub joins line by line; this computer joins the generated files and the plan rows entry by entry, and the batch is
    built here. 2026-12-24: of 22 "conflicts" 5 joined here in 0.3 s each, and one job started on a head its branch had
    left. One fetch for all the questions, no work folder, nothing is written to a branch. A head that was pushed while
    it conflicted has no check at all, because GitHub starts none: no batch may take it, so somebody still brings main in."""
    ours = Path(__file__).parents[1] / "method" / "mergedriver.py"      # the running code's rules, not the checkout's older ones
    rules = f'merge.fieldkit-generated.driver="{sys.executable}" "{ours}" merge %O %A %B %P'.replace("\\", "/")

    def git(*a):
        r = run(["git", "-C", str(repo), "-c", rules, *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip()

    fetched = []

    def gone(pr):
        if not fetched:
            fetched.append(git("fetch", "--quiet", "origin"))
        code, head = git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{pr['headRefName']}")
        if code == 0 and head != pr["headRefOid"]:
            return "its branch has moved since: the next pass reads it again"
        if pr.get("statusCheckRollup") and git("merge-tree", "--write-tree", "--name-only", "origin/main", pr["headRefOid"])[0] == 0:
            return "it joins main here: the batch takes it as it is"
        return ""
    return gone


def conflicts(prs, slug, now, sent=(), gone=lambda pr: ""):
    """G11.45: with the dispatcher off, a conflicting PR with auto-merge on waits forever unless its owner hears of it.
    `gone` is asked only about a conflict nobody was told of yet."""
    return [{"key": f"{slug}:conflict:{p['number']}:{p['headRefOid']}", "slug": slug, "kind": "conflict",
             "pr": int(p["number"]), "why": "it conflicts with main, so GitHub cannot merge it", "at": now}
            for p in prs if p.get("mergeStateStatus") == "DIRTY" and p.get("autoMergeRequest") and not p.get("isDraft")
            and f"{slug}:conflict:{p['number']}:{p['headRefOid']}" not in sent and not gone(p)]


def _slug_off(repo):
    """-> the repository's slug, or '' when it has none."""
    try:
        from ..core import sync
        return sync._slug(repo)
    except Exception:  # noqa: BLE001 - no origin: nothing to say
        return ""


def text_of(ev):
    if ev["kind"] == "conflict":
        return (f"your PR #{ev['pr']} conflicts with main. Merge origin/main into its branch (`fieldkit ship update`), "
                "then `fieldkit ship push --auto`: GitHub merges it when green.")
    if ev["kind"] == "merged":
        return f"your PR #{ev['pr']} MERGED ({ev['why']}). Mark its plan row DONE if it is not, then take the next order."
    return (f"your PR #{ev['pr']} is back with you from the dispatcher ({ev['kind']}: {str(ev['why'])[:300]}). Fix it "
            "on its branch and push: the dispatcher takes it back when its head changes (`fk train`).")


_LAST_MERGE = {}


class Ports:
    """Everything outside: owners, warmth, the net, job starts. Tests replace it."""

    def owner_of(self, pr):
        """-> (station, session_id, transcript or None) of the newest session or job that pushed or reported PR pr."""
        from ..zero import net
        best = None
        for station, rec in (net.load_stations().get("stations") or {}).items():
            prs = {int(x) for x in ((rec.get("report") or {}).get("prs") or []) if str(x).isdigit()}
            if pr in prs:
                at = float((rec.get("report") or {}).get("at") or rec.get("last") or 0)
                if not best or at > best[0]:
                    best = (at, station, rec.get("host_session") or rec.get("session") or "")
        try:
            from . import tasks
            for t in tasks.ledger().values():
                if str(t.get("pr") or "").rstrip("/").split("/")[-1] == str(pr):
                    at = float(t.get("at") or 0) if str(t.get("at") or "").replace(".", "").isdigit() else 0
                    sid = t.get("session") or ""
                    st = net.hook_station(sid) if sid else f"task:{t['id']}"
                    if not best or at >= best[0]:
                        best = (at, st, sid)
        except Exception:  # noqa: BLE001
            pass
        return (best[1], best[2]) if best else (None, None)

    def owner_gone(self, station, sid, now=None):
        """True on PROOF that nobody will read the PR's order: no owner known, its session archived, or its job not
        live. A session that is only quiet (not warm) is NOT gone: it reads the order at its next stop."""
        if not station:
            return True
        now = time.time() if now is None else now
        try:
            if str(station).startswith("task:"):
                from . import tasks
                t = tasks.ledger().get(str(station)[5:])
                return not t or not tasks.is_live(t, now, None)
            if not sid:
                return True
            from ..tokens import rotate
            return any(g and (g == sid or sid.startswith(g)) for g in rotate.archived_ids())
        except Exception:  # noqa: BLE001 - unknown is not gone: never a second worker on a guess
            return False

    def warm(self, session_id, warm_s, now):
        """True when the session's transcript was written within warm_s (its prompt cache is still warm)."""
        if not session_id:
            return False
        for p in (Path.home() / ".claude" / "projects").glob(f"*/{session_id}*.jsonl"):
            try:
                if now - p.stat().st_mtime < warm_s:
                    return True
            except OSError:
                continue
        return False

    def send(self, to, text):
        from ..zero import net
        r = net.send(f"keeper@{net.machine()}", text, to=to)
        return str(((r or {}).get("entry") or {}).get("id") or "")

    def zero(self):
        from ..zero import net
        return net.zero_of(net.load_net()) or ""

    def queue_len(self, slug):
        return len(no._read(_ledger_dir() / slug / "queue.json", {}).get("prs") or {})

    def last_merge(self, slug):
        """-> epoch s of the newest `merged` journal line of this repository's dispatcher (0 = never). Read again
        only when the journal's size or time changed (G14.47)."""
        f = _ledger_dir() / slug / "journal.jsonl"
        try:
            from .. import filesig
            sig = filesig.sig(f)                      # G18.27: content too inside one clock tick
            if sig is None:
                raise OSError(str(f))
        except OSError:
            return self._last_merge(slug)
        memo = _LAST_MERGE.get(str(f))
        if memo and memo[0] == sig:
            return memo[1]
        v = self._last_merge(slug)
        _LAST_MERGE[str(f)] = (sig, v)
        return v

    def _last_merge(self, slug):
        last = 0.0
        try:
            for raw in filecache.tail_lines(_ledger_dir() / slug / "journal.jsonl", 4000):
                if '"merged"' not in raw:
                    continue
                e = json.loads(raw)
                if e.get("kind") == "merged":
                    last = max(last, time.mktime(time.strptime(e["at"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone)
        except (OSError, ValueError, KeyError):
            pass
        return last

    def slugs(self):
        return sorted(p.name for p in _ledger_dir().glob("*") if p.is_dir())


def register_event_wake(session_id, key, now=None):
    """The wake of one system event for one session, for the fan-out guard (fanout_event_ok)."""
    if not session_id:
        return
    with no._locked("eventwakes"):
        p = no.home() / "eventwakes.json"
        d = no._read(p, {})
        now = time.time() if now is None else now
        d = {k: v for k, v in d.items() if now - float(v.get("at") or 0) < 3600}
        d[f"{session_id}|{key}"] = {"session": session_id, "at": now, "used": 0}
        no._write(p, d)


def fanout_event_ok(target, now=None, pol=None):
    """The fan-out guard's one narrow exemption: Zero relaying a wake this module registered for `target` (a system
    event, deduplicated by key) passes and is consumed; at most event_wakes_per_15min of them per 15 min. A message a
    model chose to send is never one of these."""
    try:
        cap = int(((pol or no.load()).get("prwake") or {}).get("event_wakes_per_15min", 6))
        now = time.time() if now is None else now
        with no._locked("eventwakes"):
            p = no.home() / "eventwakes.json"
            d = no._read(p, {})
            spent = sum(1 for v in d.values() if v.get("used") and now - float(v["used"]) < 900)
            if spent >= cap:
                return False
            for k, v in sorted(d.items(), key=lambda kv: kv[1].get("at", 0)):
                sid = str(v.get("session") or "")
                if v.get("used") or not sid or not target or not (sid.startswith(target) or target.startswith(sid)):
                    continue
                if now - float(v.get("at") or 0) > 3600:
                    continue
                v["used"] = now
                no._write(p, d)
                no.log("event-wake-relayed", session=sid, key=k.split("|", 1)[1])
                return True
    except Exception:  # noqa: BLE001 - unreadable: no exemption (the guard decides as always)
        return False
    return False


def rule_pr_events(p, cfg, st_keeper, ctx, ports=None, pol=None):
    """Keeper rule: each new dispatcher event to its PR's owner, once (see the module text)."""
    from . import keeper
    ports = ports or Ports()
    pol = pol or (no.load().get("prwake") or {})
    if ctx.get("prs"):
        no.save_open_prs(ctx["prs"], ctx["now"])            # the hook's open-PR list: no GitHub call of its own
    st = load_state()
    kinds = set(pol.get("kinds") or [])
    out = []
    slug = _slug_off(p.repo) if getattr(p, "repo", None) else ""
    for ev in events(st) + (conflicts(ctx.get("prs") or [], slug, ctx["now"], st["sent"], joiner(p.repo)) if slug else []):
        if ev["kind"] not in kinds or ev["key"] in st["sent"]:
            continue
        st["sent"][ev["key"]] = ctx["now"]
        station, sid = ports.owner_of(ev["pr"])
        text = text_of(ev)
        if station:
            no.add_order(station, ev["key"], text, ctx["now"])   # on disk: the owner's next stop, or its successor's
        if station and sid and ports.warm(sid, float(pol.get("warm_min", 5)) * 60, ctx["now"]):
            if not ctx["dry"]:
                try:
                    register_event_wake(sid, ev["key"], ctx["now"])
                    ports.send(station, text)
                    out.append(keeper._act("pr_events", ev["key"], f"PR #{ev['pr']} {ev['kind']}: told its warm owner {station}"))
                except Exception as e:  # noqa: BLE001
                    out.append(keeper._act("pr_events", ev["key"], f"PR #{ev['pr']}: note NOT sent ({e})"[:200], False))
            continue
        gone = getattr(ports, "owner_gone", None)
        if station and gone is not None and not gone(station, sid):     # a quiet owner reads its order: one worker, not two
            out.append(keeper._act("pr_events", ev["key"], f"PR #{ev['pr']} {ev['kind']}: on disk for {station}, no fix job "
                                   "(its owner is not gone)"))
        elif ev["kind"] in set(pol.get("fix_job_kinds") or []):
            bp = keeper._brief_dir() / f"prwake-{no._safe(ev['key'])}.md"
            if ev["kind"] == "conflict":
                ev = dict(ev, why=text_of(ev))
            bp.write_text(f"# Fix PR #{ev['pr']}, sent back ({ev['kind']})\n\n{ev['why']}\n\n"
                          f"The PR's owner ({station or 'unknown'}) is not running. Check out the PR's branch, fix the "
                          "cause, push (`fieldkit ship push --auto`): the dispatcher takes it back when the head "
                          f"changes. Read why: `fk gh pr {ev['pr']}`.\nPLAN ITEM: {pol.get('plan', 'G11.42')}\n",
                          encoding="utf-8")
            out.append(keeper._start(p, "pr_events", ev["key"], bp, f"PR #{ev['pr']} {ev['kind']}, no warm owner: fix job",
                                     ctx, model=pol.get("fix_model", "sonnet")))
            if ev["key"] in ctx["retry"]:
                st["sent"].pop(ev["key"], None)                # no free slot: the next pass tries again
        elif station:
            out.append(keeper._act("pr_events", ev["key"], f"PR #{ev['pr']} {ev['kind']}: on disk for {station}"))
    save_state(st)
    return out


def heartbeat_messages(lines, limit=1500):
    """-> the heartbeat notes: every line, in as many notes as the limit needs (a line past a cut was marked sent and lost)."""
    head, out, cur = "HEARTBEAT (keeper, G11.42): ", [], ""
    for ln in lines:
        if cur and len(head + cur) + 3 + len(ln) > limit:
            out.append(head + cur)
            cur = ""
        cur = f"{cur} | {ln}" if cur else ln
    return out + [head + cur]


def rule_zero_heartbeat(p, cfg, st_keeper, ctx, ports=None, pol=None):
    """Keeper rule: one note to Zero for a merge stall or for jobs that finished (see the module text)."""
    from . import keeper
    ports = ports or Ports()
    pol = pol or (no.load().get("heartbeat") or {})
    if "_seeded" not in load_state()["done_jobs"]:
        seed_done_jobs(ctx["led"], ctx["now"])
    st = load_state()
    lines, keys = [], []
    stall_s = float(pol.get("stall_min", 45)) * 60
    for slug in ports.slugs():
        n = ports.queue_len(slug)
        last = ports.last_merge(slug)
        if not n or not last or ctx["now"] - last < stall_s:
            continue
        key = f"stall:{slug}:{int(last)}"
        if key in st["stalls"]:
            continue
        st["stalls"][key] = ctx["now"]
        keys.append(key)
        lines.append(f"STALL {slug.replace('__', '/')}: no merge for {int((ctx['now'] - last) / 60)} min with {n} PR(s) "
                     "queued (`fk train`)")
    if pol.get("job_done", True):
        for t in ctx["led"].values():
            if t.get("status") != "done" or t.get("id", "_seeded") in st["done_jobs"]:
                continue
            st["done_jobs"][t["id"]] = ctx["now"]
            keys.append(f"done:{t['id']}")
            lines.append(f"DONE {t['id']}" + (f" PR {t['pr']}" if t.get("pr") else "") + f": {str(t.get('note') or '')[:120]}")
    out = []
    if lines and not ctx["dry"]:
        zero = ports.zero()
        msgs = heartbeat_messages(lines)
        msg = msgs[0]
        try:
            if not zero:
                raise RuntimeError("no Zero on the net")
            for m in msgs:                                 # every line goes out: a cut line would never be sent again
                ports.send(zero, m)
            out.append(keeper._act("zero_heartbeat", keys[0], f"woke Zero: {msg[28:200]}"))
        except Exception as e:  # noqa: BLE001 - the keys stay sent: a heartbeat is never a flood
            out.append(keeper._act("zero_heartbeat", keys[0], f"note to Zero NOT sent ({e})"[:200], False))
    save_state(st)
    return out


def seed_done_jobs(led, now=None):
    """First run on a computer: every job already done is history, not a heartbeat (no flood on install)."""
    st = load_state()
    if st["done_jobs"]:
        return 0
    now = time.time() if now is None else now
    for t in led.values():
        if t.get("status") == "done":
            st["done_jobs"][t["id"]] = now
    st["done_jobs"].setdefault("_seeded", now)
    save_state(st)
    return len(st["done_jobs"]) - 1
