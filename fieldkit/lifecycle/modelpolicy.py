"""I-56 points 2 and 3 (owner, 2026-12-10): a standing, signed model policy, a ladder per job, and refusals that degrade.

A long unattended run must not stop because nobody is at a terminal to type `fieldkit models allow` (that one-day
exception, fieldkit/lifecycle/modelexception.py, stays as an extra path). Instead the owner signs ONE policy, valid for
months, with the mandate key passphrase (fieldkit/lifecycle/ownerproof.py, the same key `fieldkit mandate keygen` made):

    fieldkit models policy sign [--file F]    at a real terminal: show, type yes, passphrase -> policy + seal
    fieldkit models policy show [--json]      in force or not, and why; the rungs and what is left of the budget
    fieldkit models policy revoke             remove the seal (narrows only: anyone may)
    fieldkit models policy wishes [--json]    premium models a refused start asked for (the owner's morning review)

Short names: `fk model-policy`, `fk model-sign`, `fk model-revoke`, `fk model-wishes`.

The ladder (data: modelpolicy.default.json, copied and sealed into ~/.fieldkit/model-policy/) is cost tiers mapped per
provider (worker, mid, top; helper; free = local models), so it holds for every agent, never one vendor:
  - workers start on the worker tier (Sonnet); a worker SESSION may start on the mid tier (Opus 5.5) for one job when
    that job's branch has 2 red CI rounds of its own (the `fieldkit ship ci-wait` strike counter, state/parked.json)
    or its brief is tagged security / release-critical; on the top tier (Fable) only when 2 of those rounds ran on the
    mid tier;
  - every climb is logged with its job, reason and cost (escalations.jsonl beside the policy, and the spend ledger
    `fieldkit models report` reads) and refused once the rung's budget for the day or the week is spent (a hard cap
    on agents; the start then degrades to Sonnet, it never halts);
  - helpers (Agent/Task) never climb; the session mode never changes.

Point 3: a refused premium start degrades instead of halting: the refusal names the exact Sonnet (or Haiku) call to
make instead, and the premium wish goes to Zero's agent ledger and the owner's morning digest (`fieldkit review`),
never as a question.

A model can neither write nor widen the policy: an edited file no longer matches its seal (fail closed, nothing is
granted), only the owner's passphrase makes a seal, and the tool router refuses a model's write to the folder.
Light on purpose: the pre-tool hook calls decide(), so json and hashlib only, never yaml; the signature check
imports `cryptography` only when a premium start is asked for.
"""
from fieldkit import asking
import hashlib
import json
import os
import re
import socket
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from ..core import filecache, heldfile

DIR_NAME = "model-policy"
TEMPLATE = Path(__file__).with_name("modelpolicy.default.json")
UNTIL_REVOKED = "until-revoked"             # valid_days: a number of days, or this (owner decision 2026-12-10: no cap
                                            # on the owner's duration; only agents are capped, and they cannot sign)
WISHES = "premium-wishes.jsonl"
SPEND_LEDGER = "model-spend.jsonl"          # = models.yaml `ledger` (a test keeps them equal)
DOMAIN = "fieldkit-force"                   # ownerproof.prove signs f"{DOMAIN}\n{at}\n{action}"
TAG_RX = r"(?:\[{t}\]|#{t}\b|^\s*tags?\s*:[^\n]*\b{t}\b)"


def folder():
    env = os.environ.get("FIELDKIT_MODEL_POLICY_DIR")
    return Path(env) if env else Path.home() / ".fieldkit" / DIR_NAME


def policy_path():
    return folder() / "policy.json"


def seal_path():
    return folder() / "policy.seal.json"


def escalations_path():
    return folder() / "escalations.jsonl"


def _state_dir():
    from .friction import state_dir
    return state_dir()


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(raw):
    """= mandate.fingerprint (a test keeps them equal); here so the hook path never imports mandate.py (yaml)."""
    d = hashlib.sha256(raw).hexdigest()[:16]
    return "-".join(d[i:i + 4] for i in range(0, 16, 4))


