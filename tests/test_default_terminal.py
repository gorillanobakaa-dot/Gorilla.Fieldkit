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
