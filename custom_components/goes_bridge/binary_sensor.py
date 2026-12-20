"""Binary sensors: active alert, rain expected, receiver lock states, feed health."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import nowcast as nc

from .coordinator import GoesBridgeConfigEntry, GoesBridgeCoordinator
from .entity import RECEIVER, STATION, GoesBridgeEntity

PARALLEL_UPDATES = 0


def _alert_attrs(data: dict[str, Any]) -> dict[str, Any]:
    alerts = data.get("alerts") or []
    return {
        "events": [a["event"] for a in alerts],
        "headline": alerts[0].get("headline") if alerts else None,
        "expires": alerts[0].get("expires") if alerts else None,
    }


def _backfilled(data: dict[str, Any]) -> bool:
    products = data.get("products") or {}
    return any(p and p.get("source") == "backfill" for p in products.values())


def _backfill_attrs(data: dict[str, Any]) -> dict[str, Any]:
    products = data.get("products") or {}
    return {
        "products": sorted(k for k, p in products.items() if p and p.get("source") == "backfill"),
        "last_check": (data.get("backfill") or {}).get("last_run"),
    }


def _rain_attrs(data: dict[str, Any]) -> dict[str, Any]:
    now = dt_util.utcnow()
    nowcast = data.get("nowcast")
    return {
        "expected_in": nc.expected_in(nowcast, now),
        "probability": nc.probability(nowcast, now),
        "raining_now": nc.raining_now(nowcast, now),
    }


@dataclass(frozen=True, kw_only=True)
class GoesBinaryDescription(BinarySensorEntityDescription):
    """Describes one binary sensor."""

    device: str = RECEIVER
    value_fn: Callable[[dict[str, Any]], bool | None]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


BINARY_SENSORS: tuple[GoesBinaryDescription, ...] = (
    GoesBinaryDescription(
        key="alert",
        translation_key="alert",
        device=STATION,
        device_class=BinarySensorDeviceClass.SAFETY,
        value_fn=lambda d: bool(d.get("alerts")),
        attrs_fn=_alert_attrs,
    ),
    GoesBinaryDescription(
        key="rain_expected",
        translation_key="rain_expected",
        device=STATION,
        value_fn=lambda d: nc.expected(d.get("nowcast"), dt_util.utcnow()),
        attrs_fn=_rain_attrs,
    ),
    GoesBinaryDescription(
        key="receiving",
        translation_key="receiving",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: (d.get("feed") or {}).get("receiving"),
    ),
    GoesBinaryDescription(
        key="viterbi_lock",
        translation_key="viterbi_lock",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: (d.get("receiver") or {}).get("viterbi_lock"),
    ),
    GoesBinaryDescription(
        key="deframer_lock",
        translation_key="deframer_lock",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: (d.get("receiver") or {}).get("deframer_lock"),
    ),
    GoesBinaryDescription(
        key="backfill",
        translation_key="backfill",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_backfilled,
        attrs_fn=_backfill_attrs,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoesBridgeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    async_add_entities(GoesBridgeBinarySensor(entry.runtime_data, d) for d in BINARY_SENSORS)


class GoesBridgeBinarySensor(GoesBridgeEntity, BinarySensorEntity):
    """An on/off value read straight from the service snapshot."""

    entity_description: GoesBinaryDescription

    def __init__(self, coordinator: GoesBridgeCoordinator, desc: GoesBinaryDescription) -> None:
        super().__init__(coordinator, desc.device, desc.key)
        self.entity_description = desc

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
