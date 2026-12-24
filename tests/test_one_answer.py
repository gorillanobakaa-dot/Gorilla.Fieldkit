"""A command gives the answer its page promises, and two commands never answer one question differently (audit 2026-12-24)."""
import json
import re

from fieldkit import aliases, cli, masterplan, wifi
from fieldkit.cookbook import cli as cookbook
from fieldkit.icons import iconkit
from fieldkit.shot import read as shot
from fieldkit.wifi import channelsurvey
from fieldkit.winkb import cli as winkb


def test_a_short_name_is_written_once():
    names = re.findall(r"^  ([\w.-]+):\s", aliases.PUBLIC.read_text(encoding="utf-8").partition("\naliases:")[2], re.M)
    assert len(names) > 100
    assert sorted({n for n in names if names.count(n) > 1}) == [], "the second line of a name silently hides the first"


def test_the_project_brief_reads_the_one_master_plan(monkeypatch):
    row = {"text": "Repair the\nrocket harness", "private": False, "state": "OPEN"}
    monkeypatch.setattr(masterplan, "entries", lambda root=None: {
        "G10.1": row, "G2.1": row, "G3.1": dict(row, state="DONE (PR #1)"), "G4.1": dict(row, private=True),
        "G5.1": dict(row, text="something else")})
    assert cookbook._plan_rows({"plan_words": ["Rocket"]}) == ["G2.1: Repair the rocket harness", "G10.1: Repair the rocket harness"]


def test_win_kb_without_an_index_still_answers_in_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path / "none"))
    assert winkb.main(["find", "createfile", "--json"]) == 3
    said = json.loads(capsys.readouterr().out)
    assert said["results"] == [] and said["next"] == "fieldkit win-kb get"


def test_shot_verdict_can_be_told_the_kind_of_line(monkeypatch, capsys):
    runs = iter([{"file": "a", "complete": True, "download": 20.0, "upload": 15.0},
                 {"file": "b", "complete": True, "download": 200.0, "upload": 15.0}])
    monkeypatch.setattr("fieldkit.shot.speedtest", lambda f: next(runs))
    cli.main(["shot", "verdict", "a.png", "b.png", "--wan", "cellular"])
    said = capsys.readouterr().out
    assert "NOT A FAULT" in said and "CANNOT SAY YET" not in said
    unsaid = shot.verdict([{"file": f, "complete": True, "download": d, "upload": 15.0} for f, d in (("a", 20.0), ("b", 200.0))])
    assert "--wan" in unsaid["next"], "the refusal names the way on"


def test_icon_steps_that_draw_nothing_run_without_pillow(monkeypatch, capsys):
    monkeypatch.setattr(iconkit, "Image", None)
    monkeypatch.setattr(iconkit, "cmd_cache", lambda a: 0)
    assert iconkit.main(["cache"]) == 0
    assert iconkit.main(["frames", "x.ico"]) == 2
    assert "needs Pillow" in capsys.readouterr().out


def test_wifi_doctor_and_wifi_channels_name_the_same_channel():
    rules = {"usable_24": list(range(1, 14)), "regdomain": "GB", "note": ""}
    seen = [("mine", 1, 100), ("a", 1, 80), ("b", 6, 90), ("d", 9, 60)]
    nets = [{"ssid": s, "channel": str(c), "mhz": str(channelsurvey.freq_of(c, "2.4")), "band": "2.4 GHz", "signal": g} for s, c, g in seen]
    advice = wifi.channel_advice(nets, "1", "mine", rules=rules)
    rows, _ = channelsurvey.analyse([channelsurvey.Network(s, c, channelsurvey.freq_of(c, "2.4"), "2.4", g) for s, c, g in seen],
                                    rules=rules, mine={"mine"})
    assert advice["clearest"] == channelsurvey.recommend(rows)["best"].channel == 13
    assert advice["clearest"] in advice["per_channel"] and "mine (100)" not in advice["per_channel"][1]["same_channel"]
