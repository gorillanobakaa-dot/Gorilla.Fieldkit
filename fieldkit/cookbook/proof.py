"""G8.8: checks that read what a release step PRODUCES (lesson 0.1.186: three hollow checks let a broken installer through).

    cookbook proof workflow NAME (--pr N | --tag vX) [--repo DIR]   the newest run of that workflow file for the commit
                                                                    (the PR head, even after a merge; the tag's commit)
                                                                    must have SUCCEEDED; no run, a running one and a
                                                                    red one all fail
    cookbook proof assets VERSION [--dir DIR] [--policy FILE]        every installer of the release policy exists once
                                                                    in DIR and SHA256SUMS-vVERSION.txt lists it with
                                                                    its real digest

Why: `ship ci-wait PR` answers ok for a merged PR, and auto-merge does not wait for a check that is not required, so a
red installers-proof passed R5; R8 and R9 checked main's CI and an emerge status that needs no build."""
import hashlib
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml


RUN_FIELDS = "databaseId,status,conclusion,headSha,url,createdAt"


def _same(a, b):
    a, b = str(a or ""), str(b or "")
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def workflow_verdict(runs, sha, name):
    """-> (ok, why). runs: rows of a workflow's run list (any commit). Only runs of SHA count; the newest decides."""
    mine = sorted((r for r in runs or [] if _same(r.get("headSha"), sha)),
                  key=lambda r: str(r.get("createdAt", "")), reverse=True)
    if not mine:
        return False, (f"{name} has no run for {sha[:10]}: it never ran (a path filter skipped it, or nobody started "
                       f"it); start it on the branch or tag, then check again")
    r = mine[0]
    if r.get("status") != "completed":
        return False, f"{name} run {r.get('databaseId')} is {r.get('status')}: wait for it ({r.get('url', '')})"
    if r.get("conclusion") != "success":
        return False, f"{name} run {r.get('databaseId')} ended {r.get('conclusion')}: {r.get('url', '')}"
    return True, f"{name} run {r.get('databaseId')} succeeded on {sha[:10]}"


def _sums(text):
    out = {}
    for ln in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", ln)
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


def assets_verdict(policy, version, directory):
    """-> list of problems ([] = fine). Each target's installer pattern ({version} filled) matches exactly one file of
    DIRECTORY, and SHA256SUMS-v{version}.txt names it with the digest the file really has."""
    d = Path(directory)
    probs = []
    targets = (policy or {}).get("targets") or {}
    if not targets:
        return ["the release policy declares no installer targets: nothing says what must exist"]
    files = sorted(p.name for p in d.iterdir() if p.is_file()) if d.is_dir() else []
    sums_file = d / f"SHA256SUMS-v{version}.txt"
    sums = _sums(sums_file.read_text(encoding="utf-8", errors="replace")) if sums_file.is_file() else None
    if sums is None:
        probs.append(f"{sums_file.name} does not exist in {d}")
    for target, spec in targets.items():
        pat = spec["installer"].replace("{version}", re.escape(version))
        hit = [f for f in files if re.fullmatch(pat, f)]
        if len(hit) != 1:
            probs.append(f"{target}: expected exactly one installer matching {spec['installer']}, found {len(hit)}")
            continue
        name = hit[0]
        if not (d / name).stat().st_size:
            probs.append(f"{target}: {name} is empty")
        if sums is not None:
            want = sums.get(name)
            real = hashlib.sha256((d / name).read_bytes()).hexdigest()
            if want is None:
                probs.append(f"{target}: {name} is not listed in {sums_file.name}")
            elif want != real:
                probs.append(f"{target}: {name} has digest {real[:12]}, {sums_file.name} says {want[:12]}")
    return probs


def load_policy(path):
    return load_yaml(Path(path).read_text(encoding="utf-8")) or {}


def commit_of(repo, pr=None, tag=None):
    """-> (slug, sha). The PR's head commit (a merged PR keeps it) or the commit a tag points at."""
    from ..method import train
    gh = train.GH(repo)
    if pr:
        return gh.slug, gh.pr(pr)["headRefOid"]
    from .. import proc as fkproc
    r = fkproc.run(["git", "rev-parse", f"{tag}^{{commit}}"], cwd=str(repo), capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"tag {tag} is not in this checkout: {(r.stderr or '').strip()[-120:]}")
    return gh.slug, r.stdout.strip()


def workflow_check(repo, name, pr=None, tag=None):
    """-> (ok, why): the live check behind `cookbook proof workflow`. NAME may list several, comma separated."""
    from ..method import train
    slug, sha = commit_of(repo, pr, tag)
    gh = train.GH(repo)
    bad, good = [], []
    for one in [x.strip() for x in name.split(",") if x.strip()]:
        runs = gh._json("run", "list", "-R", slug, "--workflow", one, "--commit", sha, "--limit", "20",
                        "--json", RUN_FIELDS)
        ok, why = workflow_verdict(runs, sha, one)
        (good if ok else bad).append(why)
    return (not bad), "; ".join(bad or good)
