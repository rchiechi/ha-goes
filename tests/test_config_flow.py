"""Config, reconfigure and options flows."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.goes_bridge.const import DOMAIN
from custom_components.goes_bridge.coordinator import GoesBridgeError


async def test_user_flow(hass: HomeAssistant, client) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    client["state"].side_effect = GoesBridgeError("refused")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "station.example", "port": 8765, "name": "Vitality GOES"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    client["state"].side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": " station.example ", "port": 8765, "name": "Vitality GOES"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Vitality GOES"
    assert result["data"] == {"host": "station.example", "port": 8765}
    assert result["result"].unique_id == "xyz_xxz001"
    await hass.async_block_till_done()
    assert hass.states.get("weather.vitality_goes") is not None


async def test_duplicate_is_rejected(hass: HomeAssistant, client, entry) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "other.example", "port": 8765, "name": "Again"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure(hass: HomeAssistant, client, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "10.0.0.9", "port": 9000}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {"host": "10.0.0.9", "port": 9000}


async def test_options_flow(hass: HomeAssistant, client, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("image.vitality_goes_regional_radar") is None

    hass.states.async_set("sensor.outdoor_temp", "40", {"unit_of_measurement": "°F"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "temperature_entity": "sensor.outdoor_temp",
            "correct_forecast": True,
            "nowcast_forecast": False,
            "images": ["radar"],
            "image_width": 1024,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["temperature_entity"] == "sensor.outdoor_temp"
    assert entry.options["nowcast_forecast"] is False
    # Saving the options reloads the entry: the image exists and the local sensor is used.
    assert hass.states.get("image.vitality_goes_regional_radar") is not None
    assert hass.states.get("weather.vitality_goes").attributes["temperature"] == 40

    # Clearing a sensor in a later visit removes it again.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"correct_forecast": False, "images": [], "image_width": 1024}
    )
    await hass.async_block_till_done()
    assert "temperature_entity" not in entry.options
    assert hass.states.get("image.vitality_goes_regional_radar") is None
