"""No device or session starts an expensive model without a deterministic yes (HARNESS-PLAN I5 follow-up).

    check_model(model, role, origin)   -> {ok, model, tier, verdict, why}; every refusal and every allowed expensive
                                          start is appended to the ledger (model-spend.jsonl)
    guard_launch(argv, env, role, origin)  -> (argv, env) with --model and ANTHROPIC_MODEL set to the checked model;
                                          a headless launch naming no model gets the cheap default; raises Refused
    session_line(model)                -> the advisory line for an interactive session on a premium model, or ""
    report(...)                        -> counts per device and day (fieldkit models report)

The rules are data (models.yaml). The listener checks a remote request against ITS OWN data and mandate; the sender's
word about the model's tier is never read. cheap: any role. review (Opus): the reviewer role only. premium and
unknown: refused unless a mandate in force names the model in `models_allowed`.
"""
import copy
import json
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import yaml

from fieldkit import proc as fkproc

from . import modelnames
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("models.yaml")
TIERS = ("cheap", "review", "premium")
SANE = re.compile(r"[\w.\-\[\]:/]{1,80}")


class Refused(ValueError):
    """The model may not be started here; the message says why and what allows it."""


_LOADED = {}          # path -> (size, mtime_ns, parsed): the YAML is parsed once, not once per job in a round


