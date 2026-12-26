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
    # an address of a document type the fetch takes (an Act, or since 2026-12-26 a statutory instrument), never a bare word
    assert len(ids) == len(set(ids)) and all(cli.ACT_ID.match(i) and i.split("/")[0] in s["fetch"]["types"] for i in ids)
    assert not cli.ACT_ID.match("eur/2016") and "eur" not in s["fetch"]["types"]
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


def test_the_pinned_law_pack_names_one_release_and_a_pack_with_another_checksum_is_refused(tmp_path, monkeypatch, capsys):
    p = cli.sources()["pack"]
    assert p["tag"].startswith(p["tag_prefix"]) and re.fullmatch(r"[0-9a-f]{64}", p["sha256"])
    monkeypatch.setenv("FIELDKIT_LEX_DIR", str(tmp_path / "data"))
    other = {"sha256": "1" * 64, "bytes": 3, "articles": 1}
    monkeypatch.setattr(cli.wk, "release_assets", lambda s: (p["tag"], {"lex.sqlite.xz": "a", "lex.manifest.json": "m"}))
    monkeypatch.setattr(cli.wk, "fetch", lambda url, dest: Path(dest).write_bytes(json.dumps(other).encode()))
    assert cli.main(["get"]) == 1
    out = capsys.readouterr().out
    assert "REFUSED" in out and "pins" in out and not (tmp_path / "data" / "lex.sqlite").exists()


def test_installed_pack_is_found_with_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_LEX_DIR", str(tmp_path / "data"))
    man = cli.make_pack(src(), tmp_path / "out", getter(), log=lambda m: None)
    pinned = cli.sources()
    pinned["pack"]["sha256"] = man["sha256"]                  # this test's own pack is the pinned one
    monkeypatch.setattr(cli, "sources", lambda: pinned)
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


# ---- any Act by its address, the pack's address, the whole exchange, and the one harness (G19.186) ----
from fieldkit.lex import thread

ME1 = ("Dear Agent. Please confirm in writing whether the holding deposit will be repaid within seven days. "
       "Please send the gas safety certificate for the flat. "
       "Who signed the draft agreement on behalf of the landlord?")
THEM1 = "Thank you for your email. Our template agreement cannot be changed, it is company policy."
ME2 = ("Please send the gas safety certificate for the flat. "
       "Please confirm in writing whether the holding deposit will be repaid within seven days.")
THEM2 = "The gas safety certificate for the flat is attached. As previously explained, we consider the matter closed."


def test_any_act_is_added_by_its_address_once_and_a_bad_address_is_refused(tmp_path):
    db = tmp_path / "lex.sqlite"
    row = cli.add_act(db, src(), "ukpga/1900/1", getter())                 # no index yet: it is made
    assert row == {"id": "ukpga/1900/1", "title": "Test Act 1900", "articles": 2, "licence": "Open Government Licence v3.0"}
    cli.add_act(db, src(), "ukpga/1900/1", getter())                       # again: refreshed, never doubled
    assert index.meta(db)["articles"] == 2 and len(json.loads(index.meta(db)["repos"])) == 1
    hit = index.find(db, "unfairly dismissed")[0]
    assert hit["url"].endswith("/section/1") and hit["title"].startswith("Test Act 1900")
    for bad in ("eur/2016/679", "../etc/passwd", "ukpga/1900", "https://example.org/ukpga/1900/1"):
        with pytest.raises(RuntimeError, match="not an address"):
            cli.add_act(db, src(), bad, getter())
    with pytest.raises(RuntimeError, match="fail closed"):                 # a changed licence adds nothing
        cli.add_act(db, src(), "ukpga/1900/1", getter(page="All rights reserved"))
    assert index.meta(db)["articles"] == 2


