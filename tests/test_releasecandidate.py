import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from fieldkit.method import releasecandidate as rc, ship


def test_older_candidate_policy_requires_the_signed_publisher(monkeypatch, tmp_path):
    from fieldkit.core import sync

    monkeypatch.setattr(sync, "_slug", lambda _: "owner/repo")
    monkeypatch.setattr(rc, "effective_policy", lambda *_: {"publication": "local"})
    monkeypatch.setattr(rc, "publish", lambda *a, **k: pytest.fail("a non-publisher attempted promotion"))

    def authorize(action, **kwargs):
        assert action == "release_tag" and kwargs["single_publisher"] is True
        return "deny", "only the signed publisher may promote", None

    result = ship.gh_release(tmp_path, "v1.2", ["--candidate", "candidate.yaml"], mandate=authorize)
    assert result["state"] == "candidate-refused" and "only the signed publisher" in result["error"]


def test_github_waits_out_short_and_long_cooldowns():
    waits = []
    responses = iter([
        SimpleNamespace(returncode=1, stderr="rate limited", stdout="HTTP/2 429\r\nRetry-After: 3\r\n\r\n{}"),
        SimpleNamespace(returncode=0, stderr="", stdout='HTTP/2 200\n\n{"id": 42}'),
        SimpleNamespace(returncode=1, stderr="rate limited", stdout=("HTTP/2 403\nX-RateLimit-Remaining: 0\n"
                                                                    "X-RateLimit-Reset: 1199\n\n{}")),
    ])
    responses = iter([*responses, SimpleNamespace(returncode=0, stderr="", stdout='HTTP/2 200\n\n{"id": 43}')])

    def run(args, **kwargs):
        assert args[:3] == ["gh", "api", "--include"]
        return next(responses)

    gh = rc.GitHub("owner/repo", run=run, now=lambda: 1000, pause=waits.append)
    assert gh.api("releases/42") == {"id": 42}
    assert gh.api("releases/42") == {"id": 43}
    assert waits == [3, 200]


@pytest.mark.parametrize("missing, substitute", [
    ("Windows", None), ("Windows", "app.exe"), ("Debian", None), ("Mac", "app-157.0.pkg"),
])
def test_wrong_or_missing_installer_blocks_candidate(tmp_path, missing, substitute):
    expected = {"Windows": "app-160.0-setup.exe", "Debian": "app-160.0.deb", "Mac": "app-160.0.pkg"}
    policy = {"distribution": "installers", "targets": {
        target.lower(): {"installer": name.replace("160.0", "{version}")}
        for target, name in expected.items()
    }}
    names = [name for target, name in expected.items() if target != missing]
    if substitute:
        names.append(substitute)
    for name in names:
        (tmp_path / name).write_bytes(b"package")
    with pytest.raises(rc.Refused, match=f"{missing.lower()}: expected exactly one installer"):
        rc.check_assets(policy, {"version": "160.0", "assets": names}, tmp_path, "v160.0")


def test_installed_version_and_hash_must_match():
    class ProofSource:
        def proof(self, *_):
            return proof

    policy = {"targets": {"mac": {"platform": "macos", "arch": "x86_64", "minimum_os": "10.13",
                                  "workflow": ".github/workflows/release-candidate.yml"}}}
    candidate = {"version": "160.0", "runs": {"mac": 5}}
    assets = {"browser.pkg": "hash"}
    proof = {"target": "mac", "installer": "browser.pkg", "version": "157.0", "commit": "commit",
             "installed": True, "platform": "macos", "arch": "x86_64", "os_version": "10.13.6",
             "assets": {"browser.pkg": "hash"}}
    with pytest.raises(rc.Refused, match="does not match"):
        rc.check_proofs(ProofSource(), policy, candidate, "commit", assets, {"mac": "browser.pkg"})
    proof["version"] = "160.0"
    rc.check_proofs(ProofSource(), policy, candidate, "commit", assets, {"mac": "browser.pkg"})
    proof["assets"]["browser.pkg"] = "wrong"
    with pytest.raises(rc.Refused, match="hashes differ"):
        rc.check_proofs(ProofSource(), policy, candidate, "commit", assets, {"mac": "browser.pkg"})


