"""Forecast post-processing. No Home Assistant imports, so it can be tested on its own.

The service delivers the National Weather Service point forecast for the nearest forecast
point (usually an airport). `correct` nudges its first hours toward what is being measured
right now: the difference between the measurement and the forecast for the same moment is
added to the forecast and fades out exponentially.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

DECAY_HOURS = 4.0            # the correction is down to ~5% after 12 hours
MAX_CORRECTION = 15.0        # °F; a larger gap is more likely a bad sensor than weather
CORRECTED = ("temperature", "dew_point")


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def relative_humidity(temp_f: float, dew_point_f: float) -> float:
    t = (temp_f - 32.0) / 1.8
    d = (dew_point_f - 32.0) / 1.8
    rh = 100.0 * math.exp(17.625 * d / (243.04 + d)) / math.exp(17.625 * t / (243.04 + t))
    return max(0.0, min(100.0, rh))


def value_at(hourly: list[dict[str, Any]], when: datetime, key: str) -> float | None:
    """Linearly interpolated forecast value at `when`, or None outside the forecast."""
    previous = None
    for entry in hourly:
        time = parse_time(entry["datetime"])
        value = entry.get(key)
        if value is None:
            continue
        if time == when:
            return float(value)
        if time > when:
            if previous is None:
                return None
            p_time, p_value = previous
            frac = (when - p_time) / (time - p_time)
            return p_value + (value - p_value) * frac
        previous = (time, float(value))
    return None


def offsets(
    hourly: list[dict[str, Any]], observed: dict[str, float | None], observed_at: datetime
) -> dict[str, float]:
    """Measured minus forecast, per corrected quantity, at the time of the measurement."""
    out: dict[str, float] = {}
    for key in CORRECTED:
        measured = observed.get(key)
        if measured is None:
            continue
        expected = value_at(hourly, observed_at, key)
        if expected is None:
            continue
        delta = measured - expected
        if abs(delta) <= MAX_CORRECTION:
            out[key] = delta
    return out


def weight(when: datetime, reference: datetime) -> float:
    hours = (when - reference) / timedelta(hours=1)
    return math.exp(-max(hours, 0.0) / DECAY_HOURS)


def correct(
    forecast: dict[str, Any], deltas: dict[str, float], reference: datetime
) -> dict[str, list[dict[str, Any]]]:
    """Return corrected copies of the hourly, daily and twice-daily forecasts."""
    original = forecast.get("hourly") or []
    hourly = [dict(entry) for entry in original]
    for entry in hourly:
        fade = weight(parse_time(entry["datetime"]), reference)
        t_shift = deltas.get("temperature", 0.0) * fade
        if entry.get("temperature") is not None:
            entry["temperature"] = round(entry["temperature"] + t_shift, 1)
        if entry.get("apparent_temperature") is not None:
            entry["apparent_temperature"] = round(entry["apparent_temperature"] + t_shift, 1)
        if entry.get("dew_point") is not None:
            dew = entry["dew_point"] + deltas.get("dew_point", 0.0) * fade
            if entry.get("temperature") is not None:
                dew = min(dew, entry["temperature"])
                if deltas:
                    entry["humidity"] = round(relative_humidity(entry["temperature"], dew))
            entry["dew_point"] = round(dew, 1)

    t_delta = deltas.get("temperature", 0.0)

    def extreme_shift(start: datetime, end: datetime, pick) -> float:
        """Correction at the hour of the period's forecast maximum or minimum."""
        inside = [e for e in original
                  if start <= parse_time(e["datetime"]) < end and e.get("temperature") is not None]
        if not inside or not t_delta:
            return 0.0
        peak = pick(inside, key=lambda e: e["temperature"])
        peak_time = parse_time(peak["datetime"])
        if peak_time < reference:          # already happened: nothing left to correct
            return 0.0
        return t_delta * weight(peak_time, reference)

    daily = [dict(entry) for entry in forecast.get("daily") or []]
    for entry in daily:
        start = parse_time(entry["datetime"])
        if entry.get("temperature") is not None:
            shift = extreme_shift(start + timedelta(hours=6), start + timedelta(hours=24), max)
            entry["temperature"] = round(entry["temperature"] + shift, 1)
        if entry.get("templow") is not None:
            shift = extreme_shift(start + timedelta(hours=18), start + timedelta(hours=36), min)
            entry["templow"] = round(entry["templow"] + shift, 1)

    twice = [dict(entry) for entry in forecast.get("twice_daily") or []]
    for entry in twice:
        start = parse_time(entry["datetime"])
        if entry.get("temperature") is not None:
            pick = max if entry.get("is_daytime") else min
            shift = extreme_shift(start, start + timedelta(hours=12), pick)
            entry["temperature"] = round(entry["temperature"] + shift, 1)
    return {"hourly": hourly, "daily": daily, "twice_daily": twice}


def upcoming(
    forecasts: dict[str, list[dict[str, Any]]], now: datetime
) -> dict[str, list[dict[str, Any]]]:
    """Drop the parts of each forecast that are already over."""
    hour = now.replace(minute=0, second=0, microsecond=0)
    return {
        "hourly": [e for e in forecasts["hourly"] if parse_time(e["datetime"]) >= hour],
        "daily": [e for e in forecasts["daily"]
                  if parse_time(e["datetime"]) + timedelta(hours=24) > now],
        "twice_daily": [e for e in forecasts["twice_daily"]
                        if parse_time(e["datetime"]) + timedelta(hours=12) > now],
    }