def test_an_act_joins_an_index_that_already_holds_others(tmp_path):
    db = tmp_path / "lex.sqlite"
    cli.build_db(db, src(), getter())
    cli.add_act(db, src(), "uksi/1901/7", getter(title="Other Order 1901"))
    m = index.meta(db)
    assert m["articles"] == 4 and [r["id"] for r in json.loads(m["repos"])] == ["ukpga/1900/1", "uksi/1901/7"]
    assert {h["repo"] for h in index.find(db, "tribunal compensation")} == {"ukpga/1900/1", "uksi/1901/7"}


def test_each_pack_is_fetched_from_the_repository_as_it_is_called_today():
    """`fieldkit lex get` answered 404 for everyone: both packs named the repository by a name it does not have."""
    here = yaml.safe_load((ROOT / "fieldkit/core/release_update.yaml").read_text(encoding="utf-8"))["repo"]
    for f in ("fieldkit/lex/sources.yaml", "fieldkit/winkb/sources.yaml"):
        assert yaml.safe_load((ROOT / f).read_text(encoding="utf-8"))["pack"]["repo"] == here, f


def test_the_renting_acts_are_in_the_pack():
    ids = {a["id"] for a in cli.sources()["acts"]}
    assert {"ukpga/2019/4", "ukpga/1977/43", "ukpga/1988/50", "ukpga/2004/34", "ukpga/1985/70", "ukpga/2025/26",
            "uksi/2014/2359"} <= ids
    assert all(a["id"].split("/")[0] in cli.sources()["fetch"]["types"] for a in cli.sources()["acts"])


def test_a_whole_exchange_keeps_every_point_open_answered_or_ignored_twice():
    st = thread.run([("me", ME1), ("them", THEM1), ("me", ME2), ("them", THEM2)])
    by = {p["id"]: p for p in st["points"]}
    assert len(by) == 3 and st["messages"] == 2                            # a point raised again is the same point
    assert by[1]["status"] == "ignored" and by[1]["ignored_in"] == [1, 2] and by[1]["raised_again_in"] == [2]
    assert by[2]["status"] == "answered" and by[2]["answered_in"] == 2
    assert by[3]["status"] == "ignored" and st["ignored"] == [1, 3]
    assert st["next_message"] == [by[1]["text"], by[3]["text"]]
    names = [[t["name"] for t in r["tactics"]] for r in st["replies"]]
    assert "Authority Shielding" in names[0] and "False Resolution" in names[1]
    one = thread.run([("me", ME1), ("them", THEM1)])                       # once is an oversight: open, not ignored
    assert one["ignored"] == [] and one["open"] == [1, 2, 3]


def test_a_reader_corrects_the_first_pass_and_a_wrong_correction_is_refused():
    turns = [("me", ME1), ("them", THEM1), ("me", ME2), ("them", THEM2)]
    st = thread.run(turns, {"3": {"resolution": "resolved", "why": "the director signed, confirmed by letter"}})
    p = st["points"][2]
    assert p["status"] == "answered" and "director" in p["judged"] and st["ignored"] == [1]
    assert "error" in thread.run(turns, {"9": {"resolution": "resolved"}})
    assert "error" in thread.run(turns, {"1": {"resolution": "won"}})


