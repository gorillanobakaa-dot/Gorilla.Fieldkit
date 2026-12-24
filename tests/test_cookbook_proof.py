"""G8.8: the release procedure's checks read what their step produced (lesson 0.1.186: three hollow checks)."""
import hashlib

from fieldkit.cookbook import audit, proof, steps

SHA = "a" * 40
POLICY = {"targets": {"deb": {"installer": r"app_{version}_amd64\.deb"}, "win": {"installer": r"app-{version}-setup\.exe"}}}


def run(**kw):
    return dict({"databaseId": 7, "status": "completed", "conclusion": "success", "headSha": SHA,
                 "createdAt": "2026-12-20T01:00:00Z", "url": "u"}, **kw)


def test_green_run_of_the_commit_passes():
    assert proof.workflow_verdict([run()], SHA, "w.yml")[0]


def test_red_run_fails():
    ok, why = proof.workflow_verdict([run(conclusion="failure")], SHA, "w.yml")
    assert not ok and "failure" in why


def test_no_run_for_the_commit_fails_even_if_another_commit_is_green():
    assert not proof.workflow_verdict([run(headSha="b" * 40)], SHA, "w.yml")[0]
    assert not proof.workflow_verdict([], SHA, "w.yml")[0]


def test_a_running_run_is_not_a_pass():
    assert not proof.workflow_verdict([run(status="in_progress", conclusion=None)], SHA, "w.yml")[0]


def test_the_newest_run_decides():
    old_red = run(conclusion="failure", createdAt="2026-12-20T01:00:00Z")
    new_green = run(databaseId=8, createdAt="2026-12-20T02:00:00Z")
    assert proof.workflow_verdict([old_red, new_green], SHA, "w.yml")[0]
    assert not proof.workflow_verdict([new_green, dict(old_red, createdAt="2026-12-20T03:00:00Z")], SHA, "w.yml")[0]


def make(tmp_path, v="1.0", sums=True, digest=None):
    for n in (f"app_{v}_amd64.deb", f"app-{v}-setup.exe"):
        (tmp_path / n).write_bytes(n.encode())
    if sums:
        lines = [f"{digest or hashlib.sha256(n.encode()).hexdigest()}  {n}"
                 for n in (f"app_{v}_amd64.deb", f"app-{v}-setup.exe")]
        (tmp_path / f"SHA256SUMS-v{v}.txt").write_text("\n".join(lines), encoding="utf-8")


def test_assets_all_there_with_checksums(tmp_path):
    make(tmp_path)
    assert proof.assets_verdict(POLICY, "1.0", tmp_path) == []


def test_nothing_built_fails(tmp_path):
    assert len(proof.assets_verdict(POLICY, "1.0", tmp_path)) == 3


def test_missing_checksum_file_fails(tmp_path):
    make(tmp_path, sums=False)
    assert any("SHA256SUMS" in p for p in proof.assets_verdict(POLICY, "1.0", tmp_path))


def test_wrong_digest_fails(tmp_path):
    make(tmp_path, digest="0" * 64)
    assert any("digest" in p for p in proof.assets_verdict(POLICY, "1.0", tmp_path))


def test_an_installer_of_another_version_does_not_count(tmp_path):
    make(tmp_path, v="0.9")
    assert proof.assets_verdict(POLICY, "1.0", tmp_path)


def doc(*pairs):
    return {"procedures": [{"id": "p", "steps": [{"id": i, "does": d, "run": "x", "check": c} for i, d, c in pairs]}]}


def test_audit_flags_a_pr_wait_a_main_wait_and_a_repeated_check():
    kinds = {r["kind"] for r in audit.hollow(doc(("A", "Open the PR.", "fieldkit ship ci-wait {pr}"),
                                                 ("B", "Run the installers.", "fieldkit ship ci-wait --main"),
                                                 ("C", "One.", "go vet"), ("D", "Two.", "go vet")))}
    assert kinds == {"pr-only", "main-only", "same-check"}


def test_audit_accepts_a_step_that_is_about_main():
    assert audit.hollow(doc(("A", "Wait for main to be green.", "fieldkit ship ci-wait --main"))) == []


def test_the_opencode_release_has_none_of_the_three_failures():
    d = steps.load("gorilla-opencode")
    rel = {r["step"]: r["kind"] for r in audit.hollow(d) if r["procedure"] == "release"}
    assert not {"R5", "R7", "R8", "R9", "R12"} & set(rel), rel
    chk = {s["id"]: s["check"] for p in d["procedures"] if p["id"] == "release" for s in p["steps"]}
    assert "installers-proof.yml" in chk["R5"] and "release-inputs.yml" in chk["R8"] and "proof assets" in chk["R9"]
    run8 = next(s["run"] for p in d["procedures"] if p["id"] == "release" for s in p["steps"] if s["id"] == "R8")
    assert "-f version={v}" in run8


def test_a_run_still_going_is_not_a_pass_even_when_it_carries_an_old_success():
    ok, why = proof.workflow_verdict([run(status="in_progress", conclusion="success")], SHA, "w.yml")
    assert not ok and "in_progress" in why
