"""e2e: the real `fieldkit lex` entry point on this OS: nothing installed says how, an installed index finds with the
address, status and sources answer. No network: the index is made from a made-up Act in the publisher's format."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit.lex import cli

d = Path(tempfile.mkdtemp())
(d / "data").mkdir()
env = dict(os.environ, FIELDKIT_LEX_DIR=str(d / "data"))
BASE = "http://www.legislation.gov.uk/ukpga/1900/1"
XML = (f'<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:dc="http://purl.org/dc/elements/1.1/">'
       f'<dc:title>Test Act 1900</dc:title><P1group><Title>Dismissal</Title><P1 DocumentURI="{BASE}/section/1" id="section-1">'
       f'<Pnumber>1</Pnumber><P1para><Text>A worker shall not be unfairly dismissed by the employer without notice.</Text></P1para></P1></P1group></Legislation>')
src = cli.sources()
src["acts"] = [{"id": "ukpga/1900/1", "title": "Test Act 1900"}]
page = src["attribution"]["licence_page"]
cli.build_db(d / "data" / "lex.sqlite", src, lambda u: "Open Government Licence v3.0" if u == page else XML, log=lambda m: None)


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "lex", *a], capture_output=True, text=True, env=env)
    print(r.stdout, r.stderr)
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


hits = json.loads(fk("find", "unfair", "dismissal", "--json").stdout)["results"]
assert hits and hits[0]["url"] == "https://www.legislation.gov.uk/ukpga/1900/1/section/1", hits
fk("sources")
fk("status")
env["FIELDKIT_LEX_DIR"] = str(d / "empty")
fk("find", "anything", expect=3)                          # nothing installed: it says how, exit 3
(d / "me.txt").write_text("Please confirm whether the deposit was protected within 30 days. Why was a cleaning fee charged?", encoding="utf-8")
(d / "them.txt").write_text("Thank you for your email. Please submit a formal complaint through the proper channel. That is not our responsibility.", encoding="utf-8")
rep = json.loads(fk("silence", "--asked", str(d / "me.txt"), "--reply", str(d / "them.txt"), "--json", expect=3).stdout)
assert rep["ignored"] and any(t["tactic"] == "procedural_rerouting" for t in rep["turns"][0]["tactics"]), rep
me, them = str(d / "me.txt"), str(d / "them.txt")           # a whole exchange: the same reply twice is a choice
st = json.loads(fk("thread", "--me", me, "--them", them, "--json").stdout)
assert st["open"] and not st["ignored"], st                 # skipped once: open, an oversight
st = json.loads(fk("thread", "--me", me, "--them", them, "--me", me, "--them", them, "--json", expect=3).stdout)
assert st["ignored"] and st["next_message"] and len(st["points"]) == len(st["ignored"]), st
fk("thread", "--them", them, expect=2)                      # the first message must be your own
fk("get", "--act", "eur/2016/679", expect=1)                # an address of a type that is not taken: refused, no network
print("PASS: lex e2e")
