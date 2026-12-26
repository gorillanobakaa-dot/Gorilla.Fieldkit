"""fieldkit win-kb: the index, the licence gate, the pack and its proof, the download check. No network, no real Microsoft text."""
import json
import re
from pathlib import Path

import yaml

from fieldkit.winkb import cli, index, proof

ROOT = Path(__file__).resolve().parents[1]
CC = "# Attribution 4.0 International\n\nCreative Commons ...\n"


def article(path, title, body, extra=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\ntitle: {title}\n{extra}---\n\n# {title}\n\n{body}\n" + "padding words. " * 5, encoding="utf-8")


def repo(tmp, name, licence=CC):
    base = tmp / name
    article(base / "desktop-src/fs/createfile.md", "CreateFile function", "Creates or opens a file or I/O device. Use the registry key HKLM to set it.")
    article(base / "desktop-src/fs/old.md", "Old page", "moved", "redirect_url: /windows/win32/fs/createfile\n")
    article(base / "desktop-src/index.md", "Win32 home", "Welcome to the Windows API index page for developers.")
    (base / "desktop-src/toc.md").write_text("# toc\n- a\n" * 20, encoding="utf-8")
    if licence is not None:
        (base / "LICENSE.md").write_text(licence, encoding="utf-8")
    return base


def win32_only():
    s = cli.sources()
    s["repos"] = [r for r in s["repos"] if r["id"] == "win32"]
    return s


def test_sources_are_pinned_and_every_exclusion_is_explained():
    s = cli.sources()
    for r in s["repos"]:
        assert re.fullmatch(r"[0-9a-f]{40}", r["commit"]), r["id"]
        assert r["roots"] and r["url_map"], r["id"]
    assert {x["id"] for x in s["excluded"]} >= {"windows-itpro-docs", "windows-powershell-docs"}
    assert not {x["id"] for x in s["excluded"]} & {r["id"] for r in s["repos"]}
    assert all(x["why"] for x in s["excluded"])
    assert s["attribution"]["licence"] == "CC-BY-4.0"


def test_urls_follow_the_publishing_layout():
    m = {r["id"]: r["url_map"] for r in cli.sources()["repos"]}
    assert index.url_for("desktop-src/FileIO/createfile.md", m["win32"]) == "https://learn.microsoft.com/windows/win32/fileio/createfile"
    assert index.url_for("desktop-src/FileIO/index.md", m["win32"]) == "https://learn.microsoft.com/windows/win32/fileio"
    assert index.url_for("reference/7.6/Microsoft.PowerShell.Management/Get-Service.md", m["PowerShell-Docs"]) == \
        "https://learn.microsoft.com/powershell/module/microsoft.powershell.management/get-service"
    assert index.url_for("elsewhere/x.md", m["win32"]) is None


def test_the_index_skips_redirects_and_toc_and_finds_by_words(tmp_path):
    db = tmp_path / "k.sqlite"
    done, left = cli.build_db(db, {"win32": repo(tmp_path, "win32")}, win32_only())
    assert done[0]["articles"] == 2 and not left
    hits = index.find(db, "creating a file", 5)
    assert hits and hits[0]["title"] == "CreateFile function"
    assert hits[0]["url"] == "https://learn.microsoft.com/windows/win32/fs/createfile"
    assert hits[0]["source"].startswith("https://github.com/MicrosoftDocs/win32/blob/")
    assert "[" in hits[0]["passage"]
    assert not index.find(db, "moved", 5)                         # the redirect page is not an article
    assert index.find(db, "AND OR NOT - \"quoted\" registry", 5)  # operators in a person's words are never syntax
    assert index.find(db, "registry nonexistentword", 5)          # no page has every word, any word answers
    assert index.find(db, "registry", 5, repo="other") == []


def test_a_repo_without_the_cc_licence_stays_out(tmp_path):
    good = repo(tmp_path, "win32")
    bad = repo(tmp_path, "windows-driver-docs", "All rights reserved")
    none = repo(tmp_path, "windows-ai-docs", None)
    done, left = cli.build_db(tmp_path / "k.sqlite", {"win32": good, "windows-driver-docs": bad, "windows-ai-docs": none, "mystery": good},
                              cli.sources())
    assert [r["id"] for r in done] == ["win32"]
    assert {x["id"] for x in left} == {"windows-driver-docs", "windows-ai-docs", "mystery"}


def test_pack_proof_passes_and_fails_on_a_changed_pack(tmp_path):
    out = tmp_path / "out"
    man = cli.make_pack(win32_only(), out, {"win32": repo(tmp_path, "win32")}, log=lambda m: None)
    assert man["redistributable"] and man["sha256"] and man["repos"][0]["licence"] == "CC-BY-4.0"
    assert "CC-BY-4.0" in (out / "ATTRIBUTION.txt").read_text(encoding="utf-8")
    assert proof.check(out)[0] == [] or all("repos missing" in p for p in proof.check(out)[0])   # other pinned repos are absent here
    xz = out / "win-kb.sqlite.xz"
    xz.write_bytes(xz.read_bytes() + b"\0")
    assert any("sha256" in p for p in proof.check(out)[0])


def test_get_local_then_find(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path / "data"))
    repo(tmp_path / "mine" / "docs", "win32", licence=None)
    assert cli.main(["find", "createfile"]) == 3                  # nothing installed yet: says how
    assert "win-kb get" in capsys.readouterr().out
    assert cli.main(["get", "--local", str(tmp_path / "mine")]) == 0
    assert "not for redistribution" in capsys.readouterr().out
    assert cli.main(["find", "createfile", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["results"][0]["url"].endswith("/win32/fs/createfile") and out["meaning_search"] is False
    assert cli.main(["status"]) == 0 and "not confirmed" in capsys.readouterr().out


def test_get_refuses_a_download_that_does_not_match_its_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cli, "release_assets", lambda s: (None, {}))
    assert cli.main(["get"]) == 3 and "--from-source" in capsys.readouterr().out
    manifest = {"sha256": "0" * 64, "bytes": 3, "articles": 1}
    monkeypatch.setattr(cli, "release_assets", lambda s: ("win-kb-test", {"win-kb.sqlite.xz": "u1", "win-kb.manifest.json": "u2"}))

    def fake(url, dest):
        Path(dest).write_bytes(json.dumps(manifest).encode() if url == "u2" else b"not the pack")
    monkeypatch.setattr(cli, "fetch", fake)
    assert cli.main(["get"]) == 1
    assert "REFUSED" in capsys.readouterr().out
    assert not (tmp_path / "data" / "win-kb.sqlite").exists()


def test_the_card_the_command_and_the_recipe_are_wired():
    tools = {t["id"]: t for t in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
    for cid in ("win-kb-find", "win-kb-get"):
        assert tools[cid]["harness"] == "windows" and tools[cid]["platforms"] == ["windows", "linux"]
    assert tools["win-kb-find"]["safety"] == "read-only" and tools["win-kb-find"]["output"] == "third-party"
    assert "win-kb" in json.loads((ROOT / "fieldkit/core/cmdtree.json").read_text(encoding="utf-8"))["v"]
    recipe = yaml.safe_load((ROOT / "fieldkit/emerge/recipes/win-kb.yaml").read_text(encoding="utf-8"))
    assert [s["id"] for s in recipe["stages"]] == ["pack", "proof"]


def test_a_copy_of_the_itpro_repo_is_indexed_with_learn_addresses(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path / "data"))
    article(tmp_path / "copy" / "windows/client-management/mdm-overview.md", "MDM overview", "Mobile device management of Windows.")
    assert cli.main(["get", "--local", str(tmp_path / "copy")]) == 0
    capsys.readouterr()
    assert cli.main(["find", "mobile", "management", "--json"]) == 0
    hit = json.loads(capsys.readouterr().out)["results"][0]
    assert hit["repo"] == "windows-itpro-docs"
    assert hit["url"] == "https://learn.microsoft.com/windows/client-management/mdm-overview"


def test_a_pinned_pack_is_read_by_its_tag_however_many_releases_came_after(monkeypatch):
    import io
    seen = []
    urls = {"lex.sqlite.xz": "u1", "lex.manifest.json": "u2"}
    pinned = {"tag_name": "lex-2026-12-26", "assets": [{"name": n, "browser_download_url": u} for n, u in urls.items()]}
    newest = [{"tag_name": f"v0.{n}.0", "assets": []} for n in range(30)]      # the pack fell off the newest 30

    def answer(req, timeout=0):
        seen.append(req.full_url)
        return io.BytesIO(json.dumps(pinned if "/tags/" in req.full_url else newest).encode())
    monkeypatch.setattr(cli.urllib.request, "urlopen", answer)
    pack = {"repo": "o/r", "tag_prefix": "lex-", "asset": "lex.sqlite.xz", "manifest": "lex.manifest.json"}
    assert cli.release_assets({"pack": dict(pack, tag="lex-2026-12-26")}) == ("lex-2026-12-26", urls)
    assert seen == ["https://api.github.com/repos/o/r/releases/tags/lex-2026-12-26"]
    assert cli.release_assets({"pack": pack}) == (None, {})                    # no pin: the newest 30, as before
    assert seen[-1].endswith("/releases?per_page=30")
