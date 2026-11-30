"""Skills on demand (owner, 2026-11-30): find, load, the recent window, and a drift check that can fail."""
import datetime as dt
import json

from fieldkit.skills import ondemand

DATA = {"stub": "fieldkit-find-skills", "always_full": ["fieldkit-find-skills"], "window_minutes": 30,
        "others": [], "stub_dirs": [".gemini/skills"]}


def mk(root, name, desc):
    (root / name).mkdir(parents=True)
    (root / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\nbody of {name}\n",
                                          encoding="utf-8")


def settings(home, state):
    (home / ".claude" / "settings.json").write_text(json.dumps({"skillOverrides": {"big": state}}), encoding="utf-8")


def test_check_passes_when_names_only_and_fails_when_the_list_grows_back(tmp_path):
    mk(tmp_path / ".claude" / "skills", "big", "d" * 400)
    mk(tmp_path / ".gemini" / "skills", "fieldkit-find-skills", "find")
    settings(tmp_path, "name-only")
    assert not any(r["findings"] for r in ondemand.check(DATA, home=tmp_path, used=set()))
    settings(tmp_path, "on")
    mk(tmp_path / ".gemini" / "skills", "big", "d" * 400)
    rows = {r["agent"]: r for r in ondemand.check(DATA, home=tmp_path, used=set())}
    assert rows["claude-code"]["findings"] and rows[".gemini/skills"]["findings"]
    assert rows["claude-code"]["tokens"] >= 100
    assert not ondemand.check(DATA, home=tmp_path, used={"big"})[0]["findings"]     # used in the window: allowed


def test_find_and_load(tmp_path, capsys):
    mk(tmp_path / ".claude" / "skills", "zz-only-here", "recycle the zebra folders")
    cat = ondemand.catalog(home=tmp_path, repo=[])
    assert ondemand.find(["zebra"], cat)[0][0] == "zz-only-here"
    assert ondemand.main(["load", "zz-only-here", "--home", str(tmp_path)]) == 0
    assert "body of zz-only-here" in capsys.readouterr().out
    assert ondemand.main(["load", "nope", "--home", str(tmp_path)]) == 1


def test_recent_window(tmp_path):
    now = dt.datetime.now(dt.timezone.utc)
    d = tmp_path / ".claude" / "projects" / "p"
    d.mkdir(parents=True)
    rows = [{"timestamp": (now - dt.timedelta(minutes=m)).isoformat(),
             "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": n}}]}
            for m, n in ((5, "fresh"), (90, "stale"))]
    (d / "s.jsonl").write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in rows), encoding="utf-8")
    assert ondemand.recent(30, home=tmp_path, now=now) == {"fresh"}
