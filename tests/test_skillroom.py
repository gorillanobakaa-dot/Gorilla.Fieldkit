from fieldkit.method import skillroom


def page(n):
    return "---\nname: x\n---\n" + "a" * (n * 4)


def test_full_page_is_said(tmp_path):
    d = tmp_path / "skills" / "x"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(page(4900), encoding="utf-8")
    msg = skillroom.gate(tmp_path, files=["skills/x/SKILL.md"])
    assert msg and "skills/x/SKILL.md" in msg


def test_room_left_is_silent(tmp_path):
    d = tmp_path / "skills" / "x"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(page(4000), encoding="utf-8")
    assert skillroom.gate(tmp_path, files=["skills/x/SKILL.md"]) is None


def test_tools_page_has_room():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    text = (root / "skills/fieldkit-tools/SKILL.md").read_text(encoding="utf-8")
    assert skillroom.room(text) > 500