def test_online_digest_must_match():
    draft = {"assets": [{"name": "test.deb", "state": "uploaded", "digest": "sha256:other"}]}
    with pytest.raises(rc.Refused, match="hash cannot be confirmed"):
        rc.online_assets(draft, {"test.deb": "expected"})


def test_replacing_one_installer_reuses_only_independent_proof():
    installers = {"windows": "windows.exe", "debian": "debian.deb", "mac": "mac.pkg"}
    specs = {target: {"workflow": ".github/workflows/release-candidate.yml", "platform": platform, "arch": "x86_64"}
             for target, platform in (("windows", "windows"), ("debian", "debian"), ("mac", "macos"))}
    candidate = {"version": "1.0", "runs": {"windows": 4, "debian": 2, "mac": 3}}
    assets = {"windows.exe": "win-new", "debian.deb": "deb", "mac.pkg": "mac", "shared.zip": "shared"}

    class Proofs:
        def proof(self, target, run, workflow, commit):
            assert run == candidate["runs"][target]
            observed = {installers[target]: assets[installers[target]], "shared.zip": "shared"}
            if target != "windows":
                observed["windows.exe"] = "win-old"
            return {"target": target, "version": "1.0", "commit": commit, "installed": True,
                    "installer": installers[target], "platform": specs[target]["platform"], "arch": "x86_64",
                    "assets": observed}

    rc.check_proofs(Proofs(), {"targets": specs}, candidate, "commit", assets, installers)
    for spec in specs.values():
        spec["install_inputs"] = [r"shared\.zip"]
    with pytest.raises(rc.Refused, match="windows: package hashes differ"):
        rc.check_proofs(Proofs(), {"targets": specs}, candidate, "commit",
                        dict(assets, **{"shared.zip": "replacement"}), installers)


