"""`fieldkit release init`: give a project the installer release rule (policy, workflow, installer templates).

The rule and its checklist: fieldkit/method/installer_checklist.yaml (one file). Nothing is overwritten."""

import re
from pathlib import Path

from . import releasecandidate as rc
from fieldkit.core.settings import load_yaml

TEMPLATES = Path(__file__).with_name("release_templates")
DEFAULTS = {  # kind -> (policy platform, arch, installer pattern, runner / container)
    "windows": ("windows", "x86_64", "{app}-{{version}}-setup\\.exe", "windows-latest"),
    "deb": ("debian", "amd64", "{app}_{{version}}_amd64\\.deb", "debian:stable"),
    "arch": ("arch", "x86_64", "{app}-{{version}}-1-x86_64\\.pkg\\.tar\\.zst", "archlinux:latest"),
    "macos": ("macos", "x86_64", "{app}-{{version}}\\.pkg", "macos-latest"),
}


def _text(name):
    return (TEMPLATES / name).read_text(encoding="utf-8")


def _put(path, text, written, force=False):
    if path.exists() and not force:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    written.append(str(path))


OLD_KEYS = ("self_hosted", "spool", "spool_dir", "runs_on")      # the retired self-hosted spool requirement
KIND_OF = {"windows": "windows", "debian": "deb", "ubuntu": "deb", "linux": "deb", "arch": "arch", "macos": "macos"}


def migrate(repo):
    """An older policy (no kind per target, or the retired spool requirement) is rewritten to the new schema,
    the old file kept as .bak first. -> True when it changed anything."""
    import yaml

    path = Path(repo) / rc.POLICY_PATH
    if not path.is_file():
        return False
    data = load_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return False
    changed = False
    for key in OLD_KEYS:
        changed |= data.pop(key, None) is not None
    for spec in (data.get("targets") or {}).values():
        if not isinstance(spec, dict):
            continue
        for key in OLD_KEYS:
            changed |= spec.pop(key, None) is not None
        if "kind" not in spec and spec.get("platform") in KIND_OF:
            spec["kind"] = KIND_OF[spec["platform"]]
            changed = True
    if changed:
        path.with_name(path.name + ".bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8", newline="\n")
    return changed


def migrate_enrolled(repos=None, say=print):
    """`fieldkit update --apply`: migrate the policy of every enrolled repo this machine knows. -> [repo paths changed]."""
    if repos is None:
        from ..core import sync
        repos = sync.repos()
    done = []
    for repo in repos:
        try:
            if migrate(repo):
                done.append(str(repo))
        except Exception as e:  # noqa: BLE001 - one unreadable policy must not stop the others
            say(f"release policy NOT upgraded in {repo}: {str(e)[:160]}")
    return done

def init(repo, app, kinds=None, *, terminal=False, local_hosts=None):
    """Write the policy, the release-candidate workflow and the installer templates; return the files written."""
    if not re.fullmatch(r"[a-z][a-z0-9-]*", app or ""):
        raise rc.Refused("app must be a lowercase name (letters, digits, dashes)")
    kinds = list(kinds or DEFAULTS)
    if any(k not in DEFAULTS for k in kinds):
        raise rc.Refused(f"kind must be one of {', '.join(DEFAULTS)}")
    local_hosts = local_hosts or {}
    repo, written, targets, jobs = Path(repo), [], [], []
    if migrate(repo):
        written.append(str(repo / rc.POLICY_PATH) + " (migrated, old file kept as .bak)")
    for kind in kinds:
        platform, arch, pattern, runner = DEFAULTS[kind]
        lines = [f"  {kind}:", f"    kind: {kind}", f"    platform: {platform}", f"    arch: {arch}",
                 f"    installer: '{pattern.format(app=app)}'"]
        if kind in local_hosts:
            lines += ["    proof: local", f"    host: {local_hosts[kind]}"]
        else:
            lines.append("    workflow: .github/workflows/release-candidate.yml")
            container = f"\n    container: {runner}" if ":" in runner else ""
            on = "ubuntu-latest" if container else runner
            jobs.append(f"  {kind}:\n    runs-on: {on}{container}\n    steps:\n"
                        "      - uses: actions/checkout@v4\n"
                        f"      - run: echo \"build, then: python -m fieldkit.method.installproof --target {kind} "
                        "--version ${GITHUB_REF_NAME#v} --directory dist --output proof.json -- ./install-check\"\n"
                        "      - uses: actions/upload-artifact@v4\n"
                        f"        with: {{name: install-proof-{kind}, path: proof.json}}")
        targets.append("\n".join(lines))
    _put(repo / rc.POLICY_PATH, _text("fieldkit-release.yaml.tmpl").replace("@TARGETS@", "\n".join(targets)) + "", written)
    if jobs:
        _put(repo / ".github/workflows/release-candidate.yml",
             _text("release-candidate.yml.tmpl").replace("@JOBS@", "\n".join(jobs)), written)
    sub = {"@APP@": app, "@TERMINAL@": "true" if terminal else "false"}
    for kind, name, dest in (("windows", "windows.iss.tmpl", f"packaging/{app}.iss"),
                             ("deb", "app.desktop.tmpl", f"packaging/{app}.desktop"),
                             ("arch", "app.desktop.tmpl", f"packaging/{app}.desktop"),
                             ("macos", "macos-pkg.sh.tmpl", "packaging/macos-pkg.sh")):
        if kind in kinds:
            text = _text(name)
            for key, value in sub.items():
                text = text.replace(key, value)
            _put(repo / dest, text, written)
    rc.validate_policy(rc.read_mapping(repo / rc.POLICY_PATH))      # what we wrote is a valid policy
    return written


def status(repo):
    """The release-ready check: does this project declare the installer policy? -> (ok, plain line)."""
    path = Path(repo) / rc.POLICY_PATH
    if not path.is_file():
        return False, f"no {rc.POLICY_PATH}: run `fieldkit release init --repo . --app NAME`"
    try:
        policy = rc.validate_policy(rc.read_mapping(path))
    except (rc.Refused, OSError, ValueError) as exc:
        return False, f"{rc.POLICY_PATH} is refused: {exc}"
    return True, f"{rc.POLICY_PATH} ok ({len(policy.get('targets', {}))} installer targets)"
