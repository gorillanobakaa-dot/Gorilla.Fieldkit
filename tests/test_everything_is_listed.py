"""Nothing of Fieldkit can exist only on the computer of the person who made it.

Owner, 2 January 2027: a friend's new computer got no Gorilla Trash, no watchers and no tool collections, and nobody had
noticed. The list is fieldkit/portable/manifest.yaml. These tests are red when something is made and not put on it."""
import importlib
import re
from pathlib import Path

import pytest

from fieldkit.core import crossos
from fieldkit.gaps import system
from fieldkit.portable import machine

ROOT = Path(__file__).resolve().parents[1]
DOC = system.manifest()
ROWS = [it for it in DOC["items"] if it["scope"] == "machine"]
CODE = {".py", ".ps1", ".psm1", ".sh", ".cmd", ".bat", ".iss"}
#: words that make something start by itself, or put it in a menu, on any of the three systems
REGISTERS = re.compile(
    r"""schtasks["', ]+/create|register-scheduledtask|systemctl["', ]+--user["', ]+enable|["']systemd-run["']"""
    r"""|launchctl["', ]+(?:load|bootstrap)|createkeyex\(|\\classes\\.*\\shell\\|^[A-Z_]*JOB = \{["']task["']""", re.I | re.M)


def sources():
    for top in ("fieldkit", "kits", "packaging", "hooks"):
        for p in (ROOT / top).rglob("*"):
            if p.suffix.lower() in CODE and "__pycache__" not in p.parts:
                yield p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8", errors="replace")


def unlisted(files, doc=DOC):
    known = {s for it in doc["items"] for s in it.get("sources", ())} | {x["source"] for x in doc["left_out"]}
    return sorted(name for name, text in files if name not in known and REGISTERS.search(text))


def test_whatever_registers_something_with_a_computer_stands_on_the_list():
    lost = unlisted(sources())
    assert not lost, (f"{lost}: this code makes something start by itself or adds a menu entry. Add an item to "
                      "fieldkit/portable/manifest.yaml, so that every new computer gets it, or a `left_out` line that says why not")


@pytest.mark.parametrize("text", [
    'JOB = {"task": "Fieldkit something", "unit": "fieldkit-something"}', 'run(["schtasks", "/Create", "/TN", "x"])',
    "Register-ScheduledTask -TaskName 'x'", '["systemctl", "--user", "enable", "--now", "x.timer"]',
    '["launchctl", "bootstrap", "gui/1", "x"]', 'KEY = r"Software\\Classes\\*\\shell\\Fieldkit.New"'])
def test_a_new_timer_or_menu_that_nobody_listed_is_named(text):
    assert unlisted([("fieldkit/new/thing.py", text)]) == ["fieldkit/new/thing.py"]


def test_every_timer_of_ours_is_set_up_for_everybody_or_left_out_with_a_reason():
    listed = {x["timer"] for x in DOC["items"] + DOC["left_out"] if x.get("timer")}
    found = set()
    for name, text in sources():
        for m in re.finditer(r"""^([A-Z_]+) = \{["']task["']: .*["']unit["']""", text, re.M):
            found.add(f"{name[:-3].replace('/', '.').removesuffix('.__init__')}:{m.group(1)}")
    assert len(found) >= 9 and found == listed


@pytest.mark.parametrize("it", ROWS, ids=lambda it: it["id"])
def test_every_item_of_a_computer_says_all_that_is_needed(it):
    assert all(isinstance(k, str) for k in it), "a bare on or off is read as true or false"
    assert it["check"] in machine.CHECK and set(it["systems"]) <= {"win32", "linux", "darwin"}
    assert it.get("turn_on") or it.get("timer")
    assert len(it["systems"]) == 3 or len(it["why_not"].split()) >= 4, "a system is left out: say why in why_not"
    assert not it.get("needs") or it["needs"] in machine.NEEDS
    assert all((ROOT / s).is_file() for s in it["sources"])
    if it.get("timer"):
        module, name = it["timer"].split(":")
        assert {"task", "unit", "label"} <= set(getattr(importlib.import_module(module), name))


OS_NAME = {"win32": "windows", "linux": "linux", "darwin": "macos"}


@pytest.mark.parametrize("here", OS_NAME)
def test_every_command_of_the_list_runs_on_each_system_it_names(here):
    """The first new Mac got nothing: the card of `portable` named two systems, so the command politely did nothing."""
    asked = [["portable", v] for v in ("check", "apply", "remove", "prove", "rest")] + [["rules", "install"], ["rules", "check"]]
    asked += [it[k][2:] for it in ROWS if here in it["systems"] for k in ("turn_on", "turn_off")
              if it.get(k) and it[k][1] == "fieldkit"]
    refused = [" ".join(c) for c in asked if crossos.decide(c, here=OS_NAME[here])["action"] != "run"]
    assert not refused, f"{refused}: the card in fieldkit/desk/tools.yaml does not name {here}"


def test_every_line_that_is_left_out_has_a_file_and_a_plain_reason():
    for x in DOC["left_out"]:
        assert (ROOT / x["source"]).is_file(), x["source"]
        assert len(x["why"].split()) >= 4 and "later" not in x["why"], x


def test_a_tool_that_asks_for_an_administrator_finds_the_helper_that_ships():
    """Sixteen tools looked for the helper in a folder that only the owner's computer has."""
    for name, text in sources():
        if re.search(r"""["'/\\]Elevate["'/\\]""", text):
            assert re.search(r"""kits["'] / ["']elevate\.py|here / "elevate\.py"|shell_runas|kits import elevate""", text), (
                f"{name} looks for the helper only in the owner's own folder: fall back to fieldkit/kits/elevate.py")
