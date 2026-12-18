"""Every installer kind requires no_shadow_copy: a new install is never hidden by an old copy."""
import pytest
from fieldkit.method import releasecandidate as rc


def test_every_kind_requires_no_shadow_copy():
    kinds = rc.checklist()
    assert kinds
    for kind, items in kinds.items():
        assert "no_shadow_copy" in items, kind


def test_proof_without_it_is_refused():
    for kind, items in rc.checklist().items():
        proof = {"checks": {i: True for i in items if i != "no_shadow_copy"}}
        with pytest.raises(rc.Refused):
            rc.check_items("t", {"kind": kind}, proof)
