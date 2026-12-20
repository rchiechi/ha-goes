"""Set the integration up in a real Home Assistant core and check what it exposes."""

from homeassistant.components.weather import DOMAIN as WEATHER_DOMAIN, SERVICE_GET_FORECASTS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

import pytest

from custom_components.goes_bridge.coordinator import GoesBridgeError

from .conftest import NOW

WEATHER = "weather.vitality_goes"


async def _setup(hass: HomeAssistant, entry, options=None) -> None:
    entry.add_to_hass(hass)
    if options:
        hass.config_entries.async_update_entry(entry, options=options)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _forecast(hass: HomeAssistant, kind: str) -> list[dict]:
    response = await hass.services.async_call(
        WEATHER_DOMAIN,
        SERVICE_GET_FORECASTS,
        {"entity_id": WEATHER, "type": kind},
        blocking=True,
        return_response=True,
    )
    return response[WEATHER]["forecast"]


@pytest.mark.freeze_time(NOW)
async def test_weather_from_observation(hass: HomeAssistant, client, entry) -> None:
    await hass.config.async_set_time_zone("America/New_York")
    await _setup(hass, entry)
    state = hass.states.get(WEATHER)
    assert state.state == "sunny"
    attrs = state.attributes
    assert attrs["temperature"] == 41
    assert attrs["dew_point"] == 25
    assert attrs["humidity"] == 53
    assert attrs["wind_bearing"] == 225
    assert attrs["wind_speed"] == 8
    assert attrs["pressure"] == 30.17
    assert attrs["temperature_unit"] == "°F"
    assert attrs["forecast_source"] == "satellite"
    assert attrs["forecast_issued"] == "2026-12-20T08:47:00-05:00"
    assert attrs["supported_features"] == 7
    # Airport observation 1.7°F below the forecast at 16:00, faded by half an hour.
    assert attrs["temperature_correction"] == pytest.approx(-1.5, abs=0.05)


@pytest.mark.freeze_time(NOW)
async def test_forecasts(hass: HomeAssistant, client, entry, state) -> None:
    await hass.config.async_set_time_zone("America/New_York")
    await _setup(hass, entry, {"correct_forecast": False})

    hourly = await _forecast(hass, "hourly")
    assert hourly[0]["datetime"] == "2026-12-20T16:00:00Z"
    assert hourly[0]["temperature"] == 43               # 42.7, reported in whole degrees
    assert hourly[0]["condition"] == "sunny"
    assert hourly[0]["wind_bearing"] == 270
    assert "precipitation" not in hourly[0]          # unknown stays absent, not zero
    assert len(hourly) > 140
    night = next(h for h in hourly if h["datetime"] == "2026-12-21T06:00:00Z")
    assert night["condition"] == "clear-night"

    daily = await _forecast(hass, "daily")
    assert len(daily) == 7
    assert (daily[0]["temperature"], daily[0]["templow"]) == (52, 33)
    assert daily[3]["condition"] == "rainy"
    assert daily[3]["precipitation_probability"] == 100
    assert "templow" not in daily[6]

    twice = await _forecast(hass, "twice_daily")
    assert twice[0]["is_daytime"] is True
    assert twice[0]["detailed_description"].startswith("Sunny. Highs in the lower 50s")
    assert twice[1]["is_daytime"] is False


@pytest.mark.freeze_time(NOW)
async def test_local_sensors_and_correction(hass: HomeAssistant, client, entry) -> None:
    hass.states.async_set("sensor.outdoor_temp", "3.5", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.outdoor_humidity", "61", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.wind_dir", "190", {"unit_of_measurement": "°"})
    hass.states.async_set("sensor.wind_speed", "10", {"unit_of_measurement": "km/h"})
    hass.states.async_set("sensor.uv", "2.1", {})
    hass.states.async_set("sensor.broken", "unavailable", {})
    await _setup(
        hass,
        entry,
        {
            "temperature_entity": "sensor.outdoor_temp",
            "humidity_entity": "sensor.outdoor_humidity",
            "wind_bearing_entity": "sensor.wind_dir",
            "wind_speed_entity": "sensor.wind_speed",
            "uv_index_entity": "sensor.uv",
            "pressure_entity": "sensor.broken",
        },
    )
    attrs = hass.states.get(WEATHER).attributes
    assert attrs["temperature"] == 38                                # 3.5°C, whole degrees
    assert attrs["humidity"] == 61
    assert attrs["wind_bearing"] == 190
    assert attrs["wind_speed"] == pytest.approx(6.2, abs=0.05)       # 10 km/h
    assert attrs["uv_index"] == 2.1
    assert attrs["pressure"] == 30.17                                # falls back to the airport
    assert attrs["dew_point"] == 25
    # 38.3°F measured against 44.5°F forecast for 16:30.
    assert attrs["temperature_correction"] == pytest.approx(-6.2, abs=0.05)

    hourly = await _forecast(hass, "hourly")
    at_17 = next(h for h in hourly if h["datetime"] == "2026-12-20T17:00:00Z")
    assert at_17["temperature"] == 41                    # 46.3 - 6.2 * 0.88
    far = next(h for h in hourly if h["datetime"] == "2026-12-23T17:00:00Z")
    assert far["temperature"] == 63                      # untouched 3 days out

    # The entity follows the local sensor between polls of the service.
    hass.states.async_set("sensor.outdoor_temp", "5.0", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER).attributes["temperature"] == 41


