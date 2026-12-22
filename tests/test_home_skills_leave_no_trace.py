"""G18.41: skills a test writes into the home folder are gone when it ends."""
import conftest as c


def test_new_home_skill_files_are_taken_out_and_old_ones_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    old = tmp_path / ".claude" / "skills" / "old" / "SKILL.md"
    old.parent.mkdir(parents=True)
    old.write_text("x", encoding="utf-8")
    before = c.home_skill_files()
    new = tmp_path / ".claude" / "skills" / "new" / "SKILL.md"
    new.parent.mkdir(parents=True)
    new.write_text("y", encoding="utf-8")
    assert new in c.home_skill_files()
    c.take_out_new_home_skill_files(before)
    assert not new.exists() and not new.parent.exists()
    assert old.exists()
