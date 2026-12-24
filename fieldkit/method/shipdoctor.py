"""Repository settings as data, and the fast path's numbers (plan G11.45).

    fieldkit ship doctor                     this repository against fieldkit/desk/github-settings.yaml; adds protection
                                             under the mandate, asks the owner (inbox) for anything that removes it
    fieldkit ship doctor --all               every repository of the account (not archived, not forks)
    fieldkit ship doctor --check             read only: say the differences, change nothing
    fieldkit ship doctor --slug R --loosen   at the owner's terminal only: apply what removes protection, asked one by one
    fieldkit ship numbers [--days N]         merges per day, minutes from green to merged, CI minutes per PR, conflicts

A required check name that nothing recent reports (main's latest commits, recent pull requests) blocks every merge:
it is reported (exit 3), never added, and its removal is the owner's.

Exit 0 the repository matches (or could not be read: said, never a stop), 3 differences remain, 2 bad usage.
No model. Every GitHub call goes through fieldkit.github.engine (gh).
"""
import argparse
import base64
import calendar
import fnmatch
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


from fieldkit import proc as fkproc

from ..github import engine
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).resolve().parents[1] / "desk" / "github-settings.yaml"
QUEUE_NA = ("not-available (personal account): GitHub refused it on a repository owned by a user "
            "(HTTP 422); see https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/"
            "configuring-pull-request-merges/managing-a-merge-queue")
TAG_RULESET = "Fieldkit tags"
TAG_RULES = ("deletion", "update")
ON_MEANS_PROTECTED = ("checks_up_to_date", "block_deletion", "block_force_push", "linear_history", "pr_required",
                      "tag_protection", "secret_scanning", "push_protection", "dismiss_stale", "resolve_conversations",
                      "last_push_approval", "code_owner_review")
# required checks first: auto-merge is switched on only once something must be green
ORDER = ("required_checks", "block_deletion", "block_force_push", "tag_protection", "checks_up_to_date",
         "delete_branch_on_merge", "auto_merge", "merge_queue", "pages")


def policy(path=None):
    return load_yaml(Path(path or DATA).read_text(encoding="utf-8")) or {}


_ME = []


def me():
    """-> the GitHub login gh is signed in as ("" when unknown); read once per process."""
    if not _ME:
        try:
            _ME.append(str((engine.api("GET", "user") or {}).get("login") or ""))
        except Exception:  # noqa: BLE001 - no gh, no network: no "@me" repositories
            _ME.append("")
    return _ME[0]


def managed(slug, pol=None, login=None):
    """True when slug matches a `repos` pattern. "@me/*" is the signed-in account, so a new user's own repositories
    get the safe settings too (2026-12-11: the strict setting held every PR; no account name in public data)."""
    pats = (pol or policy()).get("repos") or []
    if not slug:
        return False
    out = []
    for p in pats:
        p = str(p)
        if p.lower().startswith("@me/"):
            who = me() if login is None else login
            if not who:
                continue
            p = who + p[3:]
        out.append(p)
    return any(fnmatch.fnmatch(slug.lower(), p.lower()) for p in out)


def wanted(slug, pol=None, checks=None):
    pol = pol or policy()
    want = dict(pol.get("defaults") or {})
    for pat, extra in (pol.get("overrides") or {}).items():
        if fnmatch.fnmatch(slug.lower(), str(pat).lower()):
            want.update(extra or {})
    if want.get("required_checks") == "both-os":
        from .ship import expected_contexts
        want["required_checks"] = list(checks or expected_contexts(slug))
    return {k: v for k, v in want.items() if v is not None}


def tag_protected(st):
    """True when active tag rulesets forbid both deleting and moving a tag."""
    have = {x.get("type") for r in st.get("rulesets") or [] if r.get("target") == "tag" and r.get("enforcement") == "active"
            for x in r.get("rules") or []}
    return "deletion" in have and bool(have & {"update", "non_fast_forward"})


def _memo(repo, key, ready=None):
    """The answer kept for one workflow listing (names and blob shas): read it with ready=None, else write it."""
    f = stamp_file(repo).with_suffix(".mgready")
    try:
        if ready is None:
            saved = json.loads(f.read_text(encoding="utf-8"))
            return bool(saved["ready"]) if saved.get("key") == key else None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"key": key, "ready": ready}), encoding="utf-8")
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return None


