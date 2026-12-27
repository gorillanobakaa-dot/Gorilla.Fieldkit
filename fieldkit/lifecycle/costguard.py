"""fieldkit costguard: never pay for a cold wake (plan G11.40, owner 2026-12-11).

    fk wake-cost SESSION              what waking it would cost, and whether the guard allows it
    fk retire-session SESSION [--branch B] [--pr N] [--left TEXT]    write its handover and mark it RETIRED (never woken)
    fk cap [DAILY MONTHLY]            show the spend per provider; set an optional cap (a person; 0 0 = off)
    fieldkit costguard guard SESSION --task TEXT     refuse a costly wake and start a fresh small job instead
    fieldkit costguard sweep          name every session quiet longer than the prompt cache lives, and what waking it costs

Why: waking an idle session re-reads its whole context at full price. 60 sessions x 200k tokens = 12 million tokens for
one cold round. Data: fieldkit/lifecycle/costguard.yaml. State: ~/.fieldkit/costguard/. Exit 0 allowed, 3 refused or
parked.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from ..core import filecache, heldfile
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).resolve().parent
USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "cached_tokens")


def policy():
    pol = load_yaml((HERE / "costguard.yaml").read_text(encoding="utf-8"))["costguard"]
    local = _read(HERE.parent.parent / "fieldkit.local.json", {}).get("costguard") or {}
    for k, v in list(local.items()) + list(_read(home() / "caps.json", {}).items()):
        if isinstance(v, dict) and isinstance(pol.get(k), dict):
            pol[k] = {**pol[k], **v}
        else:
            pol[k] = v
    return pol


def home():
    return Path(os.environ.get("FIELDKIT_COSTGUARD_HOME") or Path.home() / ".fieldkit" / "costguard")


def _read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def log(kind, now=None, **kw):
    p = home() / "ledger.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time() if now is None else now, "kind": kind, **kw}) + "\n")


def rows(kind=None):
    """Ledger rows one at a time (never the whole log in memory); only `kind` when given."""
    try:
        for x in filecache.iter_lines(home() / "ledger.jsonl"):
            try:
                r = json.loads(x)
            except ValueError:
                continue
            if kind is None or (isinstance(r, dict) and r.get("kind") == kind):
                yield r
    except OSError:
        return

def ledger():
    """Every row as a list: small ledgers and tests only; the callers in this file use rows()."""
    return list(rows())

# -- 1. what a wake costs ----------------------------------------------------------------------------------------------
def key(session):
    """One name for a session however it is written: claude:7fa765b3@HOST, local_<uuid>, or the transcript id."""
    s = str(session or "").strip()
    if ":" in s:
        s = s.split(":", 1)[1]
    s = s.split("@", 1)[0]
    if s.startswith("local_"):
        try:
            from . import desktop
            for rec in desktop.sessions():
                if rec.get("id") == s and rec.get("cli"):
                    return rec["cli"][:8]
        except Exception:  # noqa: BLE001 - no desktop store: the id stays as it is
            pass
        return s
    return s[:8]


def _roots():
    h = Path.home()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or h / ".claude") / "projects"
    codex = Path(os.environ.get("CODEX_HOME") or h / ".codex") / "sessions"
    return [(claude, "*/{k}*.jsonl"), (h / ".fieldkit" / "usage", "*/{k}*.jsonl"), (codex, "**/rollout-*{k}*.jsonl")]


def transcript(session, roots=None):
    k = key(session)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,}", k):
        return None
    for root, pat in roots or _roots():
        if root.is_dir():
            hits = sorted(root.glob(pat.format(k=k)), key=lambda p: p.stat().st_mtime)
            if hits:
                return hits[-1]
    return None


def transcripts(sessions, roots=None):
    """-> {session: its newest transcript}: transcript() for many sessions with ONE listing of each folder. One pass
    walked 1519 project folders again for every one of 2500 sessions: 141 s (2026-12-22)."""
    from bisect import bisect_left
    out, todo = {}, {s: key(s) for s in sessions if re.fullmatch(r"[A-Za-z0-9_-]{6,}", key(s))}
    for root, pat in roots or _roots():
        if not todo:
            break
        if not root.is_dir():
            continue
        folder, name = pat.rsplit("/", 1)
        files = sorted((f.name, str(f)) for f in root.glob(f"{folder}/*.jsonl"))
        starts = name.startswith("{k}")                  # the id opens the name, else it stands somewhere inside
        for s, k in list(todo.items()):
            if starts:
                i, hits = bisect_left(files, (k, "")), []
                while i < len(files) and files[i][0].startswith(k):
                    hits.append(files[i][1])
                    i += 1
            else:
                head = name.split("*", 1)[0]
                hits = [f for n, f in files if n.startswith(head) and k in n[len(head):]]
            if hits:
                out[s] = max((Path(h) for h in hits), key=lambda f: f.stat().st_mtime)
                del todo[s]
    return out


def measure(session, now=None, path=None, pol=None):
    """-> {tokens, model, idle_s, path} from the session's own transcript, or None when this computer has none."""
    pol = pol or policy()
    w = pol["wake"]
    p = Path(path) if path else transcript(session)
    if p is None or not p.is_file():
        return None
    st = p.stat()
    with open(p, "rb") as f:
        f.seek(max(0, st.st_size - int(w["tail_bytes"])))
        tail = f.read().decode("utf-8", "replace")
    tokens, model = None, ""
    for line in reversed(tail.splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        m = d.get("message") if isinstance(d.get("message"), dict) else d
        u = m.get("usage") if isinstance(m.get("usage"), dict) else m
        model = model or str(m.get("model") or "")
        if tokens is None and any(isinstance(u.get(k), int) for k in USAGE_KEYS):
            tokens = sum(u.get(k) or 0 for k in USAGE_KEYS)
        if tokens is not None and model:
            break
    if tokens is None:
        tokens = st.st_size // max(1, int(w["bytes_per_token"]))
    now = time.time() if now is None else now
    return {"tokens": int(tokens), "model": model, "idle_s": max(0.0, now - st.st_mtime), "path": str(p)}


def price(tokens, model, pol=None):
    """Dollars to write `tokens` into a cold cache."""
    pol = pol or policy()
    per = float(pol["fallback_price_per_mtok"])
    try:
        from ..tokens import session_cost as sc
        table = sc.prices()
        name = sc.canonical_model(model, table)
        for prov in table["providers"].values():
            if prov["models"].get(name):
                e = prov["models"][name][-1]
                per = float(e.get("cache_write_1h") or e["input"])
                break
    except Exception:  # noqa: BLE001 - no price table: the fallback price, never zero
        pass
    return tokens * per / 1e6


def verdict(m, retired=False, pol=None):
    """-> (allow, why). m is measure()'s answer."""
    pol = pol or policy()
    w = pol["wake"]
    if m is not None and m["idle_s"] <= float(w["live_s"]):
        return True, "working now: a note is not a wake"
    if retired:
        return False, "RETIRED: its handover is on disk, follow-up work goes to a fresh job"
    if m is None:
        return True, "no transcript on this computer: not measured here"
    cold = m["idle_s"] > float(w["cache_ttl_s"])
    # a warm session re-reads its history from the prompt cache, so it may be larger (owner, 2026-12-13)
    limit = int(w["max_tokens"]) if cold else int(w.get("warm_max_tokens", w["max_tokens"]))
    if m["tokens"] > limit:
        return False, f"{m['tokens'] // 1000}k tokens to re-read {'cold' if cold else 'warm'} (limit {limit // 1000}k)"
    if cold and any(x in m["model"].lower() for x in w["expensive"]):
        return False, f"cold {m['model']} session (idle {int(m['idle_s'] // 60)} min)"
    return True, f"{'cold but small' if cold else 'warm'}: {m['tokens'] // 1000}k tokens"


# -- 2. retire ---------------------------------------------------------------------------------------------------------
def retired(session):
    return _read(home() / "retired.json", {}).get(key(session))


def retire(session, branch="", pr="", left="", why="idle", cwd="", now=None):
    """Write the handover to disk and mark the session RETIRED. -> the record. A person's run is journaled (undo
    un-retires it); the hooks' quiet runs are not. Retiring only writes files: no process is stopped."""
    k = key(session)
    if not k or not sys.stdin.isatty():
        return _retire(session, branch, pr, left, why, cwd, now)
    from ..method import undo
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", k)
    with undo.record("setting", [home() / "retired.json", home() / "handover" / f"{safe}.md"],
                     what=f"of the session {k} (retired)"):
        return _retire(session, branch, pr, left, why, cwd, now)


def _retire(session, branch="", pr="", left="", why="idle", cwd="", now=None):
    now = time.time() if now is None else now
    k = key(session)
    if not k:
        raise ValueError("no session named")
    note = home() / "handover" / f"{re.sub(r'[^A-Za-z0-9._-]+', '_', k)}.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(f"# Handover of {session}\n\n- retired: {why}\n- folder: {cwd or 'unknown'}\n"
                    f"- branch: {branch or 'unknown'}\n- PR: {pr or 'none known'}\n\n## What is left\n\n"
                    f"{left or 'Nothing recorded. Check the branch and the PR before doing anything.'}\n", encoding="utf-8")
    all_ = _read(home() / "retired.json", {})
    rec = {"session": str(session), "at": now, "why": why, "handover": str(note), "branch": branch, "pr": str(pr),
           "cwd": cwd}
    all_[k] = rec
    _write(home() / "retired.json", all_)
    log("retired", now, session=str(session), why=why)
    return rec


