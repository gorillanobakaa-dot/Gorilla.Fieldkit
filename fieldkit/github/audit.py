"""`fieldkit github audit`: every setting of a repository that touches throughput or approvals, against the speed
profile in speed.yaml. Read only. Names each setting that costs speed or needs a person, says why, and gives the
combined effect in merges per day. A setting speed.yaml does not know is listed as "unknown: analyze"."""
import statistics
from datetime import datetime

from . import engine, ghdocs
from .engine import GhError

PROFILE_DEFAULT = "long-horizon"
_COST_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3, "blocks": 4}


def speed():
    return engine._load("speed.yaml")


def _dig(obj, dotted):
    for k in dotted.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


class Reader:
    """Reads each setting once; every call that fails is 'not set' (None), never an error."""

    def __init__(self, repo, st=None, shared=None):
        self.repo = repo
        self.shared = shared if shared is not None else {}   # run-wide: the signed-in user is asked once
        self.st = st or engine.read_state(repo)
        self.vals = engine.values(self.st)
        self.owner = repo.split("/")[0]
        self._cache = {}
        self.failed = []   # G19.323: each read that failed, with GitHub's words (said as NOT READ, never as absent)

    def get(self, path):
        path = path.format(repo=self.repo, default=self.st["default"], owner=self.owner)
        if path not in self._cache:
            self._cache[path] = engine._try("GET", path, failed=self.failed)
        return self._cache[path]

    def rule(self, typ):
        return [x for x in engine._rules(self.st) if x.get("type") == typ]

    def read(self, entry):
        r = entry["read"]
        if "engine" in r:
            return self.vals.get(r["engine"])
        if "info" in r:
            return _dig(self.st["info"], r["info"])
        if "rule" in r:
            return bool(self.rule(r["rule"]))
        if "rule_param" in r:
            typ, key = r["rule_param"].split(".", 1)
            for x in self.rule(typ):
                v = (x.get("parameters") or {}).get(key)
                if v is not None:
                    return v
            return None
        d = self.get(r["api"])
        return _dig(d, r["field"]) if isinstance(d, dict) else None

    def ci_minutes(self, assumed):
        """Median minutes of the last successful workflow runs, or the assumed number."""
        d = self.get("repos/{repo}/actions/runs?per_page=30&status=success")
        mins = []
        for run in (d or {}).get("workflow_runs", []) if isinstance(d, dict) else []:
            try:
                a = datetime.fromisoformat(run["run_started_at"].replace("Z", "+00:00"))
                b = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
                mins.append((b - a).total_seconds() / 60)
            except (KeyError, ValueError, AttributeError):
                continue
        if mins:
            return max(1.0, round(statistics.median(mins), 1)), "measured from the last %d runs" % len(mins)
        return float(assumed), "no recent run to measure, so assumed"

    def concurrency(self, table):
        if "user" not in self.shared:
            self.shared["user"] = engine._try("GET", "user", failed=self.failed)
        me = self.shared["user"]
        if isinstance(me, dict) and me.get("login") == self.owner:
            plan = ((me.get("plan") or {}).get("name") or "free").lower()
            return table.get(plan, table["free"]), f"plan '{plan}'"
        if self.failed and me is None:   # G19.323: a failed read is NOT READ, not "not readable"
            return table["free"], "at least; NOT READ (GitHub did not answer for the signed-in user; retry next pass)"
        return table["free"], "at least; this owner's plan is not readable"


def satisfied(value, wanted):
    if wanted == "ran-on-main":
        return bool(value)
    if wanted in (False, 0, None):
        return value in (None, False, 0, "", [])
    return value == wanted


def _unknown(rd, data):
    n = data["neutral"]
    known_repo = set(n["repo_fields"])
    known_repo |= {e["read"]["info"].split(".")[0] for e in data["settings"].values() if "info" in e["read"]}
    out = []
    for k, v in sorted(rd.st["info"].items()):
        if k.startswith(("allow_", "has_", "delete_", "web_commit", "use_", "merge_commit", "squash_merge")) \
                and k not in known_repo:
            out.append((f"repository field {k}", v))
    for k, v in sorted((rd.st["info"].get("security_and_analysis") or {}).items()):
        if k not in n["security_fields"]:
            out.append((f"security setting {k}", v))
    for path, known, label in (("repos/{repo}/actions/permissions", n["actions_permission_fields"], "Actions setting"),
                               ("repos/{repo}/actions/permissions/workflow", n["workflow_fields"], "Actions workflow setting")):
        d = rd.get(path)
        for k, v in sorted((d or {}).items()) if isinstance(d, dict) else []:
            if k not in known:
                out.append((f"{label} {k}", v))
    seen = set()
    for r in rd.st["rulesets"]:
        for x in r.get("rules") or []:
            t = x.get("type")
            if t and t not in n["rule_types"] and t not in seen:
                seen.add(t)
                out.append((f"ruleset rule type {t}", x.get("parameters")))
    return out