@pytest.mark.freeze_time(NOW)
async def test_sensors_and_devices(hass: HomeAssistant, client, entry, state) -> None:
    state["alerts"] = [
        {
            "event": "Severe Thunderstorm Warning", "severity": "warning",
            "headline": "Storm near Springfield", "onset": "2026-12-20T16:00:00Z",
            "expires": "2026-12-20T17:00:00Z", "issued": "2026-12-20T16:00:10Z",
            "product": "SVR", "text": "* Until noon.", "id": "KXYZ.SV.W.0001",
        }
    ]
    state["products"]["observation"]["source"] = "backfill"
    await _setup(hass, entry)

    summary = hass.states.get("sensor.vitality_goes_summary")
    assert summary.state == "2026-12-20T11:51:00+00:00"
    assert summary.attributes["summary"].startswith("A front brings showers")
    zone = hass.states.get("sensor.vitality_goes_zone_forecast")
    assert zone.state.startswith("Today: Sunny.")
    assert "Tonight" in zone.attributes["periods"]
    assert hass.states.get("sensor.vitality_goes_alerts").state == "1"
    alert = hass.states.get("binary_sensor.vitality_goes_alert")
    assert alert.state == "on"
    assert alert.attributes["events"] == ["Severe Thunderstorm Warning"]

    receiver = state["receiver"]
    assert hass.states.get("sensor.vitality_goes_receiver_snr").state == str(receiver["snr"])
    assert hass.states.get("sensor.vitality_goes_receiver_viterbi_ber").state == str(
        receiver["viterbi_ber"]
    )
    assert hass.states.get("binary_sensor.vitality_goes_receiver_receiving").state == "on"
    assert hass.states.get("binary_sensor.vitality_goes_receiver_viterbi_lock").state == "on"
    backfill = hass.states.get("binary_sensor.vitality_goes_receiver_backfill_in_use")
    assert backfill.state == "on"
    assert backfill.attributes["products"] == ["observation"]
    assert hass.states.get("sensor.vitality_goes_receiver_last_file_received").state.startswith(
        "2026-12-20T16:"
    )

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert sorted(d.name for d in devices) == ["Vitality GOES", "Vitality GOES Receiver"]
    # Every entity has a unique id, so all of them can be renamed and disabled in the UI.
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 24
    assert all(e.unique_id.startswith(entry.entry_id) for e in entities)


@pytest.mark.freeze_time(NOW)
async def test_rain_nowcast(hass: HomeAssistant, client, entry, state) -> None:
    await _setup(hass, entry, {"correct_forecast": False})
    chance = hass.states.get("sensor.vitality_goes_rain_probability_next_hour")
    assert chance.state == "80"
    assert chance.attributes["unit_of_measurement"] == "%"
    assert chance.attributes["motion_from_bearing"] == 225
    assert [s["probability"] for s in chance.attributes["steps"]] == [0, 12, 45, 80, 95, 60]
    assert hass.states.get("sensor.vitality_goes_rain_expected_in").state == "44"
    expected = hass.states.get("binary_sensor.vitality_goes_rain_expected")
    assert expected.state == "on"
    assert expected.attributes["expected_in"] == 44
    assert hass.states.get("sensor.vitality_goes_rain_nowcast_radar_time").state == (
        "2026-12-20T16:28:30+00:00"
    )
    # Airport observation 41 °F at 53 %: wet-bulb just under 34 °F.
    kind = hass.states.get("sensor.vitality_goes_precipitation_type")
    assert kind.state == "mixed"
    assert kind.attributes["wet_bulb_temperature"] == pytest.approx(33.8, abs=0.1)

    hourly = await _forecast(hass, "hourly")
    assert hourly[0]["datetime"] == "2026-12-20T16:00:00Z"
    assert [h["precipitation_probability"] for h in hourly[:3]] == [12, 95, 0]
    assert hourly[1]["condition"] == "snowy-rainy"
    assert hourly[2]["condition"] == "sunny"


