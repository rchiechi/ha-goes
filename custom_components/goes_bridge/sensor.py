"""Sensors: text products, alerts, product timestamps and receiver statistics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS,
    EntityCategory,
    UnitOfFrequency,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from . import nowcast as nc
from .const import CONF_HUMIDITY, CONF_TEMPERATURE

from .coordinator import GoesBridgeConfigEntry, GoesBridgeCoordinator
from .entity import RECEIVER, STATION, GoesBridgeEntity
from .forecast import parse_time
from .local import local_value

PARALLEL_UPDATES = 0
SOURCES = ["satellite", "backfill"]


def _time(value: str | None) -> datetime | None:
    return parse_time(value) if value else None


def _get(data: dict[str, Any], *path: str) -> Any:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _zone_text(data: dict[str, Any]) -> str | None:
    periods = _get(data, "zone_forecast", "periods") or []
    if not periods:
        return None
    return f"{periods[0]['name']}: {periods[0]['text']}"[:255]


def _zone_attrs(data: dict[str, Any]) -> dict[str, Any]:
    zone = data.get("zone_forecast") or {}
    return {
        "issued": zone.get("issued"),
        "headlines": zone.get("headlines") or [],
        "periods": {p["name"]: p["text"] for p in zone.get("periods") or []},
    }


def _summary_attrs(data: dict[str, Any]) -> dict[str, Any]:
    discussion = data.get("discussion") or {}
    return {
        "summary": discussion.get("summary"),
        "sections": {s["title"]: s["text"] for s in discussion.get("sections") or []},
    }


def _alert_attrs(data: dict[str, Any]) -> dict[str, Any]:
    alerts = data.get("alerts") or []
    return {"events": [a["event"] for a in alerts], "alerts": alerts}


def _rain_attrs(data: dict[str, Any]) -> dict[str, Any]:
    now = dt_util.utcnow()
    nowcast = nc.fresh(data.get("nowcast"), now) or {}
    motion = nowcast.get("motion") or {}
    return {
        "radar_time": nowcast.get("issued"),
        "raining_now": nc.raining_now(nowcast, now) if nowcast else None,
        "motion_speed": motion.get("speed"),
        "motion_from_bearing": motion.get("from_bearing"),
        "steps": [
            {
                "datetime": step["datetime"],
                "probability": step["probability"],
                "reflectivity": step["dbz"],
                "source": step.get("source"),
            }
            for step in nc.steps(nowcast, now)
        ],
    }


@dataclass(frozen=True, kw_only=True)
class GoesSensorDescription(SensorEntityDescription):
    """Describes one sensor."""

    device: str = STATION
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


SENSORS: tuple[GoesSensorDescription, ...] = (
    GoesSensorDescription(
        key="summary",
        translation_key="summary",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _time(_get(d, "discussion", "issued")),
        attrs_fn=_summary_attrs,
    ),
    GoesSensorDescription(
        key="zone_forecast",
        translation_key="zone_forecast",
        value_fn=_zone_text,
        attrs_fn=_zone_attrs,
    ),
    GoesSensorDescription(
        key="alerts",
        translation_key="alerts",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: len(d.get("alerts") or []),
        attrs_fn=_alert_attrs,
    ),
    GoesSensorDescription(
        key="rain_probability",
        translation_key="rain_probability",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: nc.probability(d.get("nowcast"), dt_util.utcnow()),
        attrs_fn=_rain_attrs,
    ),
    GoesSensorDescription(
        key="rain_expected_in",
        translation_key="rain_expected_in",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda d: nc.expected_in(d.get("nowcast"), dt_util.utcnow()),
    ),
    GoesSensorDescription(
        key="nowcast_issued",
        translation_key="nowcast_issued",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _time(_get(d, "nowcast", "issued")),
    ),
    GoesSensorDescription(
        key="forecast_issued",
        translation_key="forecast_issued",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _time(_get(d, "forecast", "issued")),
    ),
    GoesSensorDescription(
        key="observation_time",
        translation_key="observation_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _time(_get(d, "observation", "time")),
    ),
    GoesSensorDescription(
        key="forecast_source",
        translation_key="forecast_source",
        device_class=SensorDeviceClass.ENUM,
        options=SOURCES,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _get(d, "forecast", "source"),
    ),
    GoesSensorDescription(
        key="observation_source",
        translation_key="observation_source",
        device_class=SensorDeviceClass.ENUM,
        options=SOURCES,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _get(d, "observation", "source"),
    ),
    GoesSensorDescription(
        key="snr",
        translation_key="snr",
        device=RECEIVER,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: _get(d, "receiver", "snr"),
    ),
    GoesSensorDescription(
        key="peak_snr",
        translation_key="peak_snr",
        device=RECEIVER,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _get(d, "receiver", "peak_snr"),
    ),
    GoesSensorDescription(
        key="viterbi_ber",
        translation_key="viterbi_ber",
        device=RECEIVER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda d: _get(d, "receiver", "viterbi_ber"),
    ),
    GoesSensorDescription(
        key="frequency_offset",
        translation_key="frequency_offset",
        device=RECEIVER,
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _get(d, "receiver", "frequency_offset"),
    ),
    GoesSensorDescription(
        key="rs_avg",
        translation_key="rs_avg",
        device=RECEIVER,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: _get(d, "receiver", "rs_avg"),
    ),
    GoesSensorDescription(
        key="last_file",
        translation_key="last_file",
        device=RECEIVER,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _time(_get(d, "feed", "last_file")),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoesBridgeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            *(GoesBridgeSensor(coordinator, desc) for desc in SENSORS),
            PrecipitationTypeSensor(coordinator),
        ]
    )


class GoesBridgeSensor(GoesBridgeEntity, SensorEntity):
    """A value read straight from the service snapshot."""

    entity_description: GoesSensorDescription
    # Long forecast and alert texts stay out of the recorder database.
    _unrecorded_attributes = frozenset(
        {"summary", "sections", "periods", "headlines", "alerts", "steps"}
    )

    def __init__(self, coordinator: GoesBridgeCoordinator, desc: GoesSensorDescription) -> None:
        super().__init__(coordinator, desc.device, desc.key)
        self.entity_description = desc

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)


class PrecipitationTypeSensor(GoesBridgeEntity, SensorEntity):
    """Rain, mixed or snow, from the wet-bulb temperature being measured.

    Uses the local temperature and humidity sensors if set, otherwise the airport observation.
    """

    _attr_translation_key = "precipitation_type"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = nc.PRECIPITATION_TYPES

    def __init__(self, coordinator: GoesBridgeCoordinator) -> None:
        super().__init__(coordinator, STATION, "precipitation_type")
        options = coordinator.config_entry.options
        self._entities = {
            key: options[key] for key in (CONF_TEMPERATURE, CONF_HUMIDITY) if options.get(key)
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._entities:
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, list(self._entities.values()), self._changed
                )
            )

    @callback
    def _changed(self, _event: Event[EventStateChangedData]) -> None:
        self.async_write_ha_state()

    def _reading(self, key: str, observed: str) -> float | None:
        value = local_value(self.hass, self._entities.get(key), key)
        if value is None:
            obs = self.coordinator.data.get("observation") or {}
            value = obs.get(observed) if obs.get("available") else None
        return value

    @property
    def _inputs(self) -> tuple[float | None, float | None]:
        return self._reading(CONF_TEMPERATURE, "temperature"), self._reading(
            CONF_HUMIDITY, "humidity"
        )

    @property
    def native_value(self) -> str | None:
        return nc.precipitation_type(*self._inputs)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        temperature, humidity = self._inputs
        if temperature is None or humidity is None:
            return None
        return {
            "wet_bulb_temperature": round(nc.wet_bulb(temperature, humidity), 1),
            "wet_bulb_unit": UnitOfTemperature.FAHRENHEIT,
        }
