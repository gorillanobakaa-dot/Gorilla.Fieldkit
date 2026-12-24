# Version: 1.0.0 · updated 26-11-30-21-30
"""shipjob: one record per ship job, and what Git and GitHub actually say about it (GitHub harness increment 3, I-39).

    fieldkit ship plan JOB [--paths P ...] [--release vX.Y.Z]   record the intent: repository, base, branch, paths, finish
    fieldkit ship status JOB                                    last verified stage, the evidence, the first thing missing

Intent is written before any remote write; the observed identity after it is read back, never assumed. A second plan
of the same job on another branch or base is a conflict: both are kept. A failed read keeps the last confirmed stage
and says "evidence unavailable". Nothing here writes to Git or GitHub.
"""
import json
import os
import re
import time
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core import heldfile
from . import shiprefs
from .ship import _gh, _rev, git

STAGES = ("planned", "committed", "pushed", "pr-open", "merged", "published")
PR_FIELDS = "number,url,state,baseRefName,headRefOid,headRepository,headRepositoryOwner,isCrossRepository,mergeCommit"


def jobs_dir():
    from ..core.settings import state_root
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "ship-jobs"


def slug_of(repo):
    url = git(repo, "remote", "get-url", "origin").stdout.strip()
    parts = [p for p in re.split(r"[/:\\]", url.removesuffix(".git")) if p]
    return "/".join(parts[-2:])