def _workflow_files(api, repo, branch):
    files = api("GET", f"repos/{repo}/contents/.github/workflows?ref={branch}")
    return [f for f in files if isinstance(f, dict) and str(f.get("name", "")).endswith((".yml", ".yaml"))] \
        if isinstance(files, list) else []


def _reads_merge_group(api, repo, branch, files):
    for f in files:
        raw = api("GET", f"repos/{repo}/contents/{f['path']}?ref={branch}")
        if "merge_group" in base64.b64decode((raw or {}).get("content", "")).decode("utf-8", "replace"):
            return True
    return False


def merge_group_ready(repo, branch="main", api=None):
    """True when a workflow file on the default branch runs on `merge_group`: only then may the merge queue be on, because
    the queue waits for the required checks to run on its own group (G12.2). One listing call; the file reads are
    skipped when the listing (names and blob shas) is the one the last answer was made from (G19.84)."""
    api = api or engine.api
    try:
        files = _workflow_files(api, repo, branch)
        keyed = all(f.get("sha") for f in files)
        key = hashlib.sha256(json.dumps(sorted((f.get("path", ""), f.get("sha", "")) for f in files)).encode()).hexdigest()
        kept = _memo(repo, key) if keyed else None
        if kept is not None:
            return kept
        ready = _reads_merge_group(api, repo, branch, files)
        if keyed:
            _memo(repo, key, ready)
        return ready
    except (engine.GhError, KeyError, TypeError, ValueError):
        return False


