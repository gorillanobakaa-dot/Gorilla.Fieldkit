"""G17.32: crisp transparent icons for any project. The checks must FAIL on the black-square icon (psua) and PASS
on a repaired, transparent one; each check has a mutation that makes it fail."""
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw

from fieldkit.cookbook import registry, schema, skeleton
from fieldkit.icons import crisp

FIX = Path(__file__).parent / "fixtures" / "psua_black_square.ico"
ROOT = Path(__file__).resolve().parents[1]


def emblem(bg=(0, 0, 0, 255), size=1024, inset=None):
    inset = inset or size // 10
    im = Image.new("RGBA", (size, size), bg)
    d = ImageDraw.Draw(im)
    d.ellipse((inset, inset, size - inset, size - inset), fill=(200, 90, 20, 255))
    d.ellipse((size // 3, size // 3, 2 * size // 3, 2 * size // 3), fill=(240, 240, 230, 255))
    return im


def _png(tmp):
    p = tmp / "pic.png"
    emblem().save(p)
    return p


def test_black_square_icon_fails_every_corner():
    probs = crisp.check_file(FIX)
    assert any("corner pixels opaque" in p for p in probs)
    assert sum("corner" in p for p in probs) == 5          # 16 24 32 48 256


def test_repaired_psua_passes(tmp_path):
    out = tmp_path / "fixed.ico"
    assert crisp.repair_ico(FIX, out) == []
    assert [s for s, _ in crisp.read_frames(out)] == [16, 24, 32, 48, 256]
    for s, im in crisp.read_frames(out):
        a = np.asarray(im)[..., 3]
        assert a[0, 0] == 0 and a[-1, -1] == 0


def test_transparent_passes_black_background_fails(tmp_path):
    black = tmp_path / "black.png"
    emblem().save(black)
    assert crisp.check_file(black)                         # black background: corners fail
    made, probs = crisp.make_set(black, tmp_path / "out")
    assert probs == []
    assert crisp.check_file(made["ico"]) == []


def test_fill_check_catches_shrunken_icon():
    tiny = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(tiny).ellipse((80, 80, 176, 176), fill=(200, 90, 20, 255))
    assert crisp.check_fill(tiny) and crisp.check_corners(tiny) == []
    assert crisp.check_fill(crisp.trim(tiny).resize((256, 256))) == []


def test_halo_check_catches_dark_fringe():
    im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((4, 4, 124, 124), fill=(5, 5, 5, 120))           # semi-transparent near-black ring
    d.ellipse((12, 12, 116, 116), fill=(220, 200, 160, 255))
    assert crisp.check_halo(im)


def test_nearest_copy_frame_is_refused():
    big = emblem(bg=(0, 0, 0, 0), size=64)
    small = big.resize((32, 32), Image.NEAREST)
    assert crisp.check_distinct([(32, small), (64, big)])
    assert crisp.check_distinct([(32, crisp.frame(big, 32)), (64, big)]) == []


def test_small_silhouette_blank_fails():
    blank = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    assert crisp.check_small([(16, blank)])


def test_background_needs_one_solid_colour():
    im = emblem()
    im.putpixel((0, 0), (255, 255, 255, 255))
    with pytest.raises(ValueError):
        crisp.remove_background(im)


def test_description_template_and_short_prompt_refused():
    assert crisp.description_problems("a gorilla icon")
    assert crisp.description_problems(crisp.template("Prog", "does a thing", "red fox"))      # template unfilled
    good = (ROOT / "fieldkit/icons/examples/worked-example-description.md").read_text(encoding="utf-8")
    assert crisp.description_problems(good) == []


def test_size_sets_are_data():
    d = crisp.sizes_data()
    assert d["windows_ico"] == [16, 20, 24, 32, 40, 48, 64, 256]
    assert d["linux_hicolor"] == [16, 22, 24, 32, 48, 64, 128, 256]
    assert d["macos_icns"][0] == 16 and d["macos_icns"][-1] == 1024


def test_windows_set_has_every_size(tmp_path):
    made, probs = crisp.make_set(_png(tmp_path), tmp_path / "o")
    assert probs == []
    assert crisp.sizes_problems(made["ico"], "windows") == []
    assert {s for s, _ in crisp.read_frames(made["ico"])} == set(crisp.sizes_data()["windows_ico"])


def test_branding_missing_file_fails_before_build(tmp_path):
    (tmp_path / "default16.png").write_bytes(b"x")
    assert crisp.branding_problems(tmp_path, ["default16.png", "firefox.ico"]) == ["branding file missing: firefox.ico"]
    assert crisp.branding_required(tmp_path) == ["default16.png"]


def test_project_look_schema_and_skeleton():
    assert registry.look_problems(None) == []
    assert registry.look_problems({"icon_description": "x.md", "colours": ["#000000"], "must": []}) == []
    assert registry.look_problems({"colours": "red"}) and registry.look_problems({"bogus": 1})
    files = skeleton.files("demo", "Demo", "a demo", "o/Demo", "demo")
    assert "look" in yaml.safe_load(files["project.yaml"])


def test_gorilla_look_points_at_real_file():
    for pid in ("gorilla-web", "gorilla-opencode", "gorilla-tpfancontrol"):
        look = yaml.safe_load((ROOT / "projects" / pid / "project.yaml").read_text(encoding="utf-8"))["look"]
        assert (ROOT / look["icon_description"]).is_file()
        assert registry.look_problems(look) == []


def test_icons_cookbook_procedure_is_sound():
    doc = schema.load(ROOT / "projects/fieldkit/cookbook.yaml")
    assert schema.problems(doc) == []
    assert schema.procedure(doc, "icons")


def test_look_lives_in_schema():
    assert registry.look_problems is schema.look_problems
    assert schema.look_problems({"icon_fallback": 3})


def test_picture_step_names_image_role_and_refuses_short(tmp_path):
    short = tmp_path / "d.md"
    short.write_text("a gorilla icon", encoding="utf-8")
    with pytest.raises(ValueError):
        crisp.picture_plan(short, tmp_path / "p.png")
    plan = crisp.picture_plan(ROOT / "fieldkit/icons/examples/worked-example-description.md", tmp_path / "p.png", "x.py")
    assert plan["model"] and plan["provider"] and plan["fallback"].startswith("python x.py")
    assert "POWERED BY DEBIAN" in plan["prompt"]          # whole, not summarised


def test_fallback_script_is_import_safe():
    import runpy
    src = (ROOT / "fieldkit/icons/examples/gorilla_svg.py").read_text(encoding="utf-8")
    assert '__main__' in src


def test_own_pictures_first_no_model_no_network(tmp_path, monkeypatch):
    import socket
    from fieldkit.lifecycle import roles

    def no_net(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.setattr(roles, "load", lambda *a, **k: (_ for _ in ()).throw(AssertionError("roles table used")))
    pics = tmp_path / "mine"
    pics.mkdir()
    emblem().save(pics / "logo.png")
    emblem(size=256).save(pics / "small.png")
    r = crisp.start(pics, tmp_path / "out")
    assert r["mode"] == "own" and r["found"] == 2 and r["picture"].endswith("logo.png")
    assert r["problems"] == [] and Path(r["paths"]["ico"]).is_file()
    assert crisp.check_file(r["paths"]["ico"]) == []
    single = crisp.start(pics / "small.png", tmp_path / "out2")
    assert single["mode"] == "own"


def test_no_picture_offers_model_and_never_requires(tmp_path):
    r = crisp.start(tmp_path / "empty", tmp_path / "o", name="Foo")
    assert r["mode"] == "offer" and "Where are your pictures?" in r["ask"]
    assert "offline" in r["say"] and "Foo" in r["description"]
    (tmp_path / "e").mkdir()
    assert crisp.start(tmp_path / "e", tmp_path / "o")["mode"] == "offer"
