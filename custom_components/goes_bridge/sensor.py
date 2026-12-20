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
    SIGNAL_STRENGTH_DECIBELS,
    EntityCategory,
    UnitOfFrequency,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GoesBridgeConfigEntry, GoesBridgeCoordinator
from .entity import RECEIVER, STATION, GoesBridgeEntity
from .forecast import parse_time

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
    async_add_entities(GoesBridgeSensor(entry.runtime_data, desc) for desc in SENSORS)


class GoesBridgeSensor(GoesBridgeEntity, SensorEntity):
    """A value read straight from the service snapshot."""

    entity_description: GoesSensorDescription
    # Long forecast and alert texts stay out of the recorder database.
    _unrecorded_attributes = frozenset({"summary", "sections", "periods", "headlines", "alerts"})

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
