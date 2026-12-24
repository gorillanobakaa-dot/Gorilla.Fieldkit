"""`fieldkit release verify` on a release without Linux packages (2026-12-24: Fieldkit v0.12.0 was refused with "workflow
linux-install.yml not found", although its two files were fine)."""
import hashlib
import json
from pathlib import Path

import pytest

from fieldkit.build import relfiles


def _github(monkeypatch, names):
    data = {n: f"the bytes of {n}".encode() for n in names}
    sums = "".join(f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in data.items()).encode()
    files, asked = {**data, "SHA256SUMS-v1.2.3.txt": sums}, []

    def gh(args, *_a, **_k):
        asked.append(args[:2])
        if args[:2] == ["release", "view"]:
            return json.dumps({"body": "", "isDraft": False, "assets": [
                {"name": n, "size": len(b), "digest": "sha256:" + hashlib.sha256(b).hexdigest()} for n, b in files.items()]})
        if args[:2] == ["release", "download"]:
            for n, b in files.items():
                (Path(args[args.index("-D") + 1]) / n).write_bytes(b)
            return ""
        raise RuntimeError("HTTP 404: workflow linux-install.yml not found")
    monkeypatch.setattr(relfiles, "_gh", gh)
    monkeypatch.setattr(relfiles, "check_xz", lambda *_a: ([], []))
    return asked


def test_a_source_release_needs_no_package_install_run(tmp_path, monkeypatch):
    asked = _github(monkeypatch, ["fieldkit-v1.2.3.zip"])
    r = relfiles.verify("v1.2.3", "o/r", tmp_path / "new")
    assert r["ok"], r["problems"]
    assert ["workflow", "run"] not in asked
    assert any("NOT checked" in x and "no .deb or .rpm" in x for x in relfiles.lines(r))


def test_fieldkits_own_installers_were_installed_by_the_run_that_made_them(tmp_path, monkeypatch):
    asked = _github(monkeypatch, ["fieldkit-v1.2.3.zip", "fieldkit_1.2.3_amd64.deb"])
    r = relfiles.verify("v1.2.3", "o/r", tmp_path / "new")
    assert r["ok"], r["problems"]
    assert ["workflow", "run"] not in asked


def test_any_other_release_still_needs_its_table_on_the_page(tmp_path, monkeypatch):
    _github(monkeypatch, ["program-v1.2.3.exe"])
    r = relfiles.verify("v1.2.3", "o/r", tmp_path / "new")
    assert not r["ok"] and any("page table" in p for p in r["problems"])


def test_a_release_with_a_package_still_needs_the_run(tmp_path, monkeypatch):
    asked = _github(monkeypatch, ["app_1.2.3_amd64.deb"])
    with pytest.raises(RuntimeError, match="linux-install"):
        relfiles.verify("v1.2.3", "o/r", tmp_path / "new")
    assert ["workflow", "run"] in asked
