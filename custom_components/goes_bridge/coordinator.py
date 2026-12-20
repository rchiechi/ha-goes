"""Polls the goes-bridge service."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import API_VERSION, DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type GoesBridgeConfigEntry = ConfigEntry[GoesBridgeCoordinator]


class GoesBridgeError(Exception):
    """The service could not be reached or answered with something unexpected."""


class GoesBridgeClient:
    """Minimal HTTP client for goes-bridge."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int) -> None:
        self._session = session
        self.base_url = f"http://{host}:{port}"
        self._etag: str | None = None
        self._state: dict[str, Any] | None = None

    async def async_get_state(self) -> dict[str, Any]:
        """Return the current snapshot, reusing the previous one when nothing changed."""
        headers = {"If-None-Match": self._etag} if self._etag and self._state else {}
        try:
            async with asyncio.timeout(15):
                async with self._session.get(
                    f"{self.base_url}/api/v1/state", headers=headers
                ) as resp:
                    if resp.status == 304 and self._state is not None:
                        return self._state
                    if resp.status != 200:
                        raise GoesBridgeError(f"unexpected status {resp.status}")
                    state = await resp.json(content_type=None)
                    etag = resp.headers.get("ETag")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise GoesBridgeError(str(err) or type(err).__name__) from err
        if not isinstance(state, dict) or state.get("api") != API_VERSION:
            raise GoesBridgeError("not a goes-bridge service, or an incompatible version")
        self._state, self._etag = state, etag
        return state

    async def async_get_image(self, image_id: str, width: int) -> bytes:
        """Return the newest frame of an image as JPEG."""
        try:
            async with asyncio.timeout(120):
                async with self._session.get(
                    f"{self.base_url}/api/v1/image/{image_id}", params={"width": str(width)}
                ) as resp:
                    if resp.status != 200:
                        raise GoesBridgeError(f"unexpected status {resp.status}")
                    return await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GoesBridgeError(str(err) or type(err).__name__) from err


class GoesBridgeCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Keeps the latest snapshot from the service."""

    config_entry: GoesBridgeConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GoesBridgeConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL
        )
        self.client = GoesBridgeClient(
            async_get_clientsession(hass), entry.data["host"], entry.data["port"]
        )

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.client.async_get_state()
        except GoesBridgeError as err:
            raise UpdateFailed(f"Error talking to goes-bridge: {err}") from err
