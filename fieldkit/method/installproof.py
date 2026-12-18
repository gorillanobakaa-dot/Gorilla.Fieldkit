"""Run a project's install check and record the candidate bytes on that runner."""

import argparse
import json
import os
import platform
import re
import shutil
import stat
import subprocess
from fieldkit import proc as fkproc
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

import yaml

from ..core import host
from . import releasecandidate as candidate
from .ship import git


def observe_host():
    machine = host.host()
    system = host.this_platform()
    version = machine["release"]
    if system == "macos":
        version = platform.mac_ver()[0]
    elif system == "linux":
        version = host._os_release().get("VERSION_ID", version)
    arch = machine["machine"].lower()
    return system, machine["distro"], {"amd64": "x86_64", "aarch64": "arm64"}.get(arch, arch), version


@contextmanager
def runnable_installer(package, member):
    if member is None:
        yield package
        return
    name = candidate.installer_member(member)
    if package.suffix.casefold() != ".zip":
        raise candidate.Refused("installer_member requires a ZIP candidate")
    with tempfile.TemporaryDirectory(prefix="fieldkit-installer-") as folder:
        extracted = Path(folder) / ("installer" + PurePosixPath(name).suffix)
        try:
            with zipfile.ZipFile(package) as archive:
                entries = [entry for entry in archive.infolist() if entry.filename == name]
                if len(entries) != 1:
                    raise candidate.Refused(f"expected one ZIP member {name!r}, found {len(entries)}")
                entry = entries[0]
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if entry.is_dir() or not entry.file_size or mode not in (0, stat.S_IFREG):
                    raise candidate.Refused(f"ZIP member {name!r} must be a nonempty regular installer")
                with archive.open(entry) as source, extracted.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise candidate.Refused(f"cannot read ZIP installer: {exc}") from exc
        extracted.chmod(0o700)
        yield extracted


def read_checks(path, kind):
    """The install command writes {checklist id: true} to FIELDKIT_CHECKS for each thing it found in place."""
    wanted = candidate.checklist().get(kind, {})
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {item: True for item in wanted if isinstance(found, dict) and found.get(item) is True}


def prove_local(repo, target, host, version, installer, checks_file, output, *, assets=(), observe=observe_host):
    """A signed-by-seal proof of a REAL install on a household machine (a target whose policy says proof: local).
    The install command has already run on this host and written its checks file; this records and seals the result."""
    from .ship import git

    commit = git(repo, "rev-parse", "--verify", "HEAD").stdout.strip()
    spec = ((candidate.policy_at(repo, commit) or {}).get("targets") or {}).get(target)
    if not spec or spec.get("proof") != "local" or spec.get("host") != host:
        raise candidate.Refused(f"{target}: policy does not allow a local proof from host {host}")
    system, distro, arch, os_version = observe()
    installer = Path(installer).resolve(strict=True)
    digests = {p.name: candidate.file_digest(p) for p in [installer, *(Path(a).resolve(strict=True) for a in assets)]}
    proof = {"target": target, "version": version, "commit": commit, "platform": spec["platform"], "arch": arch,
             "os_version": os_version, "installed": True, "installer": installer.name, "host": host,
             "checks": read_checks(checks_file, spec.get("kind")), "assets": digests}
    proof["seal"] = candidate.seal(proof)
    Path(output).write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return proof


