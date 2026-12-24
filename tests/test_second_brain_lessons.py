"""G9.15: the scripts and lessons of SECOND.BRAIN as tools - each check proves it can fail, not only pass."""
import hashlib
import json
import re

import pytest

from fieldkit.build import kernel_lessons as kl
from fieldkit.build import triage
from fieldkit.core import dupfuncs
from fieldkit.firefox import ftl_repair as ftl
from fieldkit.firefox import lesson_preflight as lp
from fieldkit.firefox import manifest_verify as mv
from fieldkit.network import webrtc_diag as wd


# -- ftl-repair -----------------------------------------------------------------------------------------------------
def test_dedup_collapses_doubles_and_triples():
    new, n = ftl.dedup_text("a = Gorilla Gorilla Gorilla Unleashed Unleashed\n")
    assert new == "a = Gorilla Unleashed\n" and n >= 3
    assert ftl.dedup_text("a = Gorilla Unleashed\n")[1] == 0


def test_variant_keys_lose_the_brand_and_text_is_untouched():
    src = "m = { PLATFORM() ->\n    [Gorilla windows] Open Gorilla Gorilla\n   *[other Gorilla] Close\n}\n"
    new, n = ftl.fix_variant_keys_text(src)
    assert n == 2 and "[windows]" in new and "[other]" in new and "Open Gorilla Gorilla" in new
    assert ftl.poison_in(src) == 2 and ftl.poison_in(new) == 0


def test_graft_appends_missing_message_and_term_once():
    vault = "-brand = Fx\nhello = Hi { -brand }\nbye = Bye\n"
    tree = "hello = Hi\n"
    new, ids = ftl.graft_text(tree, vault)
    assert ids == ["-brand", "bye"] and "GORILLA REPAIR" in new and "bye = Bye" in new
    assert ftl.graft_text(new, vault)[1] == []          # a second run adds nothing


def _tree(tmp_path, text):
    f = tmp_path / "browser/locales/en-US/browser/x.ftl"
    f.parent.mkdir(parents=True)
    f.write_bytes(text.encode())
    return f


def test_run_is_a_dry_run_until_apply(tmp_path):
    f = _tree(tmp_path, "a = Gorilla Gorilla\r\n")
    r = ftl.run("dedup-brand", tmp_path)
    assert r["findings"] == 1 and f.read_bytes() == b"a = Gorilla Gorilla\r\n"
    ftl.run("dedup-brand", tmp_path, apply=True)
    assert f.read_bytes() == b"a = Gorilla\r\n"         # line endings kept


def test_gate_fails_on_poisoned_key_and_passes_when_clean(tmp_path):
    f = _tree(tmp_path, "m = { PLATFORM() ->\n    [Gorilla linux] x\n   *[other] y\n}\n")
    assert ftl.main(["gate", str(tmp_path)]) == 3
    ftl.run("variant-keys", tmp_path, apply=True)
    assert ftl.main(["gate", str(tmp_path)]) == 0 and f.exists()


def test_graft_needs_a_vault(tmp_path):
    _tree(tmp_path, "a = b\n")
    assert ftl.main(["graft", str(tmp_path)]) == 2


# -- manifest verify ------------------------------------------------------------------------------------------------
def test_manifest_verify_finds_missing_and_changed(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "a.txt").write_text("one")
    (tree / "b.txt").write_text("two")
    snap = tmp_path / "snap" / "2026-01-01_snapshot"
    snap.mkdir(parents=True)
    sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
    (snap / "MANIFEST.txt").write_text(
        f"{sha('one')}  a.txt  [x]\n{sha('CHANGED')}  b.txt\n{sha('gone')}  c.txt\nnot a line\n")
    r = mv.verify(tmp_path / "snap", tree)
    assert r["checked"] == 2 and r["differs"] == ["b.txt (2026-01-01_snapshot)"] and r["missing"] == ["c.txt"]
    assert mv.main([str(tmp_path / "snap"), str(tree)]) == 3
    (snap / "MANIFEST.txt").write_text(f"{sha('one')}  a.txt\n")
    assert mv.main([str(tmp_path / "snap"), str(tree)]) == 0


