"""P54: fieldkit mac default-browser / retire-app, with a fake ssh runner (nothing touches a real Mac)."""
import base64

from fieldkit.mac import macbrowser as B

APP = "/Applications/Gorilla Unleashed.app"
BID = "org.mozilla.gorilla.unleashed"


class FakeMac:
    def __init__(self, https_opens=APP, sudo_ok=True, present=True):
        self.lines, self.https_opens, self.sudo_ok, self.present, self.moved = [], https_opens, sudo_ok, present, False

    def __call__(self, line):
        self.lines.append(line)
        if line.startswith("ls -d"):
            return 0, APP
        if line.startswith("defaults read"):
            return 0, BID
        if "base64 -D" in line:
            return 0, "backup x.bak\nset http https html xhtml url -> " + BID
        if "URLForApplicationToOpenURL" in line:
            return 0, self.https_opens
        if "&& echo PRESENT" in line:
            return 0, "PRESENT" if self.present else ""
        if "echo THERE" in line:
            return 0, "THERE" if self.moved else ""
        if line.startswith("sudo -n"):
            if not self.sudo_ok:
                return 1, ""
            self.moved = True
            return 0, ""
        if line.startswith("mkdir"):
            if "Safari" in line and not self.sudo_ok:
                return 1, "Permission denied"
            self.moved = True
            return 0, ""
        return 0, ""


def test_script_keeps_the_scratchpad_logic():
    for word in ("secure.plist", "killall", "LSHandlerRoleAll", "public.xhtml", "public.url", "bak-"):
        assert word in B.SET_SCRIPT


def test_default_browser_finds_app_sets_and_verifies(monkeypatch):
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    mac, out = FakeMac(), []
    assert B.default_browser_mac(mac, out=out.append) == 0
    assert any("VERIFIED" in o and "NOT" not in o for o in out)
    send = next(x for x in mac.lines if "base64 -D" in x)
    assert BID in send and B.SET_SCRIPT == base64.b64decode(send.split()[1]).decode()


def test_default_browser_not_verified_when_safari_still_wins(monkeypatch):
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    out = []
    assert B.default_browser_mac(FakeMac(https_opens="/Applications/Safari.app"), out=out.append) == 1
    assert any("NOT VERIFIED" in o for o in out)


def test_plan_changes_nothing():
    mac, out = FakeMac(), []
    assert B.default_browser_mac(mac, plan=True, out=out.append) == 0
    assert not any("base64" in x for x in mac.lines) and any("PLAN" in o for o in out)


def test_windows_prints_page_only():
    out = []
    assert B.default_browser_local("x", system="win32", out=out.append) == 3
    assert any(B.WINDOWS_PAGE in o for o in out) and any("NOT VERIFIED" in o for o in out)


def test_linux_uses_xdg_settings():
    calls = []

    def runner(argv):
        calls.append(argv)
        return 0, "gorilla.desktop"
    assert B.default_browser_local("gorilla", system="linux", runner=runner, out=lambda s: None) == 0
    assert calls[0][:3] == ["xdg-settings", "set", "default-web-browser"] and calls[0][3] == "gorilla.desktop"


def test_doctor_reports_a_dangling_handler():
    rows = B.doctor_rows(lambda line: (0, "DANGLING https org.mozilla.firefox\nOK"))
    assert rows[0][0] is False and "org.mozilla.firefox" in rows[0][1]
    assert B.doctor_rows(lambda line: (0, "OK"))[0][0] is True


def test_retire_moves_never_deletes_and_prints_restore():
    mac, out = FakeMac(), []
    assert B.retire_app(mac, "air", "Chess", out=out.append, now="T1") == 0
    mv = next(x for x in mac.lines if x.startswith("mkdir"))
    assert "rm " not in mv and "MANIFEST.json" in mv and "Agents.Work.Trash-user/T1" in mv
    assert any(o.startswith("RESTORE") for o in out)


def test_retire_without_sudo_prints_ssh_t_and_adds_inbox():
    mac, out, box = FakeMac(sudo_ok=False), [], []
    assert B.retire_app(mac, "air", "Safari.app", out=out.append, inbox=lambda *a: box.append(a), now="T1") == 3
    assert any("ssh -t air" in o for o in out) and len(box) == 1 and "ssh -t air" in box[0][2]


def test_retire_refuses_a_path():
    assert B.retire_app(FakeMac(), "air", "../x", out=lambda s: None) == 2
    assert B.retire_app(FakeMac(), "air", "a/b.app", out=lambda s: None) == 2
