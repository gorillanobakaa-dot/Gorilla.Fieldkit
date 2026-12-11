"""The end of the installers says what to type next (E10 test 1, 2026-12-11: the install ended on a developer line,
`NEXT: fieldkit ship doctor --slug OWNER/NAME`, and never named a command)."""
from pathlib import Path

from fieldkit.method import shipdoctor

ROOT = Path(__file__).resolve().parents[1]


def test_both_installers_end_with_one_sentence_and_the_menu_command():
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "Fieldkit is ready." in ps and "Scripts\fk.exe" not in ps and "'fk.exe'" in ps and "fk.exe' --version" not in ps
    assert "& $fk --version" in ps and "To open the menu, copy this line" in ps and "-contains $scripts" in ps
    assert "Fieldkit is ready." in sh and '"$FKBIN" --version' in sh and "To open the menu, copy this line" in sh


def test_installer_call_on_a_folder_without_github_origin_prints_nothing(tmp_path, capsys):
    assert shipdoctor.main(["doctor", "--install", "--repo", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""
