"""Tests for the AI cleaner (fieldkit.aiclean), on made-up folders only.

Every test works in its own temporary folder. Only the "real move" test touches the Recycle Bin / Trash,
with one tiny file it made itself."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
import time
import unittest

from fieldkit.aiclean import cleaner as C

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fieldkit", "aiclean")
D, RC, TX = C.D, C.RC, C.TX
OLD = time.time() - 30 * 86400


def touch(path, data=b"x", age=OLD):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    if age:
        os.utime(path, (age, age))
    return path


def fields(text):
    return {f for _, f, _, _ in string.Formatter().parse(text) if f}


class Words(unittest.TestCase):
    def test_every_language_has_every_key_with_the_same_slots(self):
        en = TX.TEXT["en"]
        for lang, words in TX.TEXT.items():
            self.assertEqual(set(words), set(en), "language %s: missing or extra keys" % lang)
            for k, v in words.items():
                self.assertEqual(fields(v), fields(en[k]), "language %s, key %s: different {slots}" % (lang, k))

    def test_every_key_used_in_the_code_exists(self):
        src = ""
        for f in ("cleaner.py", "recipes.py"):
            with open(os.path.join(HERE, f), encoding="utf-8") as fh:
                src += fh.read()
        used = set(re.findall(r"TX\.t\(\"(\w+)\"", src))
        self.assertTrue(used)
        self.assertEqual(used - set(TX.TEXT["en"]), set())

    def test_every_sentence_renders_in_every_language(self):
        sample = dict(n=3, p=2, l=1, b="1.2 GB", f=r"C:\x\y.txt", bin="bin", x="Claude Code", s=4, i=5, home="HOMEDIR",
                      a="yes", age="24h", r="1 GB", m="2 GB", name="English", t="0:42", e="code 5", k=2, why="x", d="2026-12-01",
                      o=1, v=1, u="PC-u", st="Staged", run="STOPPED", b_="Chrome", db="modelFiles", app="Edge", kinds="ONNX", exe="chrome.exe", c="2026-10-12 17:08", z="Ctrl 0")
        for lang in TX.TEXT:
            TX.use(lang)
            for k in TX.TEXT[lang]:
                text = TX.t(k, **sample)
                self.assertNotIn("{", text, (lang, k))
        TX.use("en")

    def test_yes_words(self):
        for w in ("YES", "yes", " Da ", "SÍ", "si", "OUI", "ja", "sim"):
            self.assertTrue(TX.is_yes(w), w)
        for w in ("", "y", "no", "NU", "yess", "0"):
            self.assertFalse(TX.is_yes(w), w)

    def test_unknown_language_falls_back_to_english(self):
        TX.use("xx")
        self.assertEqual(TX.t("m2"), TX.TEXT["en"]["m2"])
        TX.use("en")


class Ages(unittest.TestCase):
    def test_parse_age(self):
        cases = {"30s": 30, "10m": 600, "24h": 86400, "7d": 7 * 86400, "2w": 14 * 86400, "1y": 365.25 * 86400,
                 "3": 3 * 86400, "": 0, None: 0, "0": 0}
        for text, want in cases.items():
            self.assertAlmostEqual(RC.parse_age(text), want, delta=1, msg=text)
        self.assertGreater(RC.parse_age("6mo"), 150 * 86400)

    def test_bad_age_is_refused(self):
        with self.assertRaises(Exception):
            RC.parse_age("soon")


class Inspect(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="aicleaner-test-")
        self.dev = os.lstat(self.root).st_dev
        self.cut = time.time() - 600

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def why(self, path):
        return RC.inspect(path, self.dev, self.cut)[0]

    def test_plain_old_folder_may_go_and_is_measured(self):
        d = os.path.join(self.root, "scratch")
        touch(os.path.join(d, "a.py"), b"12345")
        touch(os.path.join(d, "sub", "b.txt"), b"123")
        for x in (os.path.join(d, "sub"), d):        # a folder that just got files is "recent" too: age it
            os.utime(x, (OLD, OLD))
        why, size, files, _ = RC.inspect(d, self.dev, self.cut)
        self.assertIsNone(why)
        self.assertEqual((size, files), (8, 2))

    def test_git_project_stays(self):
        d = os.path.join(self.root, "proj")
        touch(os.path.join(d, ".git", "HEAD"))
        self.assertIn("git", self.why(d))

    def test_bare_git_repository_stays(self):
        d = os.path.join(self.root, "bare")
        for n in ("HEAD",):
            touch(os.path.join(d, n))
        os.makedirs(os.path.join(d, "objects"))
        os.makedirs(os.path.join(d, "refs"))
        self.assertIn("bare git", self.why(d))

    def test_login_and_key_files_stay(self):
        for name in (".credentials.json", "auth.json", "settings.json", "my-api-key.txt", "server.pem", ".env"):
            d = os.path.join(self.root, "has-" + name.strip("."))
            touch(os.path.join(d, name))
            self.assertIsNotNone(self.why(d), name)

    def test_recent_change_inside_stays(self):
        d = os.path.join(self.root, "busy")
        touch(os.path.join(d, "old.txt"))
        touch(os.path.join(d, "new.txt"), age=None)
        self.assertIn("recently", self.why(d))

    def test_model_files_stay(self):
        d = os.path.join(self.root, "m")
        touch(os.path.join(d, "x.gguf"))
        self.assertIn("model", self.why(d))

    def test_hard_link_stays(self):
        src = touch(os.path.join(self.root, "orig.txt"))
        d = os.path.join(self.root, "hl")
        os.makedirs(d)
        try:
            os.link(src, os.path.join(d, "copy.txt"))
        except OSError:
            self.skipTest("hard links not possible here")
        self.assertIn("hard-linked", self.why(d))

    def test_link_or_junction_stays(self):
        target = os.path.join(self.root, "target")
        os.makedirs(target)
        d = os.path.join(self.root, "withlink")
        os.makedirs(d)
        link = os.path.join(d, "jump")
        try:
            if os.name == "nt":
                subprocess.run(["cmd", "/c", "mklink", "/J", link, target], check=True, capture_output=True)
            else:
                os.symlink(target, link)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("links not possible here")
        self.assertIn("link", self.why(d))
        self.assertIn("link", self.why(link))

    def test_sqlite_family_moves_together(self):
        db = touch(os.path.join(self.root, "x.sqlite"))
        touch(db + "-wal")
        fam = RC._family(db + "-wal")
        self.assertEqual(sorted(fam), sorted([db, db + "-wal"]))


class Sandbox(unittest.TestCase):
    """A whole fake home: the Claude recipe must take old chats and scratch, and keep everything else."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="aicleaner-home-")
        self.tok = dict(D.TOK)
        self.moved = D._MOVED
        home = os.path.join(self.root, "home")
        for k in list(D.TOK):
            D.TOK[k] = None
        D.TOK.update(HOME=home, TEMP=os.path.join(self.root, "temp"), XCACHE=os.path.join(home, ".cache"),
                     XDATA=os.path.join(home, ".local", "share"), XCFG=os.path.join(home, ".config"),
                     XSTATE=os.path.join(home, ".local", "state"), APPDATA=os.path.join(self.root, "roaming"),
                     LOCAL=os.path.join(self.root, "local"), CFG=os.path.join(self.root, "roaming"))
        D._MOVED = []
        c = os.path.join(home, ".claude")
        self.p = {
            "old_chat": touch(os.path.join(c, "projects", "proj", "11111111-1111-1111-1111-111111111111.jsonl")),
            "open_chat": touch(os.path.join(c, "projects", "proj", "22222222-2222-2222-2222-222222222222.jsonl")),
            "new_chat": touch(os.path.join(c, "projects", "proj", "33333333-3333-3333-3333-333333333333.jsonl"), age=None),
            "memory": touch(os.path.join(c, "projects", "proj", "memory", "MEMORY.md")),
            "settings": touch(os.path.join(c, "settings.json")),
            "login": touch(os.path.join(c, ".credentials.json")),
            "skill": touch(os.path.join(c, "skills", "s", "SKILL.md")),
            "todo": touch(os.path.join(c, "todos", "t.json")),
            "plan": touch(os.path.join(c, "plans", "p.md")),
            "git_scratch": touch(os.path.join(c, "plans", "repo", ".git", "HEAD")),
        }
        desk = os.path.join(self.root, "roaming") if D.OSK == "w" else os.path.join(home, ".config")   # where Claude Desktop lives here
        rec = os.path.join(desk, "Claude", "claude-code-sessions", "a", "b")
        os.makedirs(rec)
        with open(os.path.join(rec, "local_aaaa.json"), "w", encoding="utf-8") as fh:
            json.dump({"sessionId": "local_aaaa", "cliSessionId": "22222222-2222-2222-2222-222222222222",
                       "isArchived": False}, fh)
        with open(os.path.join(rec, "local_bbbb.json"), "w", encoding="utf-8") as fh:
            json.dump({"sessionId": "local_bbbb", "cliSessionId": "11111111-1111-1111-1111-111111111111",
                       "isArchived": True}, fh)

    def tearDown(self):
        D.TOK.clear()
        D.TOK.update(self.tok)
        D._MOVED = self.moved
        RC.INUSE.clear()
        shutil.rmtree(self.root, ignore_errors=True)

    def plan(self, running=()):
        items, kept = RC.recipe_plan(D, RC.DEFAULT_GROUPS, {"claude-code"}, time.time() - 600, set(running), [], ())
        return {os.path.normcase(i["path"]) for i in items}, kept

    def taken(self, picked, key):
        n = os.path.normcase(self.p[key])
        return any(n == x or n.startswith(x + os.sep) for x in picked)

    def test_takes_old_chats_and_scratch_keeps_the_rest(self):
        picked, _kept = self.plan()
        for key in ("old_chat", "todo", "plan"):
            self.assertTrue(self.taken(picked, key), key)
        for key in ("open_chat", "new_chat", "memory", "settings", "login", "skill"):
            self.assertFalse(self.taken(picked, key), key)

    def test_git_inside_scratch_is_never_taken(self):
        picked, _kept = self.plan()
        self.assertFalse(self.taken(picked, "git_scratch"))

    def test_running_tool_is_listed_not_skipped(self):
        RC.BUSY_AGE = 86400
        touch(os.path.join(D.TOK["HOME"], ".claude", "todos", "busy.json"), age=time.time() - 3600)
        picked, _kept = self.plan(running={"claude-code"})
        self.assertTrue(self.taken(picked, "old_chat"))
        inuse = [v[1] for v in RC.INUSE.values()]
        self.assertTrue(any(p.endswith("busy.json") or "todos" in p for p in inuse), inuse)