def pr_checks(repo, api=None):
    """-> the check names that ran on recent pull request heads. Only these may be required: a name that runs only on
    main would leave every pull request waiting forever."""
    api = api or engine.api
    names = set()
    try:
        prs = api("GET", f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=5")
        for p in prs if isinstance(prs, list) else []:
            r = engine.check_runs(api, repo, p["head"]["sha"])
            names |= {c["name"] for c in (r or {}).get("check_runs") or []}
    except (engine.GhError, KeyError, TypeError):
        return names
    return names


def decided(pol=None):
    """-> {setting id: value} of the standing owner decisions in the settings file (also names the decision's date)."""
    out = {}
    for d in (pol or policy()).get("owner_decisions") or []:
        if isinstance(d, dict) and d.get("id") and "value" in d:
            out[str(d["id"])] = d["value"]
    return out


def plan(st, want, ran_on_prs, owner_decided=None, unreported=None, queue_ready=True):
    """-> [{id, current, wanted, kind, why}], only what differs. kind: adds (applied under the mandate), loosens (the
    owner's), blocked (would stall or merge unchecked: said, never applied). unreported: engine.unreported_required."""
    cur = dict(engine.values(st), tag_protection=tag_protected(st), pages=bool(st["info"].get("has_pages")))
    out, have = [], set(cur.get("required_checks") or [])
    checks_after = set(have)
    unreported = unreported or {}
    stale = sorted(have & set(unreported))
    if stale and "required_checks" not in want:
        want = dict(want, required_checks=[])
    for sid in sorted(want, key=lambda s: ORDER.index(s) if s in ORDER else len(ORDER)):
        w, c, kind, why = want[sid], cur.get(sid), "adds", ""
        if sid == "required_checks":
            missing = [n for n in w if n not in have]
            if not missing and not stale:
                continue
            never = [n for n in missing if n not in ran_on_prs or n in unreported]
            w = sorted(have | set(missing))               # only ever added to: a check already required stays
            if stale:                                     # blocks every merge now; removing it is the owner's
                w = sorted((have | set(missing) - set(never)) - set(stale))
                why = "; ".join(f"'{n}' {unreported[n]}" for n in stale) + ": every pull request waits forever"
                kind = "loosens" if w else "blocked"
                checks_after = set()
            elif never:
                kind, why = "blocked", (f"{', '.join(never)} never ran on a pull request here: requiring it would "
                                        "leave every pull request waiting forever")
            else:
                checks_after = set(w)
        elif engine.same(c, w):
            continue
        elif sid in ON_MEANS_PROTECTED and c and not w and sid in (owner_decided or {}) \
                and engine.same(owner_decided[sid], w):
            kind, why = "decided", "standing owner decision (owner_decisions in the settings file)"
        elif sid in ON_MEANS_PROTECTED and c and not w:
            kind, why = "loosens", "this removes a protection"
        elif sid == "merge_queue" and w and not queue_ready:
            kind, why = "blocked", "no workflow on the default branch has the merge_group trigger: the queue would wait for checks that never run"
        elif sid == "merge_queue" and w and not set(want.get("required_checks") or have) <= (checks_after | have):
            kind, why = "blocked", "the required checks are not in place yet"
        elif sid == "auto_merge" and w and not set(want.get("required_checks") or ["?"]) <= checks_after:
            kind, why = "blocked", "both OS checks are not required: auto-merge would merge before CI ends"
        out.append({"id": sid, "current": c, "wanted": w, "kind": kind, "why": why})
    return out


def covered(slug):
    """True when a mandate in force here names this repository."""
    try:
        from ..mandate import jobs
        return jobs.mandate_for(slug.split("/")[-1]) is not None
    except Exception:  # noqa: BLE001 - an unreadable mandate never opens anything
        return False


def set_one(slug, sid, value):
    """Change one setting and read it back. -> '' or why it is not in force."""
    try:
        if sid == "pages":                                # G16.4: publish site/ by the pages workflow
            if value:
                engine.api("POST", f"repos/{slug}/pages", {"build_type": "workflow"})
            return "" if bool(engine.read_state(slug)["info"].get("has_pages")) == bool(value) else \
                "GitHub does not report Pages after the change"
        if sid == "tag_protection":
            engine.api("POST", f"repos/{slug}/rulesets", {
                "name": TAG_RULESET, "target": "tag", "enforcement": "active", "bypass_actors": [],
                "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}},
                "rules": [{"type": t} for t in TAG_RULES]})
            return "" if tag_protected(engine.read_state(slug)) else "GitHub does not report it after the change"
        engine.set_value(engine.read_state(slug), sid, value)
        now = engine.values(engine.read_state(slug)).get(sid)
    except engine.GhError as e:
        return e.text[:300]
    return "" if engine.same(now, value) else f"GitHub now reports {engine.fmt(now)}"


def _inbox(title, why, command):
    from ..autopilot import inbox
    return inbox.add(title, why, command, kind="hardline", explain=dict(
        project="Fieldkit", plain=title,
        approve_effect="The GitHub setting is changed as the command says.",
        leave_effect="The setting stays as it is and the release check keeps reporting it."))


def _tell_zero(text):
    from ..zero import net
    seat = net.zero_of(net.load_net())
    if seat:
        net.send(f"gh-doctor@{net.machine()}", text, to=seat)


def ask_owner(slug, loose, inbox=_inbox, tell=_tell_zero):
    """ONE owner inbox item per repository for everything that removes protection (the same title updates it)."""
    title = f"GitHub settings: {slug} is stricter than the settings file"
    why = "; ".join(f"{c['id']} is {engine.fmt(c['current'])}, wanted {engine.fmt(c['wanted'])}"
                    + (f" ({c['why']})" if c["id"] == "required_checks" else "") for c in loose)
    item = inbox(title, why + ". Removing a protection is the owner's.", f"fieldkit ship doctor --slug {slug} --loosen")
    if isinstance(item, dict) and item.get("n") and not item.get("repeats"):
        try:
            tell(f"Inbox {item['n']} (hardline): {title}. {why}")
        except Exception:  # noqa: BLE001 - the inbox item stands
            pass
    return item


def doctor(slug, change=True, covered_fn=covered, inbox=_inbox, tell=_tell_zero, pol=None, setter=set_one, checks=None):
    """-> {slug, ok, state, changes, applied, failed}. Never raises for GitHub trouble. checks: the names a bootstrap
    proved green on both systems (ship push --auto), required instead of the default names."""
    pol = pol or policy()
    rep = {"slug": slug, "ok": True, "state": "matches", "changes": [], "applied": [], "failed": []}
    if not managed(slug, pol):
        if any(str(p).lower().startswith("@me/") for p in pol.get("repos") or []) and not me():
            return dict(rep, state="not-checked", error="gh is not signed in, so @me (your own repositories) is unknown")
        return dict(rep, state="not-managed")
    try:
        st = engine.read_state(slug)
    except engine.GhError as e:
        return dict(rep, state="not-checked", error=e.text[:300])
    info = st["info"]
    if info.get("fork") or info.get("archived"):
        return dict(rep, state="not-managed")
    want = wanted(slug, pol, checks)
    if want.get("merge_queue") and (info.get("owner") or {}).get("type") == "User":
        want = {k: v for k, v in want.items() if k != "merge_queue"}      # never call the API for it
        rep["not_available"] = [f"merge_queue: {QUEUE_NA}"]
    have = set(engine.values(st)["required_checks"])
    need_ran = "required_checks" in want and not set(want["required_checks"]) <= have
    bad = engine.unreported_required(st, sorted(have | set(want.get("required_checks") or [])))
    qr = merge_group_ready(slug, st.get("default") or "main") if want.get("merge_queue") and not engine.values(st).get("merge_queue") else True
    changes = plan(st, want, pr_checks(slug) if need_ran else set(), decided(pol), bad, qr)
    rep["changes"] = changes
    if not changes:
        return rep
    admin = change and bool((info.get("permissions") or {}).get("admin"))
    may = admin and covered_fn(slug)
    todo = [c for c in changes if (c["kind"] == "adds" and may) or (c["kind"] == "decided" and admin)]
    if todo:
        engine.write_snapshot(st, "fast-path")            # `fieldkit github undo latest` puts it back
        for c in changes:
            if c not in todo:
                continue
            bad = setter(slug, c["id"], c["wanted"])
            rep["failed" if bad else "applied"].append(f"{c['id']}: {bad}" if bad else c["id"])
            if bad and c["id"] == "required_checks":
                break                                     # without them auto-merge must not be switched on
    loose = [c for c in changes if c["kind"] == "loosens"]
    if loose and change:
        rep["inbox"] = ask_owner(slug, loose, inbox, tell).get("n")
    left = [c for c in changes if c["id"] not in rep["applied"]]
    return dict(rep, ok=not left, state="differs" if left else "fixed")


def review_approved():
    """True when fk review passed its one-shot approval token (written only at the owner's terminal, used once)."""
    import os
    from ..core.settings import state_root
    tok = os.environ.get("FK_REVIEW_APPROVED", "")
    p = state_root() / "state" / "review-approval.token"
    try:
        ok = bool(tok) and p.read_text(encoding="utf-8").strip() == tok
        if ok:
            p.unlink()
        return ok
    except OSError:
        return False


def loosen(slug, ask=input, out=print, owner=None, setter=set_one, pol=None, yes=False):
    """The owner's door: apply what removes protection, one yes each, at a real terminal only. `yes` (fk review's
    --yes) answers every question with the owner's ONE approve, and only with fk review's token (owner 2026-12-18)."""
    if yes and review_approved():
        ask, owner = (lambda *_: "y"), (lambda: True)
    if owner is None:
        from ..buildh import task
        owner = task.owner_terminal
    if not owner():
        out("REFUSED: removing a protection is the owner's, at the owner's own terminal.")
        return 1
    st = engine.read_state(slug)
    bad_names = engine.unreported_required(st, engine.values(st)["required_checks"])
    loose = [c for c in plan(st, wanted(slug, pol), set(), decided(pol), bad_names)
             if c["kind"] in ("loosens", "decided")]
    if not loose:
        out(f"{slug}: nothing stricter than the file. Nothing to change.")
        return 0
    engine.write_snapshot(st, "fast-path-loosen")
    bad = 0
    for c in loose:
        if ask(f"{slug}: {c['id']} {engine.fmt(c['current'])} -> {engine.fmt(c['wanted'])}. Apply? [y/N]: ").strip().lower() != "y":
            out("  skipped")
            continue
        why = setter(slug, c["id"], c["wanted"])
        out(f"  FAILED: {why}" if why else "  done and verified")
        bad += bool(why)
    return 3 if bad else 0


def lines(r):
    if r["state"] == "not-checked":
        return [f"{r['slug']}: not checked ({r.get('error', '')[:160]})"]
    if r["state"] in ("matches", "not-managed"):
        return [f"{r['slug']}: {r['state']}"]
    out = [f"{r['slug']}: {r['state']}"]
    for c in r["changes"]:
        if c["id"] in r["applied"]:
            out.append(f"  applied and verified: {c['id']} = {engine.fmt(c['wanted'])}")
            continue
        tail = {"adds": "adds protection, not applied (check only, no admin, or no mandate)",
                "loosens": f"the owner's (inbox {r.get('inbox') or '-'})"}.get(c["kind"], c["why"])
        if c["id"] == "required_checks" and c["kind"] == "loosens":
            tail = f"{c['why']}; {tail}"
        out.append(f"  {c['id']}: is {engine.fmt(c['current'])}, wanted {engine.fmt(c['wanted'])}; {tail}")
    out += [f"  FAILED {f}" for f in r["failed"]]
    return out


def all_slugs():
    argv = ["gh", "repo", "list", "--no-archived", "--source", "--limit", "200", "--json", "nameWithOwner"]
    rc, out, err = engine._exec(argv)
    if rc:
        raise engine.GhError((err or out).strip())
    return [r["nameWithOwner"] for r in json.loads(out or "[]")]


# ---- when: ship push and the keeper start it in the background, once per every_h ------------------------------------
def stamp_file(slug):
    root = os.environ.get("FIELDKIT_GITHUB_DOCTOR_DIR") or str(Path.home() / ".fieldkit" / "github-doctor")
    return Path(root) / (slug.replace("/", "__") + ".stamp")


def start_if_stale(slug, argv_tail, now=None, spawn=None, pol=None):
    """Run `ship doctor` detached when the last start for `slug` is older than every_h; a push never waits for it.
    Nothing starts inside an autopilot run (it has no GitHub login). -> True when started."""
    now = time.time() if now is None else now
    f = stamp_file(slug)
    try:
        if os.environ.get("FIELDKIT_AUTOPILOT") == "1" or os.environ.get("FIELDKIT_NO_GH_DOCTOR"):
            return False
        every = float((pol or policy()).get("every_h", 24)) * 3600
        if f.is_file() and now - f.stat().st_mtime < every:
            return False
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        os.utime(f, (now, now))
        argv = [sys.executable, "-m", "fieldkit", "ship", "doctor", *argv_tail]
        if spawn:
            spawn(argv)
            return True
        kw = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if os.name == "nt":
            kw["creationflags"] = fkproc.BACKGROUND
        else:
            kw["start_new_session"] = True
        fkproc.Popen(argv, **kw)
        return True
    except Exception:  # noqa: BLE001 - a courtesy check never breaks the push or the tick
        return False


# ---- numbers --------------------------------------------------------------------------------------------------------
def read_get(path):
    """GET through gh; with no login, the public API without a credential (as core/sync._public_check_runs does). GitHub
    then sees this address read a public repository, as `git fetch` already tells it."""
    try:
        return engine.api("GET", path)
    except engine.GhError:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f"https://api.github.com/{path}",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "fieldkit"})
        for wait in (2, 8, None):                       # GitHub answers 502 to a heavy listing now and then
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https host
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                if e.code < 500 or wait is None:
                    raise
                time.sleep(wait)