def audit_repo(repo, profile=PROFILE_DEFAULT, st=None, reader=None, shared=None):
    """-> dict: gaps (each with why and cost), unknown, measured numbers and the combined effect. Read only."""
    data = speed()
    rd = reader or Reader(repo, st, shared)
    if profile not in {p for e in data["settings"].values() for p in (e.get("wanted") or {})} | {PROFILE_DEFAULT}:
        raise SystemExit(f"unknown profile '{profile}' in speed.yaml")
    ci, ci_how = rd.ci_minutes(data["assumptions"]["ci_minutes"])
    conc, conc_how = rd.concurrency(data["assumptions"]["concurrent_jobs"])
    per_run = int(1440 // ci)
    gaps, ok, report_only = [], [], []
    for sid, e in data["settings"].items():
        val = rd.read(e)
        w = (e.get("wanted") or {}).get(profile, "keep")
        item = {"id": sid, "title": e["title"], "now": val, "wanted": w, "cost": e["verdict"]["cost"],
                "person": e["verdict"]["person"], "unattended": e["verdict"]["unattended"], "cap": e["verdict"]["cap"],
                "effect": e["verdict"]["effect"], "what": e["effect"], "hard": bool(e.get("hard")),
                "source": e["source"], "set": e.get("set")}
        if sid == "actions_cache":
            lim = e["limit_bytes"]
            if isinstance(val, (int, float)) and val > 0.9 * lim:
                item.update(wanted="under 90% full", now=f"{val / lim:.0%} full")
                gaps.append(item)
            else:
                ok.append(sid)
            continue
        if w == "keep":
            report_only.append(item)
            continue
        if val is None and w not in (False, 0, None):
            report_only.append(item)      # the repository does not report it (no admin rights, older plan): no claim
            continue
        if satisfied(val, w):
            ok.append(sid)
            continue
        if e["verdict"]["cap"] == "batch":
            item["batch"] = int(rd.read({"read": {"rule_param": "merge_queue.max_entries_to_merge"}}) or 1)
        gaps.append(item)
    gaps.sort(key=lambda g: -_COST_ORDER[g["cost"]])
    caps = []
    for g in gaps:
        if g["cap"] == "serial":
            caps.append(per_run)
        elif g["cap"] == "person":
            caps.append(0)
        elif g["cap"] == "batch":
            caps.append(per_run * g["batch"])
    states = {**{i: "ok" for i in ok}, **{g["id"]: "gap" for g in gaps}}
    queue = next((g.get("batch") for g in gaps if g["id"] == "merge_queue"), None)
    together = [{"id": x["id"], "cap": x["cap"], "effect": x["effect"], "docs": x["docs"]}
                for x in ghdocs.interactions(states, queue)]       # G12.7: settings checked together, effects.yaml
    best = per_run * conc
    now = min(caps) if caps else best
    return {"repo": repo, "profile": profile, "ci_minutes": ci, "ci_how": ci_how, "concurrent_jobs": conc,
            "concurrent_how": conc_how, "merges_per_day_now": min(now, best), "merges_per_day_profile": best,
            "capped_by": [g["id"] for g in gaps if g["cap"] in ("serial", "person", "batch")],
            "gaps": gaps, "together": together, "findings": [m["text"] for m in engine.find_mistakes(rd.st) if m["id"] == "check-not-on-prs"],
            "unknown": [{"what": a, "value": b} for a, b in _unknown(rd, data)],
            "report_only": [{"id": i["id"], "title": i["title"], "now": i["now"]} for i in report_only],
            "ok": ok, "needs_person": sorted({g["id"] for g in gaps if g["person"]})}


def _fmt(v):
    return "not set" if v in (None, "") else ("on" if v is True else "off" if v is False else str(v))


def render(r):
    L = [f"{r['repo']}   profile: {r['profile']}",
         f"  One CI run takes about {r['ci_minutes']:g} min - {r['ci_how']}; GitHub runs {r['concurrent_jobs']} jobs at once - {r['concurrent_how']}."]
    if not r["gaps"]:
        L.append("  Nothing here costs speed or needs a person.")
    for g in r["gaps"]:
        tag = "SAFETY OFF" if g["hard"] else f"costs speed: {g['cost']}" + (", needs a person" if g["person"] else "")
        L.append(f"  - {g['title']}: now {_fmt(g['now'])}, wanted {_fmt(g['wanted'])}   [{tag}]\n"
                 f"      Why: {g['what']} {g['effect']}\n      Source: {g['source']}")
    for f in r.get("findings") or []:
        L.append(f"  - BLOCKS EVERY PR: {f}")
    for u in r["unknown"]:
        L.append(f"  - unknown: analyze {u['what']} (now {_fmt(u['value'])}); add it to fieldkit/github/speed.yaml")
    for t in r.get("together") or []:
        L.append(f"  - TOGETHER ({t['id']}): {t['effect']}   [GitHub says: fk gh docs {t['docs'][0]}]")
    L.append("  Merges actually made, measured: `fk gh speed` (read that first; the ceiling below is only a limit).")
    if r["capped_by"]:
        L.append(f"  Combined: with these {len(r['capped_by'])} on ({', '.join(r['capped_by'])}), at most "
                 f"a ceiling of {r['merges_per_day_now']} merges per day unattended (the settings' limit, not a measurement); with the profile, a ceiling of {r['merges_per_day_profile']}. The real count: `fk gh speed`.")
    else:
        L.append(f"  Combined: settings do not cap merges; the ceiling is {r['merges_per_day_profile']} per day (a limit, not a measurement; the real count: `fk gh speed`).")
    L.append("  NEXT: " + ("fieldkit github apply " + r["profile"] if r["gaps"] else "nothing to do"))
    return "\n".join(L)


def list_repos():
    rc, out, err = engine._exec(["gh", "repo", "list", "--limit", "1000", "--no-archived", "--json", "nameWithOwner"])
    if rc != 0:
        raise GhError((err or out).strip())
    import json
    return [x["nameWithOwner"] for x in json.loads(out or "[]")]


def run(repo=None, all_repos=False, profile=PROFILE_DEFAULT):
    repos = list_repos() if all_repos else [repo]
    res, shared = [], {}
    for rp in repos:
        try:
            res.append(audit_repo(rp, profile, shared=shared))
        except GhError as e:
            res.append({"repo": rp, "error": e.text, "gaps": [], "unknown": []})
    return res
