"""fieldkit lex: parsing the official XML, the licence gate, the title check, the pack and its proof, the download check.
No network, no real legislation text: a small made-up Act in the publisher's format."""
import json
import re
from pathlib import Path

import pytest
import yaml

from fieldkit.lex import cli, proof
from fieldkit.winkb import index

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://www.legislation.gov.uk/ukpga/1900/1"
HOME = '<a href="x">Open Government Licence v3.0</a> except where otherwise stated'


def act_xml(title="Test Act 1900"):
    return f"""<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:dc="http://purl.org/dc/elements/1.1/">
<ukm:Metadata xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"><dc:title>{title}</dc:title></ukm:Metadata>
<Primary><Body>
<P1group><Title>Dismissal of a worker</Title>
<P1 DocumentURI="{BASE}/section/1" id="section-1"><Pnumber>1</Pnumber><P1para><P2><Pnumber>1</Pnumber><P2para><Text>A worker shall not be unfairly dismissed by the employer without notice.</Text></P2para></P2></P1para></P1>
</P1group>
<P1group><Title>Too short</Title><P1 DocumentURI="{BASE}/section/2" id="section-2"><Pnumber>2</Pnumber><P1para><Text>Short.</Text></P1para></P1></P1group>
<Schedule><P1 DocumentURI="{BASE}/schedule/1/paragraph/1" id="schedule-1-paragraph-1"><Pnumber>1</Pnumber><P1para><Text>The tribunal may award compensation for a breach of the notice provisions in this Schedule.</Text></P1para></P1></Schedule>
</Body></Primary></Legislation>"""


def src(acts=None):
    s = cli.sources()
    s["acts"] = acts or [{"id": "ukpga/1900/1", "title": "Test Act 1900"}]
    return s


def getter(page=HOME, title="Test Act 1900"):
    def get(url):
        return page if url == cli.sources()["attribution"]["licence_page"] else act_xml(title)
    return get


def test_sources_are_ogl_every_exclusion_is_explained_and_no_act_is_listed_twice():
    s = cli.sources()
    ids = [a["id"] for a in s["acts"]]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"ukpga/\d{4}/\d+", i) for i in ids)
    assert s["attribution"]["licence"] == "Open Government Licence v3.0"
    assert {x["id"] for x in s["excluded"]} >= {"caselaw", "field-manuals", "owner-method"}
    assert all(x["why"] for x in s["excluded"])


def test_parse_gives_the_publishers_own_address_and_drops_stubs():
    title, rows = cli.parse_act(act_xml(), "ukpga/1900/1")
    assert title == "Test Act 1900"
    assert [r["url"] for r in rows] == ["https://www.legislation.gov.uk/ukpga/1900/1/section/1",
                                       "https://www.legislation.gov.uk/ukpga/1900/1/schedule/1/paragraph/1"]
    assert rows[0]["title"] == "section 1: Dismissal of a worker" and rows[0]["body"].startswith("1 1 A worker")


def test_find_returns_passage_and_address_and_never_treats_words_as_syntax(tmp_path):
    db = tmp_path / "k.sqlite"
    done = cli.build_db(db, src(), getter(), log=lambda m: None)
    assert done[0]["articles"] == 2
    hits = index.find(db, "unfair dismissal", 5)
    assert hits and hits[0]["url"] == "https://www.legislation.gov.uk/ukpga/1900/1/section/1" and "[" in hits[0]["passage"]
    assert index.find(db, "AND OR NOT - \"quoted\" compensation", 5)
    assert index.find(db, "compensation", 5, repo="ukpga/2000/2") == []


def test_a_changed_licence_stops_the_build(tmp_path):
    with pytest.raises(RuntimeError, match="no longer states"):
        cli.build_db(tmp_path / "k.sqlite", src(), getter(page="All rights reserved"), log=lambda m: None)


def test_a_wrong_act_number_stops_the_build(tmp_path):
    with pytest.raises(RuntimeError, match="the publisher calls it"):
        cli.build_db(tmp_path / "k.sqlite", src(), getter(title="Some Other Act 1950"), log=lambda m: None)


def test_pack_proof_passes_and_fails_on_a_changed_pack(tmp_path):
    out = tmp_path / "out"
    man = cli.make_pack(src(), out, getter(), log=lambda m: None)
    assert man["redistributable"] and man["sha256"] and man["repos"][0]["licence"] == "Open Government Licence v3.0"
    assert "Open Government Licence" in (out / "ATTRIBUTION.txt").read_text(encoding="utf-8")
    assert {x["id"] for x in man["left_out"]} >= {"caselaw", "field-manuals"}
    assert all("Acts missing" in p for p in proof.check(out)[0])   # the other listed Acts are absent from this tiny pack
    xz = out / "lex.sqlite.xz"
    xz.write_bytes(xz.read_bytes() + b"\0")
    assert any("sha256" in p for p in proof.check(out)[0])


def test_the_repository_holds_no_legal_text_or_private_material():
    for p in (ROOT / "fieldkit/lex").rglob("*"):
        assert p.is_dir() or p.suffix in (".py", ".yaml", ".pyc"), p
    text = (ROOT / "fieldkit/lex/sources.yaml").read_text(encoding="utf-8")
    assert "SECOND.BRAIN" not in text and "lex.Lawyer" not in text and "Agentic.Lawyer" not in text


