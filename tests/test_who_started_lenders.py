from fieldkit.who import started


def test_conhost_shortcut_is_a_lender_and_a_direct_one_is_not():
    lines = [r"C:\Menu\Gorilla OpenCode.lnk|C:\Windows\System32\conhost.exe|C:\x\gorilla-opencode.exe",
             r"C:\Menu\Other.lnk|C:\x\other.exe|"]
    assert len(lines) == 2
    got = started.shortcut_lenders("Gorilla OpenCode", lines)
    assert [g["shortcut"] for g in got] == [r"C:\Menu\Gorilla OpenCode.lnk"]
    assert got[0]["arguments"].endswith("gorilla-opencode.exe")


def test_script_quotes_the_name():
    assert "O''Neil" in started.shortcut_script("O'Neil")
