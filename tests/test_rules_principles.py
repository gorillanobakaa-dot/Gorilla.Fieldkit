"""G15.38: principles come from ONE yaml; generated parts cannot be hand-edited; `rules show` works offline."""
import shutil
from pathlib import Path

from fieldkit import rules_principles as rp

ROOT = Path(rp.__file__).resolve().parents[1]


def _copy(tmp_path):
    for f in (rp.DATA, rp.DOC, rp.VISION):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / f, tmp_path / f)
    return tmp_path


def test_repository_is_in_step():
    assert rp.drift(ROOT) == []


def test_the_improve_and_dual_use_principles_exist():
    assert {"improve", "dual-use"} <= {p["id"] for p in rp.load(ROOT)}


def test_hand_edit_of_the_generated_doc_is_caught(tmp_path):
    r = _copy(tmp_path)
    d = r / rp.DOC
    d.write_text(d.read_text(encoding="utf-8") + "\nhand edit\n", encoding="utf-8")
    assert any("PRINCIPLES.md" in m for m in rp.drift(r))


def test_hand_edit_of_the_vision_block_is_caught(tmp_path):
    r = _copy(tmp_path)
    v = r / rp.VISION
    v.write_text(v.read_text(encoding="utf-8").replace("push back", "push forward", 1), encoding="utf-8")
    assert any("VISION" in m for m in rp.drift(r))


def test_build_repairs_drift(tmp_path):
    r = _copy(tmp_path)
    (r / rp.DOC).write_text("x", encoding="utf-8")
    assert rp.build(r) == "written" and rp.drift(r) == []


def test_missing_field_is_caught(tmp_path):
    r = _copy(tmp_path)
    y = r / rp.DATA
    y.write_text(y.read_text(encoding="utf-8").replace("owner_words:", "owner_wordz:", 1), encoding="utf-8")
    assert any("owner_words" in m for m in rp.drift(r))


def test_show_prints_a_topic_and_the_list(capsys):
    assert rp.main(["show", "improve"]) == 0
    assert "push back" in capsys.readouterr().out
    assert rp.main(["show"]) == 0
    assert rp.main(["show", "zzzz-none"]) == 1


def test_profile_template_is_empty_and_never_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(rp.Path, "home", classmethod(lambda c: tmp_path))
    assert rp.main(["profile"]) == 0
    f = tmp_path / ".fieldkit" / "profile.yaml"
    assert 'language: ""' in f.read_text(encoding="utf-8")
    f.write_text("mine", encoding="utf-8")
    rp.main(["profile"])
    assert f.read_text(encoding="utf-8") == "mine"


def test_shipped_principles_name_no_person_or_machine():
    t = (ROOT / rp.DATA).read_text(encoding="utf-8").lower()
    for word in ("gorillanobak" + "aa", "gorilla no" + " baka", "gorilla" + "1", "roman" + "ian", "va" + "io", "mac" + "book"):
        assert word not in t


def test_fresh_home_install_then_check_is_clean_and_update_stays_clean(tmp_path, monkeypatch):
    """A fresh install, then the same again (an update): every agent file passes `rules check`, under the size limit."""
    from fieldkit import rules
    monkeypatch.setattr(rules, "_which", lambda name: None)
    for p in rules.global_files(tmp_path).values():
        p.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        rules.install_all(home=tmp_path, backup_dir=tmp_path / "bk")
        bad = [x for x in rules.check(home=tmp_path) if not x["ok"] and not x.get("missing")]
        assert bad == []


def test_install_copy_writes_the_principles_for_an_install(tmp_path):
    from fieldkit import rules_principles as rp
    assert rp.install_copy(tmp_path) == "written"
    f = tmp_path / ".fieldkit" / "PRINCIPLES.md"
    assert "## improve:" in f.read_text(encoding="utf-8")
    assert rp.install_copy(tmp_path) == "same"
    f.write_text("stale", encoding="utf-8")
    assert rp.install_copy(tmp_path) == "written"


def test_slice4_universal_principles_ship():
    """G15.38 slice 4: two more universal lessons from the memory inventory reach every install."""
    assert {"refusal-is-not-the-owner", "no-small-caps"} <= {p["id"] for p in rp.load(ROOT)}


def test_personal_profile_value_in_shared_file_is_caught(tmp_path):
    r = _copy(tmp_path)
    home = tmp_path / "home"
    (home / ".fieldkit").mkdir(parents=True)
    (home / ".fieldkit" / "profile.yaml").write_text("language: Zzyzxlandish\n", encoding="utf-8")
    assert rp.profile_leaks(r, home) == []
    d = r / rp.DATA
    d.write_text(d.read_text(encoding="utf-8") + "\n# Zzyzxlandish\n", encoding="utf-8")
    assert any("Zzyzxlandish" in m for m in rp.profile_leaks(r, home))


def test_installed_copy_must_match_the_yaml(tmp_path):
    agent = tmp_path / ".claude" / "CLAUDE.md"
    agent.parent.mkdir(parents=True)
    agent.write_text("x", encoding="utf-8")
    assert any("missing" in m for m in rp.installed_drift(tmp_path, ROOT, [agent]))
    assert rp.install_copy(tmp_path, ROOT) == "written"
    assert rp.installed_drift(tmp_path, ROOT, [agent]) == []
    cp = tmp_path / ".fieldkit" / "PRINCIPLES.md"
    cp.write_text(cp.read_text(encoding="utf-8") + "hand edit\n", encoding="utf-8")
    assert any("not what" in m for m in rp.installed_drift(tmp_path, ROOT, [agent]))


def test_no_agent_file_no_finding(tmp_path):
    assert rp.installed_drift(tmp_path, ROOT, [tmp_path / "none.md"]) == []
