"""The GitHub speed choice, made once per person (owner order 2026-12-12), and the one screen that asks for it.

    fieldkit github welcome [--if-new]      audit your repositories once per Fieldkit version and per new repository;
                                            gaps: show ONE screen (a person at a terminal) or use the saved choice
    fieldkit github standing [CHOICE|clear] show, set or clear the saved choice: long-horizon | ai-assisted-auditing | leave

The saved choice is applied to every existing and every future repository without asking again, logged, with the
snapshot `fieldkit github undo` reads. A run with nobody present and no saved choice changes nothing and files ONE
inbox item (never a block). Secret scanning, push protection, no force-push and no deletion of main are never touched.
"""
from fieldkit import asking
import json
import sys
import time
from pathlib import Path

from . import audit, engine
from .engine import GhError

CHOICES = {
    "long-horizon": "Fast and autonomous (long-horizon): no approvals, CI must be green, merges by itself, many pull requests at once",
    "ai-assisted-auditing": "Check each change myself (ai-assisted-auditing): one approval per pull request, the rest still automatic",
    "leave": "Leave as is: change nothing, ask nothing again",
}
ORDER = ["long-horizon", "ai-assisted-auditing", "leave"]
INBOX_TITLE = "Choose how fast GitHub may merge your work (one choice, once)"


def folder():
    from fieldkit.core import settings
    return Path(settings.state_root()) / "state" / "github"


