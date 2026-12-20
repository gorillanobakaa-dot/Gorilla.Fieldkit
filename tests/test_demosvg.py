import os
import xml.dom.minidom as minidom

from fieldkit import demosvg

ROOT = os.path.dirname(os.path.dirname(__file__))


def test_svg_valid_small_and_captioned():
    svg = demosvg.render()
    minidom.parseString(svg)
    assert len(svg.encode()) < 2_000_000
    assert 'viewBox="0 0 1366 768"' in svg
    assert svg.count('class="cap"') == len(demosvg.SCENES) == 3
    for cmd in ("fk what my laptop is too hot", "fk inbox", "fk theme"):
        assert cmd in svg
    assert "<desc" in svg


def test_scenes_fill_thirty_seconds():
    assert sum(s[0] for s in demosvg.SCENES) == 30


def test_still_has_no_animation():
    still = demosvg.render(still=True)
    minidom.parseString(still)
    assert "<animate" not in still


def test_committed_files_match_and_readme_has_alt():
    with open(os.path.join(ROOT, "docs/demo/fieldkit-demo.svg"), encoding="utf-8") as f:
        assert f.read() == demosvg.render()
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        r = f.read()
    assert 'docs/demo/fieldkit-demo.svg" width="683" alt="' in r