def test_manifest_cannot_point_outside_the_tree(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tmp_path / "secret.txt").write_text("s")
    m = tmp_path / "MANIFEST.txt"
    m.write_text(hashlib.sha256(b"s").hexdigest() + "  ../secret.txt\n")
    assert mv.verify(m, tree)["missing"] == ["../secret.txt (outside the tree)"]


# -- kernel lessons -------------------------------------------------------------------------------------------------
GOOD = 'make KDEB_PKGVERSION="1" bindeb-pkg\nclean_name="${base/_1_amd64/_amd64}"\n'


def test_deb_names_double_version_fails_and_sound_script_passes():
    assert kl.check_deb_names(GOOD, "7.1.2") == []
    bad = kl.check_deb_names('make KDEB_PKGVERSION="7.1.2" bindeb-pkg\n', "7.1.2")
    assert any("equals the kernel version" in p for p in bad) and any("strips" in p for p in bad)
    assert any("not set" in p for p in kl.check_deb_names("make bindeb-pkg\n", "7.1.2"))
    assert kl.check_deb_names("make olddefconfig\n", "7.1.2") == []     # no bindeb-pkg, nothing to check


def test_clean_deb_name():
    assert kl.clean_deb_name("linux-image-7.1.2-x_7.1.2_amd64.deb", "7.1.2") == "linux-image-7.1.2-x_amd64.deb"
    assert kl.clean_deb_name("linux-headers-7.1.2_1_amd64.deb") == "linux-headers-7.1.2_amd64.deb"


def test_registry_lists_the_patched_file_it_does_not_name(tmp_path):
    d = tmp_path / "patched"
    d.mkdir()
    (d / "reg.c").write_text("x")
    (d / "alc269.c").write_text("x")
    assert kl.check_registry(d, "net/wireless/reg.c\n") == ["alc269.c"]
    assert kl.check_registry(d, "net/wireless/reg.c\nsound/alc269.c\n") == []


def test_vault_reads_pass_and_writes_fail():
    v = "/srv/Kernel.Vault"
    assert kl.check_vault(f"cp {v}/a.c ./work/\ncat {v}/b", v) == []
    hits = kl.check_vault(f"rm -rf {v}/a\necho x > {v}/f\ncp ./w {v}/\nsed -i s/a/b/ {v}/c", v)
    assert len(hits) == 4


def test_kernel_preflight_exit_codes(tmp_path):
    s = tmp_path / "b.sh"
    s.write_text('make KDEB_PKGVERSION="7.1.2" bindeb-pkg\n')
    assert kl.main(["--script", str(s), "--version", "7.1.2"]) == 3
    s.write_text(GOOD)
    assert kl.main(["--script", str(s), "--version", "7.1.2"]) == 0
    assert kl.main([]) == 2


# -- triage signatures from the lessons -----------------------------------------------------------------------------
def _ids(text, which):
    return {m["id"] for m in triage.triage_text(text, which)["matches"]}


def test_kernel_lesson_signatures_fire():
    race = "fixdep: error opening file: drivers/gpu/drm/.drm_displayid.o.d: No such file or directory\n"
    assert "fixdep-race" in _ids(race, "debian-kernel")
    dbl = "error: dpkg: linux-image-7.1.2-unleashed_7.1.2_amd64.deb is bad\n"
    assert "deb-double-version" in _ids(dbl, "debian-kernel")
    assert "deb-double-version" not in _ids("error: linux-image-7.1.2-unleashed_1_amd64.deb is bad\n", "debian-kernel")


FIREFOX_LOGS = {
    "xpcom-load-symlink": "error: Couldn't load XPCOM.",
    "lld-strip-emit-relocs": "ld.lld-21: error: --strip-all and --emit-relocs may not be used together",
    "rust-style-pref-macro": 'error: no rules expected "layout.css.alpha-color-function.enabled" in static_prefs::pref!()',
    "js-prefs-missing-member": "CompileOptions.h:133:40: error: no member named 'experimental_source_phase_imports' in 'JS::Prefs'",
    "clang21-incomplete-type-trait": "error: 'mIsSome' is a protected member of 'mozilla::detail::MaybeStorage<X, false>'",
    "binding-alias-conflict": "error: definition of type 'OwningArrayBufferViewOrArrayBuffer' conflicts with type alias of the same name",
    "out-of-line-return-type": "error: return type of out-of-line definition of 'Http3Session::RequestHead' differs from that in the declaration",
    "setting-group-duplicate": 'JavaScript error: SettingGroupManager.mjs, line 27: Error: Setting group "browserLayout" already registered',
}


