"""Base entity: two devices per config entry, the weather station and the receiver."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GoesBridgeCoordinator

STATION = "station"
RECEIVER = "receiver"


class GoesBridgeEntity(CoordinatorEntity[GoesBridgeCoordinator]):
    """Common device and naming setup."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GoesBridgeCoordinator, device: str, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        version = coordinator.data.get("version")
        if device == RECEIVER:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_receiver")},
                name=f"{entry.title} Receiver",
                manufacturer="SatDump",
                model="GOES HRIT receiver",
                entry_type=DeviceEntryType.SERVICE,
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)},
                name=entry.title,
                manufacturer="goes-bridge",
                model="GOES EMWIN weather",
                sw_version=version,
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=coordinator.client.base_url,
            )
