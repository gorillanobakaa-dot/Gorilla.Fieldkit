"""G9.3 Firefox: the one-shot source patches captured as data and run by one tool (fieldkit firefox oneshot)."""
import json

from fieldkit.firefox import oneshot

REPLACE = '''import io
P = r"C:\\X\\Gorilla.firefox\\harness\\lib\\a.py"
s = io.open(P, encoding="utf-8", newline="").read()
old = "def f():\\n    return 1\\n"
new = "def f():\\n    return 2\\n"
assert old in s, "missing"
s = s.replace(old, new, 1)
io.open(P, "w", encoding="utf-8", newline="\\n").write(s)
print("done")
'''

INSERT = '''import io
P = r"C:\\X\\Gorilla.firefox\\harness\\lib\\a.py"
s = io.open(P, encoding="utf-8", newline="").read()
if "def g" in s:
    raise SystemExit("already patched")
FN = """
def g():
    return 3
"""
anchor = "def f():"
assert anchor in s
s = s.replace(anchor, FN.lstrip("\\n") + anchor, 1)
io.open(P, "w", encoding="utf-8", newline="\\n").write(s)
'''

SPAN = '''import io
P = r"C:\\X\\Gorilla.firefox\\b.txt"
s = io.open(P, encoding="utf-8", newline="").read()
i = s.index("BEGIN") + len("BEGIN")
j = s.index("END")
s = s[:i] + "\\nnew body\\n" + s[j:]
io.open(P, "w", encoding="utf-8", newline="\\n").write(s)
'''

COMPLEX = '''import io, subprocess
P = r"C:\\X\\Gorilla.firefox\\a.py"
s = io.open(P, encoding="utf-8", newline="").read()
subprocess.run(["git", "status"])
'''