class Execute(unittest.TestCase):
    """The move step, with the bin replaced by a fake: the log must always say exactly what moved."""

    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="aicleaner-out-")
        self.real = C.to_trash
        self.items = [{"pid": "t", "path": os.path.join(self.out, "f%d" % n), "portable": "f%d" % n, "role": "P",
                       "bytes": 10, "what": "test"} for n in range(5)]

    def tearDown(self):
        C.to_trash = self.real
        shutil.rmtree(self.out, ignore_errors=True)

    def args(self, **kw):
        a = type("A", (), dict(preview=False, yes=True, no_script_copy=True))()
        a.__dict__.update(kw)
        return a

    def log(self):
        f = [x for x in os.listdir(self.out) if x.startswith("CLEAN-LOG-")]
        self.assertEqual(len(f), 1)
        with open(os.path.join(self.out, f[0]), encoding="utf-8-sig") as fh:
            return fh.read()

    def test_ctrl_c_half_way_still_writes_the_log(self):
        calls = []

        def fake(path):
            calls.append(path)
            if len(calls) == 3:
                raise KeyboardInterrupt
            return "bin"
        C.to_trash = fake
        rc = C.execute(self.args(), self.out, 1, "test", self.items, [], [])
        text = self.log()
        self.assertEqual(rc, 3)
        self.assertEqual(text.count("MOVED"), 2)
        self.assertIn("STOPPED by you after 2 of 5", text)

    def test_preview_moves_nothing(self):
        C.to_trash = lambda p: self.fail("preview must not move")
        self.assertEqual(C.execute(self.args(preview=True), self.out, 1, "test", self.items, [], []), 0)

    def test_no_yes_moves_nothing(self):
        C.to_trash = lambda p: self.fail("no YES, nothing may move")
        old_ask = C.ask
        C.ask = lambda prompt: "no"
        try:
            self.assertEqual(C.execute(self.args(yes=False), self.out, 1, "test", self.items, [], []), 0)
        finally:
            C.ask = old_ask


