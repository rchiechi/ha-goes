"""Config and options flows."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_CORRECT_FORECAST,
    CONF_IMAGE_WIDTH,
    CONF_NOWCAST_FORECAST,
    CONF_IMAGES,
    DEFAULT_IMAGE_WIDTH,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DOMAIN,
    LOCAL_SENSORS,
)
from .coordinator import GoesBridgeClient, GoesBridgeConfigEntry, GoesBridgeError


def _connection_schema(defaults: dict[str, Any], with_name: bool) -> vol.Schema:
    fields: dict[Any, Any] = {
        vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
        vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
    }
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME))] = str
    return vol.Schema(fields)


class GoesBridgeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask where the goes-bridge service runs and check that it answers."""

    VERSION = 1

    async def _probe(self, host: str, port: int) -> dict[str, Any]:
        client = GoesBridgeClient(async_get_clientsession(self.hass), host, port)
        return await client.async_get_state()

    @staticmethod
    def _station_id(state: dict[str, Any]) -> str:
        location = state.get("location") or {}
        return f"{location.get('office', '')}_{location.get('zone', '')}".lower()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                state = await self._probe(host, user_input[CONF_PORT])
            except GoesBridgeError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(self._station_id(state))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip() or DEFAULT_NAME,
                    data={CONF_HOST: host, CONF_PORT: user_input[CONF_PORT]},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_connection_schema(user_input or {}, with_name=True),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                state = await self._probe(host, user_input[CONF_PORT])
            except GoesBridgeError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(self._station_id(state))
                self._abort_if_unique_id_mismatch(reason="different_station")
                return self.async_update_reload_and_abort(
                    entry, data={CONF_HOST: host, CONF_PORT: user_input[CONF_PORT]}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(user_input or dict(entry.data), with_name=False),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: GoesBridgeConfigEntry) -> GoesBridgeOptionsFlow:
        return GoesBridgeOptionsFlow()


class GoesBridgeOptionsFlow(OptionsFlowWithReload):
    """Local sensors, forecast correction and which images to expose."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            # A cleared entity selector is simply absent from the input.
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        coordinator = getattr(self.config_entry, "runtime_data", None)
        catalog = (coordinator.data.get("images") or []) if coordinator else []
        image_choices = [
            selector.SelectOptionDict(value=img["id"], label=f"{img['category']}: {img['title']}")
            for img in catalog
        ]
        # Keep selections that are not in the catalogue right now (service restarting).
        known = {img["id"] for img in catalog}
        image_choices += [
            selector.SelectOptionDict(value=image_id, label=image_id)
            for image_id in options.get(CONF_IMAGES, [])
            if image_id not in known
        ]

        fields: dict[Any, Any] = {}
        for key in LOCAL_SENSORS:
            suggested = {"suggested_value": options[key]} if options.get(key) else {}
            fields[vol.Optional(key, description=suggested)] = selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["sensor", "input_number", "number"])
            )
        fields[
            vol.Required(CONF_CORRECT_FORECAST, default=options.get(CONF_CORRECT_FORECAST, True))
        ] = selector.BooleanSelector()
        fields[
            vol.Required(CONF_NOWCAST_FORECAST, default=options.get(CONF_NOWCAST_FORECAST, True))
        ] = selector.BooleanSelector()
        fields[vol.Optional(CONF_IMAGES, default=options.get(CONF_IMAGES, []))] = (
            selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=image_choices,
                    multiple=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )
        )
        fields[
            vol.Required(CONF_IMAGE_WIDTH, default=options.get(CONF_IMAGE_WIDTH, DEFAULT_IMAGE_WIDTH))
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=256, max=4096, step=64, mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="px",
            )
        )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))
