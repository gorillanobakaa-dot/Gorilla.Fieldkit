"""G19.198 part B: the catalog (fieldkit/aiclean/catalog.py) is the one list of where AI tools keep files.
The cleaner profiles may only name home folders the catalog knows; no second list may appear beside them."""
from pathlib import Path

from fieldkit.aiclean import catalog as C
from fieldkit.capture import profiles as P

CAPTURE = Path(P.__file__).parent


def catalog_homes():
    out = set()
    for prov in C.PROVIDERS:
        out.update(t for _o, _r, t in prov["paths"])
    for rows in C.SCRATCH.values():
        out.update(t for _o, t in rows)
    return {t.replace("{HOME}", "{home}").replace("{XDATA}", "{xdata}") for t in out}


def unknown_roots(spec, known):
    bad = []
    for app, prof in spec["profiles"].items():
        for root in prof["roots"]:
            v = root.get("default") or root.get("path") or root.get("base")
            if v and v.startswith("{home}") and not any(
                    c == v or c.startswith(v + "/") or v.startswith(c + "/") for c in known):
                bad.append((app, v))
    return bad


def test_every_profile_home_root_is_in_the_catalog():
    assert len(catalog_homes()) > 500
    assert unknown_roots(P.load_spec(), catalog_homes()) == []


def test_a_profile_root_the_catalog_lacks_is_found():
    spec = {"profiles": {"x": {"roots": [{"default": "{home}/.not-in-any-catalog"}]}}}
    assert unknown_roots(spec, catalog_homes()) == [("x", "{home}/.not-in-any-catalog")]


def test_no_second_profile_list_beside_profiles_yaml():
    others = [p.name for p in CAPTURE.glob("*.yaml")
              if p.name != "profiles.yaml" and "\nprofiles:" in "\n" + p.read_text(encoding="utf-8")]
    assert others == []
