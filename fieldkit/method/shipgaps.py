# Version: 1.0.0 · updated 26-12-14-16-00
"""Release gaps of every owner repo, for `fieldkit ship gaps` (`fk unreleased`); plan G15.6 (owner, 2026-12-14: every
Gorilla project's fixes reach its own release).

Read only, from the GitHub API alone (no clone, no fetch), through the same cached reader as `fk gh`: for each
non-archived repo the owner owns, the latest published release and how many commits its default branch holds that
the release does not. Before this, Zero read the table by hand (state/reports/history-audit/release-gaps.md); now any
session or small model runs one command, with no model awake.

    fieldkit ship gaps [--json]     exit 0 every repo released and current, 3 a repo has unreleased commits or no release
"""
from fieldkit.github import ghcore


def gap(slug, gh):
    """-> {"repo", "release", "behind"}; behind is an int, "all" (never released) or None (unknown, with "say")."""
    d, why = gh.json("api", f"repos/{slug}/releases/latest")
    if d is None:
        if "404" in (why or ""):
            return {"repo": slug, "release": None, "behind": "all"}
        return {"repo": slug, "release": None, "behind": None, "say": (why or "no answer")[:160]}
    tag = d.get("tag_name") or ""
    c, why = gh.json("api", f"repos/{slug}/compare/{tag}...HEAD")    # HEAD: the default branch
    n = (c or {}).get("ahead_by")
    if not isinstance(n, int):
        return {"repo": slug, "release": tag, "behind": None, "say": (why or "compare gave no count")[:160]}
    return {"repo": slug, "release": tag, "behind": n}


def gaps(gh=None, owner=None):
    """-> {"ok", "table", "error"?}; ok only when every owned repo has a release and nothing unreleased."""
    gh = gh or ghcore.reader()
    try:
        login, rows, _ = ghcore.reachable(gh, owner=owner)
    except ghcore.Stop as e:
        return {"ok": False, "table": [], "error": str(e)}
    mine = [r["nameWithOwner"] for r in rows if r["nameWithOwner"].split("/")[0].lower() == (owner or login or "").lower()]
    table = [gap(s, gh) for s in mine]
    return {"ok": bool(table) and all(t["behind"] == 0 for t in table), "table": table}


def lines(d):
    out = [f"SHIP GAPS {'OK' if d['ok'] else 'NOT OK'}"] + ([f"  DO  {d['error']}"] if d.get("error") else [])
    order = sorted(d["table"], key=lambda t: (t["behind"] == 0, t["repo"].lower()))
    for t in order:
        if t["behind"] == "all":
            out.append(f"  DO  {t['repo']}: never released")
        elif t["behind"] is None:
            out.append(f"  ??  {t['repo']}: unknown ({t.get('say', '')})")
        elif t["behind"]:
            out.append(f"  DO  {t['repo']}: {t['behind']} commits since {t['release']}")
        else:
            out.append(f"  OK  {t['repo']}: {t['release']} is current")
    if not d["ok"]:
        out.append("NEXT: release each DO repo with `fieldkit ship release vX.Y.Z` (or ship gh-release), one per batch window")
    return out
