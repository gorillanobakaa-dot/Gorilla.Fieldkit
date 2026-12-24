"""Only the owner's identity on commits (R9, owner 2026-12-19).

    fieldkit ship preflight --only identity     (alias `fk identity`) the commits of this branch
    python -m fieldkit.method.identity range A..B | config | owner

GitHub credits a commit to the account that owns its author EMAIL. 4299 commits carried the placeholder
your-email@example.com and showed the stranger "renoschubert" in the Contributors box. The allow list is data
(fieldkit/desk/commit_identity.yaml). One setting names the owner: $FIELDKIT_GIT_EMAIL, "git_email" and "git_name" in
fieldkit.local.json, else `gh api user`; never a placeholder, never a private address.
Exit codes: 0 fine, 2 refused (one plain line says how to fix it).
"""
import fnmatch
import os
import re
import sys
from pathlib import Path

from .. import proc as fkproc
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).resolve().parent.parent / "desk" / "commit_identity.yaml"
FIX = ("set the owner's noreply address: git config user.email ID+LOGIN@users.noreply.github.com "
       "(fk identity shows the right one), then git commit --amend --reset-author")


def allowed_patterns(path=DATA):
    d = load_yaml(Path(path).read_text(encoding="utf-8")) or {}
    return [str(p).lower() for p in (d.get("owners") or []) + (d.get("bots") or [])]


def is_allowed(email, patterns=None):
    email = (email or "").strip().lower()
    pats = allowed_patterns() if patterns is None else patterns
    return bool(email) and any(fnmatch.fnmatchcase(email, p) for p in pats)


def _git(repo, *args, must=False):
    """git's answer; "" when it gave none, or with `must` an error: a check that read nothing must not say OK."""
    r = fkproc.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode and must:
        raise RuntimeError(f"git {args[0]} gave no answer, so no commit was checked: {(r.stderr or '').strip()[:200]}")
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def owner(repo="."):
    """-> (name, noreply email) of the owner from the one setting, or None (offline and not set)."""
    env = os.environ.get("FIELDKIT_GIT_EMAIL")
    if env:
        return os.environ.get("FIELDKIT_GIT_NAME") or "gorilla", env
    try:
        from ..core import settings
        loc = settings.local_settings() or {}
    except Exception:  # noqa: BLE001 - no settings: the next source
        loc = {}
    if loc.get("git_email"):
        return loc.get("git_name") or "gorilla", loc["git_email"]
    from . import mergeproof
    return mergeproof.gh_noreply(repo)


def commits(repo, rng):
    """-> [(sha, author name, author email, committer name, committer email)] of the range."""
    out = _git(repo, "log", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce", rng, must=True)
    return [tuple(line.split("\x1f")) for line in out.splitlines() if line.count("\x1f") == 4]


def check_range(repo, rng, patterns=None):
    """-> [finding line] for every commit of the range whose author or committer email is not on the allow list."""
    pats = allowed_patterns() if patterns is None else patterns
    found = []
    for sha, an, ae, cn, ce in commits(repo, rng):
        for role, name, email in (("author", an, ae), ("committer", cn, ce)):
            if not is_allowed(email, pats):
                found.append(f"{sha[:9]} {role} {email or '(empty)'} ({name})")
    return found


def check_config(repo=".", patterns=None):
    """-> '' when the email a commit made now would carry is allowed, else the finding."""
    if "github.com" not in _git(repo, "remote", "get-url", "origin"):
        return ""                                  # not a GitHub clone: nothing there is credited (push-check and preflight still look)
    email = (os.environ.get("GIT_AUTHOR_EMAIL") or _git(repo, "config", "user.email"))
    ce = os.environ.get("GIT_COMMITTER_EMAIL") or email
    for role, e in (("author", email), ("committer", ce)):
        if e and not is_allowed(e, patterns):      # none set: git refuses the commit itself (a CI runner, a fresh clone)
            return f"git would commit as {role} {e or '(no email set)'}"
    return ""


def message(found):
    return (f"identity REFUSED: {len(found)} commit identity(ies) GitHub would credit to a stranger: "
            f"{'; '.join(found[:4])}. FIX: {FIX}")


def gate(root, base="main"):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    found = check_range(root, f"origin/{base}..HEAD")
    return message(found) if found else None


def _say_range(rng):
    try:
        found = check_range(".", rng)
    except RuntimeError as e:
        print(f"identity NOT CHECKED: {e}")
        return 2
    print(message(found) if found else f"identity OK: every commit of {rng} has an allowed author and committer")
    return 2 if found else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "config"
    if cmd == "owner":
        who = owner()
        print(f"{who[0]} <{who[1]}>" if who else "no owner identity: set git_email in fieldkit.local.json")
        return 0 if who else 1
    if cmd == "range" and len(argv) > 1:
        return _say_range(argv[1])
    f = check_config(".")
    print(f"identity REFUSED: {f}. FIX: {FIX}" if f else "identity OK: the next commit carries an allowed email")
    return 2 if f else 0


if __name__ == "__main__":
    sys.exit(main())