class PieceByPiece(unittest.TestCase):
    """The bin refuses a folder because one file inside is open: everything else still goes, the open file
    stays and is listed with its reason (the owner's run moved 750 MB of 3.1 GB before this)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="aicleaner-piece-")
        self.real = C.to_trash
        self.top = os.path.join(self.d, "LocalCache")
        touch(os.path.join(self.top, "a", "free1.bin"), b"x" * 100)
        touch(os.path.join(self.top, "a", "open.lock"), b"x" * 7)
        touch(os.path.join(self.top, "b", "free2.bin"), b"x" * 50)

    def tearDown(self):
        C.to_trash = self.real
        shutil.rmtree(self.d, ignore_errors=True)

    def test_only_the_open_file_stays(self):
        moved = []

        def fake(path):
            if path == self.top or path.endswith("open.lock") or path == os.path.join(self.top, "a"):
                raise C.TrashError(32, "in use")
            moved.append(path)
            shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            return "bin"
        C.to_trash = fake
        left, log = [], []
        got = C.move_item("claude-code", self.top, 157, left, log)
        self.assertEqual(got, 150)
        self.assertEqual([x[1] for x in left], [os.path.join(self.top, "a", "open.lock")])
        self.assertEqual(left[0][3], "r_locked")
        self.assertTrue(os.path.exists(os.path.join(self.top, "a", "open.lock")))
        self.assertFalse(os.path.exists(os.path.join(self.top, "b")))


class Fast(unittest.TestCase):
    """The lookups that replaced pair-by-pair comparing (93 s -> 1 s) must give the same answers."""

    def test_tree(self):
        sep = os.sep
        t = C.D.Tree([sep.join(["", "h", "a"]), sep.join(["", "h", "ab"]), sep.join(["", "h", "a", "x"])])
        self.assertTrue(t.covers(sep.join(["", "h", "a", "x", "y"])))
        self.assertTrue(t.covers(sep.join(["", "h", "a"])))
        self.assertFalse(t.covers(sep.join(["", "h", "abc"])))
        self.assertEqual(t.inside(sep.join(["", "h", "a"])), [C.D.norm(sep.join(["", "h", "a", "x"]))])

    def test_outermost(self):
        sep = os.sep
        items = [{"path": sep.join(["", "h", "a", "x"])}, {"path": sep.join(["", "h", "a"])},
                 {"path": sep.join(["", "h", "ab"])}]
        self.assertEqual(sorted(i["path"] for i in C.RC.outermost(items)),
                         sorted([sep.join(["", "h", "a"]), sep.join(["", "h", "ab"])]))

    def test_reasons_are_plain_words(self):
        self.assertEqual(C.reason_key("holds a git project"), "r_git")
        self.assertEqual(C.reason_key("in use now by the running tool"), "r_inuse")
        self.assertEqual(C.reason_key("protected name (keys, logins, settings): auth.json"), "r_login")
        self.assertEqual(C.reason_key("something inside changed recently"), "r_recent")
        self.assertEqual(C.reason_key("a session still open in the Claude app (not archived)"), "r_session")
        self.assertEqual(C.reason_key("whatever new"), "r_other")


class LongPaths(unittest.TestCase):
    def test_a_path_over_400_characters_is_read_and_measured(self):
        base = tempfile.mkdtemp(prefix="aicleaner-long-")
        try:
            deep = base
            while len(deep) < 420:
                deep = os.path.join(deep, "d" * 40)
            os.makedirs(C.RC.ext(deep))
            with open(C.RC.ext(os.path.join(deep, "f.txt")), "wb") as fh:
                fh.write(b"hello")
            why, size, files, _n = C.RC.inspect(base, None, None)
            self.assertEqual((why, size, files), (None, 5, 1))
            self.assertTrue(C.has_long(base))
        finally:
            shutil.rmtree(C.RC.ext(base), ignore_errors=True)

    @unittest.skipUnless(os.name == "nt", "the Recycle Bin path limit is a Windows matter")
    def test_a_bin_that_refuses_long_paths_still_gets_everything(self):
        base = tempfile.mkdtemp(prefix="aicleaner-short-", dir=os.path.join(C.D.HOME, "AppData", "Local", "Temp"))
        real = C.to_trash
        taken = []

        def fussy(path):
            # Windows' bin silently DELETES FOR GOOD what is too deep for it (seen 2026-12-12: a 442-character
            # test folder never reached the bin). So nothing that deep may ever be handed to it.
            if C.has_long(path, len(os.path.dirname(path)) + 259 - C.RC.BIN_PREFIX):
                self.fail("handed a too-deep place to the bin: " + path)
            taken.append(path)
            shutil.rmtree(C.RC.ext(path))
            return "bin"
        try:
            top = os.path.join(base, "top")
            deep = top
            while len(deep) < 430:
                deep = os.path.join(deep, "deep-folder-" + "x" * 28)
            os.makedirs(C.RC.ext(deep))
            with open(C.RC.ext(os.path.join(deep, "f.txt")), "wb") as fh:
                fh.write(b"hello")
            C.to_trash = fussy
            left, log = [], []
            self.assertEqual(C.move_item("t", top, 5, left, log), 5)
            self.assertEqual(left, [])
            self.assertFalse(os.path.lexists(C.RC.ext(top)))
            self.assertTrue(len(taken) >= 2)
            self.assertTrue(all("through the short path" in x for x in log))
        finally:
            C.to_trash = real
            shutil.rmtree(C.RC.ext(base), ignore_errors=True)

    def test_ext_and_plain_round_trip(self):
        if os.name != "nt":
            self.assertEqual(C.RC.ext("/a"), "/a")
            return
        p = "C:\\x\\" + "a" * 300
        self.assertTrue(C.RC.ext(p).startswith("\\\\?\\C:\\"))
        self.assertEqual(C.RC.plain(C.RC.ext(p)), p)


class AfterClean(unittest.TestCase):
    """The menu after a clean: undo, startup entries, never a program folder Windows owns."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        C.AF.TRASHED[:] = []
        self.addCleanup(C.AF.TRASHED.clear)

    def test_undo_puts_each_piece_back_where_it_really_belongs(self):
        """A lifted piece went to the bin from a short path: it comes back to its TRUE place, parent first."""
        bin_ = os.path.join(self.tmp, "bin")
        home = os.path.join(self.tmp, "home", "top")
        os.makedirs(os.path.join(bin_, "R1", "keep"))
        os.makedirs(os.path.join(bin_, "R2"))
        touch(os.path.join(bin_, "R2", "deep.txt"), b"deep")
        since = time.time()
        C.AF.note(r"C:\~AIC\2\piece", os.path.join(home, "a", "b", "piece"))
        C.AF.note(r"C:\~AIC\1\top", home)
        records = [(r"C:\~AIC\1\top", since, os.path.join(bin_, "I1"), os.path.join(bin_, "R1")),
                   (r"C:\~AIC\2\piece", since, os.path.join(bin_, "I2"), os.path.join(bin_, "R2"))]
        for _o, _t, rec, _c in records:
            touch(rec, b"i", age=None)
        put, clash, missing = C.AF.undo(lambda p: p, records, since)
        self.assertEqual((len(put), clash, missing), (2, [], []))
        self.assertTrue(os.path.isdir(os.path.join(home, "keep")))
        self.assertEqual(open(os.path.join(home, "a", "b", "piece", "deep.txt"), "rb").read(), b"deep")
        self.assertFalse(os.path.exists(os.path.join(bin_, "I1")))

    def test_undo_never_overwrites_something_new(self):
        bin_ = os.path.join(self.tmp, "bin")
        place = os.path.join(self.tmp, "place")
        touch(os.path.join(bin_, "R1"), b"old")
        touch(place, b"new")
        since = time.time()
        C.AF.note(place)
        put, clash, _m = C.AF.undo(lambda p: p, [(place, since, os.path.join(bin_, "I1"), os.path.join(bin_, "R1"))],
                                   since)
        self.assertEqual((put, clash), ([], [place]))
        self.assertEqual(open(place, "rb").read(), b"new")
        self.assertTrue(os.path.exists(os.path.join(bin_, "R1")))

    def test_recycle_bin_record_is_read(self):
        import struct
        rec = os.path.join(self.tmp, "$IABC.txt")
        path = "D:\\work\\x\\" + "y" * 300
        when = int((time.time() + 11644473600) * 1e7)
        with open(rec, "wb") as fh:
            fh.write(struct.pack("<qqqi", 2, 5, when, len(path) + 1) + (path + "\0").encode("utf-16-le"))
        got = C.AF._read_i(rec)
        self.assertEqual(got[0], path)
        self.assertLess(abs(got[1] - time.time()), 5)

    def test_startup_program_name(self):
        if os.name == "nt":                 # a path is read the way this system writes it
            self.assertEqual(C.AF._exe_of(r'"C:\Program Files\LM Studio\LM Studio.exe" --run-as-service'), "LM Studio")
            self.assertEqual(C.AF._exe_of(r"C:\x\ollama.exe serve"), "ollama")
        else:
            self.assertEqual(C.AF._exe_of('"/opt/LM Studio/lm-studio" --run-as-service'), "lm-studio")
            self.assertEqual(C.AF._exe_of("/usr/bin/ollama serve"), "ollama")

    def test_windows_app_packages_are_never_cleaned(self):
        if D.OSK != "w":
            self.skipTest("Windows only")
        self.assertTrue(C.windows_owned(r"C:\Program Files\WindowsApps\Microsoft.Copilot_0.4.2.0_neutral__8wekyb3d8bbwe"))
        self.assertTrue(C.outside_user(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp", "x")))
        self.assertFalse(C.windows_owned(os.path.join(D.HOME, "AppData", "Local", "Microsoft", "WindowsApps", "x.exe")))
        self.assertEqual(C.reason_key("windows app package"), "r_osapp")

    def test_after_menu_enter_closes_and_offers_undo(self):
        seen = []
        C.LAST.clear()
        C.LAST.update(since=time.time(), freed=0, left=[])
        C.AF.note(os.path.join(self.tmp, "gone"))
        old_ask, old_say, old_start = C.ask, C.say, C.AF.startup_entries
        C.ask = lambda p: ""
        C.say = lambda text="": seen.append(text)
        C.AF.startup_entries = lambda *_a: []
        try:
            self.assertEqual(C.after_menu(None), "close")
        finally:
            C.ask, C.say, C.AF.startup_entries = old_ask, old_say, old_start
        self.assertTrue(any(TX.t("n_undo", b="0 B", n=1, bin=C._bin())[:12] in line for line in seen))



class Leftovers(unittest.TestCase):
    """Choice 3 also finds what an installed tool family left: old versions, updater downloads, a removed desktop app."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_startup_names_match_whole_words_only(self):
        self.assertEqual(C._ids_for("AutonomicMgr"), [])          # Lenovo, not GPT4All ("nomic")
        self.assertEqual(C._ids_for("Daily analysis"), [])
        self.assertEqual(C._ids_for("Nomic"), ["gpt4all"])
        self.assertEqual(C._ids_for("electron.app.LM Studio"), ["lm-studio"])

    def test_old_versions_and_updaters_and_removed_desktop_apps(self):
        local = os.path.join(self.tmp, "Local")
        roaming = os.path.join(self.tmp, "Roaming")
        paths = {}
        for name in ("copilot-desktop-gh-2.96.0", "copilot-desktop-gh-2.103.3", "copilot-desktop-gh-2.98.0",
                     "someapp-updater"):
            paths[name] = os.path.join(local, name)
            os.makedirs(paths[name])
        paths["gonecrew-desktop"] = os.path.join(roaming, "gonecrew-desktop")
        os.makedirs(paths["gonecrew-desktop"])
        data = {"providers": [{"id": "t", "status": "PRESENT", "found": [
            {"path": paths[n], "role": "B" if n.endswith("updater") else "S"} for n in paths]}]}
        old_tok, old_names = dict(D.TOK), C.installed_names
        D.TOK.update(LOCAL=local, APPDATA=roaming)
        C.installed_names = lambda: {"githubcopilot", "kiro"}
        try:
            C.mark_orphans(data)
        finally:
            D.TOK.clear()
            D.TOK.update(old_tok)
            C.installed_names = old_names
        orphan = {os.path.basename(f["path"]): f.get("orphan") for f in data["providers"][0]["found"]}
        self.assertIsNone(orphan["copilot-desktop-gh-2.103.3"])          # the newest version stays
        self.assertIn("2.103.3", orphan["copilot-desktop-gh-2.96.0"])
        self.assertIn("2.103.3", orphan["copilot-desktop-gh-2.98.0"])
        self.assertIn("installers", orphan["someapp-updater"])
        self.assertIn("no longer installed", orphan["gonecrew-desktop"])
        self.assertEqual(C.orphan_ids(data), {"t"})

    def test_menu_names_every_program_never_plus_n(self):
        items = [dict(pid="p%d" % i, bytes=(i + 1) * 10 ** 6) for i in range(11)]
        old = C._name
        C._name = lambda pid: "Program-" + pid
        try:
            parts = C._tops(items)
            lines = C._flow("from:", parts, 7)
        finally:
            C._name = old
        text = " ".join(C._ANSI.sub("", l) for l in lines)
        for i in range(11):
            self.assertIn("Program-p%d " % i, text)                    # every program is named
        self.assertNotIn("+", text)                                     # never a bare "+N more"
        import shutil as sh
        width = max(40, sh.get_terminal_size((100, 24)).columns - 1)
        self.assertTrue(all(len(C._ANSI.sub("", l)) <= width for l in lines))
        for l in lines[1:]:                                             # wrapped lines start under the first name
            self.assertEqual(len(l) - len(l.lstrip()), 7 + len("from:") + 1)

    def test_uninstall_list_never_offers_models_or_empty_names(self):
        data = {"providers": [
            dict(id="qwen", kind="model", status="LEFTOVER", found=[{"path": "x", "role": "M"}], registry=[]),
            dict(id="cursor", kind="ide", status="LEFTOVER", found=[], registry=[]),
            dict(id="bob", kind="ide", status="LEFTOVER", found=[{"path": "y", "role": "X"}], registry=[]),
            dict(id="kiro", kind="ide", status="PRESENT", found=[], registry=[])]}
        self.assertEqual([p["id"] for p in C.removable_tools(data)], ["bob", "kiro"])

    def test_arrow_key_list_marks_counts_and_never_takes_a_locked_line(self):
        rows = [dict(kind="head", text="Programs"),
                dict(kind="item", text="A", size=1024, detail=[os.path.join("C:", "long", "path", "A")], lock=""),
                dict(kind="item", text="B", size=2048, detail=["/b"], lock="protected folder"),
                dict(kind="item", text="C", size=4096, detail=["/c"], lock="")]
        screens = []

        def run(keys):
            it = iter(keys)
            return C.PK.run([dict(r) for r in rows], "List", C.TX.t, read=lambda: next(it), write=screens.append,
                            size=lambda: (100, 30))
        self.assertEqual(run(["space", "enter"]), [1, 3])                       # the heading: all of it, never B
        self.assertEqual(run(["space", "up", "space", "esc"]), [])              # again on the heading: none
        self.assertEqual(run(["enter"]), [1, 3])                                # Enter on a heading takes its lines
        self.assertEqual(run(["down", "space", "space", "space", "enter"]), [1, 3])   # B is locked: Space skips it
        self.assertEqual(run(["down", "space", "esc"]), [])                     # Esc: nothing chosen
        self.assertEqual(run(["down", "down", "down", "enter"]), [3])           # nothing marked: Enter takes this line
        self.assertEqual(run(["down", "down", "enter", "esc"]), [])             # a locked line is never taken
        self.assertEqual(run(["a", "enter"]), [1, 3])                           # A = every line that can be chosen
        self.assertEqual(run(["a", "a", "esc"]), [])
        screens.clear()
        run(["down", "space", "esc"])
        self.assertIn(C.TX.t("pk_group", n=2), screens[1])                     # on the heading: what Space does
        self.assertIn(os.path.join("C:", "long", "path", "A"), screens[2])     # the full path of the line
        self.assertIn(C.TX.t("pk_marked", n=1, m=2, b="1.0 KB"), screens[3])   # counted: 1 of 2, and its size
        self.assertIn(C.TX.t("pk_locked", why="protected folder"), screens[3])  # the cursor is on B: why not
        self.assertEqual(C.PK._cut("abcdefghij", 6), "...hij")                  # a cut keeps the END of a path
        self.assertIn("[ X ]", screens[3])                                      # big boxes, easy to see
        long = [dict(kind="item", text="C:\\" + "very-long-folder\\" * 10 + "end.log", size=2048, detail=["x"], lock="")]
        shown = []
        C.PK.run(long, "List", C.TX.t, read=lambda: "esc", write=shown.append, size=lambda: (50, 30))
        row = [x for x in shown[1].splitlines() if "end.log" in x][0]
        self.assertIn("[   ]", row)                                              # a long path never pushes out
        self.assertIn("2.0 KB", row)                                             # the box or the size
        self.assertIn("[   ]", screens[3])

    def test_the_list_says_what_each_place_is_and_what_you_lose(self):
        sep = os.sep
        items = [dict(pid="claude-code", path=sep.join(["h", ".claude", "projects", "p", "a.jsonl"]), role="S", bytes=900),
                 dict(pid="claude-code", path=sep.join(["h", "Temp", "claude", "x", "scratchpad", "bench"]), role="?", bytes=50),
                 dict(pid="claude-code", path=sep.join(["h", "Claude", "Code Cache"]), role="X", bytes=70)]
        self.assertEqual(C.eff_role(items[1]), "P")                          # inside a scratchpad: temporary work
        rows = C.place_rows(items, [], [])
        heads = [r["text"] for r in rows if r["kind"] == "head"]
        # safe first, YOUR conversations last, and every heading says what it is
        self.assertTrue(heads[0].startswith(C.TX.t("k_tag_x")))
        self.assertTrue(heads[-1].startswith(C.TX.t("k_tag_s")))
        hist = [r for r in rows if r.get("do") and r["do"][1] is items[0]][0]
        self.assertEqual(hist["risk"], "lose")
        self.assertIn(C.TX.t("lose_you", l=C.TX.t("k_lose_s")), hist["detail"])
        # A marks only what comes back by itself or is temporary, and says why
        screens = []
        keys = iter(["a", "enter"])
        got = C.PK.run([dict(r) for r in rows], "List", C.TX.t, read=lambda: next(keys), write=screens.append,
                       size=lambda: (160, 40))
        self.assertNotIn(rows.index(hist), got)
        self.assertEqual(len(got), 2)
        self.assertIn(C.TX.t("pk_a_safe"), screens[2])
        self.assertIn(C.TX.t("k_tag_s"), screens[1])                         # the WHAT column on every line
        # before YES: by kind, what you lose, and a warning for what is yours
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            C.lose_summary(items)
        text = out.getvalue()
        self.assertIn(C.TX.t("lose_you", l=C.TX.t("k_lose_s")), text)
        self.assertIn(C.TX.t("lose_warn", n=1, b=D.human(900), bin=C._bin()), text)

    def test_every_path_can_be_copied_and_opened(self):
        SC = C.SC
        tmp = tempfile.mkdtemp()
        try:
            folder = os.path.join(tmp, "Some Folder With Spaces")
            lst = touch(os.path.join(folder, "REMOVE-PREVIEW.txt"))
            # a path with spaces, followed by other words, is found whole and only as far as it exists
            line = "  Full list: %s (12 MB)" % lst
            self.assertEqual([x[2] for x in SC.find_paths(line)], [lst])
            self.assertEqual(SC.find_paths("  nothing here C:\\no\\such\\place"), [])
            saved = (SC.LINKS, SC.LAST_LIST)
            try:
                SC.LINKS = True
                marked = SC.mark_paths(line)
                self.assertIn("\x1b]8;;file:///", marked)                      # Ctrl+click opens it
                self.assertIn(lst, marked)                                     # the path is still all there
                self.assertEqual(SC.LAST_LIST, [lst, False])                   # L will open this list
                SC.LINKS = False
                self.assertNotIn("\x1b]8", SC.mark_paths(line))                # no links where they are not known
                # at a question, L opens the full list and the same question comes back; the hint is said once
                import builtins
                opened, answers = [], iter(["l", "2"])
                saved_in, saved_open = builtins.input, SC.open_file
                builtins.input, SC.open_file = (lambda p="": next(answers)), (lambda f: opened.append(f) or True)
                out = io.StringIO()
                try:
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(C.ask("? "), "2")
                finally:
                    builtins.input, SC.open_file = saved_in, saved_open
                self.assertEqual(opened, [lst])
                self.assertIn(C.TX.t("list_hint", f=lst), out.getvalue())
            finally:
                SC.LINKS, SC.LAST_LIST = saved
            # in a list: C copies the full path of the line, O shows it in the file manager
            rows = [dict(kind="head", text="Tool"), dict(kind="item", text="x", size=1, detail=[lst], lock="")]
            copied, shown, screens = [], [], []
            keys = iter(["c", "down", "c", "o", "esc"])
            C.PK.run(rows, "List", C.TX.t, read=lambda: next(keys), write=screens.append, size=lambda: (120, 30),
                     copy=lambda p: copied.append(p) or True, opener=lambda p: shown.append(p) or True)
            self.assertEqual(copied, [lst])                                    # never the heading
            self.assertEqual(shown, [lst])
            self.assertIn(C.TX.t("pk_nopath"), screens[2])
            self.assertIn(C.TX.t("pk_copied", p=lst), screens[4])
            self.assertIn("C ", C.TX.t("pk_keys"))                             # the key line says so
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_big_gorilla_line_and_no_letters_left_behind(self):
        SC = C.SC
        saved = (SC.COLOR, SC.EMOJI, SC.BIG)
        out = io.StringIO()
        st = SC.Status()
        st.out = out
        try:
            SC.COLOR, SC.EMOJI, SC.BIG = True, True, True
            st.phase = "Reading"
            text, size = st._line(0)
            self.assertIn("\U0001F98D", text)
            # the gorilla takes 2 cells on screen: counted as 2, so the clear covers the whole line
            self.assertEqual(size, len("  \U0001F98D 0:00  Reading") + 1)
            st.drawn = size
            st.clear()
            self.assertIn("\x1b#5", out.getvalue())                             # both rows back to normal size
            SC.BIG = False
            out.seek(0), out.truncate()
            st.drawn = size
            st.clear()
            self.assertIn("\x1b[2K", out.getvalue())                            # the whole row is erased
        finally:
            SC.COLOR, SC.EMOJI, SC.BIG = saved
        # + or - typed at a question makes the letters bigger or smaller, then the same question comes back
        import builtins
        saved_in, saved_zoom, steps = builtins.input, SC.zoom, []
        answers = iter(["+", "++", "-", "3"])
        builtins.input, SC.zoom = (lambda p="": next(answers)), (lambda n: steps.append(n) or True)
        try:
            self.assertEqual(C.ask("? "), "3")
        finally:
            builtins.input, SC.zoom = saved_in, saved_zoom
        self.assertEqual(steps, [1, 2, -1])
        self.assertIn(C.zoom_keys(), ("Ctrl", "Cmd"))                         # the start says how to zoom
        self.assertIn("Ctrl", C.TX.t("zoom_hint", k="Ctrl", z="Ctrl 0"))

    def test_after_any_choice_the_next_step_menu_goes_back_to_that_choice(self):
        saved = (dict(C.LAST), C.AF.startup_entries, C.AF.load_off, C.ask)
        C.AF.startup_entries = lambda D, f: []
        C.AF.load_off = lambda d: []
        out = io.StringIO()
        try:
            C.LAST.clear()
            C.LAST.update(from7=True, since=time.time())
            C.ask = lambda prompt: "1"
            with contextlib.redirect_stdout(out):
                self.assertEqual(C.after_menu(None), "levels")             # first line: back to levels 1-5
            self.assertIn(C.TX.t("n_levels"), out.getvalue())
            C.LAST.update(from7=False, choice="3")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(C.after_menu(None), "again")              # every choice: back to its own list
            self.assertIn(C.TX.t("n_again", n="3", x=C.TX.t("m3")), out.getvalue())
            C.LAST["choice"] = ""
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(C.after_menu(None), "menu")               # no choice known: the main menu
        finally:
            C.LAST.clear()
            C.LAST.update(saved[0])
            C.AF.startup_entries, C.AF.load_off, C.ask = saved[1:]

    def test_cleaning_list_moves_only_the_marked_places(self):
        import types
        items = [dict(pid="kiro", path=os.path.join(self.tmp, "a"), bytes=7, role="C"),
                 dict(pid="kiro", path=os.path.join(self.tmp, "b"), bytes=5, role="C"),
                 dict(pid="cursor", path=os.path.join(self.tmp, "c"), bytes=3, role="C")]
        skipped = [("kiro", "protected folder (Documents/Desktop/Downloads/projects): " + os.path.join(self.tmp, "d"))]
        rows = C.place_rows(items, [], skipped)
        texts = [r["text"] for r in rows]
        for i in items:
            self.assertIn(i["path"], texts)                                     # every place, by its FULL path
        kept = [r for r in rows if r["text"].endswith("d")][0]
        self.assertTrue(kept["lock"])                                           # what stays is shown, with its reason
        moved = []
        saved = (C.checklist, C.ask, C.move_item)
        C.checklist = lambda rows, title: [k for k, r in enumerate(rows) if r["text"] == items[1]["path"]]
        C.ask = lambda prompt: "YES"
        C.move_item = lambda pid, path, b, left, log: (moved.append(path), b)[1]
        try:
            a = types.SimpleNamespace(preview=False, yes=False, no_script_copy=True)
            with contextlib.redirect_stdout(io.StringIO()):
                C.execute(a, self.tmp, 1, "t", items, skipped, [])
        finally:
            C.checklist, C.ask, C.move_item = saved
        self.assertEqual(moved, [items[1]["path"]])                            # only the one that was marked

    def test_choice_4_offers_traces_and_model_files_with_their_paths(self):
        home = self.tmp
        free = os.path.join(home, ".cache", "lm-studio", "models", "pub", "A-GGUF")
        kept = os.path.join(home, "Desktop", "qwen trial")
        for d in (free, kept):
            os.makedirs(d)
            open(os.path.join(d, "m.gguf"), "w").close()
        data = {"providers": [
            dict(id="opencode", kind="agent", status="LEFTOVER", found=[], registry=[], project_markers=[],
                 past_evidence=["MuiCache (program was run): ~/Downloads/OpenCode Installer.exe"]),
            dict(id="cursor", kind="ide", status="LEFTOVER", found=[], registry=[], past_evidence=[],
                 project_markers=["~/Documents/proj/.cursorignore"]),
            dict(id="qwen", kind="model", status="LEFTOVER", registry=[],
                 found=[dict(path=free, role="M", source="model-store", bytes=5),
                        dict(path=kept, role="M", source="sweep", bytes=3)])]}
        saved = (C.D.HOME, C.D.OSK, C.running_providers, C.lmstudio_loaded, C.lmstudio_last_loaded, C.ask,
                 C.PK.interactive)
        C.D.HOME, C.D.OSK = home, "w"
        C.running_providers = lambda: (set(), True)
        C.lmstudio_loaded = lambda running: None
        C.lmstudio_last_loaded = lambda: {}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rows = C.choice_rows(data, protected={os.path.join(home, "Desktop")})
            items = {r["text"].split("  ")[0]: r for r in rows if r["kind"] == "item"}
            oc = [r for r in rows if r.get("do", ("",))[:2] == ("record", "opencode")][0]
            self.assertEqual(oc["lock"], "")                                    # a Windows record: it can go
            self.assertIn(os.path.join(home, "Downloads", "OpenCode Installer.exe").replace("\\", "/"),
                          oc["detail"][0].replace("\\", "/"))                   # the real path, not %USERPROFILE%
            cu = [r for r in rows if r.get("do", ("",))[:2] == ("record", "cursor")][0]
            self.assertEqual(cu["lock"], C.TX.t("rm_lk_traces"))                # a file in your project: stays
            self.assertIn(".cursorignore", cu["detail"][0])
            models = {r["do"][2]: r for r in rows if r.get("do", ("",))[0] == "model"}
            self.assertEqual(models[free]["lock"], "")                          # an LM Studio model: it can go
            self.assertEqual(models[kept]["lock"], C.TX.t(C.reason_key("protected folder")))
            self.assertIn(free, models[free]["detail"])
            C.PK.interactive = lambda: False
            C.ask = lambda prompt: "1 2"
            with contextlib.redirect_stdout(io.StringIO()):
                tools, extra = C.pick_tools(data, home, protected={os.path.join(home, "Desktop")})
            self.assertEqual(tools, set())
            self.assertEqual([x[0] for x in extra], ["record", "model"])        # numbered on screen, chosen by number
            self.assertTrue(items)
        finally:
            (C.D.HOME, C.D.OSK, C.running_providers, C.lmstudio_loaded, C.lmstudio_last_loaded, C.ask,
             C.PK.interactive) = saved

    def test_no_english_sentence_is_written_straight_to_the_screen(self):
        src = open(os.path.join(HERE, "cleaner.py"), encoding="utf-8").read()
        bad = re.findall(r'(?:say|ask)\(\s*"\s*[A-Za-z][a-z]+ [a-z]+[^"]*"', src)
        self.assertEqual(bad, [])                       # every sentence goes through TX.t, in 7 languages

    def test_models_last_loaded_from_lm_studio_and_loaded_one_never_offered(self):
        home = self.tmp
        lm = os.path.join(home, ".cache", "lm-studio")
        for rel in ("models/pub/A-GGUF", "models/pub/B-GGUF", "hub/models/cat/b"):
            os.makedirs(os.path.join(lm, *rel.split("/")))
        for rel in ("models/pub/A-GGUF/a.gguf", "models/pub/B-GGUF/b.gguf"):
            open(os.path.join(lm, *rel.split("/")), "w").close()
        os.makedirs(os.path.join(lm, ".internal"))
        json.dump({"json": [["pub/A-GGUF/a.gguf", {"lastLoadedTimestamp": 1000000}],
                            ["cat/b", {"lastLoadedTimestamp": 2000000}]]},
                  open(os.path.join(lm, ".internal", "model-data.json"), "w"))
        json.dump({"dependencies": [{"sources": [{"user": "pub", "repo": "B-GGUF"}]}]},
                  open(os.path.join(lm, "hub", "models", "cat", "b", "manifest.json"), "w"))
        a_dir = os.path.join(lm, "models", "pub", "A-GGUF")
        b_dir = os.path.join(lm, "models", "pub", "B-GGUF")
        old_home, old_loaded, old_ask = C.D.HOME, C.lmstudio_loaded, C.ask
        C.D.HOME = home
        try:
            got = C.lmstudio_last_loaded()
            self.assertEqual(got[os.path.normcase(os.path.join(a_dir, "a.gguf"))], 1000.0)
            self.assertEqual(got[os.path.normcase(b_dir)], 2000.0)           # the catalog name, through its manifest
            C.lmstudio_loaded = lambda running: [os.path.normcase(os.path.join(b_dir, "b.gguf"))]
            C.ask = lambda prompt: "1,2"
            items = [dict(pid="qwen", path=a_dir, bytes=1), dict(pid="qwen", path=b_dir, bytes=1)]
            with contextlib.redirect_stdout(io.StringIO()):
                chosen = C.pick_models(items, {"lm-studio"})
            self.assertEqual([i["path"] for i in chosen], [a_dir])           # B is loaded now: never offered
        finally:
            C.D.HOME, C.lmstudio_loaded, C.ask = old_home, old_loaded, old_ask

    def test_pip_launchers_stay_and_browser_data_names_its_site(self):
        py = os.path.join(self.tmp, "Python312")
        scripts, lib = ("Scripts", "Lib") if os.name == "nt" else ("bin", "lib")      # where pip puts launchers here
        sc = os.path.join(py, scripts)
        di = os.path.join(py, lib, "site-packages", "huggingface_hub-1.0.dist-info")
        os.makedirs(sc)
        os.makedirs(di)
        open(os.path.join(sc, "hf.exe"), "w").close()
        open(os.path.join(sc, "loose.exe"), "w").close()
        with open(os.path.join(di, "RECORD"), "w") as fh:
            fh.write("../../%s/hf.exe,sha256=x,1\nhuggingface_hub/__init__.py,sha256=y,2\n" % scripts)
        C._PIP.clear()
        self.assertEqual(C.pip_owner(os.path.join(sc, "hf.exe")), "huggingface_hub")
        self.assertIsNone(C.pip_owner(os.path.join(sc, "loose.exe")))
        self.assertEqual(C._site(os.path.join(self.tmp, "IndexedDB", "https_build.nvidia.com_0.indexeddb.leveldb")),
                         "build.nvidia.com")
        self.assertEqual(C._site(os.path.join(self.tmp, "models", "Qwen4")), "")

    def test_pip_owner_reads_the_linux_shaped_environment(self):
        env = os.path.join(self.tmp, "venv-linux")
        sc = os.path.join(env, "bin")
        di = os.path.join(env, "lib", "python3.12", "site-packages", "huggingface_hub-1.0.dist-info")
        os.makedirs(sc)
        os.makedirs(di)
        open(os.path.join(sc, "hf"), "w").close()
        with open(os.path.join(di, "RECORD"), "w") as fh:
            fh.write("../../../bin/hf,sha256=x,1\n")
        C._PIP.clear()
        self.assertEqual(C.pip_owner(os.path.join(sc, "hf")), "huggingface_hub")

    @unittest.skipUnless(os.name == "nt", "a Microsoft Store package is removed by Windows' own command")
    def test_store_app_left_in_windowsapps_gets_windows_own_removal_as_admin(self):
        p = dict(id="ms-copilot", registry=[], found=[
            {"path": r"C:\Program Files\WindowsApps\Microsoft.Copilot_0.4.2.0_neutral__8wekyb3d8bbwe", "role": "B"}])
        old_osk, old_admin = C.D.OSK, C.D.is_admin
        C.D.OSK = "w"
        try:
            C.D.is_admin = lambda: True
            acts = C.RM.uninstall_actions(C.D, p, {})
            self.assertEqual(len(acts), 1)
            self.assertIn("-AllUsers -Name 'Microsoft.Copilot'", acts[0]["cmd"][-1])
            self.assertIn("Remove-AppxProvisionedPackage", acts[0]["cmd"][-1])
            C.D.is_admin = lambda: False
            self.assertEqual(C.RM.uninstall_actions(C.D, p, {}), [])      # the screen says: start as administrator
        finally:
            C.D.OSK, C.D.is_admin = old_osk, old_admin

    def test_ai_extensions_are_found_by_their_own_words_and_checks_compare(self):
        import tempfile, types
        FX = C.FX
        with tempfile.TemporaryDirectory() as h:
            prof = os.path.join(h, ".config", "google-chrome", "Default")
            for ext, man in (("aaa", {"name": "__MSG_n__", "description": "Chat with an AI on any page",
                                      "default_locale": "en", "version": "2.1", "host_permissions": ["<all_urls>"]}),
                             ("bbb", {"name": "Maintain Tabs", "description": "keeps tabs tidy", "version": "1"})):
                d = os.path.join(prof, "Extensions", ext, "1.0_0")
                os.makedirs(os.path.join(d, "_locales", "en"))
                with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as fh:
                    json.dump(man, fh)
                with open(os.path.join(d, "_locales", "en", "messages.json"), "w", encoding="utf-8") as fh:
                    json.dump({"n": {"message": "PageHelper"}}, fh)
            with open(os.path.join(prof, "Preferences"), "w", encoding="utf-8") as fh:
                json.dump({"extensions": {"settings": {"aaa": {"state": 0}}}}, fh)
            ff = os.path.join(h, ".mozilla", "firefox", "x.default")
            os.makedirs(ff)
            with open(os.path.join(ff, "extensions.json"), "w", encoding="utf-8") as fh:
                json.dump({"addons": [{"id": "g@x", "type": "extension", "location": "app-profile", "active": True,
                                       "version": "3", "defaultLocale": {"name": "Grammarly"}, "path": ff},
                                      {"id": "s@x", "type": "extension", "location": "app-system-defaults",
                                       "active": True, "defaultLocale": {"name": "Built-in AI thing"}}]}, fh)
            fake = types.SimpleNamespace(OSK="l", HOME=h, TOK={}, safe_scandir=C.D.safe_scandir, is_admin=lambda: False)
            rows = []
            FX.extension_rows(fake, rows)
            names = {r["kw"]["name"]: r for r in rows}
            self.assertEqual(sorted(names), ["Grammarly", "PageHelper"])     # "Maintain" is not "ai"; built-ins stay out
            self.assertEqual(names["PageHelper"]["tone"], "off")              # switched off in the profile's settings
            self.assertIn(("fx_x_all", {}), names["PageHelper"]["notes"])     # it can read every page
            self.assertEqual(names["Grammarly"]["kw"]["u"], "about:addons")   # where the browser removes it
            # the next check says what is new, what changed and what is gone
            out = os.path.join(h, "out")
            os.makedirs(out)
            first = FX.snapshot(rows, lambda r: r["kw"]["name"], lambda r: r["status"])
            with open(os.path.join(out, "AI-CHECK-20260101-120000.json"), "w", encoding="utf-8") as fh:
                json.dump(first, fh)
            when, prev = FX.last_snapshot(out)
            self.assertEqual(when, "2026-01-01 12:00")
            later = [dict(names["PageHelper"], status="fx_s_ext_on", tone="active"),
                     FX.row("fx_a_ext", "fx_x_ext", "fx_s_ext_on", "/new", 0, name="New AI")]
            new, changed, gone = FX.compare(prev, later)
            self.assertEqual((new, list(changed), [g["text"] for g in gone]), ({1}, [0], ["Grammarly"]))
            self.assertEqual(changed[0], "fx_s_ext_off")                      # what it was before

    def test_ai_check_names_hidden_browser_models_and_model_files_by_type(self):
        import tempfile, types
        FX = C.FX
        self.assertEqual(FX.firefox_db_name("3870112724rsegmnoittet-es.sqlite"), "remote-settings")
        with tempfile.TemporaryDirectory() as h:
            ud = os.path.join(h, ".config", "google-chrome")
            for d in ("OptGuideOnDeviceModel", os.path.join("Default", "AutofillAiModelCache"), "Well Known Domains"):
                os.makedirs(os.path.join(ud, d))
            with open(os.path.join(ud, "OptGuideOnDeviceModel", "weights.bin"), "wb") as fh:
                fh.write(b"0" * 10)
            hidden = os.path.join(h, ".config", "SomeVendorApp", "res", "face.tflite")
            os.makedirs(os.path.dirname(hidden))
            with open(hidden, "wb") as fh:
                fh.write(b"0" * (FX.MODEL_MIN + 1))
            with open(os.path.join(ud, "OptGuideOnDeviceModel", "inside.onnx"), "wb") as fh:
                fh.write(b"0" * (FX.MODEL_MIN + 1))        # already listed above: never counted twice
            fake = types.SimpleNamespace(OSK="l", HOME=h, TOK={}, safe_scandir=C.D.safe_scandir, is_admin=lambda: False)
            rows = FX.audit(fake)
            labels = [r["label"] for r in rows]
            self.assertIn("fx_b_nano", labels)                       # Gemini Nano, named for what it is
            self.assertIn("fx_b_autofill", labels)
            self.assertNotIn("Well Known Domains", " ".join(r["path"] for r in rows))   # not AI: not listed
            found = [r for r in rows if r["label"] in ("fx_m_found", "fx_m_found1")]
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["kw"]["app"], "SomeVendorApp")
            self.assertEqual([p for _b, p in found[0]["files"]], [hidden])
            nano = [r for r in rows if r["label"] == "fx_b_nano"][0]
            self.assertEqual(nano["tone"], "active")
            for r in rows:                                            # every row says what, status, where, in 7 languages
                for lang in ("en", "ro", "es", "it", "fr", "de", "pt"):
                    C.TX.use(lang)
                    kw = dict(r["kw"], kinds=" + ".join(C.TX.t(x) for x in r.get("kinds", [])))
                    self.assertTrue(C.TX.t(r["label"], **kw) and C.TX.t(r["status"], **kw) and C.TX.t(r["how"]))
            C.TX.use("en")

    def test_ai_removal_moves_only_what_was_picked_after_yes(self):
        import tempfile
        FX = C.FX
        self.assertEqual(FX.parse_pick("1 3, 5-6 x 99", 6), [1, 3, 5, 6])
        with tempfile.TemporaryDirectory() as h:
            nano = os.path.join(h, "OptGuideOnDeviceModel")
            prog = os.path.join(h, "Vendor")
            os.makedirs(nano)
            os.makedirs(prog)
            keep = os.path.join(prog, "app.exe")
            model = os.path.join(prog, "face.tflite")
            for f in (keep, model, os.path.join(nano, "w.bin")):
                open(f, "w").close()
            rows = [FX.row("fx_a_browser", "fx_b_nano", "fx_s_gen", nano, 5, "fx_h_browser", "active", b_="Brave"),
                    dict(FX.row("fx_a_models", "fx_m_found1", "fx_s_kinds", prog, 7, "fx_h_model", "active", k=1, app="Vendor"),
                         files=[(7, model)], kinds=["fx_e_tflite"]),
                    FX.row("fx_a_reg", "fx_r_button", "fx_v_off", "HKCU-x")]
            pick = FX.removable(rows)
            self.assertEqual(len(pick), 2)                       # a registry value is never offered
            self.assertEqual(FX.targets(pick[1]), [(model, 7)])  # only the model file, never the program folder
            moved = []
            answers = iter(["2", "NO"])
            old = (C.ask, C.to_trash, C.running_browser_roots, C.finish)
            C.ask, C.running_browser_roots = (lambda _q: next(answers)), (lambda: [])
            C.to_trash = lambda p: moved.append(p) or "bin"
            C.finish = lambda *_a: 0
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    C.remove_ai(h, pick)                         # NO: nothing moves
                    self.assertEqual(moved, [])
                    answers = iter(["2", "YES"])
                    C.remove_ai(h, pick)
            finally:
                C.ask, C.to_trash, C.running_browser_roots, C.finish = old
            self.assertEqual(moved, [model])
            self.assertTrue(os.path.exists(keep))

    def test_separate_browser_profile_says_who_named_it_and_what_it_holds(self):
        import tempfile, types, sqlite3, json
        FX = C.FX
        with tempfile.TemporaryDirectory() as h:
            local = os.path.join(h, "Local")
            prof = os.path.join(local, "ShopBot", "Default")
            ext = os.path.join(prof, "Extensions", "abc", "1.0_0")
            os.makedirs(ext)
            with open(os.path.join(ext, "manifest.json"), "w") as fh:
                json.dump({"name": "Helper"}, fh)
            for f, body in (("Last Browser", "chrome.exe".encode("utf-16-le")), ("Local State", json.dumps(
                    {"profile": {"info_cache": {"Default": {"user_name": "someone@example.com"}}}}).encode())):
                with open(os.path.join(local, "ShopBot", f), "wb") as fh:
                    fh.write(body)
            db = sqlite3.connect(os.path.join(prof, "History"))
            db.executescript("create table urls(id integer, url text); create table visits(url integer, visit_time integer);"
                             "insert into urls values (1, 'https://accounts.google.com/x'), (2, 'https://shop.test/cart?token=SECRET');"
                             "insert into visits values (1, 1), (2, 2);")
            db.commit()
            db.close()
            skill = os.path.join(h, ".claude", "skills", "shop", "SKILL.md")
            os.makedirs(os.path.dirname(skill))
            with open(skill, "w") as fh:
                fh.write("intro\nstart chrome --user-data-dir=%LOCALAPPDATA%/ShopBot\n")
            fake = types.SimpleNamespace(OSK="w", HOME=h, TOK={"LOCAL": local, "APPDATA": os.path.join(h, "Roaming")},
                                         safe_scandir=C.D.safe_scandir, is_admin=lambda: False)
            rows = []
            FX.stray_profiles(fake, rows)
            self.assertEqual(len(rows), 1)
            notes = dict((k, v) for k, v in rows[0]["notes"])
            self.assertEqual(notes["fx_o_named"], dict(f=skill, n=2))
            self.assertEqual(notes["fx_o_pages"]["x"], "shop.test/cart")      # no sign-in pages, no ?token=
            self.assertEqual(notes["fx_o_ext"]["x"], "Helper")
            self.assertIn("fx_o_signed", notes)
            self.assertNotIn("someone@example.com", repr(rows))              # the account address is never shown

    def test_switched_off_startup_entries_are_remembered(self):
        e = dict(pid="lm-studio", kind="run", name="x", where="w", command="c", how=["HKCU", "Run", "x"])
        C.AF.remember_off(self.tmp, [e])
        C.AF.remember_off(self.tmp, [e])                                 # once, however often
        self.assertEqual(len(C.AF.load_off(self.tmp)), 1)
        C.AF.forget_off(self.tmp, [e])
        self.assertEqual(C.AF.load_off(self.tmp), [])


class HeldScratch(unittest.TestCase):
    """Clean slate: AI scratch held back only by 'touched lately' or 'session not archived' is offered, on purpose."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="aicleaner-held-")
        RC.INUSE.clear()

    def tearDown(self):
        RC.INUSE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_held_scratch_is_offered_free_red_and_never_marked_by_a(self):
        old = os.path.join(self.tmp, "Temp", "claude", "x", "scratchpad")
        touch(os.path.join(old, "run.py"), b"y" * 3000)
        os.utime(old, (OLD, OLD))
        open_s = os.path.join(self.tmp, "Temp", "claude", "y", "scratchpad")
        touch(os.path.join(open_s, "cmd.txt"), b"z" * 500)
        os.utime(open_s, (OLD, OLD))
        fresh = os.path.join(self.tmp, "Temp", "claude", "z", "scratchpad")
        touch(os.path.join(fresh, "now.py"), age=None)                  # changed just now: really in use
        RC.note_inuse("claude-code", old, old, 3000)
        RC.note_inuse("claude-code", fresh, fresh, 1)
        skipped = [("claude-code", C.HELD_WHY[1] + ": " + open_s)]
        rows = C.place_rows([], [], skipped)
        offered = {r["text"]: r for r in rows if r.get("do") and r["do"][0] == "item"}
        self.assertIn(old, offered)
        self.assertIn(open_s, offered)
        self.assertNotIn(fresh, offered)                                # < 15 min: stays locked
        for p in (old, open_s):
            self.assertEqual(offered[p]["lock"], "")
            self.assertEqual(offered[p]["risk"], "lose")
            self.assertEqual(offered[p]["tag"], C.TX.t("k_tag_p"))
        self.assertEqual(offered[open_s]["size"], 500)                   # measured, never a guessed 0
        self.assertEqual(sum(1 for r in rows if r["text"] == old), 1)    # not shown again as "in use"
        self.assertTrue(any(r["text"] == fresh and r.get("lock") for r in rows))
        pick = C.PK.Pick(rows)
        for p in (old, open_s):
            self.assertNotIn(rows.index(offered[p]), pick.safe)          # A never marks them

    def test_scratch_lying_in_temp_with_an_agents_folder_goes_whole(self):
        saved = D.TOK.get("TEMP")
        D.TOK["TEMP"] = self.tmp
        try:
            home = os.path.join(self.tmp, "fieldkit-test-claude-abc")
            os.makedirs(os.path.join(home, "agents"))
            f = {"path": home, "portable": home, "role": "P", "source": "sweep", "children": ["agents/"]}
            self.assertEqual([x["path"] for x in C._split_roots([f], set("PXL"))], [home])
        finally:
            D.TOK["TEMP"] = saved


class Capture(unittest.TestCase):
    """Choice 9, before a capture: a visible archive folder (never the bin), a manifest and a put-back."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="aicleaner-cap-")
        self.src = os.path.join(self.tmp, "home", ".codex")
        self.a = touch(os.path.join(self.src, "sessions", "old.jsonl"), b"a" * 100)
        self.b = touch(os.path.join(self.src, "log", "x.log"), b"b" * 50)
        self.items = [dict(pid="codex", path=os.path.join(self.src, "sessions"), bytes=100),
                      dict(pid="codex", path=self.b, bytes=50)]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_move_keeps_the_path_writes_the_manifest_and_puts_everything_back(self):
        saved = C.to_trash
        C.to_trash = lambda p: self.fail("the bin is never used here")
        try:
            root = C.CAP.new_root(os.path.join(self.tmp, "Desktop"), now=OLD)
            moved, count, left = C.CAP.move_all(self.items, root)
        finally:
            C.to_trash = saved
        self.assertEqual((moved, count, left), (150, 2, []))
        self.assertIn("AI history before capture", root)
        self.assertFalse(os.path.exists(self.a))
        dst = C.CAP.target_for(root, self.a)
        self.assertTrue(os.path.isfile(dst))                            # same folders, under files/
        self.assertIn(os.path.join("home", ".codex", "sessions", "old.jsonl"), dst)
        rows = C.CAP.read_manifest(root)
        self.assertEqual({r["source"] for r in rows}, {self.items[0]["path"], self.b})
        self.assertEqual(sum(int(r["bytes"]) for r in rows), 150)
        touch(self.b, b"new")                                           # something new at the old place
        back, size, stayed, _log = C.CAP.put_back(root)
        self.assertEqual((back, size, len(stayed)), (1, 100, 1))
        self.assertTrue(os.path.isfile(self.a))                         # back where it was
        with open(self.b, "rb") as fh:
            self.assertEqual(fh.read(), b"new")                         # the new file is never overwritten
        self.assertTrue(os.path.isfile(C.CAP.target_for(root, self.b)))  # the old one waits in the archive

    def test_the_put_back_script_works_on_its_own(self):
        root = C.CAP.new_root(os.path.join(self.tmp, "Desktop"))
        C.CAP.move_all(self.items, root)
        script = C.CAP.write_put_back(root, {"script": "PUT EVERYTHING BACK", "done": "back {n} {s} {f}",
                                             "none": "none {f}"})
        self.assertTrue(os.path.isfile(script))
        r = subprocess.run([sys.executable, os.path.join(root, "put_back.py"), root], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(self.a) and os.path.isfile(self.b))
        marks = C.CAP.write_marker([root, os.path.join(self.tmp, "map")], time.time(), 2, "150 B", root)
        for m in marks:
            with open(m, encoding="utf-8") as fh:
                self.assertIn("CAPTURE START", fh.read())

    def test_fresh_places_stay_and_fieldkit_raw_moves_distilled_stays(self):
        store = os.path.join(self.tmp, "state")
        old = touch(os.path.join(store, "agent-runs", "r1.json"))
        new = touch(os.path.join(store, "agent-runs", "r2.json"), age=None)        # changed just now
        log = touch(os.path.join(store, "build23.log"))
        keep = touch(os.path.join(store, "coordination", "PLAN.md"))
        odd = touch(os.path.join(store, "mystery", "x.bin"))
        items, kept = C.CAP.fieldkit_plan([(store, False)])
        self.assertEqual({i["path"] for i in items}, {old, log})       # old raw events only, piece by piece
        why = {k[1].rpartition(": ")[2]: k[1] for k in kept}
        self.assertTrue(why[new].startswith("changed recently"))        # 15-minute lock
        self.assertEqual(C.reason_key(why[os.path.dirname(keep)]), "r_distilled")
        self.assertEqual(C.reason_key(why[os.path.dirname(odd)]), "r_byhand")
        items, kept = C.CAP.fieldkit_plan([(store, True)], ignored=lambda p: False)
        self.assertEqual(items, [])                                     # inside git and not ignored: never touched
        self.assertTrue(C.CAP.is_fresh(new))
        self.assertFalse(C.CAP.is_fresh(keep))

    def test_open_claude_sessions_are_counted_per_app_and_offered_only_on_purpose(self):
        app = os.path.join(self.tmp, "Claude")
        rec = os.path.join(app, "claude-code-sessions", "a")
        os.makedirs(rec)
        for n, arch in (("local_1", False), ("local_2", True), ("local_3", None)):
            with open(os.path.join(rec, n + ".json"), "w", encoding="utf-8") as fh:
                fh.write("{bad" if arch is None else json.dumps({"isArchived": arch}))
        self.assertEqual(C.CAP.open_sessions_by_app([app, os.path.join(self.tmp, "none")]), {app: 2})
        held = [dict(pid="claude-code", path=self.a, role="S", bytes=100)]
        rows = C.capture_rows(self.items, held, [("claude-code", C.LIVE_WHY + ": " + self.b)])
        row = [r for r in rows if r.get("do") and r["do"][1] is held[0]][0]
        self.assertEqual((row["lock"], row["risk"]), ("", "lose"))
        pick = C.PK.Pick(rows)
        self.assertNotIn(rows.index(row), pick.safe)                    # A never marks them
        self.assertTrue([r for r in rows if r["text"] == self.b and r.get("lock")])   # Zero: listed, locked
        self.assertEqual(C.reason_key(C.LIVE_WHY), "r_live")
        self.assertTrue(C.CAP.keep_hit(r"C:\x\projects\p\1a57e34b-0000.jsonl", {"1a57e34b"}))
        self.assertFalse(C.CAP.keep_hit(r"C:\x\projects\p\2b000000.jsonl", {"1a57e34b"}))
        self.assertEqual(C.DO["capture"], 12)


class CaptureHome(Sandbox):
    """The keep rules of choice 9 on a whole fake home."""
    test_takes_old_chats_and_scratch_keeps_the_rest = test_git_inside_scratch_is_never_taken = None
    test_running_tool_is_listed_not_skipped = None                      # run once, in Sandbox

    def test_capture_takes_old_chats_keeps_settings_live_and_fresh(self):
        zero = touch(os.path.join(D.TOK["HOME"], ".claude", "projects", "proj",
                                  "44444444-4444-4444-4444-444444444444.jsonl"))
        RC.BUSY_AGE = C.CAP.FRESH
        try:
            a = C.argparse.Namespace(older_than=None, cache_only=True, keep_scratch=True, include_state=False,
                                     include_memory=False, keep_session=None)
            items, held, kept = C.plan_capture({"providers": []}, a, {"claude-code"}, [], set(), (),
                                               keep_ids={"44444444"})
        finally:
            RC.BUSY_AGE = 86400
        picked = {os.path.normcase(i["path"]) for i in items}
        self.p["zero"] = zero
        for key in ("old_chat", "todo", "plan"):
            self.assertTrue(self.taken(picked, key), key)
        for key in ("open_chat", "new_chat", "memory", "settings", "login", "skill", "git_scratch", "zero"):
            self.assertFalse(self.taken(picked, key), key)
        self.assertIn(os.path.normcase(self.p["open_chat"]), {os.path.normcase(h["path"]) for h in held})
        self.assertTrue(any(C.reason_key(k[1]) == "r_live" for k in kept))

    def test_skills_rules_and_memory_never_move_whatever_their_name(self):
        c = os.path.join(D.TOK["HOME"], ".claude")
        skill = touch(os.path.join(c, "skills", "fieldkit-scratch", "SKILL.md"))       # "scratch" in a skill's name
        inner = touch(os.path.join(c, "plans", "pack", "rules", "r.md"))                # rules inside a scratch place
        self.assertTrue(C.keep_inside(os.path.dirname(skill)))
        self.assertTrue(C.keep_inside(os.path.join(c, "plans")))
        self.assertTrue(C.keep_inside(os.path.join(c, "x", "CLAUDE.md")))
        self.assertIsNone(C.keep_inside(os.path.join(c, "todos")))
        test_home = os.path.join(D.TOK["TEMP"], "fieldkit-test-claude-1")
        touch(os.path.join(test_home, "agents", "a.md"))
        self.assertIsNone(C.keep_inside(test_home))                                     # a copy in TEMP goes whole
        a = C.argparse.Namespace(older_than=None, cache_only=False, keep_scratch=False, include_state=False,
                                 include_memory=False, keep_session=None)
        items, kept = C.plan_slate({"providers": []}, a, {"claude-code"}, [], set(), ())
        picked = {os.path.normcase(i["path"]) for i in items}
        self.p.update(skill=skill, inner=inner)
        self.assertFalse(self.taken(picked, "skill"))
        self.assertFalse(self.taken(picked, "inner"))
        self.assertTrue(self.taken(picked, "todo"))


@unittest.skipUnless(os.environ.get("AI_CLEANER_REAL_MOVE") == "1", "set AI_CLEANER_REAL_MOVE=1 to test the real bin")
class RealMove(unittest.TestCase):
    def test_a_file_goes_to_the_bin_not_deleted(self):
        d = tempfile.mkdtemp(prefix="aicleaner-move-")
        f = touch(os.path.join(d, "aicleaner-test-file.txt"), b"test")
        where = C.to_trash(f)
        self.assertFalse(os.path.exists(f))
        self.assertTrue(where)
        shutil.rmtree(d, ignore_errors=True)


class Door(unittest.TestCase):
    """`fieldkit aiclean`: the verbs hand the right words to the cleaner, and a preview moves nothing."""

    def run_cli(self, argv):
        from fieldkit.aiclean import cli
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_each_verb_hands_the_cleaner_its_own_words(self):
        from fieldkit.aiclean import cli
        seen = {}
        saved = C.main
        C.main = lambda argv=None: seen.setdefault("argv", list(argv)) and 0
        try:
            for verb, words in cli.VERBS.items():
                seen.clear()
                self.assertEqual(self.run_cli([verb, "--preview", "--only", "cursor"])[0], 0)
                self.assertEqual(seen["argv"], words + ["--preview", "--only", "cursor"])
        finally:
            C.main = saved
        self.assertEqual(set(cli.VERBS), {"menu", "slate", "tidy", "leftovers", "uninstall"})
        self.assertEqual(cli.VERBS["slate"], ["--do", "slate"])

    def test_map_preview_lists_the_catalog_and_scans_nothing(self):
        rc, out, _err = self.run_cli(["map", "--preview"])
        lines = [x for x in out.splitlines() if x.strip()]
        self.assertEqual(rc, 0)
        self.assertGreaterEqual(len(lines), 83)
        self.assertTrue(any(x.startswith("cursor ") for x in lines))

    def test_a_wrong_verb_exits_2_and_says_what_it_can_take(self):
        rc, _out, err = self.run_cli(["nope"])
        self.assertEqual(rc, 2)
        self.assertIn("slate", err)
        self.assertEqual(self.run_cli(["--help"])[0], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class CompareTwoPreviewsTest(unittest.TestCase):
    def _preview(self, d, name, tools):
        p = os.path.join(d, name)
        lines = ["CLEAN PREVIEW - x", "n places", ""]
        for tool, places in tools.items():
            lines.append("=== %s  1 KB" % tool)
            lines += ["  [cache] %10s  %s" % (sz, pl) for pl, sz in places.items()]
            lines.append("")
        with open(p, "w", encoding="utf-8-sig") as fh:
            fh.write("\n".join(lines))
        return p

    def test_same_and_different_tools(self):
        from fieldkit.aiclean import compare as CM
        with tempfile.TemporaryDirectory() as d:
            a = self._preview(d, "a.txt", {"cursor": {"/x/a": "1 KB"}, "zed": {"/z/1": "2 KB", "/z/2": "3 KB"}})
            b = self._preview(d, "b.txt", {"cursor": {"/x/a": "1 KB"}, "zed": {"/z/1": "9 KB", "/z/3": "3 KB"}})
            diffs, tools = CM.compare(a, b)
            self.assertEqual(tools, ["cursor", "zed"])
            self.assertEqual(list(diffs), ["zed"])
            self.assertEqual(diffs["zed"], (["/z/2"], ["/z/3"], ["/z/1"]))
            self.assertEqual(CM.compare(a, b, ["cursor"])[0], {})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(CM.main([a, b]), 3)
                self.assertEqual(CM.main([a, a]), 0)
                self.assertEqual(CM.main([a]), 2)
