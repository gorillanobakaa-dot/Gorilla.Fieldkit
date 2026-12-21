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
    e = d["macos_icns"]
    assert {e[k] for k in ("icp4", "icp5", "ic07", "ic08", "ic09")} == {16, 32, 128, 256, 512}      # 1x
    assert (e["ic11"], e["ic12"], e["ic13"], e["ic14"], e["ic10"]) == (32, 64, 256, 512, 1024)      # @2x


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

def _project_looks():
    out = {}
    for p in sorted((ROOT / "projects").glob("*/project.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if isinstance(d.get("look"), dict):
            out[d["id"]] = d["look"]
    return out

def test_every_product_has_its_own_named_palette():
    products, looks = crisp.palettes_data(), _project_looks()
    assert crisp.palette_problems(products, looks) == []
    assert {"Gorilla Unleashed", "Gorilla OpenCode", "sensors.gorilla"} <= set(products)
    owned = [name for lk in looks.values() for name in (lk.get("palettes") or {})]
    assert len(owned) == len(set(owned)) and len(owned) >= 4          # one product per project, none shared
    flames = [tuple(v) for lk in looks.values() for v in (lk.get("palettes") or {}).values()]
    assert len(flames) == len(set(flames))

def test_palette_check_fails_on_shared_or_unnamed():
    base = {"A": {"flames": ["#111111", "#222222", "#333333"]}, "B": {"flames": ["#444444", "#555555", "#666666"]}}
    assert crisp.palette_problems(base) == []
    shared = dict(base, B={"flames": ["#111111", "#222222", "#333333"]})
    assert any("share one palette" in x for x in crisp.palette_problems(shared))
    unnamed = dict(base, **{"": {"flames": ["#777777", "#888888", "#999999"]}})
    assert any("no product name" in x for x in crisp.palette_problems(unnamed))
    assert crisp.palette_problems(base, {"p": {"palettes": {"C": ["#111111", "#222222", "#333333"]}}})   # unknown product
    assert crisp.palette_problems(base, {"p": {"palettes": {"A": ["#000000", "#222222", "#333333"]}}})   # differs
    assert schema.look_problems({"palettes": {"flames": ["#C94312"]}})        # a part name, not a product name

def test_palette_drives_recolour_profile_and_fallback(tmp_path):
    look = _project_looks()["gorilla-opencode"]
    prof = crisp.recolour_profile(look, tmp_path / "m.png")
    assert prof["colours"] == {"gorilla-opencode": "#00B8D4"} and set(prof) >= {"source", "crop", "colours"}
    svg = crisp.recolour_svg('<stop stop-color="#F06E18"/><stop stop-color="#c94312"/>', look["palettes"]["Gorilla OpenCode"])
    assert "#00B8D4" in svg and "#00788C" in svg and "F06E18" not in svg.upper()
    plan = crisp.picture_plan(ROOT / look["icon_description"], tmp_path / "p.png", "x.py",
                              flames=look["palettes"]["Gorilla OpenCode"])
    assert plan["fallback"].endswith("#00788C,#00B8D4,#7FF4FF")
    with pytest.raises(ValueError):
        crisp.recolour_profile({"palettes": {}}, tmp_path / "m.png")


def test_make_writes_every_target_set(tmp_path):
    pic = _png(tmp_path)
    paths, probs = crisp.make_set(pic, tmp_path / "o")
    assert probs == []
    d = crisp.sizes_data()
    for s in d["linux_hicolor"]:
        assert Image.open(tmp_path / "o" / "hicolor" / f"{s}x{s}" / "apps" / "icon.png").size == (s, s)
    assert not (tmp_path / "o" / "hicolor" / "scalable").exists()      # a PNG master gives no scalable svg
    assert crisp.icns_problems(paths["icns"]) == []


def test_missing_linux_and_icns_fail(tmp_path):
    assert crisp.linux_problems(tmp_path)
    assert crisp.icns_problems(tmp_path / "none.icns")
    (tmp_path / "bad.icns").write_bytes(b"nope")
    assert crisp.icns_problems(tmp_path / "bad.icns")


def test_branding_check_reads_source_tree_and_fails_before_build(tmp_path):
    src, built = tmp_path / "src", tmp_path / "built"
    src.mkdir(); built.mkdir()
    for n in ("default16.png", "firefox.ico"):
        (src / n).write_bytes(b"x")
    (built / "default16.png").write_bytes(b"x")
    assert crisp.branding_check(src, built) == ["branding file missing: firefox.ico"]
    (built / "firefox.ico").write_bytes(b"x")
    assert crisp.branding_check(src, built) == []


def _icns_types(path):
    import struct
    data = Path(path).read_bytes()
    i, out = 8, {}
    while i + 8 <= len(data):
        typ, ln = data[i:i + 4].decode(), struct.unpack(">I", data[i + 4:i + 8])[0]
        out[typ] = ln
        i += ln
    return out


def test_icns_has_16_and_32_at_1x_and_2x(tmp_path):
    paths, probs = crisp.make_set(_png(tmp_path), tmp_path / "o")
    assert probs == []
    assert {"icp4", "icp5", "ic11", "ic12"} <= set(_icns_types(paths["icns"]))
    bad = tmp_path / "bad.icns"      # mutation: the 16 px 1x entry is gone
    bad.write_bytes(paths["icns"].read_bytes().replace(b"icp4", b"xxxx", 1))
    assert any("icp4" in p for p in crisp.icns_problems(bad))


def test_scalable_svg_only_from_a_real_svg_master(tmp_path):
    src = tmp_path / "art"
    src.mkdir()
    emblem().save(src / "logo.png")
    r = crisp.start(src, tmp_path / "o1")
    assert "svg" not in r["paths"] and any("Scalable SVG left out" in n for n in r["notes"])
    (src / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle cx="4" cy="4" r="4"/></svg>')
    r = crisp.start(src, tmp_path / "o2")
    assert r["paths"]["svg"].read_text().count("<circle") == 1 and r["notes"] == []
    r["paths"]["svg"].write_text('<svg><image href="data:image/png;base64,AA"/></svg>')      # mutation
    assert any("not a vector" in p for p in crisp.linux_problems(tmp_path / "o2"))


def test_in_app_branding_images_made_from_project_list(tmp_path):
    src = tmp_path / "branding"
    src.mkdir()
    Image.new("RGBA", (48, 48)).save(src / "default48.png")
    Image.new("RGBA", (300, 300)).save(src / "about-logo.png")
    Image.new("RGBA", (500, 80)).save(src / "wordmark.png")
    Image.new("RGBA", (64, 64)).save(src / "firefox.ico", sizes=[(16, 16), (32, 32), (64, 64)])
    (src / "wordmark.svg").write_text("<svg/>")
    art = tmp_path / "art"
    art.mkdir()
    emblem().save(art / "logo.png")
    r = crisp.start(art, tmp_path / "o", branding=src)
    made = Path(r["paths"]["master"]).parent / "branding"
    assert Image.open(made / "default48.png").size == (48, 48)
    assert Image.open(made / "about-logo.png").size == (300, 300)
    assert {s for s, _ in crisp.read_frames(made / "firefox.ico")} == {16, 32, 64}
    assert {n for n, _ in r["branding"]["left"]} == {"wordmark.png", "wordmark.svg"}
    assert any("wordmark" in p for p in r["problems"])      # what we cannot draw is reported, not hidden
    assert crisp.branding_problems(made, ["default48.png", "firefox.ico"]) == []
    (made / "default48.png").unlink()      # mutation
    assert crisp.branding_problems(made, ["default48.png"]) == ["branding file missing: default48.png"]


def test_branding_subfolders_walked_and_relative_path_kept(tmp_path):
    src = tmp_path / "branding"
    (src / "content").mkdir(parents=True)
    Image.new("RGBA", (48, 48)).save(src / "default48.png")
    Image.new("RGBA", (300, 300)).save(src / "content" / "about-logo.png")
    Image.new("RGBA", (600, 600)).save(src / "content" / "about-logo@2x.png")
    (src / "content" / "about-wordmark.svg").write_text("<svg/>")
    assert crisp.branding_required(src) == ["content/about-logo.png", "content/about-logo@2x.png",
                                            "content/about-wordmark.svg", "default48.png"]
    master = crisp.trim(crisp.remove_background(emblem()))
    made, left = crisp.write_branding(master, src, tmp_path / "o")
    assert "content/about-logo@2x.png" in made
    assert Image.open(tmp_path / "o" / "branding" / "content" / "about-logo@2x.png").size == (600, 600)
    assert [n for n, _ in left] == ["content/about-wordmark.svg"]
    (tmp_path / "o" / "branding" / "content" / "about-logo.png").unlink()      # mutation: a nested file is missing
    assert crisp.branding_problems(tmp_path / "o" / "branding", crisp.branding_required(src)) != []


def test_left_lines_printed_and_in_json(tmp_path, capsys):
    import json
    from fieldkit.icons import iconkit
    src = tmp_path / "b"
    src.mkdir()
    (src / "wordmark.svg").write_text("<svg/>")
    art = tmp_path / "art"
    art.mkdir()
    emblem().save(art / "logo.png")
    iconkit.main(["crisp", "start", str(art), "--out", str(tmp_path / "o"), "--branding", str(src)])
    assert "LEFT wordmark.svg: " in capsys.readouterr().out
    iconkit.main(["crisp", "start", str(art), "--out", str(tmp_path / "o2"), "--branding", str(src), "--json"])
    assert json.loads(capsys.readouterr().out)["branding"]["left"][0][0] == "wordmark.svg"


def test_svg_only_folder_is_rasterised_never_offers_a_model(tmp_path, monkeypatch):
    art = tmp_path / "art"
    art.mkdir()
    (art / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><circle cx="4" cy="4" r="4"/></svg>')

    def fake(svg, out, size=1024):
        emblem(bg=(0, 0, 0, 0)).save(out)
        return str(out)
    monkeypatch.setattr(crisp, "rasterise_svg", fake)
    r = crisp.start(art, tmp_path / "o")
    assert r["mode"] == "own" and r["problems"] == []
    monkeypatch.setattr(crisp, "rasterise_svg", lambda *a, **k: None)      # mutation: no rasteriser
    r = crisp.start(art, tmp_path / "o2")
    assert r["mode"] == "no-rasteriser" and "fieldkit emerge run resvg" in r["say"] and "pip" not in r["say"] and "image model" not in r["say"]