def _t(s):
    return calendar.timegm(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))


def numbers(slug, days=7, get=read_get, now=None, sample=3, open_cap=20):
    """The fast path's four numbers. A number with no data is None, never a guess."""
    now = time.time() if now is None else now
    since = now - days * 86400
    merged = []
    for page in range(1, 9):
        rows = get(f"repos/{slug}/pulls?state=closed&sort=updated&direction=desc&per_page=50&page={page}")
        merged += [p for p in rows if p.get("merged_at") and _t(p["merged_at"]) >= since]
        if len(rows) < 50 or _t(rows[-1]["updated_at"]) < since:
            break
    runs = []
    for page in (1, 2, 3):
        got = get(f"repos/{slug}/actions/runs?event=pull_request&per_page=50&page={page}").get("workflow_runs") or []
        runs += got
        if len(got) < 50:
            break
    green = {}
    for r in runs:
        if r.get("conclusion") == "success":
            green[r["head_sha"]] = max(green.get(r["head_sha"], 0), _t(r["updated_at"]))
    wait = [(_t(p["merged_at"]) - green[p["head"]["sha"]]) / 60 for p in merged
            if p["head"]["sha"] in green and _t(p["merged_at"]) >= green[p["head"]["sha"]]]
    heads = {}
    for r in runs:
        heads.setdefault(r.get("head_branch"), set()).add(r["head_sha"])
    per_run = []
    for sha in [p["head"]["sha"] for p in merged if p["head"]["sha"] in green][:sample]:
        total = 0.0
        for r in [r for r in runs if r["head_sha"] == sha]:
            for page in (1, 2, 3):
                jobs = get(f"repos/{slug}/actions/runs/{r['id']}/jobs?per_page=100&page={page}").get("jobs") or []
                total += sum((_t(j["completed_at"]) - _t(j["started_at"])) / 60 for j in jobs
                             if j.get("started_at") and j.get("completed_at") and j.get("conclusion") != "skipped")
                if len(jobs) < 100:
                    break
        per_run.append(total)
    pushes = [len(heads[p["head"]["ref"]]) for p in merged if p["head"]["ref"] in heads]
    every_open = get(f"repos/{slug}/pulls?state=open&per_page=100")
    open_prs = every_open[:open_cap]
    states = [get(f"repos/{slug}/pulls/{p['number']}").get("mergeable_state") for p in open_prs]
    known = [s for s in states if s and s != "unknown"]
    still, looked = green_still_open(slug, every_open, runs, get, now, open_cap)
    med = statistics.median
    return {"slug": slug, "days": days, "merged": len(merged), "merges_per_day": round(len(merged) / days, 1),
            "green_to_merged_min": round(med(wait), 1) if wait else None, "green_to_merged_n": len(wait),
            **waiting_numbers(wait, still, looked),
            "ci_job_min_per_pr": round(med(per_run) * med(pushes)) if per_run and pushes else None,
            "ci_job_min_per_run": round(med(per_run)) if per_run else None, "ci_sample": len(per_run),
            "conflicting_share": round(sum(s == "dirty" for s in known) / len(known), 2) if known else None,
            "open_checked": len(known)}


