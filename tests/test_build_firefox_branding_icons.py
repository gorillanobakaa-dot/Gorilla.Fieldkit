"""G17.32: Firefox preflight fails closed on a branding icon with a black background or a shrunken subject."""
from PIL import Image

from fieldkit.build import firefox_preflight as pf


def _tree(tmp_path, picture=None):
    root, src = tmp_path / "harness", tmp_path / "src"
    root.mkdir()
    (root / "mozconfig").write_text("ac_add_options --with-branding=browser/branding/gorilla\n", encoding="utf-8")
    d = src / "browser" / "branding" / "gorilla"
    d.mkdir(parents=True)
    if picture is not None:
        picture.save(d / "default256.png")
    return pf.Ctx(root=root, src=src)


def _subject(size, box, background=(0, 0, 0, 0)):
    im = Image.new("RGBA", (size, size), background)
    im.paste(Image.new("RGBA", (box, box), (200, 120, 40, 255)), ((size - box) // 2, (size - box) // 2))
    return im


def test_a_crisp_icon_passes(tmp_path):
    ok, why = pf._c_branding_icons(_tree(tmp_path, _subject(256, 250)))
    assert ok, why


def test_a_black_background_fails(tmp_path):
    ok, why = pf._c_branding_icons(_tree(tmp_path, _subject(256, 250, background=(0, 0, 0, 255))))
    assert not ok and "corner" in why


def test_a_shrunken_subject_fails(tmp_path):
    ok, why = pf._c_branding_icons(_tree(tmp_path, _subject(256, 80)))
    assert not ok and "fills" in why


def test_no_icon_in_the_named_branding_folder_fails(tmp_path):
    ok, _ = pf._c_branding_icons(_tree(tmp_path))
    assert not ok


def test_the_check_is_a_blocker_in_the_list():
    c = [x for x in pf.CHECKS if x.cid == "branding-icons"]
    assert c and c[0].severity == pf.BLOCKER