@pytest.mark.parametrize("sig_id", sorted(FIREFOX_LOGS))
def test_firefox_lesson_signatures_fire(sig_id):
    assert sig_id in _ids(FIREFOX_LOGS[sig_id] + "\n", "firefox-linux")


def test_firefox_signatures_do_not_fire_on_a_clean_log():
    assert _ids("0:12.5 Compiling style v0.0.1\n0:13.1 Your build was successful!\n", "firefox-linux") == set()


# -- firefox preflight ----------------------------------------------------------------------------------------------
def _w(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def test_tree_preflight_catches_each_lesson_and_passes_a_clean_tree(tmp_path):
    spl = "- name: widget.transparent-windows\n  type: bool\n  value: %s\n"
    _w(tmp_path, "modules/libpref/init/StaticPrefList.yaml", spl % "true")
    _w(tmp_path, "dom/bindings/BufferSourceBindingFwd.h", "using OwningArrayBufferViewOrArrayBuffer = X;\n")
    _w(tmp_path, "browser/branding/g/content/about-logo.svg", "<svg/>")
    _w(tmp_path, "browser/components/preferences/config/a.mjs", 'SettingGroupManager.registerGroup("browserLayout", {});')
    _w(tmp_path, "browser/components/preferences/config/b.mjs", "registerGroup('browserLayout', {});")
    r = lp.check_tree(tmp_path)
    assert all(r[k] for k in r) and len(r["about-logo-variants"]) == 3
    assert lp.main(["tree", str(tmp_path)]) == 3
    _w(tmp_path, "modules/libpref/init/StaticPrefList.yaml", spl % "false")
    _w(tmp_path, "dom/bindings/BufferSourceBindingFwd.h", "class OwningArrayBufferViewOrArrayBuffer;\n")
    for n in lp.LEGACY_LOGOS:
        _w(tmp_path, f"browser/branding/g/content/{n}", "<svg/>")
    _w(tmp_path, "browser/components/preferences/config/b.mjs", "registerGroup('other', {});")
    assert lp.main(["tree", str(tmp_path)]) == 0


def test_tree_preflight_skips_checks_for_files_the_tree_lacks(tmp_path):
    assert set(lp.check_tree(tmp_path).values()) == {None}
    assert lp.main(["tree", str(tmp_path)]) == 2              # nothing was checked: that is not a pass


def test_prefs_check_flags_a_wrong_value_and_counts_unset():
    prefs = lp.load_prefs()
    assert len(prefs) >= 20 and len({p["name"] for p in prefs}) == len(prefs)
    wrong, unset = lp.check_prefs('user_pref("toolkit.telemetry.enabled", true);\n'
                                  'user_pref("browser.urlbar.merino.endpointURL", "");\n')
    assert len(wrong) == 1 and "toolkit.telemetry.enabled" in wrong[0]
    assert "browser.urlbar.merino.endpointURL" not in unset and "app.normandy.enabled" in unset
    assert lp.check_prefs('user_pref("browser.urlbar.merino.endpointURL", "https://x");\n')[0]


def test_prefs_check_reads_static_pref_list_and_cli_exit(tmp_path):
    f = _w(tmp_path, "p.yaml", "- name: app.normandy.enabled\n  type: bool\n  value: true\n")
    assert lp.main(["prefs", str(f)]) == 3
    f.write_text('user_pref("app.normandy.enabled", false);\n')
    assert lp.main(["prefs", str(f)]) == 3, "a pref the file does not set keeps the browser's default, which may be on"
    f.write_text("".join(f'user_pref("{p["name"]}", {json.dumps(p["want"])});\n' for p in lp.load_prefs()))
    assert lp.main(["prefs", str(f)]) == 0


def test_telemetry_scanner_knows_the_merino_host(tmp_path):
    from fieldkit.core import telemetry
    host = "merino" + ".services.mozilla.com"
    (tmp_path / "a.js").write_text(f'fetch("https://{host}/api/v1/suggest")\n')
    assert any(f["kind"] == "endpoint" for f in telemetry.scan(tmp_path)["findings"])


# -- webrtc diag ----------------------------------------------------------------------------------------------------
def test_role_of_reads_the_contentproc_type():
    assert wd.role_of(["firefox"]) == "Parent"
    assert wd.role_of(["firefox", "-contentproc", "-childID", "3", "tab"]) == "Tab content"
    assert wd.role_of(["firefox", "-contentproc", "rdd"]) == "RDD (decoder)"
    assert wd.role_of(["firefox", "-contentproc", "socket"]) == "Socket"


def test_packet_analysis_numbers():
    r = wd.analyse_packets([(0.0, 100), (0.1, 100), (0.3, 300)])
    assert r["packets"] == 3 and r["bytes"] == 500 and r["mean_spacing_ms"] == 150.0 and r["jitter_ms"] == 100.0
    assert wd.analyse_packets([])["packets"] == 0
    assert wd.parse_tshark("1.5\t60\nbad\n2.5\t80\n") == [(1.5, 60), (2.5, 80)]


def test_summarise_and_missing_tshark(monkeypatch):
    assert wd.summarise([{"Parent": 10.0}, {"Parent": 30.0}]) == {"Parent": {"mean": 20.0, "max": 30.0}}
    monkeypatch.setattr(wd.shutil, "which", lambda n: None)
    assert "tshark is not installed" in wd.packets()["error"]


# -- dupfuncs -------------------------------------------------------------------------------------------------------
def test_dupfuncs_finds_twins_and_skips_noise(tmp_path):
    (tmp_path / "a.py").write_text("def load():\n    pass\ndef main():\n    pass\ndef __init__(): pass\n")
    (tmp_path / "b.py").write_text("def load():\n    pass\ndef main():\n    pass\n")
    (tmp_path / "bad.py").write_text("def (:\n")
    r = dupfuncs.scan(tmp_path)
    assert r["duplicates"] == {"load": ["a.py", "b.py"]} and r["unparsed"] == ["bad.py"]
    assert dupfuncs.main([str(tmp_path)]) == 3
    (tmp_path / "b.py").write_text("def other():\n    pass\n")
    assert dupfuncs.main([str(tmp_path)]) == 0


# -- the cards ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("card,domain", [("ff-ftl-repair", "firefox"), ("ff-manifest-verify", "firefox"),
                                         ("ff-lesson-preflight", "firefox"), ("kernel-preflight", "kernel"),
                                         ("network", "network"), ("size-dupfuncs", "files")])
