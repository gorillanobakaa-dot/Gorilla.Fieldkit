"""G15.49: every screen colour pair is readable (>= 4.5:1), the picker works, NO_COLOR gives plain text."""
import io
from pathlib import Path

from fieldkit import inboxmsg, review
from fieldkit.ui import theme

ROOT = Path(theme.__file__).resolve().parents[1]


def test_every_theme_passes_the_contrast_audit():
    assert len(theme.themes()) == 9 and theme.DEFAULT in theme.themes()
    assert [p for t in theme.themes() for p in theme.audit_theme(t)] == []


def test_no_fieldkit_screen_writes_an_unreadable_colour_pair():
    assert theme.audit_tree(ROOT) == []


def test_the_audit_can_fail():
    bad = theme.audit_text(r"x = '\x1b[1;30;42m'", "x.py")          # the owner's green band: bold black is grey
    assert bad and "under 4.5" in bad[0]
    assert theme.audit_text(r"x = '\x1b[1;30;47m'")
    assert not theme.audit_text("\x1b[38;2;0;0;0;48;2;255;255;255m")


def test_the_key_box_passes_7_to_1_in_every_theme():
    for t in theme.themes():
        fg, bg = theme.pair("key", t)
        assert theme.contrast(fg, bg) >= 7, t


def test_plain_text_without_colour(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert theme.paint("hi", "press") == "hi" and not theme.enabled(io.StringIO())
    lines = review.paint([inboxmsg.PRESS + "1. WHAT TO PRESS:  [ a ]"], color=False)
    assert lines == ["1. WHAT TO PRESS:  [ a ]"]


def test_painted_review_line_has_the_key_box():
    out = review.paint([inboxmsg.PRESS + "1. WHAT TO PRESS:  [ a ]"], color=True)[0]
    assert theme.sgr("key") + " a " in out and "\x1b[1;30;42m" not in out


def test_picker_saves_on_enter_and_keeps_on_esc(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOME", str(tmp_path))
    monkeypatch.delenv("FK_THEME", raising=False)
    keys = iter(["down", "enter"])
    got = theme.pick(read_key=lambda: next(keys), out=io.StringIO())
    ids = list(theme.themes())
    assert got == ids[(ids.index(theme.DEFAULT) + 1) % len(ids)] and theme.current() == got
    keys = iter(["down", "esc"])
    assert theme.pick(read_key=lambda: next(keys), out=io.StringIO()) is None and theme.current() == got


# ---- G15.49 stage 2: screen rules (fieldkit/ui/audit.py), each with a mutation that must fail -------------------
from fieldkit.ui import audit, layout    # noqa: E402

E = "\\x1b"      # written as text in the mutated source; ast turns it into the real escape


def test_screen_rules_pass_on_the_tree():
    assert audit.audit_tree(ROOT) == []


def test_rust_tools_write_no_colour_by_hand():
    repo = Path(__file__).resolve().parents[1]
    assert (repo / "rust").is_dir() and audit.audit_rust_tree(repo) == []
    assert any("raw-sgr" in p for p in audit.audit_rust_source('print!("\\x1b[31mred\\x1b[0m");', "x.rs"))
    assert any("blink" in p for p in audit.audit_rust_source('print!("\\u{1b}[5m");', "x.rs"))
    assert not audit.audit_rust_source('fn a() {}\n#[cfg(test)]\nmod t { const R: &str = "\\x1b[31m"; }', "x.rs")


def test_raw_sgr_is_found_and_theme_may_write_it():
    src = f"print('{E}[33mhello')\n"
    assert any("raw-sgr" in p for p in audit.audit_source(src, "x.py"))
    assert not any("raw-sgr" in p for p in audit.audit_source(src, "theme.py", is_theme=True))
    assert not audit.audit_source(f"x = '{E}[0m'\n# NO_COLOR\n", "x.py")


def test_blink_is_found_but_256_colour_five_is_not():
    assert any("blink" in p for p in audit.audit_source(f"x = '{E}[5m' # NO_COLOR", "x.py"))
    assert any("blink" in p for p in audit.audit_source(f"x = '{E}[1;6m' # NO_COLOR", "x.py"))
    assert not any("blink" in p for p in audit.audit_source(f"x = '{E}[38;5;5m' # NO_COLOR", "x.py"))


def test_a_screen_wipe_in_a_loop_is_found_not_outside():
    loop = f"while True:\n    out.write('{E}[H{E}[2J')\n"
    assert any("clear-loop" in p for p in audit.audit_source(loop, "x.py"))
    assert any("clear-loop" in p for p in audit.audit_source("while 1:\n    os.system('cls')\n", "x.py"))
    assert any("clear-loop" in p for p in audit.audit_source(f"W = '{E}[2J'\nfor k in keys:\n    out.write(W)\n", "x.py"))
    assert not audit.audit_source(f"out.write('{E}[2J')\n", "x.py")


def test_colour_with_no_no_color_path_is_found():
    src = f"x = '{E}[38;2;1;2;3;48;2;4;5;6m'\n"
    assert any("no-color" in p for p in audit.audit_source(src, "theme.py", is_theme=True))
    assert not audit.audit_source(src + "if os.environ.get('NO_COLOR'): pass\n", "theme.py", is_theme=True)


def test_every_text_screen_gives_one_result_with_no_terminal(capsys):
    """Parity: with no terminal the framed screen is the bare body, so an agent reads what a person reads."""
    body = ["a", "b"]
    assert layout.frame("T", body, "H") == body
    layout.show("T", body, "H")
    assert capsys.readouterr().out == "a\nb\n"


def test_the_frame_has_three_regions_on_a_terminal(monkeypatch):
    class Tty(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("TERM", raising=False)
    got = layout.frame("Title", ["body"], "Next: x", stream=Tty(), width=40)
    assert got == ["Title", "", "body", "", "-" * 40, "Next: x"]     # blank lines and a rule set the regions apart (G15.49)
    monkeypatch.setenv("TERM", "dumb")
    assert layout.frame("Title", ["body"], "Next: x", stream=Tty()) == ["body"]


def test_the_picker_stops_at_the_ends_and_never_wipes_the_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOME", str(tmp_path))
    monkeypatch.delenv("FK_THEME", raising=False)
    keys = iter(["up"] * 30 + ["enter"])
    assert theme.pick(read_key=lambda: next(keys), out=io.StringIO()) == list(theme.themes())[0]   # no wrap to the bottom
    keys = iter(["down", "esc"])
    out = io.StringIO()
    out.isatty = lambda: True
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    theme.pick(read_key=lambda: next(keys), out=out)
    assert "\x1b[H" in out.getvalue() and "\x1b[2J" not in out.getvalue() and "\x1b[J" not in out.getvalue()


# ---- G15.49 third run: `fk theme audit --layout` fails on a plain screen -------------------------------------------
def test_layout_audit_fails_on_plain_screen_and_passes_on_framed():
    import os
    from fieldkit.ui import audit, layout

    def plain(screen, env):
        pass                                     # prints without layout: no probe record

    def framed(screen, env):
        os.environ["FK_LAYOUT_PROBE"] = env["FK_LAYOUT_PROBE"]
        try:
            layout.mark("x")
        finally:
            del os.environ["FK_LAYOUT_PROBE"]

    bad = audit.audit_layout((("fk", "a"), ("fk", "b")), runner=plain)
    assert len(bad) == 2 and "plain screen: fk a" in bad[0]
    assert audit.audit_layout((("fk", "a"),), runner=framed) == []


def test_layout_audit_covers_every_named_screen():
    from fieldkit.ui import audit
    names = {" ".join(s) for s in audit.SCREENS}
    for want in ("fk", "fk help", "fk man inbox", "fk find inbox", "fk what inbox", "fk theme", "fk theme list",
                 "fieldkit models menu", "fk inbox", "fk master"):
        assert want in names


def test_theme_audit_layout_exits_3_on_plain(monkeypatch):
    from fieldkit.ui import audit, theme
    monkeypatch.setattr(audit, "audit_layout", lambda: ["plain screen: fk x"])
    assert theme.main(["audit", "--layout"]) == 3
    monkeypatch.setattr(audit, "audit_layout", lambda: [])
    assert theme.main(["audit", "--layout"]) == 0


def test_a_theme_with_unreadable_text_fails_the_audit(monkeypatch):
    import copy
    name = theme.DEFAULT
    bad = copy.deepcopy(theme.themes())
    bad[name]["body"] = bad[name]["surface"]                     # text the same colour as its background: 1:1
    monkeypatch.setattr(theme, "themes", lambda: bad)
    problems = theme.audit_theme(name)
    assert problems and "under 4.5:1" in problems[0] and "body" in problems[0]
