"""Tests for the forecast correction, which has no Home Assistant dependencies."""

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.goes_bridge import forecast as fc

NOW = datetime(2026, 12, 20, 16, 30, tzinfo=timezone.utc)


def test_value_at_interpolates(state):
    hourly = state["forecast"]["hourly"]
    assert fc.value_at(hourly, NOW.replace(minute=0), "temperature") == 42.7
    assert fc.value_at(hourly, NOW, "temperature") == pytest.approx(44.5)
    assert fc.value_at(hourly, NOW - timedelta(days=2), "temperature") is None
    assert fc.value_at(hourly, NOW + timedelta(days=30), "temperature") is None


def test_offsets(state):
    hourly = state["forecast"]["hourly"]
    deltas = fc.offsets(hourly, {"temperature": 38.0, "dew_point": None}, NOW)
    assert deltas == {"temperature": pytest.approx(-6.5)}
    # A wildly different reading is treated as a broken sensor.
    assert fc.offsets(hourly, {"temperature": 90.0}, NOW) == {}


def test_correction_fades(state):
    forecast = state["forecast"]
    out = fc.correct(forecast, {"temperature": -6.0}, NOW)
    by_time = {e["datetime"]: e for e in out["hourly"]}
    original = {e["datetime"]: e for e in forecast["hourly"]}

    def shift(stamp):
        return by_time[stamp]["temperature"] - original[stamp]["temperature"]

    assert shift("2026-12-20T17:00:00Z") == pytest.approx(-6.0 * 0.8825, abs=0.06)
    assert shift("2026-12-20T20:00:00Z") == pytest.approx(-6.0 * 0.417, abs=0.06)
    assert abs(shift("2026-12-22T17:00:00Z")) < 0.06
    assert forecast["hourly"][2]["temperature"] == 46.3          # the input is not modified


def test_correction_keeps_dew_point_below_temperature(state):
    out = fc.correct(state["forecast"], {"temperature": -10.0, "dew_point": 10.0}, NOW)
    for entry in out["hourly"]:
        assert entry["dew_point"] <= entry["temperature"]
        assert 0 <= entry["humidity"] <= 100


def test_daily_extremes_follow_the_correction(state):
    forecast = state["forecast"]
    out = fc.correct(forecast, {"temperature": -6.0}, NOW)
    # Today's high (around 21Z) is still ahead and moves most; later days hardly at all.
    assert out["daily"][0]["temperature"] == pytest.approx(52 - 6.0 * 0.3247, abs=0.1)
    # Tonight's low is ~20 hours away, where almost nothing of the correction is left.
    assert out["daily"][0]["templow"] == pytest.approx(forecast["daily"][0]["templow"], abs=0.1)
    assert out["daily"][3]["temperature"] == forecast["daily"][3]["temperature"]
    assert out["twice_daily"][0]["temperature"] == out["daily"][0]["temperature"]


def test_no_correction_is_a_copy(state):
    forecast = state["forecast"]
    out = fc.correct(forecast, {}, NOW)
    assert out["hourly"] == forecast["hourly"]
    assert out["daily"] == forecast["daily"]


def test_upcoming(state):
    out = fc.upcoming(fc.correct(state["forecast"], {}, NOW), NOW)
    assert out["hourly"][0]["datetime"] == "2026-12-20T16:00:00Z"
    assert out["daily"][0]["datetime"] == "2026-12-20T05:00:00Z"
    assert out["twice_daily"][0]["datetime"] == "2026-12-20T12:00:00Z"
    later = fc.upcoming(fc.correct(state["forecast"], {}, NOW), NOW + timedelta(hours=20))
    assert later["daily"][0]["datetime"] == "2026-12-21T05:00:00Z"
    assert later["twice_daily"][0]["datetime"] == "2026-12-21T12:00:00Z"