def _read(name, default):
    try:
        return json.loads((folder() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(name, data):
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / name).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def decision():
    d = _read("standing.json", None)
    return d if isinstance(d, dict) and d.get("choice") in CHOICES else None


def set_decision(choice, by="owner"):
    if choice not in CHOICES:
        raise SystemExit(f"unknown choice '{choice}'. Choices: {', '.join(ORDER)}")
    _write("standing.json", {"choice": choice, "by": by, "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    _write("audited.json", {})                    # a new choice reaches every repository again


def clear_decision():
    try:
        (folder() / "standing.json").unlink()
    except OSError:
        pass


def version():
    from fieldkit import __version__
    return __version__


def audited():
    return _read("audited.json", {})


def mark(repos, ver=None):
    d = audited()
    for r in repos:
        d[r] = ver or version()
    _write("audited.json", d)


def hook_line():
    """SessionStart, read only, no network: one line when this Fieldkit version never audited the GitHub settings."""
    try:
        ver, seen = version(), audited()
        if ver in seen.values() or decision():
            return ""
        return "FIELDKIT GITHUB SPEED SETTINGS: not audited by this version. Run: fieldkit github welcome"
    except Exception:  # noqa: BLE001 - a courtesy line never breaks the session
        return ""


def log(row):
    folder().mkdir(parents=True, exist_ok=True)
    with open(folder() / "standing-log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(row, at=time.strftime("%Y-%m-%d %H:%M:%S")), ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------------ applying

def apply_standing(repo, choice, out=print, apply_profile=None, api=None):
    """Bring one repository to the saved choice, with no question: the profile through the same engine as
    `fieldkit github apply` (snapshot, read-back, undo), then the extra speed settings the profile has no field for.
    -> {repo, choice, changed: [...], failed: [...]}. 'leave' changes nothing."""
    res = {"repo": repo, "choice": choice, "changed": [], "failed": []}
    if choice == "leave":
        return res
    apply_profile = apply_profile or engine.apply_profile
    api = api or engine.api
    lines = []
    try:
        before = engine.values(engine.read_state(repo))
    except GhError:
        before = {}
    rc = apply_profile(choice, repo, ask=lambda _p: "y", out=lines.append, owner=lambda: True)
    try:                                    # every profile/ruleset change goes into the log, with before and after
        after = engine.values(engine.read_state(repo))
        for k in sorted(after):
            if k in before and not engine.same(before[k], after[k]):
                res["changed"].append({"id": k, "before": before[k], "after": after[k]})
    except GhError:
        pass
    res["profile_exit"] = rc
    if rc:
        res["failed"].append("profile")
    # the extras: settings in speed.yaml with a `set` body that still differ (never a safety setting)
    try:
        r = audit.audit_repo(repo, choice)
    except GhError as e:
        res["failed"].append(e.text)
        r = {"gaps": []}
    for g in r["gaps"]:
        if g["hard"] or not g.get("set") or "body" not in g["set"]:
            continue
        s = g["set"]
        try:
            api(s["method"], s["path"].format(repo=repo), s["body"])
            res["changed"].append({"id": g["id"], "before": g["now"], "after": g["wanted"]})
        except GhError as e:
            res["failed"].append(f"{g['id']}: {e.text}")
    log({"repo": repo, "choice": choice, "changed": res["changed"], "failed": res["failed"],
         "undo": "fieldkit github undo latest --repo " + repo})
    out(f"  {repo}: " + (f"{len(res['changed'])} extra setting(s) changed" if res["changed"] else "profile applied")
        + (f"; FAILED: {'; '.join(res['failed'])}" if res["failed"] else "") + "   undo: fieldkit github undo latest")
    return res


# ------------------------------------------------------------------------------------------------ the screen

def screen(results):
    """ONE plain screen: what holds you back, together, and the three choices."""
    gaps = [(r["repo"], g) for r in results for g in r["gaps"] if not g["hard"]]
    why = {}
    for _, g in gaps:
        why.setdefault(g["id"], g)
    worst = sorted(why.values(), key=lambda g: -audit._COST_ORDER[g["cost"]])[:5]
    now = min((r["merges_per_day_now"] for r in results if r["gaps"]), default=0)
    best = max((r["merges_per_day_profile"] for r in results), default=0)
    L = ["Your GitHub settings are holding you back.",
         f"{len(results)} repository(ies) checked; these settings stop you using your computer and your project at full capacity:", ""]
    for g in worst:
        L.append(f"  - {g['title']}: {g['effect']}")
    L += ["", f"Together: a ceiling of {now} merges a day without a person (not a measurement), instead of a ceiling of {best}.", "",
          "Pick once. It is saved and applied to every repository you have now and make later (each change is logged and can be undone):"]
    L += [f"  {i}. {CHOICES[c]}" for i, c in enumerate(ORDER, 1)]
    return "\n".join(L)


def _owner_present():
    from ..buildh import task
    try:
        return bool(task.owner_terminal())
    except Exception:  # noqa: BLE001 - not sure there is a person: there is none
        return False


def _file_item(results):
    from ..autopilot import inbox
    n = sum(1 for r in results if r["gaps"])
    return inbox.add(INBOX_TITLE,
                     f"{n} project(s) on GitHub have limits that slow the merges. Nobody was at a terminal and no choice is saved, "
                     "so nothing was changed.",
                     "fieldkit github standing long-horizon", kind="hardline", plain=False, explain=dict(
                         project="GitHub", plain="Limits on GitHub slow down the merges.",
                         approve_effect="The limits are lifted, so finished work merges by itself.",
                         leave_effect="The limits stay and merges stay slower."))


def welcome(if_new=False, ask=asking.read, out=print, lister=None, auditor=None, applier=None, present=None, item=None):
    """-> exit code. Audits only repositories not yet audited by this Fieldkit version; changes nothing without a
    saved choice or a person's answer."""
    lister, auditor = lister or audit.list_repos, auditor or audit.audit_repo
    applier, item = applier or apply_standing, item or _file_item
    try:
        repos = lister()
    except GhError as e:
        out("GitHub could not be read (" + e.text.splitlines()[0][:80] + "). Nothing was changed. After `gh auth login`: fieldkit github welcome")
        return 0
    ver, seen = version(), audited()
    todo = [r for r in repos if seen.get(r) != ver]
    if not todo:
        if not if_new:
            out("Every repository was already audited by this Fieldkit version.")
        return 0
    dec = decision()
    results = []
    pend = _read("pending.json", {})                   # B019-01: a run with no saved choice audits a repository once
    kept = {r.get("repo"): r for r in pend.get("results") or []} if pend.get("version") == ver else {}
    if dec is None and set(todo) <= set(kept):
        todo, results = [], [kept[r] for r in repos if r in kept and seen.get(r) != ver]
    for rp in todo:
        try:
            results.append(auditor(rp, dec["choice"] if dec and dec["choice"] != "leave" else audit.PROFILE_DEFAULT))
        except GhError:
            continue                                   # unreadable now: not marked, tried again next time
    gapped = [r for r in results if r["gaps"]]
    if not gapped or (dec and dec["choice"] == "leave"):
        mark([r["repo"] for r in results], ver)
        return 0
    if dec is None:
        if (present or _owner_present)():
            lines = screen(results).split("\n")
            top = len(ORDER) + 1                      # the choices and their sentence first: they are never cut off
            ans = asking.pick("Number [1-3] (anything else: ask again next time): ", lines[-top:] + [""] + lines[:-top],
                              ask=ask, say=out)
            if not (ans.isdigit() and 1 <= int(ans) <= len(ORDER)):
                out("Nothing chosen. Nothing changed.")
                return 0
            set_decision(ORDER[int(ans) - 1], by="person at terminal")
            dec = decision()
            out(f"Saved: {CHOICES[dec['choice']]}")
            if dec["choice"] == "leave":
                mark([r["repo"] for r in results], ver)
                return 0
        else:
            _write("pending.json", {"version": ver, "results": results})
            item(results)
            out("No saved choice and nobody at a terminal: nothing changed; one inbox item filed.")
            return 0
    failed = 0
    for r in gapped:
        res = applier(r["repo"], dec["choice"], out=out)
        failed += bool(res["failed"])
    mark([r["repo"] for r in results], ver)
    return 3 if failed else 0


def main_standing(choice, out=print):
    if choice in (None, "show"):
        d = decision()
        out("Saved choice: " + (f"{d['choice']} (set {d['at']} by {d['by']})" if d else "none")
            + "\nNEXT: " + ("fieldkit github welcome" if d else "fieldkit github standing long-horizon"))
        return 0
    if choice == "clear":
        clear_decision()
        out("Cleared. Nothing was changed on GitHub.")
        return 0
    set_decision(choice, by="owner" if _owner_present() else "agent on the owner's order")
    out(f"Saved: {CHOICES[choice]}\nNEXT: fieldkit github welcome   (applies it to every repository)")
    return 0


if __name__ == "__main__":
    sys.exit(welcome())
