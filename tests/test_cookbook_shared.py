"""G17.115 step 3: a product cookbook calls the shared GitHub and session steps; it never keeps a copy of one."""
import pytest

from fieldkit.cookbook import audit, registry, schema, shared, skeleton, steps
from fieldkit.core.settings import load_yaml

OWN = {"id": "A", "does": "Build it.", "run": "fieldkit emerge run x", "check": "fieldkit emerge status x",
       "systems": ["linux"], "next": "B", "enforced_by": ["gate:emerge-stages"]}


def doc(*calls):
    return {"schema": 1, "project": "p", "procedures": [{"id": "go", "title": "Go", "steps": [dict(OWN), *calls]}]}


def test_a_call_becomes_the_full_step_and_brings_its_values():
    d = shared.expand(doc({"id": "B", "uses": "github/publish", "with": {"tag": "v{v}"}, "systems": ["linux"], "next": None}))
    s = d["procedures"][0]["steps"][1]
    assert s["run"] == "fieldkit ship gh-release v{v} -- --candidate {candidate}" and s["check"].endswith(" v{v}")
    assert s["shared"] == "github/publish" and s["systems"] == ["linux"] and s["id"] == "B" and "uses" not in s
    assert set(d["params"]) == {"candidate"} and set(d["programs"]) == {"git"}
    d["params"]["v"] = "the version"
    assert schema.problems(d, "p") == []


def test_a_product_keeps_its_own_words_and_its_stronger_check():
    d = shared.expand(doc({"id": "B", "uses": "github/merge", "does": "Open the release request.", "check": "fieldkit kpi", "next": None}))
    s = d["procedures"][0]["steps"][1]
    assert (s["does"], s["check"], s["run"]) == ("Open the release request.", "fieldkit kpi", "fieldkit ship push --auto")


@pytest.mark.parametrize("call,why", [
    ({"uses": "github/nothing"}, "does not have"),
    ({"uses": "github/merge", "run": "fieldkit ship push"}, "has no run of its own"),
])
def test_an_unsound_call_is_refused_with_its_reason(call, why):
    bad = schema.problems(shared.expand(doc({"id": "B", "next": None, **call})), "p")
    assert len(bad) == 1 and why in bad[0]


def test_a_typed_copy_of_a_shared_step_is_refused():
    copy = {**OWN, "id": "B", "next": None, "run": "fieldkit ship gh-release v{v} -- --candidate {file}"}
    r = audit.audit(books={"p": doc(copy)})
    assert any("p/go/B: it copies the shared step github/publish" in p for p in r["problems"])
    assert not any("copies" in p for p in audit.audit(books={"p": doc({**copy, "run": "fieldkit ship gh-release v{v} --page x"})})["problems"])


@pytest.mark.parametrize("project", ["debian-kernel", "firefox", "gorilla-opencode", "gorilla-tpfancontrol", "gorilla-web", "fieldkit"])
def test_every_product_reaches_the_merge_through_the_shared_step(project):
    book = steps.load(project)
    change = schema.procedure(book, "new-feature" if project == "gorilla-opencode" else "change")
    assert change["steps"][0]["shared"] == "github/start"
    assert change["steps"][-1]["shared"] == "github/merge" and change["steps"][-1]["next"] is None


def test_a_product_walks_through_the_shared_steps_to_the_end(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path))
    ran = []
    for _ in range(5):
        v = steps.done("firefox", "change", given={"name": "x", "message": "m.txt"}, runner=lambda cmd, **k: ran.append(cmd) or (0, ""))
    assert v["finished"] and len(ran) == 5 and ran[0].endswith("feat/x") and ran[-1] == "fieldkit ship status"
    assert ran[1] == "fieldkit lessons dont design"


def test_a_red_shared_step_stops_the_product_there(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path))
    v = steps.done("firefox", "change", given={"name": "x"}, runner=lambda cmd, **k: (1, "no"))
    assert not v["ok"] and v["after"] is None and steps.view("firefox", "change")["step"] == "C1"


def test_a_new_project_starts_with_the_shared_steps():
    d = shared.expand(load_yaml(skeleton.files("newone", "New", "p", "o/r", "newone")["cookbook.yaml"]))
    assert [s.get("shared") for s in d["procedures"][0]["steps"]] == ["github/start", "github/design", None, "github/merge"]


def test_who_calls_what_is_read_from_the_books():
    who = shared.users({f.parent.name: schema.load(f) for f in registry.PROJECTS.glob("*/cookbook.yaml")})
    assert ("firefox", "change") in who["github/merge"] and all(who.values()), "a shared step nobody calls goes"


def test_every_shared_step_is_whole():
    for name, s in shared.book()["steps"].items():
        assert schema._step_problems(name, {"id": "X", "next": None, **s}, shared.book()["params"], shared.book()["programs"]) == []


@pytest.mark.parametrize("project", ["gorilla-opencode", "gorilla-web"])
def test_a_release_with_installers_proves_an_old_copy_cannot_hide_it(project):
    """2026-12-24: apt has no /usr/local/bin on PATH; two installers left an old copy there, one with a green proof."""
    calls = [s.get("shared") for s in schema.procedure(schema.load(registry.PROJECTS / project / "cookbook.yaml"), "release")["steps"]]
    out = [i for i, c in enumerate(calls) if str(c).startswith("github/publish")]
    assert "github/old-copy" in calls and calls.index("github/old-copy") < out[0]


def test_opencode_proves_the_packages_it_publishes():
    """2026-12-24: the request proved build-deb.sh, the release used build-packages-nfpm.py: 0.1.193 did not install."""
    steps = schema.procedure(schema.load(registry.PROJECTS / "gorilla-opencode" / "cookbook.yaml"), "release")["steps"]
    same = [s for s in steps if "build-packages-nfpm.py" in s["check"] and "installers-proof.yml" in s["check"]]
    assert len(same) == 1 and same[0]["id"] in [s["next"] for s in steps]