def test_draft_recovers_an_interrupted_upload_without_changing_latest(tmp_path, record_property):
    for name in ("a.deb", "b.exe"):
        (tmp_path / name).write_bytes(name.encode())
    assets = {name: rc.file_digest(tmp_path / name) for name in ("a.deb", "b.exe")}
    notes = "| File | Bytes | SHA-256 |\n|---|---|---|\n" + "\n".join(
        f"| `{name}` | {len(name)} | `{digest}` |" for name, digest in assets.items())
    (tmp_path / "page.md").write_text(notes, encoding="utf-8")
    candidate = {"title": "Example 1.0", "notes": "page.md"}

    class DraftGitHub:
        slug = "example/repo"
        row = {"id": 5, "tag_name": "v1.0", "name": "Example 1.0", "body": notes,
               "draft": True, "prerelease": False, "assets": [], "html_url": "new"}
        latest = "old"
        uploads = []
        fail = True

        def release(self, tag):
            return self.row

        def gh(self, *args):
            assert args[:2] == ("release", "upload")
            name = Path(args[3]).name
            if name == "b.exe" and self.fail:
                raise rc.Refused("connection interrupted")
            self.uploads.append(name)
            self.row["assets"].append({"name": name, "digest": f"sha256:{assets[name]}", "state": "uploaded"})

        def api(self, endpoint, *args):
            if args:
                assert args == ("-X", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
                self.latest = "new"
                self.row["draft"] = False
            if endpoint == "releases/latest":
                assert self.latest == "new"
            return self.row

    gh = DraftGitHub()
    approvals = []

    def authorize():
        approvals.append(True)

    def gate(slug, tag, hotfix):
        assert (slug, tag, hotfix) == ("example/repo", "v1.0", "")
        return {"ok": True}

    with pytest.raises(rc.Refused, match="connection interrupted"):
        rc.promote(gh, "v1.0", candidate, tmp_path, assets, authorize, gate=gate)
    assert gh.row["draft"] and gh.latest == "old" and not approvals
    kept = len(gh.uploads)
    gh.fail = False
    with pytest.raises(rc.Refused, match="release window"):
        rc.promote(gh, "v1.0", candidate, tmp_path, assets, authorize,
                   gate=lambda *_: {"ok": False, "error": "release window"})
    assert gh.row["draft"] and gh.latest == "old"
    assert rc.promote(gh, "v1.0", candidate, tmp_path, assets, authorize, gate=gate) == "new"
    assert gh.uploads == ["a.deb", "b.exe"]
    assert approvals == [True, True]
    record_property("fieldkit_fixture_assets_reused", kept)
    record_property("fieldkit_fixture_uploads_completed", len(gh.uploads))


def test_independent_repo_uses_its_tagged_policy_in_cli_and_ci(tmp_path, monkeypatch):
    from fieldkit.core import sync

    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    git("init")
    git("config", "user.email", "test@example.org")
    git("config", "user.name", "Test")
    git("commit", "--allow-empty", "-m", "Before enrollment")
    git("tag", "v1.0")
    path = tmp_path / rc.POLICY_PATH
    path.parent.mkdir()
    fixture = Path(__file__).parent / "fixtures" / "release-policy" / path.name
    path.write_bytes(fixture.read_bytes())
    git("add", rc.POLICY_PATH)
    git("commit", "-m", "Enroll in candidate releases")
    git("tag", "v2.0")
    commit = git("rev-parse", "HEAD")
    path.write_text("schema: 999", encoding="utf-8")
    assert rc.policy_at(tmp_path, "refs/tags/v1.0") is None
    assert rc.policy_at(tmp_path, "refs/tags/v2.0")["schema"] == 1

    name = "pocketclock-2.0-amd64.deb"
    (tmp_path / name).write_bytes(b"package")
    digest = rc.file_digest(tmp_path / name)
    (tmp_path / "page.md").write_text(
        f"| File | Bytes | SHA-256 |\n|---|---|---|\n| `{name}` | 7 | `{digest}` |\n", encoding="utf-8")
    (tmp_path / "candidate.yaml").write_text(
        f'version: "2.0"\ntitle: Pocketclock\nnotes: page.md\nassets: [{name}]\nruns: {{linux-amd64: 42}}\n',
        encoding="utf-8")

    class ReadOnlyGitHub:
        def __init__(self, slug):
            self.slug = slug

        def api(self, endpoint):
            if not endpoint:
                return {"default_branch": "main"}
            assert endpoint in ("commits/v2.0", "commits/main")
            return {"sha": commit}

        def proof(self, target, run_id, workflow, sha):
            assert (target, run_id, workflow, sha) == ("linux-amd64", 42, ".github/workflows/install.yml", commit)
            return {"target": target, "installer": name, "version": "2.0", "commit": sha, "installed": True,
                    "platform": "linux", "arch": "amd64", "assets": {name: digest},
                    "checks": dict.fromkeys(rc.checklist()["deb"], True)}

    def unexpected(*args, **kwargs):
        pytest.fail("an enrolled repo must not use legacy publication, the pilot registry or a write mandate for CI")

    monkeypatch.setattr(sync, "_slug", lambda _: "independent/pocketclock")
    monkeypatch.setattr(rc, "GitHub", ReadOnlyGitHub)
    monkeypatch.setattr(rc, "registered_policy", unexpected)
    assert ship.gh_release(tmp_path, "v1.0", mandate=unexpected, run=unexpected)["state"] == "candidate-required"
    assert ship.gh_release_add(tmp_path, "v2.0", [tmp_path / name], mandate=unexpected,
                               run=unexpected)["state"] == "candidate-required"
    result = ship.gh_release(tmp_path, "v2.0", ["--check-candidate", "candidate.yaml"], mandate=unexpected)
    assert result == {"ok": True, "state": "candidate-verified", "tag": "v2.0"}

    git("add", rc.POLICY_PATH)
    git("commit", "-m", "Invalid policy")
    result = ship.gh_release(tmp_path, "v1.0", mandate=unexpected, run=unexpected)
    assert result["state"] == "candidate-required"
    assert "schema: 1" in result["error"]


def test_promote_retries_draft_confirmation_on_github_eventual_consistency(tmp_path):
    notes = "Release body text"
    (tmp_path / "page.md").write_text(notes, encoding="utf-8")
    waits = []
    release_polls = iter([None, None, None, {"id": 99, "draft": True}])

    class EventualGH:
        slug = "owner/repo"
        pause = staticmethod(waits.append)

        def __init__(self):
            self.created = False
            self.promoted = False

        def release(self, tag):
            return next(release_polls)

        def gh(self, *args):
            if args[:2] == ("release", "create"):
                self.created = True
            return ""

        def api(self, endpoint, *args):
            if endpoint == "releases/99" and "-X" in args:
                self.promoted = True
                return {"id": 99, "tag_name": "v1.0", "name": "Release 1.0", "body": notes, "draft": False, "prerelease": False, "assets": []}
            if endpoint == "releases/99":
                return {"id": 99, "tag_name": "v1.0", "name": "Release 1.0", "body": notes, "draft": not self.promoted, "prerelease": False, "assets": []}
            if endpoint == "releases/latest":
                return {"id": 99, "tag_name": "v1.0", "html_url": "https://example.invalid/releases/tag/v1.0", "assets": []}
            raise AssertionError(endpoint)

    gh = EventualGH()
    out = rc.promote(
        gh,
        "v1.0",
        {"title": "Release 1.0", "notes": "page.md"},
        tmp_path,
        {},
        lambda: None,
        gate=lambda slug, tag, hotfix: {"ok": True, "hotfix": hotfix, "systems": []},
    )
    assert gh.created and gh.promoted
    assert waits == [2, 2]
    assert out.endswith("/v1.0")


def test_promote_crlf_page_and_local_sums_removed(tmp_path):
    (tmp_path / "page.md").write_bytes(b"Line one\r\nLine two\r\n")
    made, deleted = [], []
    state = {"created": False}

    class GH:
        slug = "owner/repo"

        def release(self, tag):
            return {"id": 7, "draft": True} if state["created"] else None

        def gh(self, *args):
            if args[:2] == ("release", "create"):
                made.append(open(args[args.index("--notes-file") + 1], "rb").read())
                state["created"] = True
            return ""

        def api(self, endpoint, *args):
            if endpoint == "releases/assets/5":
                deleted.append(args)
                state["clean"] = True
                return {}
            if endpoint == "releases/7":
                if "-X" in args:
                    state["done"] = True
                    return {}
                extra = [] if state.get("clean") else [{"id": 5, "name": "LOCAL-BUILD-SHA256SUMS.txt"}]
                return {"id": 7, "tag_name": "v1.0", "name": "R", "body": "Line one\r\nLine two",
                        "draft": not state.get("done"), "prerelease": False, "assets": extra}
            if endpoint == "releases/latest":
                return {"id": 7, "tag_name": "v1.0", "html_url": "https://x/v1.0", "assets": []}
            raise AssertionError(endpoint)

    out = rc.promote(GH(), "v1.0", {"title": "R", "notes": "page.md"}, tmp_path, {}, lambda: None,
                     gate=lambda slug, tag, hotfix: {"ok": True, "hotfix": hotfix, "systems": []})
    assert made == [b"Line one\nLine two"] and deleted and out.endswith("/v1.0")

@pytest.mark.parametrize("key,value", [("host", "vaio"), ("device", "mac")])
def test_policy_target_naming_a_host_or_device_is_refused(key, value):
    spec = {"platform": "linux", "arch": "amd64", "installer": "app-{version}.deb", "workflow": ".github/workflows/proof.yml", "kind": "deb"}
    policy = {"schema": 1, "distribution": "installers", "targets": {"linux": spec}}
    assert rc.validate_policy(policy) is policy
    spec[key] = value
    with pytest.raises(rc.Refused, match="physical device"):
        rc.validate_policy(policy)


def test_github_api_reads_an_empty_204_as_none():
    ok = SimpleNamespace(returncode=0, stderr="", stdout="HTTP/2 204 No Content\r\nX-A: b\r\n\r\n")
    gh = rc.GitHub("owner/repo", run=lambda args, **kw: ok)
    assert gh.api("releases/assets/1", "-X", "DELETE") is None


def test_draft_patch_sends_tag_name(tmp_path, monkeypatch):
    from fieldkit.method import releasedraft
    sent = []
    page = tmp_path / "page.md"
    page.write_text("new body", encoding="utf-8")
    row = {"id": 7, "name": "old", "body": "x", "assets": [], "html_url": "u"}

    class GH:
        slug = "o/r"

        def api(self, path, *args):
            sent.append(args)
            return {}

    monkeypatch.setattr(releasedraft, "_draft", lambda gh, tag: row)
    with pytest.raises(rc.Refused):
        releasedraft.fill(GH(), "v1.0", "New", page, [], lambda: None)
    assert "tag_name=v1.0" in sent[0]


def test_draft_fill_reads_the_tag_back(tmp_path, monkeypatch):
    from fieldkit.method import releasedraft
    page = tmp_path / "page.md"
    page.write_text("body", encoding="utf-8")
    row = {"id": 7, "tag_name": "untagged-abc", "name": "T", "body": "body", "assets": [], "html_url": "u"}

    class GH:
        slug = "o/r"

        def api(self, path, *args):
            return {}

    monkeypatch.setattr(releasedraft, "_draft", lambda gh, tag: row)
    with pytest.raises(rc.Refused, match="untagged-abc"):
        releasedraft.fill(GH(), "v1.0", "T", page, [], lambda: None)


def test_a_local_proof_counts_only_sealed_and_from_the_host_the_policy_names(tmp_path):
    """The audit of 2026-12-27: with this check switched off no test went red."""
    import json
    spec, candidate = {"host": "laptop-one", "kind": "pkg"}, {"local_proofs": {"mac": "mac-proof.json"}}

    def write(**change):
        proof = {"host": "laptop-one", "version": "1.0", "checks": {"installs": True}}
        proof["seal"] = rc.seal(proof)
        proof.update(change)
        (tmp_path / "mac-proof.json").write_text(json.dumps(proof), encoding="utf-8")

    with pytest.raises(rc.Refused, match="proof file is missing"):
        rc.local_proof(spec, "mac", tmp_path, candidate)
    write()
    assert rc.local_proof(spec, "mac", tmp_path, candidate)["version"] == "1.0"
    write(version="2.0")                                        # changed after it was sealed
    with pytest.raises(rc.Refused, match="not sealed by host laptop-one"):
        rc.local_proof(spec, "mac", tmp_path, candidate)
    write()
    with pytest.raises(rc.Refused, match="not sealed by host laptop-two"):   # a true seal, of another computer
        rc.local_proof(dict(spec, host="laptop-two"), "mac", tmp_path, candidate)


def test_g19_336_each_release_refusal_names_its_next_step(monkeypatch):
    kind = next(iter(rc.checklist()))
    with pytest.raises(rc.Refused) as err:
        rc.check_items("t", {"kind": kind}, {"checks": {}})
    assert "lacks checklist items" in str(err.value)
    assert "re-run the install-proof job" in str(err.value)

    def broken(repo, ref):
        raise ValueError("bad yaml")
    monkeypatch.setattr(rc, "policy_at", broken)
    line = rc.legacy_blocker(Path("."), None, "v1")
    assert "cannot verify release policy: bad yaml" in line
    assert "restore the release policy file" in line


def test_g19_339_a_wait_over_an_hour_says_so_and_still_waits(capsys):
    waits = []
    out = [(1, "HTTP/2 429\nretry-after: 7200\n\n"), (0, "HTTP/2 200\n\n{\"a\": 1}")]

    def run(cmd, **kw):
        code, text = out.pop(0)
        return SimpleNamespace(returncode=code, stdout=text, stderr="")
    gh = rc.GitHub("o/r", run=run, pause=waits.append)
    assert gh.api("x") == {"a": 1}
    assert waits == [7200]
    assert "over one hour" in capsys.readouterr().err
    assert rc.retry_delay(429, {}, "", 0, 9) == (lambda b: b[0] * 2 ** b[1])(__import__("fieldkit.method.releasegate", fromlist=["x"]).backoff())


def test_g19_339_a_failed_hotfix_room_note_is_said_on_stderr(tmp_path, monkeypatch, capsys):
    from fieldkit.method import releasegate
    from fieldkit.zero import net
    monkeypatch.setenv("FIELDKIT_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(net, "append", lambda *a, **k: (_ for _ in ()).throw(OSError("room down")))
    releasegate._record("o/r", "v1", "why", 1.0)
    assert "room note" in capsys.readouterr().err
    assert (tmp_path / "releasegate" / "hotfixes.jsonl").exists()
