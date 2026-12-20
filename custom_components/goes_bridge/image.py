"""Image entities: the newest frame of each selected satellite or radar product."""

from __future__ import annotations

import logging

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_IMAGE_WIDTH, CONF_IMAGES, DEFAULT_IMAGE_WIDTH
from .coordinator import GoesBridgeConfigEntry, GoesBridgeCoordinator, GoesBridgeError
from .entity import STATION, GoesBridgeEntity
from .forecast import parse_time

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GoesBridgeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create one image entity per product selected in the options."""
    coordinator = entry.runtime_data
    catalog = {img["id"]: img for img in coordinator.data.get("images") or []}
    width = int(entry.options.get(CONF_IMAGE_WIDTH, DEFAULT_IMAGE_WIDTH))
    selected = entry.options.get(CONF_IMAGES, [])

    # Images that were deselected in the options would otherwise linger as unavailable.
    registry = er.async_get(hass)
    wanted = {f"{entry.entry_id}_image_{image_id}" for image_id in selected}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == "image" and entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)

    async_add_entities(
        GoesBridgeImage(hass, coordinator, catalog[image_id], width)
        for image_id in selected
        if image_id in catalog
    )


class GoesBridgeImage(GoesBridgeEntity, ImageEntity):
    """Latest frame of one product, fetched from the service when a new one arrives."""

    _attr_content_type = "image/jpeg"

    def __init__(
        self, hass: HomeAssistant, coordinator: GoesBridgeCoordinator, info: dict, width: int
    ) -> None:
        GoesBridgeEntity.__init__(self, coordinator, STATION, f"image_{info['id']}")
        ImageEntity.__init__(self, hass)
        self._image_id = info["id"]
        self._width = width
        self._attr_name = info["title"]
        self._cached: bytes | None = None
        self._cached_for: str | None = None
        self._timestamp = info.get("timestamp")
        self._set_last_updated()

    def _set_last_updated(self) -> None:
        self._attr_image_last_updated = parse_time(self._timestamp) if self._timestamp else None

    @property
    def available(self) -> bool:
        return super().available and self._timestamp is not None

    @callback
    def _handle_coordinator_update(self) -> None:
        for info in self.coordinator.data.get("images") or []:
            if info["id"] == self._image_id:
                self._timestamp = info.get("timestamp")
                break
        else:
            self._timestamp = None
        self._set_last_updated()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        if self._cached is not None and self._cached_for == self._timestamp:
            return self._cached
        stamp = self._timestamp
        try:
            data = await self.coordinator.client.async_get_image(self._image_id, self._width)
        except GoesBridgeError as err:
            _LOGGER.debug("Could not fetch image %s: %s", self._image_id, err)
            return self._cached
        self._cached, self._cached_for = data, stamp
        return data
