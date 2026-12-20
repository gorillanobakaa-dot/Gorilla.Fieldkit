"""`fieldkit ship whoami`: why would ship's gh calls have no login? One verdict line, no secret (G12.2).

2026-12-20: two headless jobs (T-20261220-083606-77f32e, T-20261220-075522-cc0862) stopped at "gh auth login" inside
`ship push --auto`, though the owner decided (inbox #145, "Yes, ship only") that ship may use the credential in a run.
This prints what ship's own environment looks like (folders and yes/no, never a token) and `gh auth status`'s exit code
as ship_env() sees it, so the next worker reads the cause instead of filing an inbox item."""
import os
import shutil
import sys

from fieldkit import proc as fkproc

SECRET_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


def facts(env=None, run=fkproc.run, which=shutil.which):
    """-> dict of plain facts about ship's environment. Values are paths or yes/no; a token's value is never read out."""
    from .ship import ship_env
    base = dict(os.environ if env is None else env)
    se = ship_env() if env is None else _ship_env_of(base)
    cfg = se.get("GH_CONFIG_DIR", "")
    hosts = os.path.join(cfg, "hosts.yml") if cfg else ""
    out = {
        "gh": which("gh") or "",
        "fieldkit": which("fieldkit") or "",
        "autopilot": base.get("FIELDKIT_AUTOPILOT", "") == "1",
        "run_gh_config_dir": base.get("GH_CONFIG_DIR", ""),
        "real_gh_config_dir_given": bool(base.get("FIELDKIT_REAL_GH_CONFIG_DIR")),
        "ship_gh_config_dir": cfg,
        "ship_gh_config_has_hosts_yml": bool(hosts and os.path.isfile(hosts)),
        "appdata_set": bool(base.get("APPDATA")),
        "token_variable_set_in_ship_env": sorted(k for k in SECRET_KEYS if se.get(k)),
        "token_variable_set_in_run_env": sorted(k for k in SECRET_KEYS if base.get(k)),
    }
    try:
        r = run(["gh", "auth", "status"], capture_output=True, text=True, timeout=30, env=se)
        out["gh_auth_status_exit"] = r.returncode
    except (OSError, ValueError) as e:
        out["gh_auth_status_exit"] = -1
        out["gh_error"] = type(e).__name__
    out["verdict"], out["next"] = verdict(out)
    return out


def _ship_env_of(base):
    from . import ship
    old = os.environ.copy()
    try:
        os.environ.clear()
        os.environ.update(base)
        return ship.ship_env()
    finally:
        os.environ.clear()
        os.environ.update(old)


def verdict(f):
    """-> (one line, next step) from the facts."""
    if not f["gh"]:
        return "no gh program on PATH", "install GitHub CLI (fieldkit emerge list shows the recipe)"
    if f["gh_auth_status_exit"] == 0:
        return "gh is logged in for ship", "ship push --auto can open the PR"
    if f["autopilot"] and not f["ship_gh_config_has_hosts_yml"] and not f["appdata_set"]:
        return ("autopilot run without APPDATA: ship cannot find gh's account folder",
                "set FIELDKIT_REAL_GH_CONFIG_DIR in the launcher (autopilot/run.py), not by hand")
    if f["autopilot"] and f["ship_gh_config_dir"] == f["run_gh_config_dir"] and not f["real_gh_config_dir_given"]:
        return "ship_env left gh's config folder hidden", "ship_env must restore GH_CONFIG_DIR (method/ship.py)"
    if not f["autopilot"] and f["run_gh_config_dir"] and not f["ship_gh_config_has_hosts_yml"]:
        return "the run hides gh's account but FIELDKIT_AUTOPILOT is not 1", "the launcher must keep FIELDKIT_AUTOPILOT=1"
    return ("gh has no login in ship's environment (folder %s)" % (f["ship_gh_config_dir"] or "default"),
            "the owner runs `gh auth login` once at a real terminal")


def one_line(f):
    """The line `ship push` prints when a gh call fails."""
    return f"ship whoami: {f['verdict']} -> {f['next']}"


def main(argv=None, prog="fieldkit ship whoami"):
    argv = list(sys.argv[1:] if argv is None else argv)
    f = facts()
    if "--json" in argv:
        import json
        print(json.dumps(f, indent=2))
    else:
        for k, v in f.items():
            print(f"{k}: {v}")
        print("NEXT: " + f["next"])
    return 0 if f["gh_auth_status_exit"] == 0 else 3