def _safe(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-.") or "x"


def record_path(slug, job, root=None):
    return Path(root or jobs_dir()) / f"{_safe(slug)}--{_safe(job)}.json"


def save(path, rec):
    """Atomic: a reader sees the old record or the new one, never half of either."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    heldfile.replace_quiet(tmp, path)           # a reader holds it for a moment on Windows (G17.51)


def changed_paths(repo, base):
    out = set(git(repo, "diff", "--name-only", f"origin/{base}...HEAD").stdout.splitlines())
    out |= set(git(repo, "diff", "--name-only", "--cached").stdout.splitlines())
    return sorted(p for p in out if p)


def plan(repo, job, base="main", paths=(), release="", root=None):
    branch = git(repo, "branch", "--show-current").stdout.strip()
    if not branch or branch == base:
        return {"ok": False, "job": job, "state": "no-branch", "next": f"work on a branch: git switch -c NAME (not {base})"}
    slug, base_sha = slug_of(repo), _rev(repo, f"origin/{base}")
    if not base_sha:
        return {"ok": False, "job": job, "state": "no-base", "next": f"git fetch origin {base}"}
    path = record_path(slug, job, root)
    old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if old and (old["branch"], old["base"]) != (branch, base):
        return {"ok": False, "job": job, "state": "conflict", "record": str(path),
                "next": f"job {job} is {old['branch']} onto {old['base']}, not {branch} onto {base}: use another job name"}
    rec = {"schema": 1, "job": job, "repo": slug, "base": base, "base_sha": old.get("base_sha", base_sha),
           "branch": branch, "paths": sorted(paths) or old.get("paths") or changed_paths(repo, base),
           "finish": "published" if release else old.get("finish", "merged"),
           "release": release or old.get("release", ""), "stage": old.get("stage", "planned"),
           "evidence": old.get("evidence", {}), "updated": int(time.time()),
           "created": old.get("created") or int(time.time())}
    save(path, rec)
    return {"ok": True, "state": rec["stage"], "record": str(path), **rec,
            "next": f"commit, then fieldkit ship push --auto; check with fieldkit ship status {job}"}


def _fetch_unless_on_base(repo, rec):
    """Read origin once per status, except when the record already holds a merged or published stage: the merge is on
    origin/base from that read, and a network fetch of the whole remote proves nothing new (G19.85)."""
    if rec.get("stage") not in ("merged", "published"):
        git(repo, "fetch", "--quiet", "--prune", "origin")


def status(repo, job, root=None, run=fkproc.run):
    path = record_path(slug_of(repo), job, root)
    if not path.is_file():
        return {"ok": False, "job": job, "state": "no-record", "next": f"fieldkit ship plan {job}"}
    rec = json.loads(path.read_text(encoding="utf-8"))
    branch, base, ev = rec["branch"], rec["base"], dict(rec.get("evidence") or {})
    _fetch_unless_on_base(repo, rec)
    head = _rev(repo, f"refs/heads/{branch}") or ev.get("head")
    ahead = git(repo, "rev-list", "--count", f"{rec['base_sha']}..{head}").stdout.strip() if head else ""
    extra, stage, missing, nxt, error = [], "planned", "a commit", "commit the change", ""
    if ahead not in ("", "0"):
        ev["head"] = head
        if rec["paths"]:
            touched = git(repo, "diff", "--name-only", f"{rec['base_sha']}..{head}").stdout.splitlines()
            extra = sorted(p for p in touched if p and p not in rec["paths"])
        stage, missing, nxt = "committed", "the head on origin", "fieldkit ship push --auto"
        if _rev(repo, f"origin/{branch}") == head:
            stage, missing, nxt = "pushed", "a pull request", "fieldkit ship push --auto"
        ok, out, err = _gh(run, repo, "pr", "list", "-R", rec["repo"], "--state", "all", "--head", branch,
                           "--limit", "200", "--json", PR_FIELDS)
        if not ok:
            error = f"evidence unavailable: gh pr list: {err}"
        else:
            prs = shiprefs.matching(json.loads(out or "[]"), rec["repo"], base, head)
            pr = (next((p for p in prs if p.get("state") == "MERGED"), None)
                  or next((p for p in prs if p.get("state") == "OPEN"), None))
            if pr:                                          # an open or merged PR also proves the head reached origin
                ev["pr"], ev["url"] = pr["number"], pr["url"]
                stage, missing, nxt = "pr-open", "the merge", f"fieldkit ship ci-wait {pr['number']} --merge"
                merge = (pr.get("mergeCommit") or {}).get("oid")
                if pr["state"] == "MERGED" and merge:
                    if git(repo, "merge-base", "--is-ancestor", merge, f"origin/{base}").returncode == 0:
                        ev["merge"], stage, missing, nxt = merge, "merged", "", f"nothing: the work is on {base}"
                    else:
                        missing, nxt = f"the merge commit on origin/{base}", f"git fetch origin {base}"
    if stage == "merged" and rec["finish"] == "published":
        tag = rec["release"]
        missing, nxt = f"the published release {tag}", f"fieldkit ship release-ready {tag}"
        ok, out, err = _gh(run, repo, "release", "view", tag, "-R", rec["repo"], "--json", "tagName,isDraft")
        if ok:
            try:
                rel = json.loads(out or "{}")
            except ValueError:
                rel = {}
            git(repo, "fetch", "--quiet", "origin", f"+refs/tags/{tag}:refs/tags/{tag}")
            has = git(repo, "merge-base", "--is-ancestor", ev["merge"], f"refs/tags/{tag}").returncode == 0
            if rel.get("tagName") == tag and not rel.get("isDraft") and has:
                ev["release"], stage, missing, nxt = tag, "published", "", f"nothing: {tag} is public and holds the merge"
            elif rel.get("tagName") == tag and not rel.get("isDraft"):
                missing, nxt = f"a release {tag} that holds the merge commit", f"fieldkit ship release-ready {tag}"
        elif "not found" not in err.lower():            # not "no such release": GitHub did not answer
            error = f"evidence unavailable: gh release view: {err}"
    if error:                                               # keep the last confirmed identity
        stage = max((stage, rec["stage"]), key=STAGES.index)
        missing, nxt = "a readable answer from GitHub", f"fieldkit ship status {job}"
    before = rec["stage"]
    rec.update(stage=stage, evidence=ev, updated=int(time.time()))
    save(path, rec)
    if stage != before:                                     # measure: one line per stage change, never per poll
        measure(rec, before, stage, root)
    return {"ok": not error and not extra, "job": job, "state": stage, "branch": branch, "base": base,
            "finish": rec["finish"], "evidence": ev, "missing": missing, "unexpected": extra, "error": error,
            "next": nxt, "record": str(path)}


def measure(rec, before, stage, root=None):
    """G13.6: log one stage change of a ship job to the GitHub measure log (fieldkit/github/findings.py), with the
    seconds since the job was planned. Never raises: a full disk must not stop a ship."""
    try:
        from ..github import findings
        now = int(time.time())
        findings.log_sample({"kind": "ship-job", "job": rec["job"], "repo": rec["repo"], "from": before, "to": stage,
                             "age_s": now - int(rec.get("created") or rec.get("updated") or now)},
                            folder=(Path(root) / "measure") if root else None)
    except Exception:
        pass

def resume(repo, job, root=None, run=fkproc.run):
    """-> (go, status): go only when the next step of this job is `ship push --auto` on the checked out branch (a commit
    waits for its push or its PR). Merged, not committed, waiting for CI, another branch or unreadable evidence: stop
    and say so. It reads only; the caller's push goes through the same gate as any push (increment 4, I-39)."""
    s = status(repo, job, root, run)
    if not s["ok"] or s["state"] not in ("committed", "pushed"):
        return False, s
    here = git(repo, "branch", "--show-current").stdout.strip()
    if here != s["branch"]:
        return False, dict(s, ok=False, next=f"git switch {s['branch']}, then run the same command")
    return True, s


def lines(d):
    out = [f"SHIP JOB {d.get('job')}: {d.get('state')}" + (f" (finish: {d['finish']})" if d.get("finish") else "")]
    out += [f"  {k}: {v}" for k, v in (d.get("evidence") or {}).items()]
    if d.get("missing"):
        out.append(f"missing: {d['missing']}")
    if d.get("unexpected"):
        out.append("unexpected paths: " + ", ".join(d["unexpected"]))
    if d.get("error"):
        out.append(f"error: {d['error']}")
    return out
