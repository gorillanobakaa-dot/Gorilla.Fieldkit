"""Deterministic time-window parser and multi-horizon ladder (10m -> 10y)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta

_UNIT_SECONDS = {
    "s": 1,
    "sec": 1,
    "secs": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "mins": 60,
    "minute": 60,
    "minutes": 60,
    "h": 3600,
    "hr": 3600,
    "hrs": 3600,
    "hour": 3600,
    "hours": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
    "w": 7 * 86400,
    "wk": 7 * 86400,
    "wks": 7 * 86400,
    "week": 7 * 86400,
    "weeks": 7 * 86400,
    "mo": 30 * 86400,
    "mon": 30 * 86400,
    "month": 30 * 86400,
    "months": 30 * 86400,
    "y": 365 * 86400,
    "yr": 365 * 86400,
    "yrs": 365 * 86400,
    "year": 365 * 86400,
    "years": 365 * 86400,
}


@dataclass(frozen=True)
class TimeWindow:
    label: str
    seconds: int

    @property
    def delta(self) -> timedelta:
        return timedelta(seconds=self.seconds)


def parse_window(spec: str) -> TimeWindow:
    """Parse '10m', 'last 20 minutes', '3 hours', '7 days', '10 years', etc."""
    raw = (spec or "").strip().lower()
    if not raw:
        return TimeWindow(label="24h", seconds=86400)

    cleaned = re.sub(r"^(last|past|for|in|the)\s+", "", raw).strip()
    cleaned = re.sub(r"^(last|past)\s+", "", cleaned).strip()

    if cleaned in ("all", "ever", "max"):
        return TimeWindow(label="10y", seconds=10 * 365 * 86400)
    if cleaned in ("now", "moment", "current"):
        return TimeWindow(label="10m", seconds=600)

    m = re.match(r"^(\d+)\s*([a-z]+)$", cleaned)
    if not m:
        raise ValueError(
            f"Could not understand time window '{spec}'. Try '10m', '24h', '7d', '1mo', or '10y'."
        )
    qty = int(m.group(1))
    unit = m.group(2)
    if unit not in _UNIT_SECONDS:
        raise ValueError(f"Unknown time unit '{unit}' in '{spec}'.")
    if qty <= 0:
        raise ValueError("Time window must be greater than zero.")
    return TimeWindow(label=f"{qty}{unit}", seconds=qty * _UNIT_SECONDS[unit])


def describe_period(spec: str) -> str:
    label = parse_window(spec).label
    count, unit = re.fullmatch(r"(\d+)([a-z]+)", label).groups()
    names = {
        1: "second", 60: "minute", 3600: "hour", 86400: "day",
        7 * 86400: "week", 30 * 86400: "month", 365 * 86400: "year",
    }
    name = names[_UNIT_SECONDS[unit]]
    return f"{count} {name}" + ("s" if count != "1" else "")


def build_horizon_ladder() -> list[TimeWindow]:
    """Return the full multi-horizon ladder requested: 10m..60m, 2h..24h, 2d..7d, 1w, 1mo..12mo, 2y..10y."""
    specs = (
        [f"{m}m" for m in (10, 20, 30, 40, 50, 60)]
        + [f"{h}h" for h in range(2, 25)]
        + [f"{d}d" for d in range(2, 8)]
        + ["1w"]
        + [f"{mo}mo" for mo in range(1, 13)]
        + [f"{y}y" for y in range(2, 11)]
    )
    return [parse_window(s) for s in specs]