def _tree(tmp_path):
    root = tmp_path / "ff"
    (root / "harness" / "lib").mkdir(parents=True)
    (root / "harness" / "lib" / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (root / "b.txt").write_text("head\nBEGIN\nold body\nEND\ntail\n", encoding="utf-8")
    return root


def _scripts(tmp_path):
    d = tmp_path / "scripts" / "one-shot-patches-2026-09-09"
    d.mkdir(parents=True)
    for name, src in (("fix_a.py", REPLACE), ("add_g.py", INSERT), ("span_b.py", SPAN), ("complex.py", COMPLEX)):
        (d / name).write_text(src, encoding="utf-8")
    return tmp_path / "scripts"


def test_extract_reads_values_without_running():
    got = oneshot.extract(REPLACE)
    assert got["edits"] == [{"op": "replace", "file": r"C:\X\Gorilla.firefox\harness\lib\a.py",
                             "old": "def f():\n    return 1\n", "new": "def f():\n    return 2\n", "count": 1}]
    assert oneshot.extract(INSERT)["marks"] == ["def g"]
    span = oneshot.extract(SPAN)["edits"][0]
    assert span["op"] == "span" and span["start"] == "BEGIN" and span["start_after"] and span["end"] == "END"


def test_a_script_that_does_more_stays_a_run_entry():
    got = oneshot.extract(COMPLEX)
    assert got["edits"] is None and "subprocess.run" in got["why"]
    assert oneshot.extract("def broken(:\n")["edits"] is None


def test_capture_keeps_every_script_and_old_id(tmp_path):
    data = oneshot.capture(_scripts(tmp_path), root="C:/X/Gorilla.firefox")
    ids = data["ids"]
    assert len(ids) == 4                                         # zero-loss: every script has an entry
    key = "tb-firefox-working-scripts-one-shot-patches-2026-09-09-fix-a"
    assert ids[key]["op"] == "edit" and ids[key]["edits"][0]["file"] == "harness/lib/a.py"
    assert ids["tb-firefox-working-scripts-one-shot-patches-2026-09-09-complex"]["op"] == "run"
    assert oneshot.resolve("firefox-working-scripts/one-shot-patches-2026-09-09/fix_a.py", data)[0] == key
    assert oneshot.resolve("fix_a", data)[0] == key


def test_preview_apply_verify_undo_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(oneshot, "journal_path", lambda cid: tmp_path / "j" / f"{cid}.json")
    root = _tree(tmp_path)
    data = oneshot.capture(_scripts(tmp_path), root="C:/X/Gorilla.firefox")
    a = root / "harness" / "lib" / "a.py"
    before = a.read_text(encoding="utf-8")
    for name in ("fix-a", "add-g"):
        cid, e = oneshot.resolve(name, data)
        rc, rep = oneshot.run(cid, e, "verify", root)
        assert rc == 3 and rep["edits"][0]["state"] == "pending"
    cid, e = oneshot.resolve("add-g", data)
    assert oneshot.run(cid, e, "preview", root)[0] == 0
    assert a.read_text(encoding="utf-8") == before               # preview changes nothing
    assert oneshot.run(cid, e, "apply", root)[0] == 0
    assert "def g():" in a.read_text(encoding="utf-8")
    assert oneshot.run(cid, e, "verify", root)[0] == 0
    assert oneshot.run(cid, e, "undo", root)[0] == 0
    assert a.read_text(encoding="utf-8") == before


def test_span_and_refusal(tmp_path, monkeypatch):
    monkeypatch.setattr(oneshot, "journal_path", lambda cid: tmp_path / "j" / f"{cid}.json")
    root = _tree(tmp_path)
    data = oneshot.capture(_scripts(tmp_path), root="C:/X/Gorilla.firefox")
    cid, e = oneshot.resolve("span-b", data)
    assert oneshot.run(cid, e, "apply", root)[0] == 0
    assert (root / "b.txt").read_text(encoding="utf-8") == "head\nBEGIN\nnew body\nEND\ntail\n"
    assert oneshot.run(cid, e, "verify", root)[0] == 0
    assert oneshot.run(cid, e, "undo", root)[0] == 0              # from the journal
    assert "old body" in (root / "b.txt").read_text(encoding="utf-8")
    (root / "b.txt").write_text("nothing here\n", encoding="utf-8")
    rc, rep = oneshot.run(cid, e, "apply", root)
    assert rc == 3 and rep["refused"]
    assert (root / "b.txt").read_text(encoding="utf-8") == "nothing here\n"


def test_overlay_points_old_cards_at_the_tool(tmp_path, monkeypatch):
    data = oneshot.capture(_scripts(tmp_path), root="C:/X/Gorilla.firefox")
    monkeypatch.setattr(oneshot, "load", lambda path=None: data)
    cards = [{"id": "tb-firefox-working-scripts-one-shot-patches-2026-09-09-fix-a", "entry": ["python", "x.py"]},
             {"id": "tb-firefox-working-scripts-one-shot-patches-2026-09-09-complex", "entry": ["python", "y.py"]},
             {"id": "other", "entry": ["z"]}]
    a, b, c = oneshot.overlay(cards)
    assert a["entry"][-2:] == ["oneshot", cards[0]["id"]] and a["modes"]["verify"][-1] == "--verify"
    assert b["entry"][-1] == cards[1]["id"] and "modes" not in b
    assert c == cards[2]


def test_command_capture_list_and_verify(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(oneshot, "journal_path", lambda cid: tmp_path / "j" / f"{cid}.json")
    root = _tree(tmp_path)
    scripts = _scripts(tmp_path)
    dfile = tmp_path / "data.yaml"
    assert oneshot.main(["capture", str(scripts), "--data", str(dfile), "--root", "C:/X/Gorilla.firefox"]) == 0
    capsys.readouterr()
    assert oneshot.main(["list", "--data", str(dfile), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["op"] for r in rows} == {"edit", "run"}
    assert oneshot.main(["fix_a", "--verify", "--data", str(dfile), "--root", str(root)]) == 3
    assert oneshot.main(["complex", "--preview", "--data", str(dfile), "--root", str(root)]) == 3
    assert oneshot.main(["nope", "--data", str(dfile)]) == 2
