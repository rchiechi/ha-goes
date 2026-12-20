"""Rain nowcast post-processing. No Home Assistant imports, so it can be tested on its own.

The service follows the radar echoes and reports, for 15-minute steps up to 90 minutes ahead,
the chance of rain at the station. These helpers turn that into the few values the entities
show, decide between rain and snow from the measured wet-bulb temperature, and put the
nowcast into the first hours of the hourly forecast.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

MAX_AGE = timedelta(minutes=45)          # an older radar frame says nothing about the next hour
ALERT_PROBABILITY = 30                   # percent; "rain expected" at or above this
ALERT_WINDOW = 60                        # minutes
LIKELY = 50                              # percent; the hourly condition becomes wet at this
SNOW_BELOW_F = 33.0                      # wet-bulb temperature
MIXED_BELOW_F = 35.5
HEAVY_DBZ = 40
PRECIPITATION_TYPES = ["rain", "mixed", "snow"]
_WET = {"rainy", "pouring", "snowy", "snowy-rainy", "lightning", "lightning-rainy", "hail",
        "exceptional"}
_CONDITION = {"rain": "rainy", "mixed": "snowy-rainy", "snow": "snowy"}


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def fresh(nowcast: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """The nowcast if there is one and its radar frame is recent enough."""
    if not nowcast or not nowcast.get("issued"):
        return None
    return nowcast if now - _time(nowcast["issued"]) <= MAX_AGE else None


def steps(nowcast: dict[str, Any] | None, now: datetime) -> list[dict[str, Any]]:
    """Steps that are still ahead and have a value."""
    current = fresh(nowcast, now)
    if current is None:
        return []
    return [
        {**step, "time": _time(step["datetime"])}
        for step in current.get("steps") or []
        if step.get("probability") is not None and _time(step["datetime"]) > now
    ]


def raining_now(nowcast: dict[str, Any] | None, now: datetime) -> bool:
    """Rain over the station on a radar frame no older than about one frame interval."""
    current = fresh(nowcast, now)
    if current is None or now - _time(current["issued"]) > timedelta(minutes=20):
        return False
    return bool((current.get("current") or {}).get("raining"))


def probability(nowcast: dict[str, Any] | None, now: datetime,
                window: int = ALERT_WINDOW) -> int | None:
    """Highest chance of rain within the next `window` minutes."""
    ahead = steps(nowcast, now)
    if not ahead:
        return None
    limit = now + timedelta(minutes=window)
    inside = [step["probability"] for step in ahead if step["time"] <= limit]
    return max(inside) if inside else None


def expected_in(nowcast: dict[str, Any] | None, now: datetime,
                threshold: int = ALERT_PROBABILITY) -> int | None:
    """Minutes until rain is first expected; 0 while it rains; None when none is in sight."""
    if raining_now(nowcast, now):
        return 0
    for step in steps(nowcast, now):
        if step["probability"] >= threshold:
            return max(0, round((step["time"] - now) / timedelta(minutes=1)))
    return None


def expected(nowcast: dict[str, Any] | None, now: datetime) -> bool | None:
    """Rain now or likely within the alert window; None without a usable nowcast."""
    if fresh(nowcast, now) is None:
        return None
    if raining_now(nowcast, now):
        return True
    chance = probability(nowcast, now)
    return chance is not None and chance >= ALERT_PROBABILITY


def wet_bulb(temp_f: float, humidity: float) -> float:
    """Wet-bulb temperature in °F (Stull 2011), good to about 1 °F in ordinary weather."""
    t = (temp_f - 32.0) / 1.8
    rh = max(5.0, min(99.0, humidity))
    tw = (t * math.atan(0.151977 * math.sqrt(rh + 8.313659)) + math.atan(t + rh)
          - math.atan(rh - 1.676331) + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh)
          - 4.686035)
    return tw * 1.8 + 32.0


def precipitation_type(temp_f: float | None, humidity: float | None) -> str | None:
    """What would reach the ground: falling snow survives while the wet-bulb is near freezing."""
    if temp_f is None or humidity is None:
        return None
    value = wet_bulb(temp_f, humidity)
    if value <= SNOW_BELOW_F:
        return "snow"
    return "mixed" if value <= MIXED_BELOW_F else "rain"


def apply_hourly(hourly: list[dict[str, Any]], nowcast: dict[str, Any] | None, now: datetime,
                 kind: str | None) -> list[dict[str, Any]]:
    """Replace the chance of precipitation of the hours the nowcast covers.

    An hour is covered when at least two steps fall inside it, or one for the hour already
    under way. A covered hour with rain likely also gets a wet condition.
    """
    ahead = steps(nowcast, now)
    if not ahead:
        return hourly
    this_hour = now.replace(minute=0, second=0, microsecond=0)
    out = []
    for entry in hourly:
        start = _time(entry["datetime"])
        inside = [s for s in ahead if start <= s["time"] < start + timedelta(hours=1)]
        if len(inside) < (1 if start == this_hour else 2):
            out.append(entry)
            continue
        entry = dict(entry)
        chance = max(s["probability"] for s in inside)
        entry["precipitation_probability"] = chance
        if chance >= LIKELY and entry.get("condition") not in _WET:
            heavy = max(s.get("dbz") or 0 for s in inside) >= HEAVY_DBZ
            entry["condition"] = "pouring" if heavy and kind in (None, "rain") \
                else _CONDITION.get(kind or "rain", "rainy")
        out.append(entry)
    return out
