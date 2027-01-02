"""Read-only status and release proofs. A failed read is always an open finding."""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from fieldkit import proc
from fieldkit.core import heldfile
from fieldkit.method import ship, shiprelease


class Unverified(RuntimeError):
    pass


def is_agent_worktree(path, repo):
    """G0.3: a worktree under <repo>/.claude/worktrees is an agent's leftover copy of the repository."""
    p = str(path).replace("\\", "/").rstrip("/").lower()
    r = str(repo).replace("\\", "/").rstrip("/").lower()
    return p.startswith(r + "/.claude/worktrees/")


def call(repo, args, timeout=120, allowed=(0,), **kwargs):
    try:
        result = proc.run(list(map(str, args)), cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", errors="strict", timeout=timeout, **kwargs)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise Unverified(f"{args[0]} {args[1]}: {type(error).__name__}") from error
    if result.returncode not in allowed:
        raise Unverified(f"{args[0]} {args[1]}: exit {result.returncode}")
    return result.stdout


def _main_checkouts(root):
    """A worktree has no rust/ build of its own: emerge builds in the main checkout, the parent of the git common dir."""
    try:
        common = proc.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root,
                          capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return []
    main = Path(common).parent if common else root
    return [] if main == root else [main / "rust/gorilla-tidy/target/release"]


def binary():
    name = "gorilla-tidy.exe" if os.name == "nt" else "gorilla-tidy"
    root = Path(__file__).resolve().parents[2]
    folders = [root / "rust/gorilla-tidy/target/release", *_main_checkouts(root), Path.home() / ".local/bin"]
    if os.environ.get("LOCALAPPDATA"):
        folders.append(Path(os.environ["LOCALAPPDATA"]) / "Fieldkit/bin")
    for folder in folders:
        if (folder / name).is_file():
            return str(folder / name)
    from ..desk import readybin
    found = readybin.program("gorilla-tidy") or shutil.which(name)
    if not found:
        raise Unverified("binary missing; NEXT: python -m fieldkit.desk.readybin bring")
    return str(found)


def proof(repo, reference=None, claims=None):
    args = [binary(), "prove", "--json"]
    if reference:
        args.extend(["--ref", reference])
    if claims:
        args.extend(["--claims", str(Path(claims).resolve())])
    return json.loads(call(repo, args, timeout=900, allowed=(0, 3)))


STATUS = ("status", "--porcelain=v1", "-z", "-uall", "--no-renames", "--ignore-submodules=none")
QUIET = {"GIT_OPTIONAL_LOCKS": "0"}


def folders(repo):
    """The work folders of a repository; [] when git does not say (the snapshot then says why)."""
    try:
        listed = call(repo, ["git", "worktree", "list", "--porcelain", "-z"], env={**os.environ, **QUIET})
    except Unverified:
        return []
    records = [r.split("\0") for r in listed.split("\0\0") if r]
    return [r[0].partition(" ")[2] for r in records if "bare" not in r]


def dirty(folder):
    """How many changed paths one work folder has, read alone: a caller with many folders spreads them over its rounds."""
    out = call(folder, ["git", "-C", folder, *STATUS], env={**os.environ, **QUIET})
    return sum(1 for line in out.split("\0") if line)


def moved_since(folder, when):
    """Did git's own files of this work folder, or its top folder, change at or after `when`? Read from file times, no
    program. In doubt True. An edit deep inside a folder that git has not been told about is not seen here."""
    from ..core import installed
    gitdir = installed._place(folder)[0]
    if not gitdir:
        return True
    newest = 0.0
    for f in (Path(folder), gitdir / "HEAD", gitdir / "index", gitdir / "logs" / "HEAD"):
        try:
            newest = max(newest, f.stat().st_mtime)
        except OSError:
            continue                                     # a folder without a first commit has no index and no log
    return newest >= when


def _changed(wt, counted, read):
    """How many changed paths the work folder has: as counted before by the caller, else read now (and named in the record)."""
    if wt["worktree"] in (counted or {}):
        return counted[wt["worktree"]]
    wt["dirty"] = [line for line in read("git", "-C", wt["worktree"], *STATUS).split("\0") if line]
    return len(wt["dirty"])


def snapshot(repo, budget=9, counted=None):
    """Inventory without fetch, index refresh, trial merges or writes. Cap all reads together. `counted`: {folder:
    number of changed paths} a caller has already read; a folder not in it is read here."""
    end = time.monotonic() + budget

    def read(*args):
        left = end - time.monotonic()
        if left <= 0:
            raise Unverified("status time budget exhausted")
        return call(repo, args, timeout=left, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})

    data = {"repo": str(repo), "open": [], "worktrees": [], "branches": {}, "checks": []}
    issues = data["open"]
    try:
        refs = read("git", "for-each-ref", "--format=%(refname) %(objectname) %(symref)",
                    "refs/heads", "refs/remotes/origin")
        data["branches"] = {name: sha for name, sha, alias in
                            (s.split(" ", 2) for s in refs.splitlines()) if not alias}
        trees = read("git", "worktree", "list", "--porcelain", "-z")
        for record in trees.split("\0\0"):
            if not record:
                continue
            wt = dict(field.partition(" ")[::2] for field in record.split("\0") if field)
            data["worktrees"].append(wt)
            if "bare" in wt:
                issues.append("bare repository; checkout unavailable")
                continue
            changed = _changed(wt, counted, read)
            if changed:
                issues.append(f"{wt['worktree']}: {changed} dirty paths")
            if is_agent_worktree(wt["worktree"], repo):
                wt["stale_agent"] = True
                issues.append(f"{wt['worktree']}: agent worktree inside the repository (.claude/worktrees): "
                              "recycle it (fieldkit size recycle --whole-folder PATH) once its work is on GitHub")
        data["describe"] = read("git", "describe", "--tags", "--always").strip()
        data["main"] = data["branches"].get("refs/heads/main")
        data["origin_main"] = data["branches"].get("refs/remotes/origin/main")
        data["ahead"], data["behind"] = map(int, read("git", "rev-list", "--left-right", "--count",
                                                      "refs/heads/main...refs/remotes/origin/main").split())
        if data["ahead"] or data["behind"]:
            issues.append(f"main {data['ahead']} ahead, {data['behind']} behind origin/main")
        for ref in data["branches"]:
            if ref not in ("refs/heads/main", "refs/remotes/origin/main"):
                issues.append(f"{ref}: release proof required")
        for wt in data["worktrees"][1:]:
            issues.append(f"{wt['worktree']}: check for stale work")
        slug = read("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
        data["slug"] = slug
        data["tag"] = read("gh", "release", "view", "-R", slug, "--json", "tagName", "--jq", ".tagName").strip()
        data["release"] = read("gh", "api", f"repos/{slug}/commits/refs/tags/{data['tag']}", "--jq", ".sha").strip()
        live = dict((name, sha) for sha, name in
                    (line.split("\t") for line in read("git", "ls-remote", "--heads", "origin").splitlines()))
        data["remote"] = live
        tracked = {name.replace("refs/remotes/origin/", "refs/heads/", 1): sha
                   for name, sha in data["branches"].items() if name.startswith("refs/remotes/origin/")}
        if live != tracked:
            issues.append("remote-tracking refs differ from origin; fetch before proving")
        if live.get("refs/heads/main") != data["release"]:
            issues.append(f"release {data['tag']} differs from published main")
        data["pulls"] = json.loads(read("gh", "pr", "list", "-R", slug, "--state", "open", "--limit", "1000",
                                        "--json", "number,headRefName,headRefOid,url"))
        rules = json.loads(read("gh", "api", f"repos/{slug}/rules/branches/main"))
        required = ship.required_contexts(rules)
        wanted = ship.expected_contexts(slug)
        if not set(wanted) <= set(required):
            try:
                classic = json.loads(read("gh", "api", f"repos/{slug}/branches/main/protection/required_status_checks"))
            except Unverified:
                classic = None
            required = ship.required_contexts(rules, classic)
        data["checks"] = sorted(required)
        if not set(wanted) <= set(required):
            issues.append(f"required checks not verified: {', '.join(sorted(set(wanted)-set(required)))}; NEXT: fieldkit github plan")
    except (Unverified, ValueError, KeyError, OSError) as error:
        issues.append(f"NOT VERIFIED: {error}")
    return data


def full(repo, reference=None, claims=None):
    # Refresh with the same audit that ship uses. Never infer success from its summary rows.
    audit = shiprelease.audit(repo)
    data = snapshot(repo, budget=120)
    data["audit"] = audit["rows"]
    report = proof(repo, reference, claims)
    data.update(proof=report)
    data["counts"] = counts(repo, data["branches"])
    return data


def counts(repo, branches):
    """{ref: [ahead, behind]} against origin/main in ONE git process (git 2.41+ %(ahead-behind)); an older git
    falls back to one rev-list per branch."""
    try:
        out = call(repo, ["git", "for-each-ref", "--format=%(refname) %(ahead-behind:refs/remotes/origin/main)",
                          "refs/heads", "refs/remotes/origin"])
        got = {ref: [int(a), int(b)] for ref, a, b in (line.split() for line in out.splitlines() if line.strip())}
        if set(branches) <= set(got):
            return {ref: got[ref] for ref in branches}
    except (Unverified, ValueError):
        pass
    return {ref: list(map(int, call(repo, ["git", "rev-list", "--left-right", "--count",
                                           f"{tip}...refs/remotes/origin/main"]).split()))
            for ref, tip in branches.items()}


def record_port(repo, slug, run_id, release, build_job, test_job):
    if not release or run_id <= 0 or not build_job or not test_job or build_job == test_job:
        raise Unverified("port evidence requires a release, a run ID and distinct build and release-test jobs")
    if not slug:
        raise Unverified("port evidence requires the repository name from GitHub")
    run = json.loads(call(repo, ["gh", "run", "view", str(run_id), "-R", slug, "--json",
                                 "headSha,status,conclusion,jobs,url"]))
    if (run["status"], run["conclusion"]) != ("completed", "failure"):
        raise Unverified("trial merge CI has no completed failure")
    jobs = []
    for name, outcome in ((build_job, "success"), (test_job, "failure")):
        matches = [j for j in run["jobs"] if j["name"] == name]
        if len(matches) != 1 or matches[0]["conclusion"] != outcome:
            raise Unverified(f"CI does not confirm {name} = {outcome}")
        jobs.append(matches[0])
    merge = run["headSha"]
    parents = json.loads(call(repo, ["gh", "api", f"repos/{slug}/commits/{merge}", "--jq",
                                     "[.parents[].sha]"]))
    if len(parents) != 2 or parents[0] != release or parents[1] == release:
        raise Unverified("CI did not run on a trial merge into this release")
    tip = parents[1]
    files = call(repo, ["git", "diff", "--no-renames", "--name-only", "-z", f"{release}...{tip}"]).split("\0")
    receipt = dict(tip=tip, release=release, merge=merge, build="passed", release_tests="failed",
                   files=[f for f in files if f], evidence=" ".join([run["url"], *(j["url"] for j in jobs)]))
    if not receipt["files"]:
        raise Unverified("trial merge has no branch changes")
    common = Path(call(repo, ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip())
    root = common / "fieldkit/tidy/ports"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as stream:
        json.dump(receipt, stream)
        stream.flush()
        os.fsync(stream.fileno())
    if heldfile.replace_quiet(stream.name, root / f"{tip}-{release}.json") == "parked":
        raise Unverified("port evidence file is held by a program; run again")