def record(repo, target, version, installer, assets, output, command, *, env=None,
           observe=observe_host, run=fkproc.run):
    """The checked-in command must install FIELDKIT_INSTALLER and verify FIELDKIT_VERSION."""
    env = dict(os.environ if env is None else env)
    if env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_EVENT_NAME") not in ("push", "workflow_dispatch"):
        raise candidate.Refused("install proof requires a push or dispatch GitHub Actions run")
    commit = git(repo, "rev-parse", "--verify", "HEAD").stdout.strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or env.get("GITHUB_SHA") != commit:
        raise candidate.Refused("the checkout differs from the Actions run commit")
    policy = candidate.policy_at(repo, commit)
    spec = (policy or {}).get("targets", {}).get(target)
    if not spec:
        raise candidate.Refused(f"no installer policy for {target} in the Actions run commit")
    workflow, _, _ = env.get("GITHUB_WORKFLOW_REF", "").partition("@")
    if workflow != f"{env.get('GITHUB_REPOSITORY')}/{spec['workflow']}":
        raise candidate.Refused(f"{target}: unexpected Actions workflow")
    if not re.fullmatch(r"[0-9][a-zA-Z0-9.+-]*", version):
        raise candidate.Refused("expected the exact product version without the v prefix")
    installer = Path(installer).resolve(strict=True)
    if not re.fullmatch(spec["installer"].replace("{version}", re.escape(version)), installer.name):
        raise candidate.Refused(f"{target}: unexpected installer name {installer.name}")
    member = spec.get("installer_member")
    system, distro, arch, os_version = observe()
    minimum = spec.get("minimum_os")
    if (spec["platform"] not in (system, distro) or arch != spec["arch"]
            or (minimum and not re.fullmatch(re.escape(minimum) + r"(?:\.\d+)*", os_version))):
        raise candidate.Refused(f"{target}: runner reports {system}/{distro} {arch} {os_version}")
    paths = {installer.name: installer}
    for asset in assets:
        path = Path(asset).resolve(strict=True)
        if path.name.casefold() in {name.casefold() for name in paths}:
            raise candidate.Refused(f"duplicate proof asset: {path.name}")
        paths[path.name] = path
    for name, path in paths.items():
        candidate.filename(name)
        if not path.is_file() or path.stat().st_size == 0:
            raise candidate.Refused(f"missing or empty proof asset: {name}")
    candidate.install_inputs(target, spec, paths, version)
    digests = {name: candidate.file_digest(path) for name, path in paths.items()}
    with runnable_installer(installer, member) as runnable, tempfile.TemporaryDirectory() as scratch:
        checks_file = Path(scratch) / "checks.json"
        env.update(FIELDKIT_INSTALLER=str(runnable), FIELDKIT_VERSION=version, FIELDKIT_CHECKS=str(checks_file))
        run(command, cwd=repo, env=env, check=True, timeout=1800)
        checks = read_checks(checks_file, spec.get("kind"))
    if any(candidate.file_digest(path) != digests[name] for name, path in paths.items()):
        raise candidate.Refused("candidate bytes changed during the install check")
    proof = {"target": target, "version": version, "commit": commit, "platform": spec["platform"],
             "arch": arch, "os_version": os_version, "installed": True, "installer": installer.name,
             "checks": checks, "assets": digests}
    if member is not None:
        proof["installer_member"] = member
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(proof, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--target", required=True)
    parser.add_argument("--version", required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--installer", type=Path)
    inputs.add_argument("--directory", type=Path, help="choose the installer by its policy filename in this directory")
    parser.add_argument("--asset", action="append", default=[], type=Path)
    parser.add_argument("--cover-directory", action="store_true", help="also record other files in --directory")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-host", help="record a LOCAL proof (policy proof: local) from this host; the install "
                                             "command has already run here and written FIELDKIT_CHECKS' file: --checks")
    parser.add_argument("--checks", type=Path, help="with --local-host: the JSON the install command wrote")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if args.local_host:
        try:
            if not (args.installer and args.checks):
                raise candidate.Refused("--local-host needs --installer and --checks")
            prove_local(args.repo, args.target, args.local_host, args.version, args.installer, args.checks,
                        args.output, assets=args.asset)
        except (ValueError, OSError, subprocess.SubprocessError, yaml.YAMLError) as exc:
            parser.exit(3, f"Local install proof refused: {exc}\n")
        print(f"LOCAL INSTALL PROOF: {args.target} {args.version} on {args.local_host} -> {args.output}")
        return
    if not command:
        parser.error("provide the install and verification command after --")
    try:
        if args.directory:
            tagged = candidate.policy_at(args.repo, "HEAD") or {}
            spec = tagged.get("targets", {}).get(args.target)
            if spec is None:
                raise candidate.Refused(f"no installer policy for {args.target}")
            pattern = spec["installer"].replace("{version}", re.escape(args.version))
            files = list(args.directory.iterdir())
            matches = [path for path in files if re.fullmatch(pattern, path.name)]
            if len(matches) != 1:
                raise candidate.Refused(f"{args.target}: expected one matching installer, found {len(matches)}")
            args.installer = matches[0]
            if args.cover_directory:
                args.asset.extend(path for path in files if path != args.installer)
        record(args.repo, args.target, args.version, args.installer, args.asset, args.output, command)
    except (ValueError, OSError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        parser.exit(3, f"Install proof refused: {exc}\n")
    print(f"INSTALL PROOF: {args.target} {args.version} -> {args.output}")


if __name__ == "__main__":
    main()
