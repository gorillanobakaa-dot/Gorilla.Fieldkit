"""Verify a complete release candidate and promote a verified GitHub draft."""

import hashlib
import json
import math
import re
import subprocess
import sys
from fieldkit import proc as fkproc
import tempfile
import time
from contextlib import nullcontext
from functools import partial
from itertools import count
from pathlib import Path
from urllib.parse import quote

import yaml
from fieldkit.core.settings import load_yaml

POLICY_PATH = ".github/fieldkit-release.yaml"
SLUG = re.compile(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+")
WORKFLOW = re.compile(r"\.github/workflows/[a-zA-Z0-9_.-]+\.ya?ml")


class Refused(ValueError):
    """A release cannot advance with the available evidence."""


DEVICE_KEYS = frozenset({"host", "hosts", "device", "machine", "runs_on_host", "local_host"})


def registered_policy(slug):
    from ..cookbook import registry

    for project in registry.load_all():
        policy = project.get("release")
        if policy and policy["repo"].lower() == slug.lower():
            return policy
    return None


def policy_at(repo, ref):
    """Read the policy blob from Git, independent of the working tree."""
    from .ship import git

    commit = git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if commit.returncode:
        return None
    tree = git(repo, "ls-tree", commit.stdout.strip(), "--", POLICY_PATH)
    if tree.returncode:
        raise Refused(f"cannot inspect {POLICY_PATH} in {ref}")
    if not tree.stdout:
        return None
    entry, _, name = tree.stdout.strip().partition("\t")
    mode, kind, blob = entry.split()
    if mode not in ("100644", "100755") or kind != "blob" or name != POLICY_PATH:
        raise Refused(f"{POLICY_PATH} must be a regular file in {ref}")
    result = git(repo, "cat-file", "blob", blob)
    if result.returncode:
        raise Refused(f"cannot read {POLICY_PATH} in {ref}")
    return validate_policy(load_yaml(result.stdout))


def effective_policy(repo, ref, slug):
    policy = policy_at(repo, ref)
    if policy is None:
        policy = registered_policy(slug)
    if policy is None:
        raise Refused("no release policy declared in the tagged tree")
    return policy


def validate_policy(data):
    policy = mapping(data)
    if type(policy.get("schema")) is not int or policy["schema"] != 1:
        raise Refused("release policy requires schema: 1")
    if policy.get("publication", "local") not in ("local", "single-publisher"):
        raise Refused("publication must be local or single-publisher")
    targets = mapping(policy.get("targets", {}))
    if policy.get("distribution") == "source" and not targets:
        workflow = policy.get("source_workflow")
        if workflow is not None and (not isinstance(workflow, str) or not WORKFLOW.fullmatch(workflow)):
            raise Refused("source_workflow must name a GitHub Actions workflow")
        if policy.get("source_archive", False) is not True and "source_archive" in policy:
            raise Refused("source_archive must be true or absent")
        if policy.get("source_archive") and not workflow:
            raise Refused("source_archive needs source_workflow: the archive must come from that run")
        return policy
    if policy.get("distribution") != "installers" or not targets:
        raise Refused("declare installer targets or explicit source distribution")
    for target, spec in targets.items():
        if not isinstance(target, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", target):
            raise Refused(f"invalid target: {target!r}")
        spec = mapping(spec)
        # proof: local is main's deliberate household-machine proof (P54); it names its host.
        bound = sorted(set(spec) & (DEVICE_KEYS - ({"host"} if spec.get("proof") == "local" else set())))
        if bound:
            raise Refused(f"{target}: a release may not need a physical device or named host ({', '.join(bound)}); "
                          "the proof runs on a GitHub runner")
        local = spec.get("proof") == "local"
        for field in ("platform", "arch", "installer") + (() if local else ("workflow",)):
            if not isinstance(spec.get(field), str) or not spec[field].strip():
                raise Refused(f"{target}: expected {field}")
        if not local and not WORKFLOW.fullmatch(spec["workflow"]):
            raise Refused(f"{target}: workflow must name a GitHub Actions workflow")
        if "{version}" not in spec["installer"]:
            raise Refused(f"{target}: installer pattern must include {{version}}")
        try:
            re.compile(spec["installer"].replace("{version}", "0"))
        except re.error as exc:
            raise Refused(f"{target}: invalid installer pattern: {exc}") from exc
        inputs = spec.get("install_inputs", [])
        if not isinstance(inputs, list) or any(not isinstance(pattern, str) or not pattern for pattern in inputs):
            raise Refused(f"{target}: install_inputs must be a list of asset filename patterns")
        for pattern in inputs:
            try:
                re.compile(pattern.replace("{version}", "0"))
            except re.error as exc:
                raise Refused(f"{target}: invalid install input pattern: {exc}") from exc
        if "minimum_os" in spec and (not isinstance(spec["minimum_os"], str)
                                     or not re.fullmatch(r"\d+(?:\.\d+)*", spec["minimum_os"])):
            raise Refused(f"{target}: minimum_os must be a quoted OS version")
        if "installer_member" in spec:
            installer_member(spec["installer_member"])
        validate_kind(target, spec)
    return policy


def checklist():
    """The one installer checklist (installer_checklist.yaml): kind -> {item id: plain sentence}."""
    data = load_yaml((Path(__file__).with_name("installer_checklist.yaml")).read_text(encoding="utf-8"))
    return {kind: {item["id"]: item["text"] for item in items} for kind, items in data["kinds"].items()}


def validate_kind(target, spec):
    """Every target is a real installer of one kind, proven on GitHub (default) or locally on a named host."""
    if "kind" not in spec:
        raise Refused(f"{target}: the release policy is the old kind (no installer kind per target); "
                      "run `fieldkit update --apply` or `fieldkit release init --repo . --app NAME` to upgrade it")
    if spec.get("kind") not in checklist():
        raise Refused(f"{target}: kind must be one of {', '.join(sorted(checklist()))}")
    mode = spec.get("proof", "github")
    if mode not in ("github", "local"):
        raise Refused(f"{target}: proof must be github or local")
    if mode == "local" and not (isinstance(spec.get("host"), str) and spec["host"].strip()):
        raise Refused(f"{target}: a local proof names the host that installs it")
    if mode == "github" and "host" in spec:
        raise Refused(f"{target}: host belongs to proof: local only")


def seal(proof):
    """The digest a local proof carries over everything else in it (tamper evidence for the evidence file)."""
    body = {k: v for k, v in proof.items() if k != "seal"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def local_proof(spec, target, directory, candidate):
    names = mapping(candidate.get("local_proofs", {}))
    path = Path(directory) / filename(names.get(target, ""))
    if not path.is_file():
        raise Refused(f"{target}: the local install proof file is missing")
    proof = mapping(json.loads(path.read_text(encoding="utf-8")))
    if proof.get("seal") != seal(proof) or proof.get("host") != spec["host"]:
        raise Refused(f"{target}: the local install proof is not sealed by host {spec['host']}")
    return proof


def check_items(target, spec, proof):
    """A missing checklist item, or one not true, refuses the release."""
    done = proof.get("checks")
    done = done if isinstance(done, dict) else {}
    missing = [item for item in checklist()[spec["kind"]] if done.get(item) is not True]
    if missing:
        raise Refused(f"{target}: install proof lacks checklist items: {', '.join(missing)}. "
                      f"Next: re-run the install-proof job for this target on its host, then publish again")


def legacy_blocker(repo, slug, tag, base=None):
    """Refuse the legacy paths for an enrolled checkout, even if its policy is broken."""
    refs = [f"refs/tags/{tag}", "refs/remotes/origin/HEAD", "HEAD"]
    if base:
        refs.insert(1, f"refs/remotes/origin/{base}")
    else:
        refs.extend(("refs/remotes/origin/main", "refs/remotes/origin/master"))
    try:
        if any(policy_at(repo, ref) is not None for ref in refs) or (slug and registered_policy(slug)):
            return "publish with fieldkit ship gh-release TAG -- --candidate FILE"
    except (ValueError, OSError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        return f"cannot verify release policy: {exc}. Next: restore the release policy file, then retry the release"
    return ""


def read_mapping(path):
    return mapping(load_yaml(path.read_text(encoding="utf-8")))


def mapping(data):
    if not isinstance(data, dict):
        raise Refused("expected a YAML or JSON mapping")
    return data


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def filename(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.+-]*", name):
        raise Refused(f"invalid asset name: {name!r}")
    return name


def installer_member(name):
    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.+ -]+(?:/[A-Za-z0-9_.+ -]+)*", name)
            or any(part.strip(". ") == "" for part in name.split("/"))):
        raise Refused("installer_member must be a relative path to a file in the ZIP")
    return name


def check_assets(policy, candidate, directory, tag):
    version = candidate["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][a-zA-Z0-9.+-]*", version) or tag != f"v{version}":
        raise Refused("the tag must be v followed by the exact product version")
    names = candidate.get("assets", [])
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise Refused("assets must be a list of filenames")
    if len({name.casefold() for name in names}) != len(names):
        raise Refused("duplicate asset names")
    assets = {}
    for name in names:
        path = directory / filename(name)
        if not path.is_file() or path.stat().st_size == 0:
            raise Refused(f"missing or empty asset: {name}")
        assets[name] = file_digest(path)
    targets = mapping(policy.get("targets", {}))
    if policy.get("distribution") == "source" and not targets and policy.get("source_archive"):
        return source_archive_assets(assets, directory, version, policy), {}
    if policy.get("distribution") == "source" and not targets and not assets:
        return assets, {}
    if policy.get("distribution") != "installers" or not targets:
        raise Refused("declare installer targets or explicit source distribution")
    installers = {}
    for target, spec in targets.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", target):
            raise Refused(f"invalid target: {target!r}")
        pattern = spec["installer"].replace("{version}", re.escape(version))
        matches = [name for name in assets if re.fullmatch(pattern, name)]
        if len(matches) != 1:
            raise Refused(f"{target}: expected exactly one installer, found {len(matches)}")
        installers[target] = matches[0]
    if len(set(installers.values())) != len(installers):
        raise Refused("each target needs its own installer")
    return assets, installers


def source_archive_assets(assets, directory, version, policy=None):
    """A source release that publishes its own installable archive (an update of a release install, P59): exactly
    fieldkit-v<version>.zip, the double-click installers the policy names (`installers`, G17.116) and
    SHA256SUMS-v<version>.txt, and the sums file must name each file with its digest."""
    zip_name, sums_name = f"fieldkit-v{version}.zip", f"SHA256SUMS-v{version}.txt"
    named = [zip_name, *(name.replace("{version}", version) for name in (policy or {}).get("installers", ()))]
    if set(assets) != {*named, sums_name}:
        raise Refused(f"a source archive release carries exactly {', '.join(named)} and {sums_name}")
    lines = [ln.split() for ln in (directory / sums_name).read_text(encoding="utf-8").splitlines() if ln.strip()]
    if sorted(lines) != sorted([assets[name], name] for name in named):
        raise Refused(f"{sums_name} must hold exactly one line for each file: the SHA-256 of {', '.join(named)}")
    return assets


LONG_WAIT_S = 3600


def wait_line(where, delay):
    """What a rate-limit wait says; over an hour it says so (G19.339)."""
    line = f"GitHub rate limited {where}: waiting {delay} s for the reset"
    return line + ("; over one hour, the release keeps waiting, nothing is cancelled" if delay > LONG_WAIT_S else "")


def note_wait(slug, path, delay, now):
    """Say each rate-limit wait; one over an hour is also stored (state/releasegate/waits.jsonl) for the keeper."""
    print(wait_line(path or slug, delay), file=sys.stderr)
    if delay <= LONG_WAIT_S:
        return
    from . import releasegate
    try:
        ledger = releasegate._log_path().with_name("waits.jsonl")
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": now, "repo": slug, "path": path, "wait_s": delay}) + "\n")
    except OSError as err:
        print(f"releasecandidate: the wait record could not be written: {err!r}", file=sys.stderr)


def retry_delay(status, headers, body, now, attempt):
    if status not in (403, 429):
        return None
    delays = []
    after = headers.get("retry-after", "")
    if after.isdecimal():
        delays.append(int(after))
    reset = headers.get("x-ratelimit-reset", "")
    if headers.get("x-ratelimit-remaining") == "0" and reset.isdecimal():
        delays.append(max(0, math.ceil(int(reset) - now) + 1))
    if delays:
        return max(1, max(delays))
    if status == 429 or "rate limit" in body.lower():
        from . import releasegate
        base, cap = releasegate.backoff()
        return base * 2 ** min(attempt, cap)
    return None


class GitHub:
    def __init__(self, slug, run=fkproc.run, now=time.time, pause=time.sleep):
        self.slug = slug
        self.run = run
        self.now = now
        self.pause = pause

    def gh(self, *args):
        result = self.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", timeout=900)
        if result.returncode:
            raise Refused((result.stderr or result.stdout).strip()[-500:])
        return result.stdout

    def api(self, path, *args):
        endpoint = f"repos/{self.slug}"
        cmd = ["gh", "api", "--include", f"{endpoint}/{path}" if path else endpoint, *args]
        for attempt in count():
            result = self.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=900)
            head, _, body = result.stdout.replace("\r\n", "\n").partition("\n\n")
            status = re.match(r"HTTP/\S+\s+(\d{3})\b", head)
            if not result.returncode and status:
                return json.loads(body) if body.strip() else None   # an empty 204 reads as None
            headers = {name.lower(): value.strip() for line in head.splitlines()[1:]
                       for name, sep, value in [line.partition(":")] if sep}
            delay = retry_delay(int(status[1]), headers, body, self.now(), attempt) if status else None
            if delay is None:
                raise Refused((result.stderr or body or "GitHub did not return an HTTP response").strip()[-500:])
            note_wait(self.slug, path, delay, self.now())
            self.pause(delay)  # a rate limit is waited out, never a reason to end the release

    def releases(self):
        for page in count(1):
            rows = self.api(f"releases?per_page=100&page={page}")
            if not isinstance(rows, list):
                raise Refused("GitHub did not return a list of releases")
            yield from rows
            if len(rows) < 100:
                return

    def release(self, tag):
        # Authenticated listing also finds drafts. A failed request cannot be taken as absence.
        matches = [row for row in self.releases() if row["tag_name"] == tag]
        if len(matches) > 1:
            raise Refused(f"multiple releases use {tag}")
        return matches[0] if matches else None

    def check_run(self, target, run_id, workflow, commit):
        if type(run_id) is not int or run_id <= 0:
            raise Refused(f"{target}: expected a numeric GitHub Actions run ID")
        row = self.api(f"actions/runs/{run_id}")
        if (row.get("head_sha") != commit or row.get("conclusion") != "success"
                or row.get("event") not in ("push", "workflow_dispatch")
                or row.get("path", "").split("@", 1)[0] != workflow
                or (row.get("head_repository") or {}).get("full_name", "").lower() != self.slug.lower()):
            raise Refused(f"{target}: run {run_id} is not a successful release check for {commit}")

    def proof(self, target, run_id, workflow, commit):
        self.check_run(target, run_id, workflow, commit)
        with tempfile.TemporaryDirectory(prefix="fieldkit-release-proof-") as folder:
            self.gh("run", "download", str(run_id), "-R", self.slug, "-n", f"install-proof-{target}", "-D", folder)
            return mapping(json.loads((Path(folder) / "proof.json").read_text(encoding="utf-8")))

    def source_proof(self, candidate, directory, workflow, commit, assets=None):
        run_id = candidate.get("source_run")
        self.check_run("source", run_id, workflow, commit)
        with tempfile.TemporaryDirectory(prefix="fieldkit-release-source-") as folder:
            self.gh("run", "download", str(run_id), "-R", self.slug, "-n", "release-candidate", "-D", folder)
            published = Path(folder)
            notes = filename(candidate["notes"])
            if (read_mapping(published / "candidate.json") != candidate
                    or file_digest(published / notes) != file_digest(directory / notes)):
                raise Refused("source candidate differs from the successful release workflow artifact")
            for name, digest in (assets or {}).items():      # the files to publish are the run's own bytes
                if not (published / name).is_file() or file_digest(published / name) != digest:
                    raise Refused(f"{name} differs from the successful release workflow artifact")


def install_inputs(target, spec, assets, version):
    inputs = set()
    for pattern in spec.get("install_inputs", []):
        matching_assets = [name for name in assets
                           if re.fullmatch(pattern.replace("{version}", re.escape(version)), name)]
        if len(matching_assets) != 1:
            raise Refused(f"{target}: install input {pattern!r} matched {len(matching_assets)} candidate assets")
        inputs.add(matching_assets[0])
    return inputs


def check_proofs(gh, policy, candidate, commit, assets, installers, directory=None):
    runs = mapping(candidate.get("runs", {}))
    local = {t for t in installers if policy["targets"][t].get("proof", "github") == "local"}
    if set(runs) != set(installers) - local:
        raise Refused("provide one trusted install run for every GitHub-proven target (and none for a local one)")
    if local and directory is None:
        raise Refused("a local proof needs the candidate directory")
    covered = set()
    for target, installer in installers.items():
        spec = policy["targets"][target]
        if target in local:
            proof = local_proof(spec, target, directory, candidate)
        else:
            proof = gh.proof(target, runs[target], spec["workflow"], commit)
        if "kind" in spec:
            check_items(target, spec, proof)
        required = {"target": target, "installer": installer, "version": candidate["version"],
                    "commit": commit, "installed": True, "platform": spec["platform"], "arch": spec["arch"]}
        if spec.get("installer_member"):
            required["installer_member"] = spec["installer_member"]
        if any(proof.get(k) != v for k, v in required.items()) or proof.get("installed") is not True:
            raise Refused(f"{target}: install proof does not match the release")
        minimum = spec.get("minimum_os")
        if minimum and not re.fullmatch(re.escape(minimum) + r"(?:\.\d+)*", str(proof.get("os_version", ""))):
            raise Refused(f"{target}: install proof must cover OS {minimum}")
        observed = mapping(proof.get("assets"))
        required_files = {installer} | install_inputs(target, spec, assets, candidate["version"])
        if any(observed.get(name) != assets[name] for name in required_files):
            raise Refused(f"{target}: package hashes differ from the install run")
        covered.update(name for name, digest in assets.items() if observed.get(name) == digest)
    if policy.get("source_archive") and not installers:
        return                        # a source archive is proven by the source run's artifact (source_proof)
    # SHA256SUMS-vX files are no install input: the page table carries the hashes, no install proof covers them
    needed = {name for name in assets if not re.fullmatch(r"SHA256SUMS-.*\.txt", name)}
    if not needed <= covered:
        raise Refused("assets missing from build evidence: " + ", ".join(sorted(needed - covered)))


LOCAL_SUMS = "LOCAL-BUILD-SHA256SUMS.txt"


def _lf(text):
    return (text or "").replace("\r\n", "\n").strip()


def online_assets(row, assets):
    observed = {}
    for asset in row["assets"]:
        name = asset["name"]
        if name in observed or name not in assets or asset.get("state") != "uploaded" or (
                asset.get("digest") != f"sha256:{assets[name]}"):
            raise Refused(f"online asset is unexpected or its hash cannot be confirmed: {name}")
        observed[name] = assets[name]
    return observed


def check_page(candidate, directory, assets, source_archive=False):
    from ..build import relfiles

    title = candidate["title"]
    notes_path = directory / filename(candidate["notes"])
    notes = notes_path.read_bytes().decode("utf-8").replace("\r\n", "\n").strip()
    if not isinstance(title, str) or not title.strip() or not notes:
        raise Refused("a title and release page are required")
    if assets and not source_archive:      # the page is committed before the archive is built: it cannot hold its hash
        problems = relfiles.check_table(notes, assets, {name: (directory / name).stat().st_size for name in assets})
        if problems:
            raise Refused("; ".join(problems))
    return title, notes_path, notes


def promote(gh, tag, candidate, directory, assets, authorize, *, hotfix="", gate=None, platforms=(), single_publisher=False,
            source_archive=False):
    from . import releasegate

    title, notes_path, notes = check_page(candidate, directory, assets, source_archive)
    slot = releasegate.publication_slot(slug=gh.slug, single_publisher=single_publisher) if gate is None else nullcontext()
    with slot:
        return _promote_draft(gh, tag, directory, assets, authorize, title, notes_path, notes, hotfix, gate, platforms)


def create_draft(gh, tag, title, notes):
    """The one place that makes a draft release. A draft is not public: only promote_draft below, behind the
    one-release-per-batch gate, publishes it."""
    with tempfile.TemporaryDirectory(prefix="fieldkit-release-page-") as folder:       # LF only, equal to the page
        lf_page = Path(folder) / "page.md"
        lf_page.write_bytes(notes.encode("utf-8"))
        gh.gh("release", "create", tag, "-R", gh.slug, "--draft", "--verify-tag", "--latest=false",
              "--title", title, "--notes-file", str(lf_page))


def _promote_draft(gh, tag, directory, assets, authorize, title, notes_path, notes, hotfix, gate, platforms):
    from . import releasegate

    row = gh.release(tag)
    if row is None:
        create_draft(gh, tag, title, notes)
        pause = getattr(gh, "pause", time.sleep)
        for attempt in range(4):
            row = gh.release(tag)
            if row is not None and row["draft"]:
                break
            if attempt < 3:
                pause(2)
        if row is None or not row["draft"]:
            raise Refused("the new draft could not be confirmed")
    release_id = row["id"]
    row = gh.api(f"releases/{release_id}")
    if row["draft"]:                   # release-inputs leaves its local sums file in the draft: it is no asset
        for asset in row["assets"]:
            if asset["name"] == LOCAL_SUMS and LOCAL_SUMS not in assets:
                gh.api(f"releases/assets/{asset['id']}", "-X", "DELETE")
        row = gh.api(f"releases/{release_id}")
    if row["tag_name"] != tag or row["name"] != title or _lf(row.get("body")) != notes:
        raise Refused(f"existing release {tag} does not match the candidate page")
    present = online_assets(row, assets)
    if row["draft"]:
        for name in sorted(assets.keys() - present.keys()):
            path = directory / name
            if file_digest(path) != assets[name]:
                raise Refused(f"asset changed after local validation: {name}")
            gh.gh("release", "upload", tag, str(path), "-R", gh.slug)
        row = gh.api(f"releases/{release_id}")
        if (online_assets(row, assets) != assets or not row["draft"] or row["name"] != title
                or _lf(row.get("body")) != notes or row["tag_name"] != tag or row["prerelease"]):
            raise Refused("the draft is incomplete or changed during upload")
        authorize()
        check = gate or partial(releasegate.guard, platforms=platforms, published_only=True)
        verdict = check(gh.slug, tag, hotfix)
        if not verdict["ok"]:
            raise Refused(verdict["error"])
        if verdict.get("systems"):
            releasegate.record_hotfix_attempt(gh.slug, tag, verdict["hotfix"], verdict["systems"])
        gh.api(f"releases/{release_id}", "-X", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
    elif present != assets:
        raise Refused(f"published release {tag} is incomplete")
    latest = gh.api("releases/latest")
    if latest["id"] != release_id or latest["tag_name"] != tag or online_assets(latest, assets) != assets:
        raise Refused(f"GitHub Latest does not match the complete release {tag}")
    return latest["html_url"]


def verify(repo, gh, tag, path):
    from .ship import git

    if not SLUG.fullmatch(gh.slug) or not re.fullmatch(r"v[0-9][a-zA-Z0-9.+-]*", tag):
        raise Refused("expected a GitHub repository and a version tag")
    path = Path(path)
    if not path.is_absolute():
        path = Path(repo) / path
    commit = git(repo, "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}").stdout.strip()
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise Refused("the candidate tag must exist locally and on GitHub")
    remote = gh.api(f"commits/{tag}")
    if remote.get("sha") != commit:
        raise Refused("the local tag and GitHub tag point to different commits")
    default = quote(gh.api("")["default_branch"], safe="")
    base = gh.api(f"commits/{default}")["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", base):
        raise Refused("the GitHub default branch commit could not be confirmed")
    if base != commit and gh.api(f"compare/{commit}...{base}")["status"] != "ahead":
        raise Refused("the candidate tag must be on the GitHub default branch history")
    policy = effective_policy(repo, commit, gh.slug)
    candidate = read_mapping(path)
    assets, installers = check_assets(policy, candidate, path.parent, tag)
    check_proofs(gh, policy, candidate, commit, assets, installers, path.parent)
    check_page(candidate, path.parent, assets, bool(policy.get("source_archive")))
    if policy.get("distribution") == "source" and policy.get("source_workflow"):
        gh.source_proof(candidate, path.parent, policy["source_workflow"], commit, assets)
    platforms = {policy["targets"][target]["platform"] for target in installers}
    return candidate, path.parent, assets, platforms


def publish(repo, slug, tag, path, authorize, *, hotfix="", gate=None):
    gh = GitHub(slug)
    candidate, directory, assets, platforms = verify(repo, gh, tag, path)
    archive = bool(assets) and not platforms and bool(effective_policy(repo, tag, slug).get("source_archive"))
    return promote(gh, tag, candidate, directory, assets, authorize, hotfix=hotfix, gate=gate, platforms=platforms,
                   single_publisher=True, source_archive=archive)
