"""Bootstrap of required checks (G11.45): a repository whose base branch requires NO check gets the two checks its own
pull request just proved green, so `fieldkit ship push --auto` can switch auto-merge on without anyone clicking.

Who acts: ship, with the owner-wide mandate (ship doctor only ADDS protection). Who learns: only GitHub, the same repository.
Rules: base requires nothing yet; the PR head's checks on BOTH systems (Ubuntu and Windows) are green and none is red
or still running; only names that reported are ever required (ship doctor refuses any other name).
Same on Windows, Linux and macOS.
"""
import json
from pathlib import Path

from ..core.sync import json_pages


def green_names(rows):
    """rows: the check_runs of the PR head. -> (names green, why not ready or '')."""
    if not rows:
        return [], "no check has reported on the pull request yet"
    waiting = sorted({str(r.get("name")) for r in rows if r.get("status") != "completed"})
    if waiting:
        return [], f"still running: {', '.join(waiting)}"
    red = sorted({str(r.get("name")) for r in rows if r.get("conclusion") not in ("success", "skipped", "neutral")})
    if red:
        return [], f"not green: {', '.join(red)}"
    return sorted({str(r.get("name")) for r in rows if r.get("conclusion") == "success"}), ""


def both_systems(names, repo):
    """-> (names for Ubuntu + Windows, why not). A system is told by the check name or the workflow's runs-on."""
    from ..core.sync import derive_os_jobs
    try:
        d = derive_os_jobs(list(names), Path(repo or ".") / ".github" / "workflows")
    except Exception as e:  # noqa: BLE001 - unreadable workflows: nothing is required
        return [], f"workflows unreadable ({type(e).__name__})"
    missing = [s for s in ("ubuntu", "windows") if not d.get(s)]
    if missing:
        return [], f"no green check proves {' and '.join(missing)}"
    return sorted(set(d["ubuntu"]) | set(d["windows"])), ""


def bootstrap(gh, run, repo, slug, sha, doctor=None):
    """gh: ship._gh. -> {"ok": bool, "names": [...], "why": str}. Never raises for GitHub trouble."""
    ok, out, err = gh(run, repo, "api", f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?per_page=100", "--paginate")
    if not ok:
        return {"ok": False, "names": [], "why": f"check runs unreadable: {err[:120]}"}
    try:
        rows = [x for page in json_pages(out) for x in page.get("check_runs") or []]
    except (ValueError, AttributeError):
        rows = []
    green, why = green_names(rows)
    if not green:
        return {"ok": False, "names": [], "why": why}
    names, why = both_systems(green, repo)
    if not names:
        return {"ok": False, "names": [], "why": why}
    if doctor is None:
        from .shipdoctor import doctor as doctor
    from ..github import engine
    from .ship import ship_env
    engine.ENV = ship_env()                    # ship's own gh login, as for its other calls; put back at once
    try:
        rep = doctor(slug, True, checks=names)
    finally:
        engine.ENV = None
    if rep.get("state") in ("not-managed", "not-checked") or rep.get("failed"):
        return {"ok": False, "names": names, "why": f"ship doctor: {rep.get('state')} {rep.get('failed') or rep.get('error', '')}"}
    return {"ok": True, "names": names, "why": ""}