def test_every_new_card_is_in_a_domain_that_is_not_other(card, domain):
    from fieldkit.desk import cards
    c = cards.all_cards()
    mine = next(x for x in c if x["id"] == card)
    assert cards.domain(mine) == domain
    assert mine["safety"] and mine["entry"] and mine["platforms"]
    assert mine["entry"][-1] == card


def test_signature_files_still_parse_with_unique_ids():
    for name in ("debian-kernel", "firefox-linux"):
        sigs = triage.load_signatures(name)
        assert len({s["id"] for s in sigs}) == len(sigs)
    assert json.dumps(sorted(FIREFOX_LOGS))


def test_firefox_harness_holds_the_repairs_and_lesson_rules():
    import yaml
    from pathlib import Path
    from fieldkit.buildh import lessonrules
    root = Path(__file__).resolve().parent.parent / "fieldkit" / "firefox"
    book = yaml.safe_load((root / "cookbook.yaml").read_text(encoding="utf-8"))
    runs = " ".join(r["run"] for r in book["repairs"])
    for tool in ("ff-ftl-repair", "ff-manifest-verify", "ff-lesson-preflight", "net-webrtc-diag", "triage"):
        assert tool in runs
    assert len({r["id"] for r in book["repairs"]}) == len(book["repairs"])
    assert lessonrules.rule_for("a rebrand left Gorilla Gorilla in the menus")["tool"].startswith("ff-ftl-repair")
    assert lessonrules.rule_for("about-logo.png returns 404")["id"] == "about-logo-black-void"
    assert lessonrules.rule_for("a lesson nobody wrote a rule for") is None
