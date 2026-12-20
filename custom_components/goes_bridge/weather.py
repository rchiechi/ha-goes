"""Weather entity: current conditions plus daily, twice-daily and hourly forecasts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.weather import (
    Forecast,
    WeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfLength,
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import (
    PressureConverter,
    SpeedConverter,
    TemperatureConverter,
)

from . import forecast as fc
from .const import (
    CONF_APPARENT_TEMPERATURE,
    CONF_CORRECT_FORECAST,
    CONF_DEW_POINT,
    CONF_HUMIDITY,
    CONF_PRESSURE,
    CONF_TEMPERATURE,
    CONF_UV_INDEX,
    CONF_WIND_BEARING,
    CONF_WIND_GUST,
    CONF_WIND_SPEED,
    LOCAL_MAX_AGE,
    LOCAL_SENSORS,
    OBSERVATION_MAX_AGE,
)
from .coordinator import GoesBridgeConfigEntry, GoesBridgeCoordinator
from .entity import STATION, GoesBridgeEntity

PARALLEL_UPDATES = 0

# Service forecast key -> Home Assistant forecast key.
_FORECAST_KEYS = {
    "datetime": "datetime",
    "condition": "condition",
    "temperature": "native_temperature",
    "templow": "native_templow",
    "apparent_temperature": "native_apparent_temperature",
    "dew_point": "native_dew_point",
    "humidity": "humidity",
    "wind_speed": "native_wind_speed",
    "wind_gust": "native_wind_gust_speed",
    "wind_bearing": "wind_bearing",
    "cloud_coverage": "cloud_coverage",
    "precipitation_probability": "precipitation_probability",
    "precipitation": "native_precipitation",
    "is_daytime": "is_daytime",
    "detailed_description": "detailed_description",
}
_CONVERTERS = {
    CONF_TEMPERATURE: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_DEW_POINT: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_APPARENT_TEMPERATURE: (TemperatureConverter, UnitOfTemperature.FAHRENHEIT),
    CONF_PRESSURE: (PressureConverter, UnitOfPressure.INHG),
    CONF_WIND_SPEED: (SpeedConverter, UnitOfSpeed.MILES_PER_HOUR),
    CONF_WIND_GUST: (SpeedConverter, UnitOfSpeed.MILES_PER_HOUR),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoesBridgeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the weather entity."""
    async_add_entities([GoesBridgeWeather(entry.runtime_data)])


