"""`fk gh cache`: the GitHub Actions cache of a repository, and the one way to clear what no workflow makes anymore.

Owner 2026-12-12 (GitHub harness overhaul, part 2): the cache held 10.8 GB against GitHub's 10 GB limit, so GitHub
evicted entries and runs downloaded their packages again. The cause was setup-python's `cache: pip` keyed on the whole
pyproject.toml and saved once per pull request scope; .github/actions/pip-cache replaced it.

    fk gh cache [--repo O/N]              size, limit, entries per key family, and how much sits in pull request scopes
    fk gh cache prune [--repo O/N]        remove the entries whose key family no workflow of this checkout makes any more
                                          (proof: read from .github); each removal is one line in state/ghnow/actions.jsonl
    --dry-run   say what would go, remove nothing        --json   the result as data

A family a workflow still makes is never removed (GitHub evicts those itself after 7 days unused). Nothing here touches
a branch, a run, a tag or an artifact.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fieldkit.github import ghact, ghcore
from fieldkit.github.ghcore import Stop

LIMIT_BYTES = 10 * 1024 ** 3        # GitHub's cache limit per repository (it evicts the oldest past it)


def family(key):
    """A key without its hashes and numbers: entries that differ only by a dependency hash are one family."""
    return re.sub(r"\d{3,}", "N", re.sub(r"[0-9a-f]{12,}", "H", key or ""))


class Cut(list):
    """A listing that stopped at its page cap: `summary` carries it as `partial` and `render` prints it."""


def _say_cut(repo, out, page):
    if page > 20:                                     # G19.323 W181: the totals are of a part, and it is said
        print(f"cache list of {repo} cut after {len(out)} entries (20 pages): totals are partial", file=sys.stderr)
        return Cut(out)
    return out


def read(gh, repo):
    out, page = [], 1
    while page <= 20:
        d, why = gh.json("api", f"repos/{repo}/actions/caches?per_page=100&page={page}")
        if d is None:
            raise Stop(f"The cache of {repo} could not be read: {(why or 'no answer').strip()[:120]}")
        rows = d.get("actions_caches") or []
        out += [{"id": c.get("id"), "key": c.get("key") or "", "ref": c.get("ref") or "", "bytes": c.get("size_in_bytes") or 0,
                 "used": c.get("last_accessed_at")} for c in rows]
        if len(rows) < 100:
            break
        page += 1
    return _say_cut(repo, out, page)


def summary(entries):
    fams = {}
    for e in entries:
        f = fams.setdefault(family(e["key"]), {"family": family(e["key"]), "entries": 0, "bytes": 0})
        f["entries"] += 1
        f["bytes"] += e["bytes"]
    total = sum(e["bytes"] for e in entries)
    pr = sum(e["bytes"] for e in entries if e["ref"].startswith("refs/pull/"))
    return {"entries": len(entries), "bytes": total, "limit_bytes": LIMIT_BYTES, "over": total > LIMIT_BYTES,
            "partial": f"first {len(entries)} read" if isinstance(entries, Cut) else "",
            "pr_scope_bytes": pr, "families": sorted(fams.values(), key=lambda f: -f["bytes"])}


def produced(root="."):
    """-> (key prefixes the workflows of this checkout write, setup-python pip still used?). Read from .github."""
    gh_dir = Path(root) / ".github"
    texts = [p.read_text(encoding="utf-8", errors="replace") for p in sorted(gh_dir.rglob("*.yml"))]
    prefixes = set()
    for t in texts:
        for m in re.finditer(r"(?m)^\s*key:\s*['\"]?([^$'\"\n]*)", t):
            prefixes.add(m.group(1).strip())     # "" = a key that starts with an expression: any key may be its
    setup_pip = any(re.search(r"(?m)^\s*cache:\s*['\"]?pip", t) for t in texts)
    return prefixes, setup_pip


def orphan(e, prefixes, setup_pip):
    """True when no workflow makes this entry's key any more (it would only take space until GitHub evicts it)."""
    k = e["key"]
    if k.startswith("setup-python-"):
        return not setup_pip
    return not any(k.startswith(p) for p in prefixes)     # "" in prefixes matches every key: nothing is proven orphan