def trusted_keys():
    """The owner keys pinned in the guarded store (mandate.trusted_keys, without its yaml import)."""
    from ..mandate import guarded
    out = {}
    for p in guarded.listing("trusted"):
        try:
            raw = bytes.fromhex(p.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if fingerprint(raw) == p.stem:
            out[p.stem] = raw
    return out


def action_text(sha, expires):
    return f"model-policy sha256={sha} expires={expires}"


def _read_json(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def verify(today=None, trusted=None):
    """-> (policy dict | None, why). Fail closed on every doubt: missing, edited, unsigned, untrusted, expired."""
    try:
        raw = policy_path().read_bytes()
    except OSError:
        return None, "no signed model policy (the owner runs `fieldkit models policy sign` once, at a terminal)"
    seal = _read_json(seal_path())
    if not seal:
        return None, "the model policy has no seal (not signed)"
    try:
        pol = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None, "the model policy is not JSON"
    # the signed action names the file's sha256 and expiry: an edited (widened) policy no longer matches its seal
    if seal.get("action") != action_text(_sha(raw), pol.get("expires")):
        return None, "the model policy changed after the owner signed it: nothing is granted"
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return None, "the cryptography package is missing: the seal cannot be checked (fail closed)"
    try:
        keys = (trusted or trusted_keys)()
    except Exception:                                        # noqa: BLE001 - an unreadable store trusts nothing
        keys = {}
    pub = keys.get(str(seal.get("key") or ""))
    if pub is None:
        return None, f"the seal's key {seal.get('key')} is not pinned as the owner's (fieldkit mandate trust)"
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(
            bytes.fromhex(seal["sig"]), f"{DOMAIN}\n{seal['at']}\n{seal['action']}".encode("utf-8"))
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return None, "the seal's signature is not valid"
    if pol.get("expires") == UNTIL_REVOKED:
        return pol, f"in force until the owner revokes it (signed {seal.get('at')}, key {seal.get('key')})"
    try:
        ends = date.fromisoformat(str(pol.get("expires")))
    except ValueError:
        return None, "the policy's expires is not a date"
    if (today or date.today()) > ends:
        return None, f"the model policy expired on {ends}: the owner signs it again"
    return pol, f"in force until {ends} (signed {seal.get('at')}, key {seal.get('key')})"


# ---- the ladder ----------------------------------------------------------------------------------------------------
CLIMB_TIERS = ("mid", "top")                 # the rungs above the worker tier (data: tiers, rungs, budget)


def spellings(model):
    """-> every spelling of the model in the one name list (fieldkit/lifecycle/modelnames.yaml, G10.5): the name as
    asked, the canonical id, the short id, the family, the aliases. Reads YAML, so the pre-tool hook calls it only once
    a signed policy is in force (a refused start with no policy loads no YAML)."""
    m = str(model or "").strip().lower()
    try:
        from . import modelnames
        e = modelnames.resolve(m)
        return [m] + [s for s in modelnames.spellings(e) if s and s != m] if e else [m]
    except Exception:                                   # the name list unreadable: the name as asked, nothing wider
        return [m]


def canonical(model):
    """-> the canonical model id (modelnames, G10.5) for logs and the digest; the name unchanged when not listed."""
    try:
        from . import modelnames
        return modelnames.canonical(model)
    except Exception:
        return str(model or "")


def tier_of(model, pol=None, resolve=False):
    """-> (tier, provider) for a model name from the policy's per-provider tier map (every agent: Claude, OpenAI/Codex,
    Gemini/Antigravity, Kiro, IBM Bob, Aggie; the local free tier), or (None, None). Highest tier first; a provider's
    "*" marks a whole provider (local) and matches no name here. resolve=True matches every spelling of the model
    in the one name list (spellings()), so `opus`, `opus-5-5` and `claude-opus-5-5` land on the same rung."""
    pol = pol if pol is not None else (_read_json(TEMPLATE) or {})
    m = str(model or "").lower()
    if not m:
        return None, None
    if resolve:
        for s in spellings(m):
            hit = tier_of(s, pol)
            if hit[0]:
                return hit
        return None, None
    for provider in unsupported_providers(pol):          # a provider whose tiers name no model: said, never skipped,
        if provider.lower() in m:                        # and never matched by another provider's names
            return UNSUPPORTED, provider
    for tier in ("top", "mid", "worker", "helper", "free"):
        for provider, names in ((pol.get("tiers") or {}).get(tier) or {}).items():
            if isinstance(names, list) and any(n != "*" and str(n).lower() in m for n in names):
                return tier, provider
    return None, None


UNSUPPORTED = "unsupported"


def unsupported_providers(pol=None):
    """-> the providers whose climb and worker tiers all list no model name (IBM Bob, Aggie until their names are
    known): their models are "unsupported: no model names known", never placed on another provider's tier."""
    pol = pol if pol is not None else (_read_json(TEMPLATE) or {})
    tiers = pol.get("tiers") or {}
    seen = {p for t in ("top", "mid", "worker") for p in (tiers.get(t) or {})}
    return sorted(p for p in seen if not any((tiers.get(t) or {}).get(p) for t in ("top", "mid", "worker", "helper")))


def tier_lines(pol=None):
    """The menu: every provider and tier, an empty one as 'unsupported: no model names known'."""
    pol = pol if pol is not None else (_read_json(TEMPLATE) or {})
    out = []
    for tier, row in (pol.get("tiers") or {}).items():
        for provider, names in row.items():
            if provider == "cost":
                continue
            out.append(f"  {tier:<6} {provider:<22} " + (", ".join(names) if names else
                                                          "unsupported: no model names known"))
    return out


def climbs(model, pol=None, resolve=False):
    """-> 'mid' | 'top' when the model is above the worker tier, else None."""
    t = tier_of(model, pol, resolve)[0]
    return t if t in CLIMB_TIERS else None


def _rung(pol, tier):
    for r in pol.get("rungs") or []:
        if isinstance(r, dict) and r.get("tier") == tier:
            return r
    return None


def _cost(pol, tier):
    try:
        return float(((pol.get("tiers") or {}).get(tier) or {}).get("cost") or 0)
    except (TypeError, ValueError):
        return 0.0


def tagged(text, tags):
    """-> the first tag the brief carries ([security], #security or a `tags:` line), or ''."""
    for t in tags or ():
        if re.search(TAG_RX.format(t=re.escape(str(t))), text or "", re.I | re.M):
            return str(t)
    return ""


def _parked_store():
    env = os.environ.get("FIELDKIT_PARKED_FILE")
    if env:
        return Path(env)
    from ..core import settings
    return Path(settings.state_root()) / "state" / "parked.json"


def red_rounds(text, branch="", store=None):
    """-> {branch: [round models]} for the branches the job names (branch_name, or a store branch named in the brief):
    the own red CI rounds `fieldkit ship ci-wait` counted (strikes and parked alike)."""
    d = _read_json(store or _parked_store()) or {}
    out = {}
    for part in ("strikes", "parked"):
        for b, rec in (d.get(part) or {}).items():
            if not isinstance(rec, dict) or not b:
                continue
            if b == branch or re.search(r"(?<![\w./-])" + re.escape(b) + r"(?![\w/-])", text or ""):
                out.setdefault(b, []).extend(str((r or {}).get("model") or "sonnet")
                                             for r in rec.get("rounds") or [] if isinstance(r, dict))
    return out


def _strikes_for(rung, rounds, pol=None):
    """-> the red rounds that count for this rung: all of them ("any"), or those that ran on the named tier."""
    on = str(rung.get("strikes_on") or "any")
    if on == "any":
        return len(rounds)
    return sum(1 for m in rounds if tier_of(m, pol)[0] == on)


def _log_rows(p):
    """Yield the rows of a JSONL log one at a time: a ledger that grew for months is never held whole."""
    try:
        for line in filecache.iter_lines(p):
            try:
                yield json.loads(line)
            except ValueError:
                continue
    except OSError:
        return


def spent(key, now=None):
    """-> (last 24 h, last 7 days) climbs to this rung: the larger count of the policy's own log and the spend ledger
    (a row removed from one does not reset the budget)."""
    now = time.time() if now is None else now
    best = (0, 0)
    try:
        spend = _state_dir() / SPEND_LEDGER
    except Exception:                                        # noqa: BLE001
        spend = None
    for p in (escalations_path(), spend):
        if p is None:
            continue
        day = week = 0
        for r in _log_rows(p):
            if r.get("verdict") != "policy-ladder" or r.get("rung") != key:
                continue
            age = now - float(r.get("epoch") or 0)
            if 0 <= age < 7 * 86400:
                week += 1
                day += age < 86400
        best = (max(best[0], day), max(best[1], week))
    return best


def _append(p, row):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def pr_states(branch):
    """-> the states of the PRs whose head is this branch (OPEN, MERGED, CLOSED), or None when GitHub cannot be asked.
    Tests replace this function."""
    from pathlib import Path
    from . import permanence                             # the one place that asks gh for the PRs of a branch
    prs = permanence._gh_prs(Path.cwd(), branch)
    return None if prs is None else [str(x.get("state") or "").upper() for x in prs]


def job_open(branch):
    """-> (open: bool, why). A job is its branch: its grant ends when the branch's PR merges or closes (a grant that
    outlived its job would be a hole). A branch with no PR yet is open; GitHub not answering is closed (fail closed)."""
    states = pr_states(branch)
    if states is None:
        return False, f"the state of {branch} on GitHub could not be read: no climb (fail closed)"
    if states and "OPEN" not in states:
        return False, f"the job {branch} is closed ({', '.join(sorted(set(states)))}): its grant ended"
    return True, ""


def _unsupported_row(model, provider, now=None):
    now = time.time() if now is None else now
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "epoch": now, "model": model,
           "provider": provider, "verdict": UNSUPPORTED, "why": "unsupported: no model names known"}
    for p in (escalations_path(), None):
        try:
            _append(p or (_state_dir() / SPEND_LEDGER), row)
        except OSError:
            pass


def decide(tool_input, now=None, today=None, trusted=None, store=None):
    """-> {"grant": bool, "rung", "why", "branch"} for a worker session asking for a premium model."""
    ti = tool_input or {}
    model = str(ti.get("model") or "")
    tier, provider = tier_of(model)
    if tier == UNSUPPORTED:
        _unsupported_row(model, provider, now)
        return {"grant": False, "rung": None, "branch": "",
                "why": f"{model}: unsupported: no model names known for {provider} (data: modelpolicy.default.json)"}
    pol, why = verify(today=today, trusted=trusted)
    if not pol:                                          # fail closed: no, expired or tampered policy = today's refusal
        return {"grant": False, "rung": climbs(model), "branch": "", "why": why}
    key = climbs(model, pol, resolve=True)               # every spelling, through the one name list (G10.5)
    if not key:
        return {"grant": False, "rung": None, "branch": "", "why": f"{model or 'no model'} is not a ladder rung"}
    rung = _rung(pol, key) if key else None
    if not rung:
        return {"grant": False, "rung": key, "branch": "", "why": f"the signed policy has no {key} rung"}
    text = " ".join(str(ti.get(k) or "") for k in ("prompt", "title", "description", "brief"))
    reason, branch = "", str(ti.get("branch_name") or "")
    tag = tagged(text, rung.get("tags"))
    if tag:
        reason = f"brief tagged {tag}"
        branch = branch or next(iter(red_rounds(text, branch, store)), "")
    else:
        need = int(rung.get("red_strikes") or 0)
        for b, rounds in red_rounds(text, branch, store).items():
            n = _strikes_for(rung, rounds, pol)
            if need and n >= need:
                reason, branch = f"{n} red CI rounds on {b} (counted on {rung.get('strikes_on', 'any')})", b
                break
    if not reason:
        return {"grant": False, "rung": key, "branch": branch,
                "why": f"no ladder reason for {key}: {rung.get('red_strikes')} red CI rounds of the job's own branch "
                       f"or a brief tag ({', '.join(rung.get('tags') or []) or 'none'}) is needed"}
    if branch:
        ok, closed = job_open(branch)
        if not ok:
            return {"grant": False, "rung": key, "branch": branch, "why": closed}
    cap = (pol.get("budget") or {}).get(key) or {}
    day, week = spent(key, now)
    if day >= int(cap.get("per_day") or 0) or week >= int(cap.get("per_week") or 0):
        return {"grant": False, "rung": key, "branch": branch,
                "why": f"the {key} budget is spent ({day}/{cap.get('per_day', 0)} today, "
                       f"{week}/{cap.get('per_week', 0)} this week)"}
    now = time.time() if now is None else now
    row = {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "epoch": now, "device": socket.gethostname(),
           "model": canonical(model), "rung": key, "provider": tier_of(model, pol, resolve=True)[1], "cost": _cost(pol, key), "tier": "premium",
           "role": "worker", "origin": "policy-ladder", "verdict": "policy-ladder", "job": branch or
           str(ti.get("title") or "")[:120], "branch": branch, "title": str(ti.get("title") or "")[:120], "why": reason}
    _append(escalations_path(), row)
    try:
        _append(_state_dir() / SPEND_LEDGER, row)
    except OSError:
        pass
    return {"grant": True, "rung": key, "branch": branch, "why": f"ladder: {key} for one job ({reason})"}


# ---- point 3: degrade, never halt ----------------------------------------------------------------------------------
def worker_choice(now=None):
    """-> {"model", "helper", "source"}: the standing worker choice, built on modelexception.standing() (G10.5): the
    owner's live `models allow` choice when there is one, else the policy's default worker and helper (Sonnet, Haiku).
    standing() answers None without reading YAML when no exception is on file, so the hook stays YAML-free."""
    try:
        from . import modelexception
        st = modelexception.standing(now)
    except Exception:
        st = None
    if st and st.get("model"):                        # display/degrade text only: names what the guard accepts, picks no job's model
        return {"model": st["model"], "helper": st.get("helper") or "claude-haiku-5-5",
                "source": f"models allow until {st.get('until')}"}
    try:                                              # P78: the active profile (fk profile use), JSON only
        from . import profiles
        a = profiles.read_active()
        r = ((a or {}).get("roles") or {}).get("claude")
        if r and r.get("executor"):
            return {"model": r["executor"], "helper": r.get("helper") or "claude-haiku-5-5",
                    "source": f"profile {a['mode']}"}
    except Exception:
        pass
    pol = _read_json(policy_path()) or _read_json(TEMPLATE) or {}
    return {"model": pol.get("default_worker") or "claude-sonnet-5-5", "helper": pol.get("helper") or "claude-haiku-5-5",
            "source": "policy default"}


def cheap_call(tool, ti):
    """-> the exact call to make instead: Sonnet for a worker session, Haiku for a helper."""
    helper = not str(tool or "").lower().endswith("start_session")
    st = worker_choice()
    model = st["helper" if helper else "model"]
    name = "Agent" if helper else "start_session"
    keep = {k: ti[k] for k in ("title", "description", "subagent_type", "initiation", "context") if ti.get(k)}
    args = ", ".join(f"{k}={json.dumps(str(v))[:60]}" for k, v in keep.items())
    return model, f"{name}({args + ', ' if args else ''}prompt=<the same prompt>, model=\"{model}\")"


def queue_wish(tool, ti, why, now=None):
    """The premium model a worker start asked for, for the owner's morning review. -> the row, or None (never raises;
    the same model and title the same day is one row)."""
    try:
        model = str(ti.get("model") or "")
        if not climbs(model) or not str(tool or "").lower().endswith("start_session"):
            return None
        now = time.time() if now is None else now
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        title = str(ti.get("title") or ti.get("description") or "")[:120]
        p = _state_dir() / WISHES
        for r in _log_rows(p):
            if r.get("day") == day and r.get("model") == model and r.get("title") == title:
                return r
        row = {"day": day, "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "model": model,
               "title": title, "why_refused": str(why)[:300], "started_on": cheap_call(tool, ti)[0]}
        _append(p, row)
        # Zero and the next agent read the agent ledger (fieldkit inbox ledger); never a question to the owner
        _append(_agent_ledger(), {"n": 0, "routed": "ledger", "kind": "premium-wish", "state": "ledger",
                                  "title": f"degraded start: {title or model} ran on {row['started_on']}",
                                  "why": f"asked for {model}; {str(why)[:200]}", "command": "", "files": [],
                                  "added": row["at"]})
        return row
    except Exception:                                        # noqa: BLE001 - the queue never stops the start
        return None


def agent_ledger_path():
    """= autopilot/inbox.ledger_file() (Zero's ledger; a test keeps them equal), without inbox's imports on the hook
    path."""
    return Path(os.environ.get("FIELDKIT_AUTOPILOT_STATE") or (Path.home() / ".fieldkit" / "autopilot")) / "agent-ledger.jsonl"


def degrade_text(tool, ti, why):
    model, call = cheap_call(tool, ti)
    wished = str(ti.get("model") or "")
    queued = (f" The wish for {wished} is queued for the owner's morning review (fieldkit review); the owner may "
              f"sign a standing policy (fieldkit models policy sign) or allow it for today (fieldkit models allow)."
              if climbs(wished) and str(tool or "").lower().endswith("start_session") else "")
    return f"{why} DEGRADE, do not stop: make this call now and carry on: {call}.{queued}"


def wishes(days=7, now=None):
    now = time.time() if now is None else now
    since = time.strftime("%Y-%m-%d", time.localtime(now - days * 86400))
    try:
        return [r for r in _log_rows(_state_dir() / WISHES) if str(r.get("day") or "") >= since]
    except Exception:                                        # noqa: BLE001
        return []


def escalations(days=1, now=None):
    now = time.time() if now is None else now
    return [r for r in _log_rows(escalations_path()) if 0 <= now - float(r.get("epoch") or 0) < days * 86400]


def wish_lines(days=1, now=None, lang="en"):
    """For `fieldkit review` (the morning digest): every climb since yesterday (job, reason, cost) and every premium
    start that was refused and ran on the cheap rung instead. Nothing here asks the owner anything."""
    from ..review_blocks import tell as _tell
    out = []
    ups = escalations(days, now)
    if ups:
        out += [_tell("po_head", "Model ladder climbs since yesterday ({n}, cost {cost:g} units); stop them all: fieldkit "
                      "models policy revoke", lang, n=len(ups), cost=sum(float(r.get("cost") or 0) for r in ups))]
        out += [_tell("po_row", "    {at} {rung} ({model}) for {job}: {why}, cost {cost}", lang, at=r.get("at"),
                      rung=r.get("rung"), model=r.get("model"), job=r.get("job"), why=r.get("why"), cost=r.get("cost"))
                for r in ups[-10:]]
    rows = wishes(days, now)
    if rows:
        out += [_tell("po_wish", "Premium models workers asked for and did not get (they ran on the cheap rung); a standing "
                      "answer: fieldkit models policy sign", lang)]
        out += [_tell("po_wish_row", "    {at} {model} for '{title}': {why}", lang, at=r.get("at"), model=r.get("model"),
                      title=r.get("title"), why=str(r.get("why_refused"))[:120])
                for r in rows[-10:]]
    return out


# ---- signing (the owner, once) -------------------------------------------------------------------------------------
def sign(src=None, confirm=None, isatty=None, prove=None, say=print, today=None, days=None):
    """The owner seals the policy (the local one, or the packaged template, or --file F) for valid_days (or --days N,
    or --until-revoked): the owner's choice, no cap."""
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1":
        say("REFUSED: the model policy is the owner's; never signed from inside an autopilot run")
        return 3
    src = Path(src) if src else TEMPLATE                  # the owner's own edited copy: --file F
    pol = _read_json(src)
    if not pol or not isinstance(pol.get("rungs"), list) or not isinstance(pol.get("budget"), dict):
        say(f"REFUSED: {src} is not a model policy (rungs and budget are needed)")
        return 2
    if days is not None:
        pol["valid_days"] = days
    if pol.get("valid_days") == UNTIL_REVOKED:
        pol["expires"] = UNTIL_REVOKED
    else:
        try:
            n = int(pol.get("valid_days") if pol.get("valid_days") is not None else 180)
        except (TypeError, ValueError):
            n = 0
        if n <= 0:
            say(f"REFUSED: valid_days is a number of days above 0, or {UNTIL_REVOKED!r}")
            return 2
        pol["expires"] = ((today or date.today()) + timedelta(days=n)).isoformat()
    if confirm is None:
        if not (isatty if isatty is not None else (sys.stdin is not None and sys.stdin.isatty())):
            say("REFUSED: signing the model policy needs the owner at a real terminal")
            return 3
        screen = ["", "SIGN the model policy?", "", "Workers start on Sonnet. Helpers stay Haiku.",
                  "A job climbs higher only by the policy's rules, inside its budget.", "", f"Ends: {pol['expires']}",
                  "", "Type list to read the steps and the budget.", ""]
        full = [json.dumps({k: pol[k] for k in ("rungs", "budget", "expires")}, indent=1)]
        confirm = asking.yes("Sign this policy? Type yes: ", screen, full, say=say)
    if not confirm:
        say("not signed")
        return 1
    raw = (json.dumps(pol, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    sha = _sha(raw)
    action = action_text(sha, pol["expires"])
    if prove is None:
        from .ownerproof import prove
    p = prove(action)
    if not p.get("ok"):
        say(f"REFUSED: {p.get('why')}")
        return 3
    folder().mkdir(parents=True, exist_ok=True)
    tmp = policy_path().with_suffix(".tmp")
    tmp.write_bytes(raw)
    heldfile.replace_quiet(tmp, policy_path())
    seal = {"sha256": sha, "key": p["key"], "sig": p["sig"], "at": p["at"], "action": action}
    seal_path().write_text(json.dumps(seal, indent=1) + "\n", encoding="utf-8")
    say(f"SIGNED: model policy in force until {pol['expires']} (key {p['key']}); revoke: fieldkit models policy revoke")
    return 0


def revoke(say=print):
    try:
        seal_path().unlink()
    except FileNotFoundError:
        say("no signed model policy")
        return 0
    say("REVOKED: the model policy grants nothing; worker sessions start on Sonnet")
    return 0


def status(now=None, today=None, trusted=None):
    pol, why = verify(today=today, trusted=trusted)
    out = {"in_force": bool(pol), "why": why, "rungs": [], "wishes": len(wishes(1, now)), "standing": worker_choice(now)}
    for r in (pol or {}).get("rungs") or []:
        day, week = spent(r.get("tier"), now)
        cap = ((pol or {}).get("budget") or {}).get(r.get("tier")) or {}
        out["rungs"].append({"key": r.get("tier"), "red_strikes": r.get("red_strikes"),
                             "strikes_on": r.get("strikes_on"), "tags": r.get("tags") or [],
                             "today": f"{day}/{cap.get('per_day', 0)}", "week": f"{week}/{cap.get('per_week', 0)}"})
    return out


def main(argv):
    """models policy sign [--file F] [--days N | --until-revoked] | show [--json] | revoke | wishes [--json]"""
    verb = argv[1] if len(argv) > 1 else ""
    if "--help" in argv or "-h" in argv:
        print(main.__doc__)
        return 0

    def opt(name):
        i = argv.index(name) if name in argv else -1
        return argv[i + 1] if 0 <= i < len(argv) - 1 else None

    if verb == "sign":
        days = UNTIL_REVOKED if "--until-revoked" in argv else opt("--days")
        if days not in (None, UNTIL_REVOKED):
            try:
                days = int(days)
            except ValueError:
                print("REFUSED: --days takes a whole number")
                return 2
        return sign(opt("--file"), days=days)
    if verb == "revoke":
        return revoke()
    if verb in ("show", "status", ""):
        s = status()
        if "--json" in argv:
            print(json.dumps(s, indent=1))
            return 0
        print(("IN FORCE: " if s["in_force"] else "NOT IN FORCE: ") + s["why"])
        for r in s["rungs"]:
            print(f"  {r['key']}: {r['red_strikes']} red rounds on {r['strikes_on']} or tags {r['tags']}; "
                  f"budget used today {r['today']}, this week {r['week']}")
        st = s["standing"]
        print(f"workers start on {st['model']}, helpers on {st['helper']} ({st['source']})")
        print(f"premium wishes since yesterday: {s['wishes']} (fieldkit models policy wishes)")
        print("tiers per provider:")
        for line in tier_lines():
            print(line)
        return 0
    if verb == "wishes":
        rows = wishes()
        if "--json" in argv:
            print(json.dumps(rows, indent=1))
        elif not rows:
            print("no premium wishes in the last 7 days")
        for r in rows if "--json" not in argv else []:
            print(f"{r.get('at')} {r.get('model')} for '{r.get('title')}' -> ran on {r.get('started_on')}")
        return 0
    print(main.__doc__)
    return 2


_agent_ledger = agent_ledger_path              # tests replace this name (tests/conftest.py), never the real ledger