def retire_current(prs, now=None, env=None):
    """This session's PR is queued for the dispatcher: write its handover; it is never woken again."""
    env = os.environ if env is None else env
    sid = env.get("CLAUDE_CODE_SESSION_ID") or env.get("FIELDKIT_STATION") or ""
    if not sid or is_zero(sid):
        return None
    nums = ", ".join(f"#{n}" for n in prs)
    return retire(sid, branch=git_facts(os.getcwd()), pr=nums, cwd=os.getcwd(), now=now, why=f"PR {nums} queued",
                  left="The dispatcher merges it. A failure of the PR's own goes to a fresh job.")


def safe_to_archive(session):
    """A retired session may be archived with no sitrep in chat when its handover is on disk and nothing is lost:
    its folder is gone, or clean with every commit on a remote."""
    rec = retired(session)
    if not rec or not Path(rec["handover"]).is_file() or not rec.get("cwd"):
        return False
    if not Path(rec["cwd"]).is_dir():
        return True
    from ..core import proc
    for args in (["status", "--porcelain"], ["log", "--oneline", "HEAD", "--not", "--remotes"]):
        r = proc.run(["git", "-C", rec["cwd"], *args], capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or r.stdout.strip():
            return False
    return True


def git_facts(cwd):
    from ..core import proc
    try:
        r = proc.run(["git", "-C", str(cwd), "branch", "--show-current"], capture_output=True, text=True, timeout=20)
        return r.stdout.strip()
    except Exception:  # noqa: BLE001 - a folder that is gone has no branch
        return ""


def is_zero(session):
    try:
        from ..zero import net
        z = net.zero_of(net.load_net())
        return bool(z) and key(z) == key(session)
    except Exception:  # noqa: BLE001
        return False


def is_seat(session):
    """Keeper item 5: Zero, the 2IC (deputy) seat, or a seat named in rules/permanent_zero.json is never retired:
    an idle deputy gets work, it does not lose its seat."""
    if is_zero(session):
        return True
    try:
        from ..core.rulesroot import rules_root
        from ..zero import net
        two = ((net.load_net() or {}).get("2ic") or {}).get("station") or ""
        if two and key(two) == key(session):
            return True
        pz = json.loads((Path(rules_root()) / "rules" / "permanent_zero.json").read_text(encoding="utf-8"))
        ids = [str(x) for x in (pz.get("transcripts") or [])] + [str((pz.get("windows_zero") or {}).get("transcript") or "")]
        sid = str(session).split(":", 1)[-1].split("@", 1)[0]
        return any(i and (i.startswith(sid) or sid.startswith(i[:8])) for i in ids) and len(sid) >= 8
    except Exception:  # noqa: BLE001 - unreadable seat list: only the plain Zero check applies
        return False


def _ledger_state(now):
    """One pass over the ledger: hashes started, fresh jobs started today, pending briefs, the last waiting count, last failed start per brief."""
    done, today, pend, last_wait, fails = set(), 0, [], None, {}
    for r in rows():
        if r["kind"] == "waiting":
            last_wait = r.get("count")
        elif r["kind"] == "start_failed":
            fails[r.get("hash")] = r["ts"]
        elif r["kind"] == "fresh":
            done.add(r.get("hash"))
            if now - r["ts"] < 86400 and r.get("started"):
                today += 1
        elif r["kind"] == "pending":
            pend.append({k: r.get(k) for k in ("hash", "brief", "cwd", "session")})
    return done, today, pend, last_wait, fails


def _note_failed(now, h, err, fails):
    """The first failed start of a brief is written, then one line a day: never silence, never a line at every sweep."""
    if now - fails.get(h, 0) >= 86400:
        log("start_failed", now, hash=h, error=f"{type(err).__name__}: {err}"[:300])


def start_pending(now=None, pol=None, start=None):
    """G14.47: a note whose fresh job could not start (daily limit, refused start) is never lost: the brief with the
    handover waits, and each sweep starts it when a place is free. -> the hashes started."""
    pol = pol or policy()
    now = time.time() if now is None else now
    done, today, pend, last_wait, fails = _ledger_state(now)
    out = []
    live = [r for r in pend if r.get("hash") not in done and Path(r.get("brief") or "").is_file()]
    if live and today >= int(pol["fresh"]["max_per_day"]) and last_wait != len(live):
        log("waiting", now, count=len(live), oldest=live[0].get("hash"), why="daily limit of fresh jobs reached")  # G19.264 W96
    for r in pend:
        h = r.get("hash")
        if h in done or not Path(r.get("brief") or "").is_file():
            continue
        if today >= int(pol["fresh"]["max_per_day"]):
            break
        try:
            (start or _start_job)(Path(r["brief"]), pol, r.get("cwd") or "")
        except Exception as e:  # noqa: BLE001 - it stays pending for the next sweep, and the reason is written (W78)
            _note_failed(now, h, e, fails)
            continue
        log("fresh", now, session=r.get("session", ""), hash=h, started=True)
        done.add(h)
        today += 1
        out.append(h)
    return out


def sweep(now=None, stations=None, pol=None, start=None):
    """Name every station of this computer quiet longer than the cache lives and what waking it would cost. Quiet is not
    finished: a person or its own work retires a session (`fk retire-session`), never the clock (G19.102)."""
    pol = pol or policy()
    if stations is None:
        from ..zero import net
        stations = {s: r for s, r in net.load_stations().get("stations", {}).items()
                    if net.machine_of(s) in (None, "", net.machine())}
    out, gone = [], _read(home() / "retired.json", {})
    alive = {s: r for s, r in stations.items() if key(s) not in gone}
    paths = transcripts(alive)
    for sid in alive:
        if sid not in paths or retired(sid) or is_seat(sid):         # no transcript on this computer: nothing to measure
            continue
        m = measure(sid, now, path=paths[sid], pol=pol)
        if m and m["idle_s"] > float(pol["wake"]["cache_ttl_s"]):
            out.append({"session": sid, "quiet_min": int(m["idle_s"] // 60), "tokens": m["tokens"],
                        "usd": round(price(m["tokens"], m["model"]), 3)})
    start_pending(now, pol, start)
    return out


# -- the guard ---------------------------------------------------------------------------------------------------------
def _start_job(brief, pol, cwd=""):
    from . import tasks
    f = pol["fresh"]
    return tasks.start(str(brief), model=f["model"], wall=int(f["wall_min"]), cwd=cwd or None)


def fresh_job(session, task, why, now=None, pol=None, start=None):
    """A fresh small job whose brief is the handover plus the task. The same task starts one job, ever."""
    pol = pol or policy()
    now = time.time() if now is None else now
    h = hashlib.sha256(f"{key(session)}\n{task}".encode()).hexdigest()[:16]
    again, today = False, 0                                  # one pass over the fresh rows, none kept
    for r in rows("fresh"):
        again = again or r.get("hash") == h
        today += 1 if now - r["ts"] < 86400 and r.get("started") else 0
    if again:
        return {"started": False, "detail": "a fresh job for this task was already started"}
    rec = retired(session)
    note = ""
    if rec:
        try:
            note = Path(rec["handover"]).read_text(encoding="utf-8")
        except OSError:
            pass
    brief = home() / "briefs" / f"{h}.md"
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text(f"# Follow-up of {key(session)} (fresh job: {why})\n\n## Task\n\n{task}\n\n## Handover\n\n"
                     f"{note or 'No handover on disk; start from the task and the repository.'}\n"
                     f"PLAN ITEM: {pol['fresh']['plan']}\n", encoding="utf-8")
    if today >= int(pol["fresh"]["max_per_day"]):
        log("pending", now, session=str(session), hash=h, brief=str(brief), cwd=(rec or {}).get("cwd") or "")
        return {"started": False, "brief": str(brief), "detail": "daily limit of fresh jobs reached: the brief waits"}
    try:
        job = (start or _start_job)(brief, pol, (rec or {}).get("cwd") or "")
    except Exception as e:  # noqa: BLE001 - a refused start is named, the brief stays on disk
        log("pending", now, session=str(session), hash=h, brief=str(brief), cwd=(rec or {}).get("cwd") or "")
        return {"started": False, "brief": str(brief), "detail": str(e)[:200]}
    log("fresh", now, session=str(session), hash=h, started=True)
    return {"started": True, "brief": str(brief), "job": (job or {}).get("id", "")}


def _norm(p):
    return os.path.normcase(os.path.normpath(str(p))) if p else ""


def live_holder(session, stations=None):
    """-> the live station that holds this session's work, or "" when none does (I-75, 2026-12-12: a refused wake of a
    busy session started a headless Follow-up job that worked the same branch in parallel, two writers).
    A session that is not retired is alive and holds its own branch (retiring is the only way a session ends here;
    idle is not dead). A retired one holds nothing, unless another live station works in the same folder."""
    if not retired(session):
        return str(session)
    cwd = _norm(retired(session).get("cwd"))
    if not cwd:
        return ""
    if stations is None:
        try:
            from ..zero import net
            stations = net.load_stations().get("stations", {})
        except Exception:  # noqa: BLE001 - no registry: nothing proves a holder
            stations = {}
    for sid, rec in stations.items():
        if key(sid) != key(session) and not retired(sid) and _norm(rec.get("cwd")) == cwd:
            return str(sid)
    return ""


def guard(session, task="", now=None, pol=None, start=None, path=None, stations=None):
    """The one question before any wake. Refused with a task: a fresh small job takes it, unless a live session holds
    the work: then the note stays queued for it and nothing starts (I-75). -> dict(allow, why, queued|fresh, ...)."""
    pol = pol or policy()
    if is_zero(session):
        return {"allow": True, "why": "Zero: it compacts instead of retiring"}
    m = measure(session, now, path, pol)
    ok, why = verdict(m, bool(retired(session)), pol)
    out = {"allow": ok, "why": why, "tokens": (m or {}).get("tokens", 0)}
    out["usd"] = round(price(out["tokens"], (m or {}).get("model", ""), pol), 3)
    if ok:
        return out
    if task:
        busy = live_holder(session, stations)
        if busy:                            # I-75: never a second worker on a branch a live session holds
            out["queued"] = busy
            log("queued", now, session=str(session), holder=busy, why=why)
        else:
            out["fresh"] = fresh_job(session, task, why, now, pol, start)
    f = pol["fresh"]
    out["saved_usd"] = round(max(0.0, out["usd"] - price(int(f["tokens"]), f["price_as"], pol)), 3)
    log("refused", now, session=str(session), why=why, tokens=out["tokens"], saved_usd=out["saved_usd"])
    return out


def send_refusal(call, start=None):
    """PreToolUse on SendMessage / send_message: -> the refusal text, or None. A broken guard never blocks a message."""
    name = str(call.get("tool_name") or "")
    if not (name == "SendMessage" or name.endswith("send_message")):
        return None
    ti = call.get("tool_input") or {}
    to = str(ti.get("to") or ti.get("session_id") or ti.get("sessionId") or "")
    if not to.startswith(("local_", "claude:")):
        return None
    try:
        g = guard(to, str(ti.get("message") or ti.get("prompt") or ""), start=start)
    except Exception:  # noqa: BLE001
        return None
    if g["allow"]:
        return None
    f = g.get("fresh") or {}
    if g.get("queued"):
        did = (f"{g['queued']} is busy and holds its branch, so no second worker starts; queue the note for its next "
               f"step with: fieldkit zero send --to {g['queued']} TEXT")
    elif f.get("started"):
        did = f"a fresh job took the message ({f.get('job') or 'started'})"
    else:
        did = f"the message is saved for a fresh job ({f.get('detail', 'no text')}): {f.get('brief', '')}"
    return (f"COST GUARD: not waking {to}: {g['why']}; it would cost about ${g['usd']:.2f}. Do not send again: {did}. "
            "NEXT: continue your own work.")


# -- 5. the money brake ------------------------------------------------------------------------------------------------
def _day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


#: version of the rule that made a cached entry; 2 = an unpriced call counts at its upper bound (G17.74)
SPEND_RULE = 2

def read_spend(now=None, adapters=None):
    """-> {provider: {day: usd}} for this month and the last week. Only changed transcripts are read again."""
    from ..tokens import session_cost as sc
    now = time.time() if now is None else now
    since = min(datetime.fromtimestamp(now, timezone.utc).replace(day=1, hour=0, minute=0, second=0).timestamp(),
                now - 8 * 86400)
    cache = _read(home() / "spend-files.json", {})
    out, keep, prices = {}, {}, sc.prices()
    if adapters is None:
        adapters = [sc.ClaudeCode(), sc.Codex(), sc.Generic(), sc.Antigravity()]
    for a in adapters:
        for p in a.sessions():
            try:
                files = a.files(p) if hasattr(a, "files") else [p]
                stamp = [[str(f), f.stat().st_size, int(f.stat().st_mtime), f.stat().st_mtime_ns] for f in files]   # G18.27: whole seconds hid a rewrite
            except OSError:
                continue
            if max(s[2] for s in stamp) < since:
                continue
            hit = cache.get(str(p))
            if not hit or hit["stamp"] != stamp or hit.get("rule") != SPEND_RULE:
                days = {}
                try:
                    for c in a.read(p, {}):
                        sc.price_call(c, prices)
                        d = (c.get("ts") or "")[:10] or _day(stamp[0][2])
                        slot = days.setdefault(c.get("provider") or a.name, {})
                        slot[d] = slot.get(d, 0.0) + c.get("usd_at_most", c.get("usd", 0.0))
                except Exception:  # noqa: BLE001 - one unreadable session never blinds the brake to the rest
                    continue
                hit = {"stamp": stamp, "days": days, "rule": SPEND_RULE}
            keep[str(p)] = hit
            for prov, days in hit["days"].items():
                for d, v in days.items():
                    out.setdefault(prov, {})
                    out[prov][d] = out[prov].get(d, 0.0) + v
    _write(home() / "spend-files.json", keep)
    return out


def capped(pol):
    """A cap is optional and off by default (owner, 2026-12-11): 0 = none. None on a flat subscription."""
    if str(pol.get("billing", "api")).lower() == "subscription":
        return False
    return any(float(pol["caps"][k]) > 0 for k in ("daily_usd", "monthly_usd"))


def over(spend, now=None, pol=None):
    """-> the reasons the brake trips, one line each; empty = no cap set, or under every cap."""
    pol = pol or policy()
    if not capped(pol):
        return []
    c = pol["caps"]
    now = time.time() if now is None else now
    today = _day(now)
    week = {_day(now - i * 86400) for i in range(1, 8)}
    out = []
    for prov, days in sorted(spend.items()):
        d, m = days.get(today, 0.0), sum(v for k, v in days.items() if k[:7] == today[:7])
        if d >= float(c["daily_usd"]) > 0:
            out.append(f"{prov}: ${d:.2f} today, the daily cap is ${float(c['daily_usd']):.2f}")
        if float(c["monthly_usd"]) > 0 and m >= float(c["monthly_usd"]):
            out.append(f"{prov}: ${m:.2f} this month, the monthly cap is ${float(c['monthly_usd']):.2f}")
        past = [v for k, v in days.items() if k in week and v > 0]
        if len(past) >= int(c["velocity_min_days"]) and d >= float(c["velocity_min_usd"]):
            avg = sum(past) / len(past)
            if d > float(c["velocity_factor"]) * avg:
                out.append(f"{prov}: ${d:.2f} today, over {c['velocity_factor']}x the ${avg:.2f} average day (velocity); new jobs start again tomorrow, and only the owner changes the factor")
    return out


def brake(now=None, pol=None, spend=None):
    """-> the reasons no new model job may start, [] when no cap is set or money allows."""
    pol = pol or policy()
    if not capped(pol):
        return []
    now = time.time() if now is None else now
    if spend is None:
        cached = _read(home() / "spend.json", {})
        if now - cached.get("at", 0) < float(pol["caps"]["cache_s"]):
            spend = cached["spend"]
        else:
            spend = read_spend(now)
            _write(home() / "spend.json", {"at": now, "spend": spend})
    return over(spend, now, pol)


def require_money(now=None):
    """The door of every model job: raises ValueError when the brake is on."""
    reasons = brake(now)
    if reasons:
        raise ValueError("MONEY BRAKE: " + "; ".join(reasons) + ". You set this cap; fk cap shows it, fk cap 0 0 removes it.")


def set_caps(daily, monthly, tty):
    """Only a person at a real terminal changes a cap: an agent that raises its own cap has no cap."""
    if not tty:
        raise PermissionError("only the owner sets the cap, at a real terminal: fk cap DAILY MONTHLY")
    if (daily, monthly) != (0, 0) and (daily <= 0 or monthly < daily):
        raise ValueError("the daily cap is above 0 and the monthly cap is at least the daily one; 0 0 = no cap")
    from ..method import undo
    with undo.record("setting", [home() / "caps.json"], what="of the spending cap"):
        _write(home() / "caps.json", {"caps": {"daily_usd": daily, "monthly_usd": monthly}})


def main(argv=None, prog="fieldkit costguard"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("estimate", "guard", "retire"):
        p = sub.add_parser(name,
            help={"estimate": "estimate what a session will cost", "guard": "say whether a session may take a task", "retire": "retire a session and record what is left"}[name])
        p.add_argument("session")
        if name == "guard":
            p.add_argument("--task", default="")
        if name == "retire":
            p.add_argument("--branch", default="")
            p.add_argument("--pr", default="")
            p.add_argument("--left", default="")
    sub.add_parser("sweep", help="retire sessions whose prompt cache expired")
    c = sub.add_parser("cap", help="show spend and set an optional cap")
    c.add_argument("daily", nargs="?", type=float)
    c.add_argument("monthly", nargs="?", type=float)
    for p in sub.choices.values():
        p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    code, nxt = 0, "nothing to do"
    if a.cmd == "estimate":
        m = measure(a.session)
        ok, why = (True, "Zero") if is_zero(a.session) else verdict(m, bool(retired(a.session)))
        out = {"allow": ok, "why": why, "tokens": (m or {}).get("tokens", 0),
               "usd": round(price((m or {}).get("tokens", 0), (m or {}).get("model", "")), 3)}
        code, nxt = 0 if ok else 3, "wake it" if ok else f"fieldkit costguard guard {a.session} --task TEXT"
    elif a.cmd == "guard":
        out = guard(a.session, a.task)
        code, nxt = 0 if out["allow"] else 3, "send the note" if out["allow"] else "do not wake it"
    elif a.cmd == "retire":
        out = retire(a.session, a.branch or git_facts("."), a.pr, a.left, why="asked", cwd=os.getcwd())
        nxt = "nothing wakes it again"
    elif a.cmd == "sweep":
        out = {"quiet": sweep()}
        nxt = "fk retire-session SESSION, for one you are done with"
    elif a.daily is not None:
        try:
            set_caps(a.daily, a.monthly if a.monthly is not None else a.daily * 10, sys.stdin.isatty())
        except (PermissionError, ValueError) as e:
            print(f"REFUSED: {e}")
            return 3
        out, nxt = {"caps": policy()["caps"]}, "the new cap is on" if capped(policy()) else "no cap is set"
        (home() / "spend.json").unlink(missing_ok=True)
    else:
        spend = read_spend()
        today = _day(time.time())
        out = {"caps": {k: policy()["caps"][k] for k in ("daily_usd", "monthly_usd")},
               "spend": {p: {"today": round(d.get(today, 0), 2),
                             "month": round(sum(v for k, v in d.items() if k[:7] == today[:7]), 2)}
                         for p, d in spend.items()},
               "over": over(spend),
               "saved_usd": round(sum(r.get("saved_usd", 0) for r in rows("refused")), 2)}
        code, nxt = 3 if out["over"] else 0, "fk cap DAILY MONTHLY (at a terminal)" if out["over"] else "nothing to do"
    if a.json:
        print(json.dumps(out))
    else:
        for k, v in out.items():
            print(f"{k}: {v}")
        print(f"NEXT: {nxt}")
    return code


if __name__ == "__main__":
    sys.exit(main())