def prune(repo, gh=None, act=None, dry=False, root="."):
    gh = gh or ghcore.reader()
    if repo != ghact.default_repo() and root == ".":
        raise Stop(f"Prune reads which caches the workflows make from this checkout; {repo} is not this checkout. "
                   f"Run it inside {repo}'s folder.", 2)
    prefixes, setup_pip = produced(root)
    entries = read(gh, repo)
    gone = [e for e in entries if orphan(e, prefixes, setup_pip)]
    res = {"repo": repo, "before": summary(entries), "prefixes": sorted(prefixes), "setup_python_pip": setup_pip,
           "removed": [], "failed": [], "result": "dry-run" if dry else "done"}
    if dry:
        res["would"] = [{"key": e["key"], "ref": e["ref"], "bytes": e["bytes"]} for e in gone]
        return res
    a = act or ghact.actor(repo)
    for e in gone:
        rc, _, err = a._gh("api", "-X", "DELETE", f"repos/{repo}/actions/caches/{e['id']}")
        row = {"action": "cache-prune", "repo": repo, "target": e["key"], "ref": e["ref"], "bytes": e["bytes"],
               "why": "no workflow of this checkout makes this key any more", "result": "done" if rc == 0 else "failed"}
        if rc:
            row["error"] = (err or "").strip()[-200:]
        ghact.record(row)
        (res["removed"] if rc == 0 else res["failed"]).append(row)
    if res["failed"]:
        res["result"] = "failed"
    return res


def gb(n):
    return f"{n / 1024 ** 3:.1f} GB"


def render(repo, s):
    L = [f"ACTIONS CACHE of {repo}: {gb(s['bytes'])} of {gb(s['limit_bytes'])} in {s['entries']} entries"
         + ("  OVER THE LIMIT: GitHub evicts the oldest, runs download again" if s["over"] else ""),
         f"  in pull request scopes: {gb(s['pr_scope_bytes'])} (a pull request cannot read another's; main's are shared)"]
    if s.get("partial"):
        L.append(f"  PARTIAL: {s['partial']}; the size and the limit line are of this part, not the whole")
    for f in s["families"][:8]:
        L.append(f"  {gb(f['bytes']):>8}  {f['entries']:4d}  {f['family'][:90]}")
    return "\n".join(L)


def usage():
    return ("fk gh cache [--repo O/N]          the Actions cache: size against the 10 GB limit, per key family\n"
            "fk gh cache prune [--repo O/N]    remove what no workflow makes any more (each removal logged)\n"
            "  --dry-run   say what would go, remove nothing     --json   the result as data\n"
            "Examples: fk gh cache     fk gh cache prune --dry-run")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit gh cache", add_help=False)
    ap.add_argument("verb", nargs="?", choices=["prune"])
    ap.add_argument("--repo")
    ap.add_argument("--dry-run", dest="dry", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a, rest = ap.parse_known_args(argv if argv is not None else sys.argv[1:])
    if a.help or rest:
        print(usage())
        return 0 if a.help else 2
    repo = a.repo or ghact.default_repo()
    try:
        if not repo:
            raise Stop("Name the repository: --repo OWNER/NAME (this folder is not a GitHub checkout).", 2)
        if a.verb == "prune":
            res = prune(repo, dry=a.dry)
        else:
            res = {"repo": repo, **summary(read(ghcore.reader(), repo)), "result": "read"}
    except Stop as e:
        print(e.text)
        print("NEXT: fk gh cache --help")
        return e.code
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    elif a.verb == "prune":
        print(render(repo, res["before"]))
        if res["result"] == "dry-run":
            print(f"WOULD remove {len(res['would'])} entries, {gb(sum(x['bytes'] for x in res['would']))}: no workflow makes their keys")
        else:
            print(f"REMOVED {len(res['removed'])} entries, {gb(sum(x['bytes'] for x in res['removed']))}"
                  + (f"; {len(res['failed'])} FAILED (state/ghnow/actions.jsonl)" if res["failed"] else ""))
        print("NEXT: fk gh cache")
    else:
        print(render(repo, res))
        print("NEXT: " + ("fk gh cache prune --dry-run" if res["over"] else "fk gh"))
    return {"done": 0, "dry-run": 0, "read": 0, "failed": 1}[res["result"]]

