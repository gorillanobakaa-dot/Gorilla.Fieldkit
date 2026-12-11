"""User configuration (config.json next to the harness)."""

import json

from . import CONFIG_PATH

DEFAULTS = {
    "topology": "extend",             # extend | clone | external | leave
    "profile": "balanced",            # balanced | clarity | speed | media | safe | keep
    "source_max_tmds_mhz": None,      # laptop HDMI port limit; None = auto (HDMI 1.4 = 340)
    "hold_seconds": 20,               # stability check after a repair
    "max_driver_restarts_per_hour": 3,
    "agent_poll_seconds": 5,
    "agent_enforce_topology": True,   # agent puts the topology back if it changes
    "confirm_new_mode_seconds": 15,   # interactive: auto-revert if you don't confirm the picture
    "tv_ip": None,                    # fixed TV IP if discovery can't find it
    "tv_link": None,                  # "wired" | "wifi" - how the TV reaches the laptop (set by the wizard)
    "hotspot_for_tv": False,          # agent keeps the laptop hotspot on while the TV is on the cable
                                      # (set to True by the Wi-Fi wizard once the TV has joined)
}


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        save(cfg)
    return cfg


def save(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