class GoesBridgeWeather(GoesBridgeEntity, WeatherEntity):
    """Conditions and forecasts received over GOES."""

    _attr_name = None
    _attr_attribution = "National Weather Service products received via GOES EMWIN"
    _attr_native_temperature_unit = UnitOfTemperature.FAHRENHEIT
    _attr_native_pressure_unit = UnitOfPressure.INHG
    _attr_native_wind_speed_unit = UnitOfSpeed.MILES_PER_HOUR
    _attr_native_visibility_unit = UnitOfLength.MILES
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.INCHES
    _attr_supported_features = (
        WeatherEntityFeature.FORECAST_DAILY
        | WeatherEntityFeature.FORECAST_HOURLY
        | WeatherEntityFeature.FORECAST_TWICE_DAILY
    )

    def __init__(self, coordinator: GoesBridgeCoordinator) -> None:
        super().__init__(coordinator, STATION, "weather")
        options = coordinator.config_entry.options
        self._local = {key: options[key] for key in LOCAL_SENSORS if options.get(key)}
        self._correct = options.get(CONF_CORRECT_FORECAST, True)
        self._forecasts: dict[str, list[dict[str, Any]]] = {}
        self._correction: dict[str, float] = {}
        self._rebuild()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._local:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, list(self._local.values()), self._local_changed
                )
            )
            self._rebuild()

    @callback
    def _local_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._rebuild()
        super()._handle_coordinator_update()
        self.hass.async_create_task(self.async_update_listeners(None))

    # ------------------------------------------------------------------ inputs
    def _local_value(self, key: str) -> float | None:
        """Reading of a configured local sensor in this entity's native unit."""
        entity_id = self._local.get(key)
        if entity_id is None or self.hass is None:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        if dt_util.utcnow() - state.last_reported > LOCAL_MAX_AGE:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        converter = _CONVERTERS.get(key)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if converter and unit and unit != converter[1]:
            try:
                value = converter[0].convert(value, unit, converter[1])
            except Exception:  # noqa: BLE001 - an unknown unit: do not guess
                return None
        return value

    @property
    def _observation(self) -> dict[str, Any]:
        obs = self.coordinator.data.get("observation") or {}
        return obs if obs.get("available") else {}

    def _current(self, key: str, observed: str) -> float | None:
        value = self._local_value(key)
        return value if value is not None else self._observation.get(observed)

    # ------------------------------------------------------------------ forecast
    def _rebuild(self) -> None:
        """Recompute the corrected forecasts from the newest snapshot and measurements."""
        forecast = self.coordinator.data.get("forecast") or {}
        hourly = forecast.get("hourly") or []
        now = dt_util.utcnow()
        deltas: dict[str, float] = {}
        reference = now
        if self._correct and hourly:
            observed = {
                "temperature": self._local_value(CONF_TEMPERATURE),
                "dew_point": self._local_value(CONF_DEW_POINT),
            }
            obs = self._observation
            if obs.get("time"):
                obs_time = fc.parse_time(obs["time"])
                if now - obs_time <= OBSERVATION_MAX_AGE:
                    # Without a local sensor, fall back to the airport observation, compared
                    # with the forecast for the time it was taken.
                    remote = fc.offsets(hourly, obs, obs_time)
                    for key in list(observed):
                        if observed[key] is None and key in remote:
                            deltas[key] = remote[key] * fc.weight(now, obs_time)
            deltas = {**deltas, **fc.offsets(hourly, observed, now)}
        self._correction = deltas
        self._forecasts = fc.upcoming(fc.correct(forecast, deltas, reference), now)

    def _forecast(self, kind: str) -> list[Forecast] | None:
        entries = self._forecasts.get(kind)
        if not entries:
            return None
        return [
            {_FORECAST_KEYS[k]: v for k, v in entry.items() if k in _FORECAST_KEYS and v is not None}
            for entry in entries
        ]

    async def async_forecast_daily(self) -> list[Forecast] | None:
        return self._forecast("daily")

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        return self._forecast("hourly")

    async def async_forecast_twice_daily(self) -> list[Forecast] | None:
        return self._forecast("twice_daily")

    # ------------------------------------------------------------------ state
    @property
    def condition(self) -> str | None:
        condition = self._observation.get("condition")
        if condition is None:
            hourly = self._forecasts.get("hourly")
            condition = hourly[0].get("condition") if hourly else None
        return condition

    @property
    def native_temperature(self) -> float | None:
        return self._current(CONF_TEMPERATURE, "temperature")

    @property
    def native_apparent_temperature(self) -> float | None:
        return self._local_value(CONF_APPARENT_TEMPERATURE)

    @property
    def native_dew_point(self) -> float | None:
        return self._current(CONF_DEW_POINT, "dew_point")

    @property
    def humidity(self) -> float | None:
        return self._current(CONF_HUMIDITY, "humidity")

    @property
    def native_pressure(self) -> float | None:
        return self._current(CONF_PRESSURE, "pressure")

    @property
    def native_wind_speed(self) -> float | None:
        return self._current(CONF_WIND_SPEED, "wind_speed")

    @property
    def native_wind_gust_speed(self) -> float | None:
        return self._current(CONF_WIND_GUST, "wind_gust")

    @property
    def wind_bearing(self) -> float | None:
        return self._current(CONF_WIND_BEARING, "wind_bearing")

    @property
    def native_visibility(self) -> float | None:
        return self._observation.get("visibility")

    @property
    def uv_index(self) -> float | None:
        return self._local_value(CONF_UV_INDEX)

    @property
    def cloud_coverage(self) -> float | None:
        hourly = self._forecasts.get("hourly")
        return hourly[0].get("cloud_coverage") if hourly else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        forecast = data.get("forecast") or {}
        obs = self._observation
        attrs: dict[str, Any] = {
            "forecast_issued": _local_iso(forecast.get("issued")),
            "forecast_source": forecast.get("source"),
            "forecast_point": (forecast.get("point") or {}).get("name"),
            "observation_time": _local_iso(obs.get("time")),
            "observation_station": obs.get("station"),
            "pressure_trend": obs.get("pressure_trend"),
        }
        if "temperature" in self._correction:
            attrs["temperature_correction"] = round(self._correction["temperature"], 1)
        return {k: v for k, v in attrs.items() if v is not None}


def _local_iso(value: str | None) -> str | None:
    if not value:
        return None
    parsed: datetime = fc.parse_time(value)
    return dt_util.as_local(parsed).isoformat()
