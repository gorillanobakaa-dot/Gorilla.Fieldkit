"""`fieldkit github audit`: every setting of a repository that touches throughput or approvals, against the speed
profile in speed.yaml. Read only. Names each setting that costs speed or needs a person, says why, and gives the
combined effect in merges per day. A setting speed.yaml does not know is listed as "unknown: analyze"."""
import statistics
from datetime import datetime

from . import engine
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

    def __init__(self, repo, st=None):
        self.repo = repo
        self.st = st or engine.read_state(repo)
        self.vals = engine.values(self.st)
        self.owner = repo.split("/")[0]
        self._cache = {}

    def get(self, path):
        path = path.format(repo=self.repo, default=self.st["default"], owner=self.owner)
        if path not in self._cache:
            self._cache[path] = engine._try("GET", path)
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
        me = engine._try("GET", "user")
        if isinstance(me, dict) and me.get("login") == self.owner:
            plan = ((me.get("plan") or {}).get("name") or "free").lower()
            return table.get(plan, table["free"]), f"plan '{plan}'"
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


def audit_repo(repo, profile=PROFILE_DEFAULT, st=None, reader=None):
    """-> dict: gaps (each with why and cost), unknown, measured numbers and the combined effect. Read only."""
    data = speed()
    rd = reader or Reader(repo, st)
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
    numbered = [n for n in rd.vals.get("required_checks") or [] if engine.NUMBERED.search(n)]
    if numbered:          # settings that are fine alone and block together: the workflow plans fewer shards than required
        gaps.append({"id": "required_checks_numbered", "title": "Required checks name single shards",
                     "now": ", ".join(numbered), "wanted": "only checks every pull request reports",
                     "what": "A pull request that runs fewer shards never reports these names.",
                     "effect": "It stays BLOCKED for ever, even with every run green (every merge, 2026-12-13).",
                     "source": "https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks",
                     "hard": False, "cost": "blocks", "person": True, "cap": "person", "set": None})
    gaps.sort(key=lambda g: -_COST_ORDER[g["cost"]])
    caps = []
    for g in gaps:
        if g["cap"] == "serial":
            caps.append(per_run)
        elif g["cap"] == "person":
            caps.append(0)
        elif g["cap"] == "batch":
            caps.append(per_run * g["batch"])
    best = per_run * conc
    now = min(caps) if caps else best
    return {"repo": repo, "profile": profile, "ci_minutes": ci, "ci_how": ci_how, "concurrent_jobs": conc,
            "concurrent_how": conc_how, "merges_per_day_now": min(now, best), "merges_per_day_profile": best,
            "capped_by": [g["id"] for g in gaps if g["cap"] in ("serial", "person", "batch")],
            "gaps": gaps, "unknown": [{"what": a, "value": b} for a, b in _unknown(rd, data)],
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
    for u in r["unknown"]:
        L.append(f"  - unknown: analyze {u['what']} (now {_fmt(u['value'])}); add it to fieldkit/github/speed.yaml")
    if r["capped_by"]:
        L.append(f"  Combined: with these {len(r['capped_by'])} on ({', '.join(r['capped_by'])}), at most "
                 f"{r['merges_per_day_now']} merges per day unattended; with the profile, up to {r['merges_per_day_profile']}.")
    else:
        L.append(f"  Combined: settings do not cap merges; up to {r['merges_per_day_profile']} per day.")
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
    res = []
    for rp in repos:
        try:
            res.append(audit_repo(rp, profile))
        except GhError as e:
            res.append({"repo": rp, "error": e.text, "gaps": [], "unknown": []})
    return res