def test_get_refuses_a_download_that_does_not_match_its_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_LEX_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cli.wk, "release_assets", lambda s: (None, {}))
    assert cli.main(["find", "x"]) == 3 and "lex get" in capsys.readouterr().out
    assert cli.main(["get"]) == 3 and "--from-source" in capsys.readouterr().out
    manifest = {"sha256": "0" * 64, "bytes": 3, "articles": 1}
    monkeypatch.setattr(cli.wk, "release_assets", lambda s: ("lex-test", {"lex.sqlite.xz": "u1", "lex.manifest.json": "u2"}))
    monkeypatch.setattr(cli.wk, "fetch", lambda url, dest: Path(dest).write_bytes(json.dumps(manifest).encode() if url == "u2" else b"not the pack"))
    assert cli.main(["get"]) == 1 and "REFUSED" in capsys.readouterr().out
    assert not (tmp_path / "data" / "lex.sqlite").exists()


def test_installed_pack_is_found_with_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_LEX_DIR", str(tmp_path / "data"))
    man = cli.make_pack(src(), tmp_path / "out", getter(), log=lambda m: None)
    monkeypatch.setattr(cli.wk, "release_assets", lambda s: ("lex-t", {"lex.sqlite.xz": "a", "lex.manifest.json": "m"}))
    monkeypatch.setattr(cli.wk, "fetch", lambda url, dest: Path(dest).write_bytes(
        json.dumps(man).encode() if url == "m" else (tmp_path / "out" / "lex.sqlite.xz").read_bytes()))
    assert cli.main(["get"]) == 0
    capsys.readouterr()
    assert cli.main(["find", "compensation", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["not_legal_advice"] and out["results"][0]["url"].startswith("https://www.legislation.gov.uk/ukpga/1900/1/")
    assert cli.main(["status"]) == 0 and "Test Act 1900" in capsys.readouterr().out


def test_the_cards_the_command_the_domain_and_the_recipe_are_wired():
    tools = {t["id"]: t for t in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
    for cid in ("lex-find", "lex-get"):
        assert tools[cid]["harness"] == "lawyer" and tools[cid]["platforms"] == ["windows", "linux"]
    assert tools["lex-find"]["safety"] == "read-only" and tools["lex-find"]["output"] == "third-party"
    assert "lex" in json.loads((ROOT / "fieldkit/core/cmdtree.json").read_text(encoding="utf-8"))["v"]
    dom = yaml.safe_load((ROOT / "fieldkit/desk/domains.yaml").read_text(encoding="utf-8"))["domains"]
    assert "lawyer" in dom and "/fieldkit/lex/" in dom["lawyer"]["paths"]
    recipe = yaml.safe_load((ROOT / "fieldkit/emerge/recipes/lex.yaml").read_text(encoding="utf-8"))
    assert [s["id"] for s in recipe["stages"]] == ["pack", "proof"]


# ---- fieldkit lex silence: made-up letters, no real correspondence ----
from fieldkit.lex import silence

ASKED = ("Dear Agent. Please confirm in writing whether the deposit was protected within 30 days of receipt. "
         "Why was a cleaning fee charged when the Tenant Fees Act 2019 section 1 prohibits it? "
         "Please provide the full name and address of the landlord within 7 days.")
REPLY1 = ("Thank you for your email. We have noted your concerns. Please submit a formal complaint through the proper channel. "
          "The cleaning fee was charged because the property needed cleaning.")
REPLY2 = ("Following our earlier message, this is not our responsibility and is a matter for the landlord. "
          "We cannot disclose the landlord address.")


def test_points_are_questions_demands_and_legal_points():
    props = silence.propositions(ASKED)
    assert [p["type"] for p in props] == ["demand", "legal_point", "demand"]
    assert not silence.propositions("Thank you for the keys. The flat is nice and warm today.")


def test_a_reply_is_audited_point_by_point_and_the_tactics_are_named():
    rep = silence.analyse(ASKED, [REPLY1])
    res = {r["point"]: r["resolution"] for r in rep["turns"][0]["points"]}
    assert res[1] == "ignored" and res[3] == "ignored" and res[2] in ("resolved", "partial")
    names = {t["tactic"] for t in rep["turns"][0]["tactics"]}
    assert "procedural_rerouting" in names and rep["verdict"] in ("MODERATE", "HIGH")
    assert all(t["counter_moves"] for t in rep["turns"][0]["tactics"])


def test_silence_repeated_across_replies_is_called_a_choice():
    rep = silence.analyse(ASKED, [REPLY1, REPLY2])
    assert 1 in rep["persistent_silences"] and rep["verdict"] == "HIGH"
    assert rep["turns"][1]["points"][2]["resolution"] == "refused"
    assert "PERSISTENT SILENCE" in silence.render(rep)


def test_a_full_answer_is_not_flagged(tmp_path):
    answer = ("The deposit was protected within 30 days of receipt, and we confirm that in writing. "
              "The cleaning fee was charged in error under the Tenant Fees Act 2019 section 1 and is refunded. "
              "The full name and address of the landlord is Mr A Landlord, 1 High Street, within the 7 days.")
    (tmp_path / "a.txt").write_text(ASKED, encoding="utf-8")
    (tmp_path / "r.txt").write_text(answer, encoding="utf-8")
    assert silence.main(["--asked", str(tmp_path / "a.txt"), "--reply", str(tmp_path / "r.txt")]) == 0
    (tmp_path / "r.txt").write_text(REPLY1, encoding="utf-8")
    assert silence.main(["--asked", str(tmp_path / "a.txt"), "--reply", str(tmp_path / "r.txt")]) == 3
    assert cli.main(["silence", "--asked", str(tmp_path / "nope.txt"), "--reply", str(tmp_path / "r.txt")]) == 2