@pytest.mark.freeze_time(NOW)
async def test_rain_nowcast_with_local_sensors_and_switched_off(
    hass: HomeAssistant, client, entry
) -> None:
    hass.states.async_set("sensor.outdoor_temp", "10", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.outdoor_rh", "85", {"unit_of_measurement": "%"})
    await _setup(
        hass,
        entry,
        {
            "temperature_entity": "sensor.outdoor_temp",
            "humidity_entity": "sensor.outdoor_rh",
            "correct_forecast": False,
            "nowcast_forecast": False,
        },
    )
    assert hass.states.get("sensor.vitality_goes_precipitation_type").state == "rain"
    hass.states.async_set("sensor.outdoor_temp", "0.5", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.vitality_goes_precipitation_type").state == "snow"
    # The sensors still report, the hourly forecast is left alone.
    assert hass.states.get("binary_sensor.vitality_goes_rain_expected").state == "on"
    hourly = await _forecast(hass, "hourly")
    assert [h["precipitation_probability"] for h in hourly[:3]] == [0, 0, 0]


@pytest.mark.freeze_time(NOW)
async def test_no_nowcast(hass: HomeAssistant, client, entry, state) -> None:
    state["nowcast"] = None
    await _setup(hass, entry)
    assert hass.states.get("sensor.vitality_goes_rain_probability_next_hour").state == "unknown"
    assert hass.states.get("sensor.vitality_goes_rain_expected_in").state == "unknown"
    assert hass.states.get("binary_sensor.vitality_goes_rain_expected").state == "unknown"
    hourly = await _forecast(hass, "hourly")
    assert hourly[1]["precipitation_probability"] == 0


@pytest.mark.freeze_time(NOW)
async def test_images(hass: HomeAssistant, client, entry, hass_client) -> None:
    await _setup(hass, entry, {"images": ["fdfc", "missing", "gone"], "image_width": 800})
    image = hass.states.get("image.vitality_goes_full_disk_color")
    assert image.state == "2026-12-20T16:00:21+00:00"
    assert hass.states.get("image.vitality_goes_not_received").state == "unavailable"
    assert hass.states.get("image.vitality_goes_regional_radar") is None     # not selected

    http = await hass_client()
    resp = await http.get("/api/image_proxy/image.vitality_goes_full_disk_color")
    assert resp.status == 200
    assert resp.headers["Content-Type"] == "image/jpeg"
    assert await resp.read() == b"\xff\xd8jpeg"
    client["image"].assert_awaited_once_with("fdfc", 800)
    await http.get("/api/image_proxy/image.vitality_goes_full_disk_color")
    client["image"].assert_awaited_once()                                    # served from cache


@pytest.mark.freeze_time(NOW)
async def test_missing_data_and_outage(hass: HomeAssistant, client, entry, state, freezer) -> None:
    state["observation"] = {"available": False, "time": "2026-12-20T16:00:00Z"}
    state["zone_forecast"] = None
    state["discussion"] = None
    await _setup(hass, entry)
    weather = hass.states.get(WEATHER)
    assert weather.state == "sunny"                       # falls back to the hourly forecast
    assert weather.attributes.get("temperature") is None
    assert "temperature_correction" not in weather.attributes
    assert hass.states.get("sensor.vitality_goes_zone_forecast").state == "unknown"
    assert hass.states.get("sensor.vitality_goes_summary").state == "unknown"

    client["state"].side_effect = GoesBridgeError("connection refused")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER).state == "unavailable"
    client["state"].side_effect = None
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(WEATHER).state == "sunny"


async def test_setup_retries_when_service_is_down(hass: HomeAssistant, client, entry) -> None:
    client["state"].side_effect = GoesBridgeError("connection refused")
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state.name == "SETUP_RETRY"
