"""The rain nowcast helpers, on the recorded snapshot."""

from datetime import datetime, timedelta, timezone

from custom_components.goes_bridge import nowcast as nc

NOW = datetime(2026, 12, 20, 16, 30, tzinfo=timezone.utc)


def test_probability_and_expected(state):
    nowcast = state["nowcast"]
    assert [s["probability"] for s in nc.steps(nowcast, NOW)] == [0, 12, 45, 80, 95, 60]
    assert nc.probability(nowcast, NOW) == 80                 # steps up to 17:30
    assert nc.probability(nowcast, NOW, window=30) == 12
    assert nc.expected_in(nowcast, NOW) == 44                 # 45% at 17:13:30
    assert nc.expected_in(nowcast, NOW, threshold=90) == 74
    assert nc.expected(nowcast, NOW) is True
    assert nc.raining_now(nowcast, NOW) is False


def test_steps_already_past_are_dropped(state):
    later = NOW + timedelta(minutes=35)
    assert [s["probability"] for s in nc.steps(state["nowcast"], later)] == [45, 80, 95, 60]
    assert nc.expected_in(state["nowcast"], later) == 8


def test_raining_now(state):
    nowcast = state["nowcast"]
    nowcast["current"] = {"dbz": 31, "raining": True}
    assert nc.raining_now(nowcast, NOW) is True
    assert nc.expected_in(nowcast, NOW) == 0
    assert nc.expected(nowcast, NOW) is True
    # The frame is too old to say it is raining now, but its later steps still count.
    assert nc.raining_now(nowcast, NOW + timedelta(minutes=25)) is False


def test_dry_and_missing(state):
    nowcast = state["nowcast"]
    for step in nowcast["steps"]:
        step["probability"] = 5
    assert nc.expected(nowcast, NOW) is False
    assert nc.expected_in(nowcast, NOW) is None
    assert nc.probability(nowcast, NOW) == 5
    assert nc.expected(None, NOW) is None
    assert nc.probability(None, NOW) is None
    stale = NOW + timedelta(minutes=50)
    assert nc.fresh(nowcast, stale) is None
    assert nc.expected(nowcast, stale) is None


def test_steps_without_a_value_are_ignored(state):
    nowcast = state["nowcast"]
    nowcast["steps"][3].update({"probability": None, "dbz": None, "source": None})
    assert nc.probability(nowcast, NOW) == 45


def test_precipitation_type():
    assert abs(nc.wet_bulb(68, 50) - 56.7) < 1.0              # 20 °C, 50 % -> 13.7 °C
    assert nc.precipitation_type(50, 80) == "rain"
    assert nc.precipitation_type(38, 69) == "mixed"           # wet-bulb just above 33 °F
    assert nc.precipitation_type(35, 60) == "snow"            # above freezing, but dry air
    assert nc.precipitation_type(41, 53) == "mixed"
    assert nc.precipitation_type(30, 90) == "snow"
    assert nc.precipitation_type(None, 90) is None


def test_apply_hourly(state):
    hourly = [h for h in state["forecast"]["hourly"] if h["datetime"] >= "2026-12-20T16:00:00Z"]
    out = nc.apply_hourly(hourly, state["nowcast"], NOW, "rain")
    assert [h["precipitation_probability"] for h in out[:3]] == [12, 95, 0]
    assert out[0]["condition"] == "sunny"
    assert out[1]["condition"] == "pouring"                   # 42 dBZ on the way
    assert out[2] == hourly[2]                                # beyond the nowcast: untouched
    assert hourly[1]["precipitation_probability"] == 0        # the input is not modified
    assert nc.apply_hourly(hourly, state["nowcast"], NOW, "snow")[1]["condition"] == "snowy"
    assert nc.apply_hourly(hourly, state["nowcast"], NOW, "mixed")[1]["condition"] == "snowy-rainy"
    assert nc.apply_hourly(hourly, None, NOW, "rain") is hourly


def test_apply_hourly_needs_two_steps_for_a_later_hour(state):
    hourly = [h for h in state["forecast"]["hourly"] if h["datetime"] >= "2026-12-20T16:00:00Z"]
    state["nowcast"]["steps"] = state["nowcast"]["steps"][:3]  # only 17:13 falls in the 17:00 hour
    out = nc.apply_hourly(hourly, state["nowcast"], NOW, "rain")
    assert out[0]["precipitation_probability"] == 12
    assert out[1] == hourly[1]


def test_a_wet_forecast_condition_is_kept(state):
    hourly = [dict(h) for h in state["forecast"]["hourly"] if h["datetime"] >= "2026-12-20T16:00:00Z"]
    hourly[1]["condition"] = "lightning-rainy"
    out = nc.apply_hourly(hourly, state["nowcast"], NOW, "rain")
    assert out[1]["condition"] == "lightning-rainy"
    assert out[1]["precipitation_probability"] == 95
