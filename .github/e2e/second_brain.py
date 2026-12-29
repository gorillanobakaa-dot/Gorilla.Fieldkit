"""e2e (G9.15): the real `fieldkit ff-ftl-repair | ff-manifest-verify | ff-lesson-preflight | kernel-preflight |
size-dupfuncs | net-webrtc-diag` entry points on this OS, each against a small fixture that is wrong and then right:
exit 3 with the finding named, exit 0 after the repair, nothing written by a dry run, line endings kept."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit.firefox.lesson_preflight import load_prefs


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace")
    print("$ fieldkit", *args, "->", r.returncode)
    print(r.stdout[-1500:], r.stderr[-1500:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


tmp = Path(tempfile.mkdtemp(prefix="second-brain-e2e-"))

# ff-ftl-repair: a poisoned variant key and a doubled brand word
ftl = tmp / "tree" / "browser" / "locales" / "en-US" / "browser" / "x.ftl"
ftl.parent.mkdir(parents=True)
bad = b"m = { PLATFORM() ->\r\n    [Gorilla linux] Open Gorilla Gorilla\r\n   *[other] Close\r\n}\r\n"
ftl.write_bytes(bad)
rc, out = fk("ff-ftl-repair", "gate", str(tmp / "tree"))
assert rc == 3 and "x.ftl" in out and "gate: 2 found in 1 of 1 files" in out, out
rc, _ = fk("ff-ftl-repair", "dedup-brand", str(tmp / "tree"))
assert rc == 3 and ftl.read_bytes() == bad, "a dry run must not write"
assert fk("ff-ftl-repair", "variant-keys", str(tmp / "tree"), "--apply")[0] == 3
assert fk("ff-ftl-repair", "dedup-brand", str(tmp / "tree"), "--apply")[0] == 3
assert ftl.read_bytes() == b"m = { PLATFORM() ->\r\n    [linux] Open Gorilla\r\n   *[other] Close\r\n}\r\n"
assert fk("ff-ftl-repair", "gate", str(tmp / "tree"))[0] == 0

# ff-manifest-verify
tree = tmp / "mtree"
tree.mkdir()
(tree / "a.txt").write_text("one")
snap = tmp / "snap"
snap.mkdir()
(snap / "MANIFEST.txt").write_text(hashlib.sha256(b"one").hexdigest() + "  a.txt\n" + "0" * 64 + "  gone.txt\n")
rc, out = fk("ff-manifest-verify", str(snap), str(tree))
assert rc == 3 and "MISSING gone.txt" in out
(snap / "MANIFEST.txt").write_text(hashlib.sha256(b"one").hexdigest() + "  a.txt\n")
assert fk("ff-manifest-verify", str(snap), str(tree))[0] == 0

# ff-lesson-preflight: the prefs of a user.js
js = tmp / "user.js"
js.write_text('user_pref("toolkit.telemetry.enabled", true);\n')
rc, out = fk("ff-lesson-preflight", "prefs", str(js))
assert rc == 3 and "toolkit.telemetry.enabled" in out
js.write_text('user_pref("toolkit.telemetry.enabled", false);\n')
rc, out = fk("ff-lesson-preflight", "prefs", str(js))
assert rc == 3 and "0 wrong" in out and "UNSET" in out       # a pref the file does not name keeps the browser's default
js.write_text("".join(f'user_pref("{p["name"]}", {json.dumps(p["want"])});\n' for p in load_prefs()))
assert fk("ff-lesson-preflight", "prefs", str(js))[0] == 0
assert fk("ff-lesson-preflight", "tree", str(tmp / "mtree"))[0] == 2     # no Firefox files: nothing was checked

# kernel-preflight
sh = tmp / "build.sh"
sh.write_text('make KDEB_PKGVERSION="7.1.2" bindeb-pkg\n')
rc, out = fk("kernel-preflight", "--script", str(sh), "--version", "7.1.2")
assert rc == 3 and "FAIL" in out
sh.write_text('make KDEB_PKGVERSION="1" bindeb-pkg\nname="${base/_1_amd64/_amd64}"\n')
assert fk("kernel-preflight", "--script", str(sh), "--version", "7.1.2")[0] == 0

# size-dupfuncs
(tmp / "p").mkdir()
(tmp / "p" / "a.py").write_text("def load():\n    pass\n")
(tmp / "p" / "b.py").write_text("def load():\n    pass\n")
rc, out = fk("size-dupfuncs", str(tmp / "p"))
assert rc == 3 and "load: a.py, b.py" in out
(tmp / "p" / "b.py").write_text("def other():\n    pass\n")
assert fk("size-dupfuncs", str(tmp / "p"))[0] == 0

# net-webrtc-diag: no such process is an honest error, never a faked report
rc, out = fk("net-webrtc-diag", "monitor", "--name", "no-such-browser-zzz", "--duration", "1", "--interval", "1")
assert rc == 1 and "no process named like" in out
# uk-data (G9.18): a small database of the real shape, a postcode in any spacing, a place name, a missing file
import os
import sqlite3
db = tmp / "uk.db"
c = sqlite3.connect(db)
c.execute("create table ONSPD_FEB_2026_UK (pcds text, lad25cd text)")
c.execute("insert into ONSPD_FEB_2026_UK values ('AB1 0AA','S12000033')")
c.execute("create table Underground_Stations (NAME text)")
c.execute("insert into Underground_Stations values ('Bank')")
c.commit()
c.close()
os.environ["FIELDKIT_UK_DB"] = str(db)
rc, out = fk("uk-data", "find", "ab10aa")
assert rc == 0 and "S12000033" in out and "Office for National Statistics" in out
rc, out = fk("uk-data", "find", "bank")
assert rc == 0 and "Underground_Stations" in out and "Transport for London" in out
assert fk("uk-data", "find", "zzzz")[0] == 3
os.environ["FIELDKIT_UK_DB"] = str(tmp / "none.db")
assert fk("uk-data", "tables")[0] == 3

# brain (G9.20): a store with two concepts, rebuild, search, write, no chromadb
root = tmp / "SB"
(root / "Chroma.DB.and.Brain.xml" / "Brain").mkdir(parents=True)
(root / "Chroma.DB.and.Brain.xml" / "Brain" / "Audio_Underrun.xml").write_text(
    "<concept><human_rationale>PROBLEM: audio crackles</human_rationale><execution_logic>SOLUTION: raise the quantum"
    "</execution_logic></concept>")
os.environ["FIELDKIT_BRAIN_DIR"] = str(root)
assert fk("brain", "search", "quantum")[0] == 3
rc, out = fk("brain", "rebuild")
assert rc == 0 and '"concepts": 1' in out
rc, out = fk("brain", "search", "quantum")
assert rc == 0 and "Audio_Underrun" in out
rc, out = fk("brain", "write", "lesson", "--title", "Wayland stutter", "--problem", "p", "--solution", "use sync")
assert rc == 0 and '"sqlite": "updated"' in out
assert "Wayland_stutter" in fk("brain", "search", "sync")[1]

# brain-lessons (G9.19): one atom, find it by its cue, check it
ed = root / "Estate.Memory" / "03.SHELL"
ed.mkdir(parents=True)
(ed / "Sed_Matches_More.xml").write_text('<concept name="Sed_Matches_More"><category>03.SHELL</category>'
    "<aliases>global sed</aliases><when_to_recall>BEFORE a global sed</when_to_recall>"
    "<wrong_instinct>the pattern is safe</wrong_instinct></concept>")
rc, out = fk("brain-lessons", "find", "global", "sed")
assert rc == 0 and "BEFORE a global sed" in out and "the pattern is safe" in out
assert fk("brain-lessons", "check")[0] == 0
(ed / "No_Cue.xml").write_text('<concept name="No_Cue"><category>x</category></concept>')
assert fk("brain-lessons", "check")[0] == 3

print("second_brain e2e: ok on", sys.platform)