DONE_GREEN = ("success", "skipped", "neutral")


def waiting_numbers(wait, still, looked):
    """-> the numbers a median hides: the slowest 1 in 10 that merged, and the oldest green one that did not."""
    slow = round(sorted(wait)[int(round(0.9 * (len(wait) - 1)))]) if wait else None
    minutes, pr = still[0] if still else (None, None)
    return {"green_to_merged_slow_min": slow, "oldest_green_open_min": None if minutes is None else round(minutes),
            "oldest_green_open_pr": pr, "green_open": len(still), "green_open_checked": looked}


def green_since(slug, sha, runs, get):
    """-> when the last check of this commit passed, or None while one is going, failed or missing."""
    mine = [r for r in runs if r["head_sha"] == sha] or (
        get(f"repos/{slug}/actions/runs?head_sha={sha}&per_page=30").get("workflow_runs") or [])
    if not mine or any(r.get("conclusion") not in DONE_GREEN for r in mine):
        return None
    return max(_t(r["updated_at"]) for r in mine)


def green_still_open(slug, open_prs, runs, get, now, cap):
    """-> ([(minutes green, number)] longest first, how many were looked at): open pull requests whose checks all passed.

    G18.120: the median counts the pull requests that merged; one that went green and never merged is in no median. The
    `cap` not updated for the longest are looked at, never a draft (a draft is parked on purpose). One whose runs left
    the recent list costs one read; a head with a run still going or failed is not green."""
    out, looked = [], 0
    ready = [p for p in open_prs if not p.get("draft") and (p.get("head") or {}).get("sha")]
    for p in sorted(ready, key=lambda p: p.get("updated_at") or "")[:cap]:
        since = green_since(slug, p["head"]["sha"], runs, get)
        looked += 1
        if since is not None:
            out.append(((now - since) / 60, p["number"]))
    return sorted(out, reverse=True), looked


