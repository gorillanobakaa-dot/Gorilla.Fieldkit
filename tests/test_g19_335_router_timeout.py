"""G19.335: the router hook's limit has a named, dated number; the install writes it; the resident server is the default."""
from fieldkit.autopilot import room
from fieldkit.hookd import client


def test_g19_335_the_router_timeout_is_the_named_measured_number(tmp_path):
    snippet = room.doctor(tmp_path / "settings.json")["snippet"]
    assert snippet["PreToolUse"][0]["hooks"][0]["timeout"] == room.ROUTER_TIMEOUT_S == 15
    assert client.REPLY_S < room.ROUTER_TIMEOUT_S      # the cold path still fits after the resident try fails


def test_g19_335_the_router_is_served_by_the_resident_server():
    assert "fieldkit.autopilot.toolrouter" in client.HOOKS
