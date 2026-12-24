"""Plan changes from an immutable inventory. Revalidate the ref and checkout before acting."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from fieldkit import proc
from fieldkit.repair import worktree_classify_recycle as recycle
from fieldkit.method import ci_wake, mergeproof, train
from fieldkit.zero import checkout_guard, claims
from .inventory import Unverified, call, proof

PROVEN = {"MERGED", "SAME-TREE", "SAME-PATCH", "SAME-CONTENT", "SUPERSEDED", "EMPTY"}


def journal(repo, entry):
    file = repo / "state/tidy/journal.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(entry, at=time.time())) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def plan(data):
    rows = data["proof"]["rows"]
    trees = data["worktrees"]
    actions = []
    findings = [s for s in data["open"] if "release proof required" not in s and "check for stale work" not in s]
    by_branch = {t.get("branch"): t for t in trees}
    pulls = {r["headRefName"] for r in data.get("pulls", [])}
    base = data.get("origin_main")

    for r in rows:
        item, kind, tip = r["item"], r["class"], r["tip"]
        action = {"item": item, "tip": tip, "class": kind, "files": r["files"], "state": r["state"],
                  "proof": r["proof"], "release": data["proof"].get("release"), "base": base}
        if kind == "STATE-NOISE":
            continue
        if kind in ("REAL-WORK", "UNPROVEN"):
            findings.append(f"{kind} {item}: {r['proof']}")
            continue
        if item.startswith("worktree "):
            p = item.removeprefix("worktree ")
            t = next((t for t in trees if t["worktree"] == p), None)
            if not t or t is trees[0] or Path(p).resolve() == Path(data["repo"]).resolve():
                continue
            classified = recycle.classify(p, t.get("branch", ""), tip, t.get("dirty", []), kind in PROVEN,
                                         0, 0, [], data.get("slug"))
            branch = t.get("branch", "")
            if branch == "refs/heads/main" or branch.removeprefix("refs/heads/") in pulls:
                continue
            if classified["verdict"] == "merged" and "locked" not in t and not r["state"].startswith("HISTORICAL"):
                actions.append(dict(action, op="recycle-tree", path=p, branch=branch))
            elif not t.get("branch"):
                findings.append(f"{kind} detached worktree {p}: {r['state']}")
            continue
        local = item.startswith("refs/heads/")
        name = item.removeprefix("refs/heads/") if local else item.removeprefix("refs/remotes/origin/")
        if name == "main":
            continue
        if local and kind == "NOT-IN-RELEASE" and data.get("counts", {}).get(item, [1])[0] == 0:
            findings.append(f"{name} is on main and awaits a release")
            continue
        if name in pulls:
            findings.append(f"open PR for {name}")
            continue
        if r["state"].startswith("HISTORICAL"):
            findings.append(f"retain {name}: {r['state']}")
            continue
        if kind in PROVEN:
            actions.append(dict(action, op="recycle-branch" if local else "prune-remote", name=name))
        elif local and kind == "NOT-IN-RELEASE" and r["state"] == "READY":
            actions.append(dict(action, op="ship", name=name, path=(by_branch.get(item) or {}).get("worktree")))
        elif local and (kind == "PORT-FAILED" or r["state"].startswith("CONFLICT")):
            actions.append(dict(action, op="brief", name=name))
        else:
            findings.append(f"{kind} {item}: {r['state']}")
    if trees and trees[0].get("branch") == "refs/heads/main" and not data.get("ahead") and data.get("behind"):
        actions.append(dict(op="ff-main", item="refs/heads/main", tip=data["main"], path=trees[0]["worktree"], base=base))
    return sorted(actions, key=lambda a: ["brief", "ship", "ff-main", "recycle-tree", "recycle-branch", "prune-remote"].index(a["op"])), findings


def guard(path):
    sid = os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID")
    request = {"tool_name":"Bash","tool_input":{"command":"git merge --ff-only origin/main"},
               "cwd":str(path),"session_id":sid}
    owner = checkout_guard.decide(request)
    held = claims.decide(request)
    if held or (owner and not owner["allowed"]):
        raise Unverified("checkout owned by another station; NEXT: fieldkit zero check")
    if any(Path(row["checkout"]).resolve() == path.resolve() for row in train.frozen(path)):
        raise Unverified("checkout frozen; NEXT: fieldkit ship freeze --help")


def fk(path, *args, allowed=(0,)):
    return call(path, [sys.executable, "-m", "fieldkit", *args], timeout=900, allowed=allowed)


def current(path, ref):
    return call(path, ["git", "rev-parse", "--verify", "--end-of-options", ref]).strip()


def clean(path, tip, ignored=False):
    guard(path)
    if current(path, "HEAD") != tip:
        raise Unverified("worktree head changed")
    for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "BISECT_START"):
        marker_path = call(path, ["git", "rev-parse", "--git-path", marker]).strip()
        if (path / marker_path).exists():
            raise Unverified(f"operation in progress: {marker}")
    args = ["git", "status", "--porcelain=v1", "-z", "-uall", "--ignore-submodules=none"]
    if ignored:
        args.append("--ignored")
    if call(path, args):
        raise Unverified("checkout contains local files")


def brief(repo, a):
    name = hashlib.sha256(a["name"].encode()).hexdigest()[:12]
    path = repo / "state/tidy/briefs" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    base = call(repo, ["git", "merge-base", a["tip"], a["release"]]).strip()
    texts = [f"# Port {a['name']} into the main branch", a["state"], a["proof"], "## Affected paths", *a["files"]]
    for title, tip in (("Branch changes", a["tip"]), ("Published changes", a["release"])):
        texts.extend([f"## {title}", call(repo, ["git", "--literal-pathspecs", "diff", "--no-ext-diff",
                                                "--no-textconv", base, tip, "--", *a["files"]])])
    path.write_text("\n\n".join(texts) + "\n", encoding="utf-8")
    line = f'fieldkit task start "{path}"'
    journal(repo, {"op":"park","branch":a["name"],"restore":"branch retained","brief":str(path),"next":line})
    return f'{line} | start_session(user_asked, fresh, model=sonnet, brief="{path}")'


def ship_branch(repo, a):
    from fieldkit.method import strikes
    if strikes.parked_for(a["name"]):
        raise Unverified("branch parked after CI failures")
    path = Path(a["path"]) if a["path"] else None
    if path:
        clean(path, a["tip"])
    else:
        folder = Path(tempfile.mkdtemp(prefix="fieldkit-tidy-"))
        path = folder / "work"
        call(repo, ["git", "worktree", "add", "--detach", str(path), a["tip"]])
    try:
        clean(path, a["tip"])
        expected = call(path, ["git", "merge-tree", "--write-tree", a["tip"], a["base"]]).strip()
        if not a["path"]:
            try:
                call(path, ["git", "merge", "--no-ff", "--no-commit", a["base"]])
            finally:
                if call(path, ["git", "rev-parse", "--verify", "-q", "MERGE_HEAD"], allowed=(0,1)).strip():
                    call(path, ["git", "merge", "--abort"])
            call(path, ["git", "switch", "--", a["name"]])
        if call(path, ["git", "symbolic-ref", "HEAD"]).strip() != a["item"]:
            raise Unverified("checkout branch changed")
        clean(path, a["tip"])
        fk(path,"rotate","check","--source","codex","--cwd",".","--newest")
        updated = json.loads(fk(path, "ship", "update", "--json"))
        if not updated.get("ok"):
            raise Unverified("ship update declined the merge")
        after = current(path,"HEAD")
        if after != a["tip"]:
            check = mergeproof.prove(path, a["tip"], updated["theirs"], after)
            resolved = [row for row in check["rows"] if row["kind"] in ("ours","line-merged")]
            journal(repo, {"op":"update","branch":a["name"],"resolved":resolved,"restore":f"git branch recovered-{a['tip'][:10]} {a['tip']}"})
            print("\n".join(f"{row['kind']} {row['path']}" for row in resolved))
        post = proof(path)
        if post.get("release") != a["release"] or current(path,"HEAD^{tree}") != expected:
            raise Unverified("updated tree differs from the clean trial merge; branch retained")
        if not any(r["item"] == a["item"] and r["tip"] == after and r["class"] == "NOT-IN-RELEASE"
                   for r in post["rows"]):
            raise Unverified("updated branch no longer proves the original work; branch retained")
        pushed = json.loads(fk(path, "ship", "push", "--auto", "--json"))
        if not pushed.get("ok"):
            raise Unverified("push not confirmed")
        pr = json.loads(call(path, ["gh","pr","view",a["name"],"--json","number,headRefOid,url"]))
        if pr["headRefOid"] != after:
            raise Unverified("PR head changed")
        if not ci_wake.running(pr["number"],None):
            # Keep the watcher outside the throwaway checkout and record its PID.
            log = repo / "state/tidy" / f"ci-{pr['number']}.log"
            with log.open("a", encoding="utf-8") as out:
                worker = proc.Popen([sys.executable,"-m","fieldkit","ship","ci-wait",str(pr["number"]),"--merge"],
                                    cwd=repo,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
            journal(repo, {"op":"ci-wait","pr":pr["number"],"pid":worker.pid,"restore":"retain PR and branch"})
        return pr["url"]
    finally:
        if not a["path"]:
            clean(path, current(path, "HEAD"), ignored=True)
            call(repo, ["git","worktree","remove",str(path)])
            fk(repo,"size","recycle",str(folder))


def tree_paths(repo, branch):
    out = call(repo, ["git","worktree","list","--porcelain","-z"])
    for record in out.split("\0\0"):
        fields = record.split("\0")
        if f"branch refs/heads/{branch}" in fields:
            yield Path(fields[0].removeprefix("worktree "))


def execute(repo, a):
    """Run one action, then write its way back in the action journal (fk undo)."""
    path = Path(a.get("path") or repo)
    before = None
    if a["op"] == "ff-main":
        try:
            before = current(path, "HEAD")
        except Unverified:
            before = None
    out = _execute(repo, a)
    _journal_undo(repo, a, path, before)
    return out


def _journal_undo(repo, a, path, before):
    """recycle-tree and recycle-branch left a recovery ref, so the branch or checkout can be made again; ff-main goes
    back to the commit it was on. ship and prune-remote acted on GitHub: not journaled."""
    op, py = a["op"], sys.executable
    try:
        from fieldkit.method import undo
        if op == "recycle-branch":
            undo.record_command("setting", f"tidy removed the branch {a['name']}",
                                ["git", "-C", str(repo), "branch", a["name"], a["tip"]])
        elif op == "recycle-tree":
            undo.record_command("setting", f"tidy removed the checkout {path.name}",
                                ["git", "-C", str(repo), "worktree", "add", str(path), a["branch"]])
        elif op == "ff-main" and before and before != a.get("base"):
            undo.record_command("setting", f"tidy moved main forward in {Path(repo).name}",
                                [py, "-m", "fieldkit.core.sync", "undo-to", str(path), before, a["base"]])
    except Exception as why:  # noqa: BLE001 - the journal never breaks what it watches, but a lost way back is said
        journal(Path(repo), {"op": op, "undo_not_recorded": f"{type(why).__name__}: {why}"[:300], "tip": a.get("tip")})


def _execute(repo, a):
    op, tip = a["op"], a["tip"]
    path = Path(a.get("path") or repo)
    if op == "brief":
        return brief(repo, a)
    if not a.get("base") or current(repo, "refs/remotes/origin/main") != a["base"]:
        raise Unverified("base changed; run prove again")
    ref = "HEAD" if op == "recycle-tree" else a["item"]
    if current(path, ref) != tip:
        raise Unverified("planned ref changed")
    if op == "ship":
        return ship_branch(repo, a)
    if op == "ff-main":
        clean(path, tip)
        if call(path, ["git","symbolic-ref","HEAD"]).strip() != "refs/heads/main":
            raise Unverified("primary checkout switched branches")
        return call(path, ["git","merge","--ff-only",a["base"]])
    if op in ("recycle-tree", "recycle-branch", "prune-remote"):
        latest = proof(repo)
        if latest.get("release") != a["release"] or not any(r["item"] == a["item"] and r["tip"] == tip and r["class"] == a["class"] and not r["state"].startswith("HISTORICAL") for r in latest["rows"]):
            raise Unverified("release or proof changed since planning")
        if op != "recycle-tree":
            for t in tree_paths(repo, a["name"]):
                guard(t)
        call(repo, ["git", "update-ref", f"refs/tidy/recovery/{tip}", tip])
    if op == "recycle-tree":
        clean(path, tip, ignored=True)
        if (any(p.resolve().is_relative_to(path.resolve()) for p in (repo, Path.cwd()))
                or path.is_symlink() or os.path.realpath(path) != os.path.abspath(path)
                or not (path / ".git").is_file()):
            raise Unverified("protected checkout")
        # Move the registered checkout to a unique sibling. A writer recreating the old
        # pathname cannot cause the recycler to consume that new directory.
        held = path.with_name(f".tidy-{uuid.uuid4().hex}")
        journal(repo, {"op":"hold-worktree", "path":str(held), "original":str(path),
                       "restore":f'git worktree move "{held}" "{path}"'})
        call(repo, ["git", "worktree", "move", str(path), str(held)])
        if call(held, ["git", "symbolic-ref", "-q", "HEAD"], allowed=(0, 1)).strip() != a["branch"]:
            raise Unverified(f"checkout changed; retained at {held}")
        clean(held, tip, ignored=True)
        output = fk(repo, "size", "recycle", str(held))
        if held.exists() or held.is_symlink():
            raise Unverified(f"recycling not confirmed at {held}")
        call(repo, ["git","worktree","remove",str(held)])
        return output
    if op == "recycle-branch":
        if list(tree_paths(repo, a["name"])):
            raise Unverified("branch still checked out")
        held = f"tidy-recovery/{uuid.uuid4().hex}"
        journal(repo, {"op":"hold-branch", "branch":held, "original":a["name"],
                       "restore":f"git branch -m -- {held} {a['name']}"})
        call(repo, ["git", "branch", "-m", "--", a["name"], held])
        if current(repo, f"refs/heads/{held}") != tip or list(tree_paths(repo, held)):
            raise Unverified(f"branch changed; retained as {held}")
        try:
            return call(repo, ["git","branch","-d","--",held])
        except Unverified:
            # A safe delete may refuse a squash merge. Restore the original branch name
            # without overwriting a branch created concurrently under that name.
            call(repo, ["git", "branch", "-m", "--", held, a["name"]])
            raise
    if op == "prune-remote":
        return fk(repo,"ship","prune","--only-branch",a["name"],"--expect-head",tip)
    raise Unverified(f"unknown action {op}")


def apply(repo, data, actions):
    results = []
    if any("NOT VERIFIED" in s or "remote-tracking refs differ" in s or "required checks not verified" in s for s in data["open"]):
        return ["mutations parked until inventory and protection are verified"]
    if any(a["op"] != "brief" for a in actions):
        fk(repo, "mandate", "status", "--repo", str(repo))
        fk(repo, "rotate", "check", "--source", "codex", "--cwd", ".", "--newest")
    for action in actions:
        tip = action["tip"]
        restore = f"git branch recovered-{tip[:12]} {tip}"
        entry = dict(action, restore=restore)
        journal(repo, dict(entry, phase="intent"))
        try:
            result = execute(repo, action)
        except (RuntimeError, OSError, KeyError, ValueError) as error:
            journal(repo, dict(entry, phase="parked", detail=str(error)))
            results.append(f"{action['item']}: {error}")
            continue
        journal(repo, dict(entry, phase="done", detail=result))
        results.append(f"{action['item']}: {result}")
    return results
