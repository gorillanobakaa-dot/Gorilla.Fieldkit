"""capture scripts: agent-written scripts land once on a shelf, secrets withheld, then searchable (G14.108)."""
import json

from fieldkit.capture import scripthub


def _transcript(root, writes):
    proj = root / "proj"
    proj.mkdir(parents=True)
    lines = [json.dumps({"message": {"content": [{"type": "tool_use", "name": "Write",
                                                  "input": {"file_path": p, "content": c}}]}}) for p, c in writes]
    (proj / "s1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_scripts_are_shelved_once_and_found(tmp_path):
    good = '"""Count the open pull requests of a repository."""\nprint(1)\n'
    _transcript(tmp_path / "t", [("C:/x/prs.py", good), ("C:/y/prs.py", good), ("C:/x/notes.txt", "hi")])
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "w.sh").write_text("# wipe temp folders\nrm -rf /tmp/x\n", encoding="utf-8")
    out = tmp_path / "shelf"
    c = scripthub.collect(tmp_path / "t", [scratch], out)
    assert (c["seen"], c["new"], c["duplicate"]) == (3, 2, 1)
    assert scripthub.collect(tmp_path / "t", [scratch], out)["new"] == 0          # a second run writes nothing
    hits = scripthub.harvest.find(scripthub.index(out), "open pull requests")
    assert hits and hits[0]["id"].endswith("prs.py")


def test_a_script_with_a_secret_is_withheld(tmp_path):
    secret = "token = 'ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8'\n"
    _transcript(tmp_path / "t", [("C:/x/leak.py", secret)])
    c = scripthub.collect(tmp_path / "t", [], tmp_path / "shelf")
    assert c["withheld"] == 1 and c["new"] == 0
