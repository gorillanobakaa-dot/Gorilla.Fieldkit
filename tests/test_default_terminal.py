"""default-terminal: the console host switch is read back, saved before the first change, undone exactly."""
import json

from fieldkit.method import default_terminal as dt


class Fake:
    def __init__(self, values=(None, None)):
        self.values = list(values)

    def read(self):
        return list(self.values)

    def write(self, values):
        self.values = list(values)


def test_set_wt_saves_the_old_values_and_reads_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path))
    reg = Fake()
    rc, msg = dt.set_choice("wt", reg, have_wt=lambda: True)
    assert rc == 0 and dt.name_of(reg.read()) == "wt"
    assert json.loads((tmp_path / "before.json").read_text())["DelegationConsole"] is None
    assert dt.undo(reg)[0] == 0 and dt.name_of(reg.read()) == "auto"


def test_if_unset_keeps_a_choice_the_user_made(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path))
    reg = Fake(dt.CHOICES["conhost"])
    rc, msg = dt.set_choice("wt", reg, if_unset=True, have_wt=lambda: True)
    assert rc == 0 and "user chose" in msg and dt.name_of(reg.read()) == "conhost"


def test_no_windows_terminal_is_refused_and_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path))
    reg = Fake()
    assert dt.set_choice("wt", reg, have_wt=lambda: False)[0] == 3
    assert reg.read() == [None, None] and not (tmp_path / "before.json").exists()


def test_a_write_that_does_not_take_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path))

    class Deaf(Fake):
        def write(self, values):
            pass
    assert dt.set_choice("wt", Deaf(), have_wt=lambda: True)[0] == 1


def test_other_systems_say_not_this_platform(monkeypatch, capsys):
    monkeypatch.setattr(dt.sys, "platform", "linux")
    assert dt.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "not-this-platform"


# G14.31: the clearest font for small windows goes into Windows Terminal's defaults, only while none is chosen.

def _wt(tmp_path, monkeypatch, settings):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path / "state"))
    p = tmp_path / "settings.json"
    p.write_text(settings if isinstance(settings, str) else json.dumps(settings), encoding="utf-8")
    return p


def test_font_is_set_in_the_defaults_and_undone(tmp_path, monkeypatch):
    p = _wt(tmp_path, monkeypatch, {"profiles": {"defaults": {}, "list": []}})
    rc, msg = dt.set_font(path=p)
    assert rc == 0 and dt.font_now(json.loads(p.read_text())) == "Cascadia Mono"
    assert dt.undo(Fake(), path=p)[0] == 0
    assert dt.font_now(json.loads(p.read_text())) is None


def test_font_if_unset_keeps_the_users_font(tmp_path, monkeypatch):
    p = _wt(tmp_path, monkeypatch, {"profiles": {"defaults": {"font": {"face": "Consolas"}}}})
    rc, msg = dt.set_font(if_unset=True, path=p)
    assert rc == 0 and "user chose" in msg and dt.font_now(json.loads(p.read_text())) == "Consolas"


def test_font_never_rewrites_a_settings_file_with_comments(tmp_path, monkeypatch):
    text = '{\n  // my note\n  "profiles": {"defaults": {}}\n}'
    p = _wt(tmp_path, monkeypatch, text)
    assert dt.set_font(path=p)[0] == 1 and p.read_text() == text


def test_font_with_no_windows_terminal_settings_is_exit_3(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DEFAULT_TERMINAL_DIR", str(tmp_path))
    assert dt.set_font(path=tmp_path / "missing.json")[0] == 3