def _parsed(p):
    try:
        p.stat()
        from .. import filesig
        key = filesig.sig(p)                          # G18.27: content too inside one clock tick
        hit = _LOADED.get(str(p))
        if hit and hit[0] == key:
            return copy.deepcopy(hit[1])              # callers may change what they get
        d = load_yaml(p.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(f"models data unreadable: {p}: {e}") from e
    _LOADED[str(p)] = (key, copy.deepcopy(d))
    return d


def load(path=None):
    p = Path(path or DATA)
    d = _parsed(p)
    miss = [k for k in ("default", "cheap", "review", "premium", "ledger") if k not in d]
    if miss:
        raise ValueError(f"models data {p}: lacks {', '.join(miss)}")
    return d


def tier_of(model, data=None):
    """-> cheap | review | premium. Premium names win, then review, then cheap; an unknown name is premium."""
    d = data or load()
    m = (model or "").lower()
    for t in ("premium", "review", "cheap"):
        if any(str(n).lower() in m for n in d[t]):
            return t
    if m in {str(x).lower() for x in (d.get("cheap_exact") or ())}:
        return "cheap"
    return "premium"


def mandate_allows(model, today=None):
    """-> (allowed, why): a mandate in force (seal, expiry, stop checked by mandate.verify) names the model."""
    try:
        from ..mandate import mandate as M
        for p in M.mandates():
            ok, _ = M.verify(p, today)
            if not ok:
                continue
            for n in (M.load(p).get("models_allowed") or []):
                # G10.5: any spelling on either side (claude-opus-5-5 / opus-5-5 / opus; modelnames.yaml)
                if str(n).lower() and (str(n).lower() in model.lower() or modelnames.same(n, model)):
                    return True, f"allowed by the mandate {p.stem} (models_allowed: {n})"
    except Exception as e:  # noqa: BLE001 - no readable mandate = no allow (fail closed)
        return False, f"no mandate could be read ({type(e).__name__})"
    return False, "no mandate in force names it in models_allowed; an owner's yes at a terminal with `fieldkit models allow` also lets it start, for 24 hours"


def ledger_path(data=None):
    from .friction import state_dir
    return state_dir() / (data or load())["ledger"]


def _append(rec, data):
    with open(ledger_path(data), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _sibling_hint(model, hint):
    from . import jobmodel
    return jobmodel.sibling_hint(model) if hint else ""


def check_model(model, role="worker", origin="local", device=None, today=None, data=None, log=True, effort=None, hint=True):
    """-> {ok, model, tier, verdict, why}. model None/empty: the cheap default. Never raises on a refusal."""
    d = data or load()
    asked = (model or "").strip()
    model = asked or d["default"]
    if not SANE.fullmatch(model):
        tier, ok, why = "premium", False, f"{model[:40]!r} is not a plain model name (refused)"
    else:
        tier = tier_of(model, d)
        if tier == "cheap":
            ok, why = True, "cheap tier"
        elif tier == "review" and role == "reviewer":
            ok, why = True, "review tier, reviewer role"
        else:
            ok, why = mandate_allows(model, today)
            if not ok and role == "worker":
                # G10.5: the owner's own yes at a terminal (`fieldkit models allow`, at most 24 h) is a yes here too;
                # before, the start_session hook honoured it but this guard did not, so the same model was refused
                from . import modelexception
                ex = modelexception.active(model)
                if ex:
                    ok, why = True, f"allowed by the owner's exception until {ex.get('until')} ({ex.get('why')})"
            if not ok:
                known = tier == "review" or any(str(n).lower() in model.lower() for n in d["premium"])
                why = (f"{model} is {'a reviewer-only' if tier == 'review' else 'a premium' if known else 'an unknown'}"
                       f" model for a {role}: {why}{_sibling_hint(model, hint)}")
    verdict = "allowed" if ok else "refused"
    out = {"ok": ok, "model": model, "canonical": modelnames.canonical(model), "tier": tier, "verdict": verdict,
           "why": why}
    if log and (not ok or tier != "cheap"):
        try:
            from ..peers import machine
            dev = device or machine.current() or socket.gethostname()
            _append({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "device": dev, "origin": origin, "model": model,
                     "role": role, "tier": tier, "verdict": verdict, **({"effort": str(effort).lower()} if effort else {})}, d)
        except OSError:
            if not ok:
                pass                   # the refusal stands even when the ledger cannot be written
            else:
                return dict(out, ok=False, verdict="refused",
                            why="the spend ledger cannot be written, so an expensive start is not allowed; make the lifecycle state folder writable, then start the job again")
    return out


def require(model, role="worker", origin="local", **kw):
    """-> the checked model name, or raises Refused."""
    r = check_model(model, role, origin, **kw)
    if not r["ok"]:
        raise Refused(r["why"])
    return r["model"]


def guard_launch(argv, env, role="worker", origin="local", agent="claude", **kw):
    """-> (argv, env) for a headless launch. An existing --model / --model=X is read, checked and rewritten to the
    checked name; none is added (the cheap default). ANTHROPIC_MODEL in env is checked too and then set to the same
    model, so a settings or env model cannot slip past. Raises Refused. Only claude takes --model here."""
    argv, env = list(argv), dict(env)
    named = None
    for i, a in enumerate(argv):
        if a == "--model" and i + 1 < len(argv):
            named = (i + 1, argv[i + 1])
        elif a.startswith("--model="):
            named = (i, a.split("=", 1)[1])
    asked = named[1] if named else env.get("ANTHROPIC_MODEL")
    model = require(asked, role, origin, **kw)
    if env.get("ANTHROPIC_MODEL") and env["ANTHROPIC_MODEL"] != model:
        require(env["ANTHROPIC_MODEL"], role, origin, **kw)
    if agent == "claude":
        if named and argv[named[0]].startswith("--model="):
            argv[named[0]] = f"--model={model}"
        elif named:
            argv[named[0]] = model
        else:
            argv += ["--model", model]
        env["ANTHROPIC_MODEL"] = model
    return argv, env


def session_line(model, data=None):
    """Advisory only: the owner chooses interactive models. -> one line for a premium model, else ''."""
    if not model:
        return ""
    d = data or load()
    if tier_of(model, d) == "cheap":
        return ""
    return f"model {model} is premium; jobs default to {d['default']}"


def read_ledger(data=None):
    p = ledger_path(data)
    out = []
    for line in p.read_text(encoding="utf-8").splitlines() if p.is_file() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("event") != "rung":
            out.append(row)
    return out


def report(rows=None):
    """-> {(day, device, verdict): count} sorted, from the ledger."""
    counts = {}
    for r in read_ledger() if rows is None else rows:
        k = (str(r.get("at", ""))[:10], r.get("device", "?"), r.get("verdict", "?"), r.get("model", "?"))
        counts[k] = counts.get(k, 0) + 1
    return dict(sorted(counts.items()))


def role_share(rows=None):
    """-> {role: {"starts": n, "share": 0..1, "models": {model: n}}} of allowed starts (plan P49: share by role)."""
    out = {}
    for r in read_ledger() if rows is None else rows:
        if r.get("verdict") != "allowed":
            continue
        e = out.setdefault(r.get("role") or "?", {"starts": 0, "models": {}, "opus_above_medium": 0})
        e["starts"] += 1
        if "opus" in str(r.get("model", "")).lower() and str(r.get("effort") or "") not in ("", "low", "medium"):
            e["opus_above_medium"] += 1               # P49 target: 0
        m = r.get("model", "?")
        e["models"][m] = e["models"].get(m, 0) + 1
    total = sum(e["starts"] for e in out.values()) or 1
    for e in out.values():
        e["share"] = round(e["starts"] / total, 3)
    return dict(sorted(out.items()))


# ---- plan P9: model availability (a model out of budget is skipped, never asked) ------------------------------------
def _avail_cfg(data=None):
    return dict((data or load()).get("availability") or {})


def availability_path(data=None):
    from .friction import state_dir
    return state_dir() / (_avail_cfg(data).get("file") or "availability.json")


def _read_avail(data=None):
    try:
        d = json.loads(availability_path(data).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _yaml_until(v, now):
    """-> epoch the owner's pin ends (inf for "always"/blank), or None when the pin is over or unreadable-as-over."""
    txt = str(v or "").strip().lower()
    m = re.search(r"\d{4}-\d{2}-\d{2}", txt)
    if not m:
        return float("inf")                                   # "always", or no date: until the owner removes the line
    end = time.mktime(time.strptime(m.group(0), "%Y-%m-%d"))
    return end if end > now else None


_UNSAVED = {}      # holds whose file could not be written: kept for this run (G19.331)
_UNSAVED_SAID = []


def unavailable_models(now=None, data=None):
    """-> {name: {"reason", "until" (epoch, inf = until removed), "source": "owner" | "harness"}} for every model that
    cannot be used right now: the owner's YAML pins and the harness's own records whose retry time has not passed."""
    now = time.time() if now is None else now
    d = data or load()
    out = {}
    for k, rec in {**_UNSAVED, **_read_avail(d)}.items():
        try:
            if float(rec.get("until", 0)) > now:
                out[str(k).lower()] = {"reason": str(rec.get("reason", "?")), "until": float(rec["until"]),
                                       "source": "harness"}
        except (TypeError, ValueError):
            continue
    for k, v in (_avail_cfg(d).get("unavailable") or {}).items():
        end = _yaml_until(v, now)
        if end is not None:
            out[str(k).lower()] = {"reason": f"owner: {v or 'unavailable'}", "until": end, "source": "owner"}
    return out


def availability(model, now=None, data=None):
    """-> (True, "") or (False, "fable unavailable until 2026-11-12 03:00 (reason)"). Names match as substrings."""
    low = (model or "").lower()
    for k, rec in unavailable_models(now, data).items():
        if k and (k in low or (low and low in k)):
            return False, f"{k} unavailable {until_text(rec['until'])} ({rec['reason'][:100]})"
    return True, ""


def is_available(model, now=None, data=None):
    return availability(model, now, data)[0]


def until_text(ts, lang="en"):
    from ..review_blocks import tell as _tell
    if ts == float("inf"):
        return _tell("until_owner", "until the owner lifts it", lang)
    return _tell("until_time", "until {at}", lang, at=time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)))


def retry_at(models, now=None, data=None):
    """-> the earliest epoch at which one of these (unavailable) models is back, or None when none is held back."""
    ends = [r["until"] for k, r in unavailable_models(now, data).items() if any(k in str(m).lower() for m in models)]
    ends = [e for e in ends if e != float("inf")]
    return min(ends) if ends else None


def _reset_time(text, now):
    """The limit's own reset time out of a CLI message, else None: a unix stamp (`|1731300000`), an ISO date-time, or
    `resets 5pm` / `reset at 3:30 am` (the next such clock time today or tomorrow, local)."""
    m = re.search(r"\|\s*(\d{10})\b", text)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", text)
    if m and re.search(r"reset|retry|until|available", text, re.I):
        try:
            return time.mktime(time.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M"))
        except ValueError:
            pass
    m = re.search(r"reset\w*\s*(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.I)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        t = time.localtime(now)
        ts = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, int(m.group(2) or 0), 0, 0, 0, -1))
        return ts if ts > now else ts + 86400
    return None


def _reason_line(text, pat, hit):
    """The readable line around a quota match: the line holding it, JSON quotes, braces and escaped newlines taken
    out, at most 160 characters around the match. The old reason was the output's last 100 characters, which for a
    job is its closing status JSON (`"rc": 75, ...`), so the guard stored a scrap instead of the limit message."""
    t = str(text).replace("\\r", "\n").replace("\\n", "\n").replace("\\t", " ")
    m = re.search(pat, t, re.I)
    if not m:
        return hit
    s = t.rfind("\n", 0, m.start()) + 1
    e = t.find("\n", m.end())
    line, at = t[s:e if e >= 0 else len(t)], m.start() - s
    if len(line) > 160:
        a = max(0, at - 80)
        line = line[a:a + 160]
    line = re.sub(r'"\s*(why|reason|error|message|text|status)"\s*:\s*', " ", line, flags=re.I)
    line = re.sub(r"\s+", " ", re.sub(r'[{}\[\]"\\]+', " ", line)).strip(" ,:;")
    return line or hit


def classify_failure(text, returncode=0, now=None, data=None):
    """-> {"reason", "until"} when a model call's output says the model cannot answer (budget, limit, quota, rate,
    "max turns"), else None. `until` is the limit's own reset time when the message has one, else now + cooldown."""
    now = time.time() if now is None else now
    cfg = _avail_cfg(data)
    low = str(text or "")
    for pat in cfg.get("patterns") or ():
        m = re.search(pat, low, re.I)
        if m:
            soon = "max turns" in m.group(0).lower()
            mins = cfg.get("no_verdict_cooldown_minutes" if soon else "cooldown_minutes") or 120
            end = _reset_time(low, now)
            return {"reason": _reason_line(low, pat, m.group(0))[:200],
                    "until": end if end and end > now else now + 60 * float(mins)}
    return None


def _keep_unsaved(model, rec, err):
    """The hold could not be written: keep it for this run, say so once on stderr, mark it saved: False."""
    rec["saved"] = False
    _UNSAVED[(model or "?").lower()] = rec
    if not _UNSAVED_SAID:
        _UNSAVED_SAID.append(1)
        print(f"models: the hold on {model} could not be saved ({type(err).__name__}); it is kept for this run only",
              file=sys.stderr)


def mark_unavailable(model, reason, until=None, now=None, data=None):
    """Record that `model` cannot answer until `until` (epoch; default now + cooldown). Never raises (advice only).
    -> the record."""
    now = time.time() if now is None else now
    d = data or load()
    end = until if until else now + 60 * float(_avail_cfg(d).get("cooldown_minutes") or 120)
    rec = {"reason": str(reason)[:200], "until": end, "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}
    try:
        cur = {k: v for k, v in _read_avail(d).items() if isinstance(v, dict) and float(v.get("until", 0)) > now}
        cur[(model or "?").lower()] = rec
        availability_path(d).write_text(json.dumps(cur, indent=1), encoding="utf-8")
    except (OSError, TypeError, ValueError) as e:
        _keep_unsaved(model, rec, e)
    return rec


def clear_unavailable(model, data=None):
    _UNSAVED.pop((model or "?").lower(), None)
    cur = _read_avail(data)
    cur.pop((model or "").lower(), None)
    try:
        availability_path(data).write_text(json.dumps(cur, indent=1), encoding="utf-8")
    except OSError:
        pass


def unavailable_lines(now=None, data=None, lang="en"):
    """-> one line per unavailable model, for `route status` and the morning review. [] when all are available."""
    from ..review_blocks import tell as _tell
    return [_tell("unavailable", "UNAVAILABLE  {model}  {until}  ({source}: {reason})", lang, model=k,
                  until=until_text(r["until"], lang), source=r["source"], reason=r["reason"][:120])
            for k, r in sorted(unavailable_models(now, data).items())]


# ---- plan P9: escalation ladder -------------------------------------------------------------------------------------
def ladder_cfg(data=None):
    return dict((data or load()).get("escalation") or {})


def next_model(model, own_failures, data=None):
    """-> the model for the next attempt (same rung below own_limit, the next rung at it, None past the top).
    A thin call into lifecycle/counsel.py, the one place every stronger-model path lives."""
    from . import counsel
    return counsel.next_model(model, own_failures, data)


def climb(model, own_failures, data=None):
    """P9: the ladder asked for the next attempt. -> {"next": model | None, "same": bool, "skipped": [rungs]}.
    A thin call into lifecycle/counsel.py (path 4, climb): the same rung choice as the advisor and the reviewer."""
    from . import counsel
    return counsel.climb(model, own_failures, data)


def tried_note(models_tried):
    """-> 'tried: haiku, sonnet' (each model once, in order), for a parked note."""
    seen = []
    for m in models_tried:
        if m and m not in seen:
            seen.append(m)
    return "models tried: " + (", ".join(seen) if seen else "unknown")


def needs_plan_review(job_type, data=None):
    """-> True when a job type names a risky area (guards, fan, security, releases): a top model reviews the plan once
    before cheap models start."""
    low = (job_type or "").lower()
    return any(str(w).lower() in low for w in ladder_cfg(data).get("risky") or ())


def attempts_path(data=None):
    from .friction import state_dir
    return state_dir() / (ladder_cfg(data).get("attempts") or "escalation.jsonl")


def record_attempt(branch, job_type, model, outcome, own=True, data=None):
    """One attempt: outcome pass | fail; own False = the failure was main's or a flake (not the branch's, no strike)."""
    if outcome not in ("pass", "fail"):
        raise ValueError("outcome is pass or fail")
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "branch": branch, "job_type": job_type or "?",
           "model": model or "?", "outcome": outcome, "own": bool(own)}
    with open(attempts_path(data), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def record_rung(branch, job_type, frm, to, why="", skipped=(), data=None):
    """A rung change (or a park: to None) is one row in escalation.jsonl, marked event=rung (not an attempt)."""
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "event": "rung", "branch": branch, "job_type": job_type or "?",
           "from": frm or "?", "to": to or "PARK", "why": str(why)[:200], "skipped": list(skipped)}
    with open(attempts_path(data), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    from . import counsel
    counsel.journal("climb", model=to or "", author=frm or "", outcome="climbed" if to else "park", why=why,
                    job=branch, data=data, skipped=list(skipped) or None)
    return rec


def read_attempts(data=None):
    p = attempts_path(data)
    out = []
    for line in p.read_text(encoding="utf-8").splitlines() if p.is_file() else []:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def success_table(rows=None, data=None):
    """-> {(model, job_type): {"tries", "passed", "own_failed", "rate"}}. A failure that was not the branch's own
    (main's red, a flake) is left out of the rate: it says nothing about the model. rate None with no countable try."""
    t = {}
    for r in read_attempts(data) if rows is None else rows:
        if r.get("outcome") == "fail" and not r.get("own", True):
            continue
        c = t.setdefault((r.get("model", "?"), r.get("job_type", "?")), {"tries": 0, "passed": 0, "own_failed": 0})
        c["tries"] += 1
        if r.get("outcome") == "pass":
            c["passed"] += 1
        else:
            c["own_failed"] += 1
    for c in t.values():
        c["rate"] = round(c["passed"] / c["tries"], 2) if c["tries"] else None
    return dict(sorted(t.items()))


def best_model(job_type, min_tries=3, rows=None, data=None):
    """-> the cheapest ladder model whose success rate on this job type is at least 0.8 over `min_tries` countable
    tries, else None (no history: start at the ladder's second rung by default, the caller's call)."""
    cfg = ladder_cfg(data)
    tab = success_table(rows, data)
    for rung in cfg.get("ladder") or ():
        for (m, jt), c in tab.items():
            if jt == job_type and rung.lower() in m.lower() and c["tries"] >= min_tries and (c["rate"] or 0) >= 0.8:
                return m
    return None


# ---- Coding agents: the catalogue comes from choice.yaml (P39, owner 2026-11-16), the quota guard lives here --------
CHOICE_PROMPT = "WHICH CODING AGENT, PROVIDER, MODEL AND REASONING LEVEL WOULD YOU LIKE TO START?"


def _choice_data():
    from . import choice
    return choice.load()


def coding_agents() -> tuple:
    return tuple((_choice_data().get("agents") or {}))


CODING_AGENTS = coding_agents()
THINKING_LEVELS = ("low", "medium", "high", "xhigh", "max")


def agents_catalog(data=None) -> dict:
    """{agent: {title, providers, models, thinking_levels, local}} from choice.yaml; models = the data file's lists plus
    the live lists choice.menu() cached. No defaults: the person chooses (choice.pick)."""
    c = _choice_data()
    provs = c.get("providers") or {}
    cached = {}
    try:
        from . import choice
        cached = json.loads(choice._state("choice-cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        pass
    out = {}
    for name, a in (c.get("agents") or {}).items():
        ms = list(a.get("models") or [])
        for p in a.get("providers") or []:
            ms += [m for m in (provs.get(p) or {}).get("models") or [] if m not in ms]
        src = a.get("live_from") or name
        ms += [m for m in ((cached.get(f"cmd:{src}") or {}).get("v") or []) if m not in ms]
        if a.get("live") == "codex-cache":
            from . import choice
            ms += [m for m in choice.codex_cache_models() if m not in ms]
        out[name] = {"title": a.get("title", name), "providers": list(a.get("providers") or []), "models": ms,
                     "thinking_levels": list(a.get("reasoning") or THINKING_LEVELS),
                     "local": any((provs.get(p) or {}).get("private") for p in a.get("providers") or [])}
    return out


def agent_availability_path(data=None):
    from .friction import state_dir
    return state_dir() / "agent-availability.json"


def _read_agent_avail(data=None) -> dict:
    p = agent_availability_path(data)
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def _write_agent_avail(cur: dict, data=None) -> None:
    try:
        agent_availability_path(data).write_text(json.dumps(cur, indent=1), encoding="utf-8")
    except OSError:
        pass


def account_of(agent: str, data=None) -> tuple[str, list]:
    """(account name, member agents) for an agent. I-34 (owner 2026-11-23): the L15, the VAIO and the MacBook Air use
    ONE Claude subscription, so a quota hold or a proof of life is about the account, not the device or the agent name.
    Accounts live in models.yaml agent_availability.accounts; an agent in none is its own one-member account."""
    a = (agent or "").strip().lower()
    d = data or load()
    for name, acc in ((d.get("agent_availability") or {}).get("accounts") or {}).items():
        members = [str(m).strip().lower() for m in (acc or {}).get("agents") or []]
        if a in members:
            return str(name), members
    return a, [a]


def _account_cfg(agent: str, data=None) -> dict:
    d = data or load()
    name, _ = account_of(agent, d)
    return ((d.get("agent_availability") or {}).get("accounts") or {}).get(name) or {}


def _rec_ts(rec: dict) -> float:
    """When a hold was written: at_ts, else the old text stamp `at` (records written before I-34)."""
    try:
        if rec.get("at_ts"):
            return float(rec["at_ts"])
        return time.mktime(time.strptime(str(rec.get("at") or ""), "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _iso_ts(text) -> float:
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def live_session_ok(agent: str, since: float, data=None, home=None) -> float:
    """G14.34: a session on this computer that got a real reply from the account after `since` is proof the account
    works: -> the newest such reply's epoch, 0.0 when none. The places to look are data (models.yaml
    agent_availability.accounts.NAME.live_transcripts, globs under the home folder); an API error the agent wrote
    into its own transcript (isApiErrorMessage, a limit text) is not a reply. Reads only files changed after `since`."""
    globs = _account_cfg(agent, data).get("live_transcripts") or []
    if not globs or not since:
        return 0.0
    base = Path(home or Path.home())
    files = []
    for g in globs:
        for f in base.glob(str(g)):
            try:
                m = f.stat().st_mtime
            except OSError:
                continue
            if m > since:
                files.append((m, f))
    best = 0.0
    for _, f in sorted(files, reverse=True)[:5]:
        try:
            with open(f, "rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 262144))
                tail = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(tail):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("type") != "assistant":
                continue
            if e.get("isApiErrorMessage") or e.get("error"):
                continue
            t = _iso_ts(e.get("timestamp"))
            if t > since:
                best = max(best, t)
            break
    return best


def unavailable_agents(now=None, data=None) -> dict:
    """Return {agent: {"reason", "until", "source"}} for coding agents currently blocked by quota or owner pin."""
    now = time.time() if now is None else now
    d = data or load()
    acfg = d.get("agent_availability") or {}
    from . import slotfill
    out = {}
    for k, val in (acfg.get("unavailable") or {}).items():
        if not val or not str(val).strip():
            continue
        end = _yaml_until(val, now)
        if end and end > now:
            out[k.lower()] = {"reason": f"pinned in models.yaml ({val})", "until": end, "source": "owner"}
    cur = _read_agent_avail(d)
    accts = cur.get("_accounts") if isinstance(cur.get("_accounts"), dict) else {}
    for k, rec in cur.items():
        if k.startswith("_") or not isinstance(rec, dict):
            continue
        if rec.get("cleared"):
            out.pop(k.lower(), None)
            continue
        if rec.get("source") != "owner":                 # the account answered after this hold was written: stale
            last_ok = float((accts.get(account_of(k, d)[0]) or {}).get("last_ok") or 0)
            # once per keeper round: every job start asked this again and walked every transcript
            if last_ok > _rec_ts(rec) or slotfill._once(("live_session", k, _rec_ts(rec)),
                                                        lambda k=k, at=_rec_ts(rec): live_session_ok(k, at, d)) > _rec_ts(rec):
                continue
        end = float(rec.get("until") or 0)
        if end > now and (k.lower() not in out or end > out[k.lower()]["until"]):
            out[k.lower()] = {
                "reason": rec.get("reason") or "quota limit",
                "until": end,
                "source": rec.get("source") or "quota-guard",
            }
    return out


def agent_availability(agent: str, now=None, data=None, probe=False, run=None) -> tuple[bool, str]:
    """Return (available: bool, why: str) for a coding agent (`antigravity`, `agy`, `codex`, `gorilla-opencode`, `claude`).
    probe=True (callers about to START a job): a quota-guard hold is checked against the account itself with the
    account's configured probe, so a hold written on another device, or one whose limit has already reset, does not
    stop work. Owner pins are never probed away. status_report and menus do not probe (no model call to look)."""
    now = time.time() if now is None else now
    a = (agent or "").strip().lower()
    if not a:
        return False, CHOICE_PROMPT
    unavail = unavailable_agents(now, data)
    if a in unavail:
        rec = unavail[a]
        if probe and rec["source"] != "owner" and _account_cfg(a, data).get("probe"):
            ok, why = probe_account(a, now=now, data=data, run=run)
            if ok:
                return True, why
            rec = unavailable_agents(now, data).get(a) or rec
        return False, f"agent {a} is blocked {until_text(rec['until'])} ({rec['source']}: {rec['reason']})"
    return True, "available"


def is_agent_available(agent: str, now=None, data=None) -> bool:
    return agent_availability(agent, now, data)[0]


def mark_agent_unavailable(agent: str, reason: str = "quota limit", until=None, now=None, data=None) -> dict:
    now = time.time() if now is None else now
    d = data or load()
    acfg = d.get("agent_availability") or {}
    end = _yaml_until(until, now) if isinstance(until, str) else (float(until) if until else now + 60 * float(acfg.get("cooldown_minutes") or 120))
    if end is None:
        end = now + 60 * float(acfg.get("cooldown_minutes") or 120)
    acct, members = account_of(agent or "?", d)
    rec = {
        "reason": str(reason)[:200],
        "until": end,
        "source": "owner" if isinstance(until, str) else "quota-guard",
        "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
        "at_ts": now,
        "account": acct,
    }
    cur = _read_agent_avail(d)
    for m in members:                                     # one subscription: the hold covers every member agent
        cur[m] = dict(rec)
    _write_agent_avail(cur, d)
    return rec


def clear_agent_unavailable(agent: str, data=None) -> None:
    d = data or load()
    acct, members = account_of(agent, d)
    cur = _read_agent_avail(d)
    for m in members:
        cur[m] = {"cleared": True, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write_agent_avail(cur, d)
    note_agent_success(agent, data=d)


def note_agent_success(agent: str, now=None, data=None) -> dict:
    """Proof of life: a job on this agent finished fine (or the probe answered), so its ACCOUNT is not out of quota,
    whichever device ran it. Every quota-guard hold on the account written before this moment stops counting."""
    now = time.time() if now is None else now
    d = data or load()
    acct, _ = account_of(agent, d)
    cur = _read_agent_avail(d)
    accts = cur.get("_accounts") if isinstance(cur.get("_accounts"), dict) else {}
    accts[acct] = {"last_ok": now, "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
                   "host": socket.gethostname(), "agent": (agent or "").lower()}
    cur["_accounts"] = accts
    _write_agent_avail(cur, d)
    return accts[acct]


def probe_account(agent: str, now=None, data=None, run=None) -> tuple[bool, str]:
    """Ask the account itself whether it works: run its configured probe (models.yaml accounts.<name>.probe, a tiny
    one-turn prompt). Answered -> note_agent_success, (True, why). A limit message -> the hold is renewed with the new
    reset time. Program missing, timeout or any other failure -> (False, why) and the hold stays (fail closed)."""
    now = time.time() if now is None else now
    d = data or load()
    acct, _ = account_of(agent, d)
    cfg = _account_cfg(agent, d)
    argv = [str(x) for x in cfg.get("probe") or []]
    if not argv:
        return False, f"account {acct} has no probe"
    if run is None:
        exe = shutil.which(argv[0])
        if not exe:
            try:
                from ..peers import agentfind
                exe = agentfind.find_path(argv[0])
            except Exception:                              # noqa: BLE001 - a finder failure is "not found"
                exe = None
        if not exe:
            return False, f"account {acct} probe: {argv[0]} not found"
        argv = [exe] + argv[1:]
        run = fkproc.run
    try:
        r = run(argv, capture_output=True, text=True, timeout=float(cfg.get("probe_timeout") or 90))
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"account {acct} probe failed: {type(e).__name__}"
    rc = int(getattr(r, "returncode", 1) or 0)
    text = f"{getattr(r, 'stdout', '') or ''}\n{getattr(r, 'stderr', '') or ''}"
    hit = classify_failure(text, rc, now=now, data=d)
    if (rc == 0 and not hit) or (hit and "max turns" in hit["reason"].lower()):   # the API answered
        note_agent_success(agent, now=now, data=d)
        return True, f"available (account {acct} probe answered)"
    if hit:
        mark_agent_unavailable(agent, reason=hit["reason"], until=hit["until"], now=now, data=d)
        return False, f"account {acct} probe: {hit['reason']}"
    return False, f"account {acct} probe exit {rc}"


def validate_agent_choice(
    agent: str | None = None,
    model: str | None = None,
    thinking: str | None = None,
    require_explicit: bool = True,
    role: str = "worker",
    origin: str = "cli",
    data=None,
) -> dict:
    """Validate (agent, model, thinking) deterministically against choice.yaml and the quota guard.

    - Never a default agent or model: a missing level returns needs_choice with the live menu (choice.menu) so the
      person picks (choice.pick); headless callers use the owner's recorded choice per job type.
    - A generic family name ("gemini" as a MODEL) and a stale name (choice.yaml stale:) are refused.
    - An agent whose quota is out is refused until its reset; the spend guard still applies (claude: check_model).
    """
    d = data or load()
    cat = agents_catalog(d)
    stale = set(_choice_data().get("stale") or [])
    a = (agent or "").strip().lower()
    m = (model or "").strip()
    t = (thinking or "").strip().lower()

    if m.lower() == "gemini":
        return {"ok": False, "verdict": "generic-refused", "prompt": CHOICE_PROMPT,
                "why": "REFUSED: 'gemini' is a family name, not a model; pick one from `fieldkit models menu`"}
    if m in stale:
        return {"ok": False, "verdict": "stale-model", "prompt": CHOICE_PROMPT,
                "why": f"REFUSED: {m!r} is a stale model name (choice.yaml stale:); pick one from `fieldkit models menu`"}
    if not a or not m or not t:
        missing = [k for k, v in (("agent", a), ("model", m), ("thinking", t)) if not v]
        return {
            "ok": False, "needs_choice": True, "verdict": "choice-required", "missing": missing, "prompt": CHOICE_PROMPT,
            "why": f"{CHOICE_PROMPT} (missing: {', '.join(missing)}; `fieldkit models menu` shows what works now; "
                   "pass --agent A --model M --thinking R, or at a terminal pick from the menu)",
            "agents": {k: {"available": is_agent_available(k, data=d), "providers": v["providers"],
                           "models": v["models"], "thinking_levels": v["thinking_levels"]} for k, v in cat.items()},
        }
    if a not in cat:
        return {"ok": False, "verdict": "unknown-agent", "prompt": CHOICE_PROMPT,
                "why": f"REFUSED: unknown coding agent {a!r}; choose one of {', '.join(cat)}"}
    avail_ok, avail_why = agent_availability(a, data=d, probe=True)
    if not avail_ok:
        return {"ok": False, "verdict": "agent-blocked", "agent": a, "prompt": CHOICE_PROMPT,
                "why": f"REFUSED: {avail_why}. {CHOICE_PROMPT}"}
    acfg = cat[a]
    if t not in acfg["thinking_levels"]:
        return {"ok": False, "verdict": "invalid-thinking", "prompt": CHOICE_PROMPT,
                "why": f"REFUSED: reasoning {t!r} is not one of {a}'s: {', '.join(acfg['thinking_levels'])}"}
    # G18.15: resolve the name BEFORE the agent-spelling rewrite: start_name turns claude-opus-5-6 into the family
    # word 'opus', and a family word resolves to the first entry (5.5), so the newer id was recorded as the older one
    given = modelnames.resolve(m)
    try:                                                  # G13.11: a model of the roles table, in the agent's own spelling
        from . import profiles
        m = profiles.start_name(a, m)
    except Exception:  # noqa: BLE001 - the name stays as given
        pass
    known = [x.lower() for x in acfg["models"]]
    # G10.5: any spelling of a model the agent offers is the same model (claude-opus-5-5 = opus-5-5 = opus); the
    # canonical id is what is recorded, checked and passed on
    ent = modelnames.resolve(m)
    if given and ent and given["family"] == ent["family"] and given["agent"] == ent["agent"]:
        ent = given                                       # the exact id the caller named, not the family's first
    if ent and (not ent["agent"] or ent["agent"] == a) and (
            m.lower() in known or any(modelnames.same(x, m) for x in known)):
        m = ent["id"]
        known.append(m)
    if m.lower() not in known and not acfg["local"]:      # a local server names its own models; it refuses unknown ones
        return {"ok": False, "verdict": "invalid-model-for-agent", "prompt": CHOICE_PROMPT,
                "why": f"REFUSED: model {m!r} is not offered by {a} ({', '.join(acfg['models'])})"}
    mchk = check_model(m, role=role, origin=f"{origin} ({a})", data=d)       # the spend guard, for EVERY agent
    if not mchk["ok"]:
        return {"ok": False, "verdict": "model-refused", "agent": a, "model": m, "thinking": t, "why": mchk["why"]}
    avail_m, avail_m_why = availability(m, data=d)
    if not avail_m:
        return {"ok": False, "verdict": "model-unavailable", "agent": a, "model": m, "thinking": t,
                "why": f"REFUSED: model {m} is unavailable ({avail_m_why})"}
    tier_val, why_val = mchk["tier"], mchk["why"]
    return {"ok": True, "verdict": "allowed", "agent": a, "model": m, "thinking": t, "tier": tier_val,
            "why": f"agent={a} model={m} thinking={t} ({why_val})"}


def status_report(data=None) -> dict:
    d = data or load()
    cat = agents_catalog(d)
    rows = []
    for name, info in cat.items():
        ok, why = agent_availability(name, data=d)
        rows.append({
            "agent": name,
            "title": info.get("title", name),
            "providers": info["providers"],
            "available": ok,
            "status_why": why,
            "models": info["models"],
            "thinking_levels": info["thinking_levels"],
        })
    return {
        "prompt": CHOICE_PROMPT,
        "thinking_levels": list(THINKING_LEVELS),
        "agents": rows,
        "unavailable_models": unavailable_models(data=d),
    }


def main(argv=None):
    argv = list(argv or [])
    if argv[:1] == ["modelcatalog"]:
        from .. import modelcatalog
        return modelcatalog.main(argv[1:])
    if argv[:1] == ["agent-models"]:
        from ..tokens import agent_models
        return agent_models.main(argv[1:])
    if argv[:1] == ["lmstudio-log"]:
        from .. import lmstudio
        return lmstudio.main(argv[1:])
    if argv[:1] in (["gguf"], ["bandwidth"]):        # P21: dense or MoE, active parameters, expected speed
        from . import gguf
        rc = gguf.main(argv)
        if rc is not None:
            return rc
        print("models gguf FILE|URL [--file NAME] [--bandwidth GBPS] [--json]: dense or MoE, active parameters, expected tokens/s")
        return 2
    if argv[:1] == ["tune"]:                         # P22: host analysis, right load settings, lms load
        from . import tune
        return tune.main(argv)
    if argv[:1] in (["bench"], ["preset"]):          # measure a local model; LM Studio presets
        from . import lmbench
        return lmbench.main(argv)
    if argv[:1] in (["menu"], ["status"], ["ask-choice"], ["remember"]):   # P39: the live four-level menu
        from . import choice
        return choice.main(argv[1:] if argv[0] != "remember" else argv)
    if argv[:1] == ["policy"]:                       # I-56: the owner's signed standing policy and the per-job ladder
        from . import modelpolicy
        return modelpolicy.main(argv)
    if argv[:1] == ["scorecard"]:                    # first-try success per model and effort, from real records
        from . import scorecard
        return scorecard.main(argv[1:])
    if argv[:1] == ["jobmodel"]:                     # P78: the one decision of a job's model (jobmodel.py)
        from . import jobmodel
        return jobmodel.main(argv[1:])
    if argv[:1] == ["profile"]:                      # P78: modes, roles, prices and tiers in one file (profiles.yaml)
        from . import profiles
        return profiles.main(argv[1:])
    if argv[:1] in (["allow"], ["allowed"], ["revoke"]):   # the owner's one-day exception to Sonnet workers (2026-12-10)
        from . import modelexception
        return modelexception.main(argv)
    if argv[:1] == ["block"] and len(argv) >= 2:
        ag = argv[1]
        until = None            # a quota block ends by itself (cooldown_minutes); --until DATE|always only when the owner says
        why = "quota maxed out / blocked by owner"
        if "--until" in argv:
            i = argv.index("--until")
            if i + 1 < len(argv):
                until = argv[i + 1]
        if "--why" in argv:
            i = argv.index("--why")
            if i + 1 < len(argv):
                why = argv[i + 1]
        rec = mark_agent_unavailable(ag, why, until=until)
        print(f"BLOCKED {ag}: {rec['reason']} ({until_text(rec['until'])})")
        return 0
    if argv[:1] == ["ok"] and len(argv) >= 2:            # proof of life by hand: the account works (I-34)
        rec = note_agent_success(argv[1])
        print(f"OK {argv[1]}: account {account_of(argv[1])[0]} answered at {rec['at']} on {rec['host']}")
        return 0
    if argv[:1] == ["unblock"] and len(argv) >= 2:
        ag = argv[1]
        clear_agent_unavailable(ag)
        print(f"UNBLOCKED {ag}")
        return 0
    if argv[:1] == ["table"]:
        tab = success_table()
        if "--json" in argv:
            print(json.dumps([dict(model=m, job_type=j, **c) for (m, j), c in tab.items()], indent=1))
        for (m, j), c in tab.items():
            if "--json" not in argv:
                print(f"{m:<22} {j:<20} {c['passed']}/{c['tries']} passed  rate {c['rate']}")
        if not tab and "--json" not in argv:
            print("no attempt recorded")
        print("NEXT: the table decides delegation (best_model); main's reds and flakes are not counted")
        return 0
    if argv[:1] != ["report"]:
        print("models menu [--json] [--refresh] [--check] [--device NAME]: what works now, agent > provider > model > reasoning\n"
              "models remember JOB_TYPE AGENT PROVIDER MODEL REASONING: the owner's choice for headless jobs of a type\n"
              "models block AGENT [--until YYYY-MM-DD|always] [--why REASON] | models unblock AGENT | models ok AGENT\n"
              "models allow MODEL --why TEXT [--hours N] (owner at a terminal; MODEL: claude-opus-5-5 | opus-5-5 | opus, "
              "or fable) | models allowed | models revoke MODEL\n"
              "models report [--json] [--roles]: counts per device and day from the spend ledger\n"
              "models table [--json]: success rate per model and job type (plan P9)\n"
              "models gguf FILE|URL: before loading a local model, dense or MoE and the expected speed (P21)\n"
              "models tune MODEL [--apply]: analyse this machine and the GGUF, pick the load settings, load through lms (P22)\n"
              "              models tune --record MODEL --first-word S --tps N | --report | --host\n"
              "models bench plan|run [--model KEY]: try load settings in LM Studio, measure them, keep the winner for models tune\n"
              "models preset list|show|keys|blank|check|make|load: LM Studio presets, with every setting it has\n"
              "models bandwidth [--measure]: this machine's memory bandwidth\n"
              "models modelcatalog | agent-models | lmstudio-log: merged model tools (old names stay aliases)")
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    if "--roles" in argv:
        rs = role_share()
        if "--json" in argv:
            print(json.dumps(rs, indent=1))
        else:
            for role, e in rs.items():
                print(f"{role:<10} {e['starts']:>5} starts  {e['share']:.0%}  " + ", ".join(f"{k} {v}" for k, v in e["models"].items())
                      + (f"  [opus above medium: {e['opus_above_medium']}]" if e["opus_above_medium"] else ""))
            if not rs:
                print("no allowed start recorded")
        print("NEXT: strategy in docs/MODEL-EFFORT-STRATEGY.md; workers on Sonnet, helpers on Haiku")
        return 0
    try:
        rep = report()
    except (OSError, ValueError) as e:
        print(f"ERROR  {e}")
        return 1
    if "--json" in argv:
        print(json.dumps([dict(zip(("day", "device", "verdict", "model"), k), count=v) for k, v in rep.items()],
                         indent=1))
    else:
        for (day, dev, verdict, model), n in rep.items():
            print(f"{day}  {dev:<14} {verdict:<8} {model:<22} {n}")
        if not rep:
            print("no expensive start or refusal recorded")
    print("NEXT: a refusal is right unless the owner signs models_allowed in a mandate (fieldkit mandate approve)")
    return 0
