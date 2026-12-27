"""G19.198 part B: the catalog (fieldkit/aiclean/catalog.py) is the one list of where AI tools keep files.
The cleaner profiles may only name home folders the catalog knows; no second list may appear beside them."""
from pathlib import Path

from fieldkit.aiclean import catalog as C
from fieldkit.capture import profiles as P

CAPTURE = Path(P.__file__).parent


def test_every_profile_home_root_is_in_the_catalog():
    assert len(C.known_homes()) > 500
    assert P.roots_outside_catalog() == []


def test_a_profile_root_the_catalog_lacks_is_found():
    spec = {"profiles": {"x": {"roots": [{"default": "{home}/.not-in-any-catalog"}]}}}
    assert P.roots_outside_catalog(spec) == [("x", "{home}/.not-in-any-catalog")]


def test_no_second_profile_list_beside_profiles_yaml():
    others = [p.name for p in CAPTURE.glob("*.yaml")
              if p.name != "profiles.yaml" and "\nprofiles:" in "\n" + p.read_text(encoding="utf-8")]
    assert others == []