def number_lines(n):
    def v(x):
        return "not measured" if x is None else x
    return [f"{n['slug']}, last {n['days']} days",
            f"  merges per day:            {n['merges_per_day']} ({n['merged']} merged)",
            f"  minutes, green to merged:  {v(n['green_to_merged_min'])} (median of {n['green_to_merged_n']}; "
            f"the slowest 1 in 10 over {v(n['green_to_merged_slow_min'])})",
            "  oldest green PR still open: " + (f"#{n['oldest_green_open_pr']}, green for {n['oldest_green_open_min']} min "
                                                f"({n['green_open']} green of {n['green_open_checked']} looked at)"
                                                if n["green_open"] else f"none ({n['green_open_checked']} looked at)"),
            f"  CI job minutes per PR:     {v(n['ci_job_min_per_pr'])} ({v(n['ci_job_min_per_run'])} per push, sample {n['ci_sample']})",
            f"  open PRs in conflict:      {v(n['conflicting_share'])} (share of {n['open_checked']})"]


def main(argv=None, prog="fieldkit ship doctor"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["doctor", "numbers"])
    ap.add_argument("--repo", default=".", help="the clone whose origin is meant (.)")
    ap.add_argument("--slug", default="", help="OWNER/NAME instead of a clone")
    ap.add_argument("--all", action="store_true", help="doctor: every repository of the account")
    ap.add_argument("--check", action="store_true", help="doctor: read only")
    ap.add_argument("--install", action="store_true", help="doctor: the installer's call: read only, never exit non-zero")
    ap.add_argument("--loosen", action="store_true", help="doctor: the owner removes a protection, at a terminal")
    ap.add_argument("--days", type=int, default=7, help="numbers: how far back")
    ap.add_argument("--yes", action="store_true", help="loosen: the owner approved in fk review (needs its token)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    slug = a.slug
    if not slug and not a.all:
        slug = engine.parse_remote(engine._exec(["git", "-C", a.repo, "remote", "get-url", "origin"])[1]) or ""
        if not slug:
            print("no GitHub origin here: nothing to check")
            print("NEXT: fieldkit ship doctor --slug OWNER/NAME")
            return 0 if a.install else 2
    try:
        if a.action == "numbers":
            n = numbers(slug, a.days)
            print(json.dumps(n) if a.json else "\n".join(number_lines(n)))
            if not a.json:                         # W3: the look-back across every repository is one verb now
                print("Every repository, queue wait per system, main red to green: fk gh --since 7d")
            return 0
        if a.loosen:
            if a.all or a.check:
                ap.error("--loosen takes one repository")
            return loosen(slug, yes=a.yes)
        slugs = all_slugs() if a.all else [slug]
        change = not (a.check or a.install)
        reps = [doctor(s, change=change) for s in slugs]
    except Exception as e:  # noqa: BLE001 - GitHub or the network: said, never a traceback
        print(f"not checked: {type(e).__name__}: {str(e)[:200]}")
        print("NEXT: fieldkit github doctor")
        return 0 if a.install else 1
    print(json.dumps(reps, default=str) if a.json else "\n".join(x for r in reps for x in lines(r)))
    bad = [r for r in reps if not r["ok"]]
    door = " --loosen   (at the owner's terminal)" if bad and any(
        c["id"] == "required_checks" and c["kind"] == "loosens" for c in bad[0]["changes"]) else ""
    print("NEXT: " + (f"fieldkit ship doctor --slug {bad[0]['slug']}{door}" if bad else "nothing to fix"))
    if change:                                     # the speed choice: once per Fieldkit version, never a block
        try:
            from ..github import standing
            standing.welcome(if_new=True, ask=lambda _p: "")
        except Exception as e:  # noqa: BLE001 - a courtesy step never fails the doctor
            print(f"GitHub speed audit skipped: {type(e).__name__}: {str(e)[:120]}")
    return 3 if bad and not a.install else 0