def test_the_thread_command_reads_files_in_the_order_given(tmp_path, capsys):
    for name, text in (("m1", ME1), ("t1", THEM1), ("m2", ME2), ("t2", THEM2)):
        (tmp_path / f"{name}.txt").write_text(text, encoding="utf-8")

    def f(n):
        return str(tmp_path / f"{n}.txt")
    assert cli.main(["thread", "--me", f("m1"), "--them", f("t1"), "--me", f("m2"), "--them", f("t2")]) == 3
    out = capsys.readouterr().out
    assert "IGNORED TWICE OR MORE" in out and "FOR YOUR NEXT MESSAGE" in out and "not a legal conclusion" in out
    assert cli.main(["thread", "--me", f("m1"), "--them", f("t1"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["open"] == [1, 2, 3]
    assert cli.main(["thread", "--them", f("t1")]) == 2                    # the first message must be your own
    assert cli.main(["thread", "--me", f("nope")]) == 2
    assert cli.main(["thread", "--me", f("t1")]) == 2                      # no question, demand or legal point in it


def test_words_put_in_your_mouth_are_named():
    st = thread.run([("me", "Please confirm the date you treat as the deadline for agreement."),
                     ("them", "Thank you. We accept your withdrawal and consider the matter closed.")])
    got = {t["tactic"]: t["matched"] for t in st["replies"][0]["tactics"]}
    assert "we accept your withdrawal" in got["gaslighting"]


def test_law_and_renting_are_one_harness():
    tools = {t["id"]: t for t in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]}
    for cid in ("lex-find", "lex-get", "lex-silence", "lex-thread", "rental-inventory-photos"):
        assert tools[cid]["harness"] == "lawyer", cid
    assert tools["lex-thread"]["safety"] == "read-only" and tools["lex-thread"]["entry"][-2:] == ["lex", "thread"]
    assert any(i["flag"] == "--act" for i in tools["lex-get"]["inputs"])
    dom = yaml.safe_load((ROOT / "fieldkit/desk/domains.yaml").read_text(encoding="utf-8"))["domains"]["lawyer"]
    assert "/kits/rental_inventory_photos/" in dom["paths"] and "rental-" in dom["ids"]
    law = (ROOT / "skills/fieldkit-lawyer/SKILL.md").read_text(encoding="utf-8")
    rent = (ROOT / "skills/fieldkit-rental-inventory/SKILL.md").read_text(encoding="utf-8")
    assert "fieldkit-rental-inventory" in law and "lex thread" in law and "lex get --act" in law
    assert "fieldkit lex find" in rent and "fieldkit-lawyer" in rent
    for name in ("sops/01-know-the-other-side.md", "sops/02-read-a-message.md", "sops/03-did-it-work.md",
                 "walkthrough-holding-deposit.md"):
        assert name in law and (ROOT / "skills/fieldkit-lawyer" / name).is_file(), name


PRIVATE = re.compile(r"SECOND\.BRAIN|Agentic\.Lawyer|lex\.Lawyer|\bFM \d|\bJP \d|\bPSYOP|\bMISO\b|\bTAAW\b|\bSCAME\b|"
                     r"field manual|para(graph)? \d+-\d+", re.I)
PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.\w+|£\s?\d|\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b|\b\d{1,2} (January|February|March|April|"
                      r"May|June|July|August|September|October|November|December)\b|\b(Mr|Mrs|Ms|Miss|Dr)\.? [A-Z]")


def test_the_public_method_holds_no_manual_text_and_the_worked_case_no_personal_detail():
    """The owner's order (2026-12-26): publish the method and one won case, sanitized. A manual that is not released to
    the public is never named or quoted; the case carries no name, address, date, amount or clause number."""
    folder = ROOT / "skills/fieldkit-lawyer"
    for p in sorted(folder.rglob("*.md")):
        text = p.read_text(encoding="utf-8")
        assert not PRIVATE.search(text), (p.name, PRIVATE.search(text).group(0))
        assert not PERSONAL.search(text), (p.name, PERSONAL.search(text).group(0))
    case = (folder / "walkthrough-holding-deposit.md").read_text(encoding="utf-8")
    years = re.sub(r"(Act|Order|order of) (19|20)\d\d|\b[a-z]{2,6}/\d{4}/\d+", "", case)   # an Act's name or address is no date
    assert not re.search(r"\b(19|20)\d\d\b", years), re.search(r"\b(19|20)\d\d\b", years).group(0)
    assert not re.search(r"\bclause \d", case, re.I)
    assert PRIVATE.search("see FM 3-05.301 para 5-58") and PERSONAL.search("on 3 March, Mr Smith, £350, SW1A 1AA")
